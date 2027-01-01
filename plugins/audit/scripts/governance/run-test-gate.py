#!/usr/bin/env python3
"""Run a phase's test gate, and answer the two questions an exit code cannot.

Measured live. A docs task's gate was `pre-commit run --all-files`, which
`/audit:init` had read off the repo's own config. Running it MODIFIED five source
files the task does not own -- `isort` and `black` are fix-in-place, and they
reported `Passed` BECAUSE they rewrote them. Had the run reached its commit step,
a documentation task would have carried +33/-62 of backend reformatting.

Then the same run produced the opposite failure. Narrowed to
`pre-commit run --files <the task's two markdown files>`, every hook SKIPPED --
that repo configures Python hooks only. Exit 0, zero checks performed, and the
task went to `done` on it.

SO ONE DESIGN PRODUCED BOTH FAILURE MODES, AND THE EXIT CODE SEPARATED NEITHER
FROM A REAL VERDICT: a gate that did too much, and a gate that did nothing. This
script exists because the two questions that tell them apart are cheap and
nobody was asking either:

  * DID THE GATE CHANGE THE TREE? `git status --porcelain -uall` before and
    after. A gate is a MEASUREMENT; one with side effects has answered a
    different question than the one asked, and a commit built on it carries work
    nobody reviewed. Any difference refuses the commit step regardless of the
    gate's own exit code. The flag is load-bearing and its limit is stated at
    `_tree_stamp.porcelain`: it expands a wholly untracked directory into its
    files, so a
    file CREATED in one is seen; it does not make the bracket content-aware, so a
    REWRITE of a file that was already untracked is invisible to it. And the
    answer is a STATUS WORD (`GATE_MUTATED`) and not only an exit code: the
    refusal used to survive in the code this process returned and in a paragraph
    addressed to the model, while the row it wrote said `passed`.
  * DID ANYTHING ACTUALLY RUN? Runners that say so are read and the count is
    reported. `pre-commit` prints one line per hook and says `Skipped`; nothing
    read it. A count of zero is reported as `NO CHECK RAN`, which is not the same
    answer as green and must never be spelled like it.
  * DID THE OS END IT, RATHER THAN THE RUN ANSWERING? A child
    the kernel kills comes back with a code that is merely `!= 0`, so the verdict
    read `sh -c 'kill -9 $$'` and `sh -c 'exit 1'` as ONE answer: exit -9 and
    exit 1, both `GATE RED`, both recorded `failed`. The signal was ALREADY on
    the record as `steps[].exit`, so this runner had observed it and the verdict
    threw the observation away -- and on another project 2 of 10 recorded
    failures were exit 139, which is the shell's spelling of a segfault. The cost
    is not only the wrong word: it writes a false red into a hash-chained ledger,
    and it spends a `maxAttempts` retry on something no code change can fix,
    which is the opposite of what `reference/orchestrator.md` says an
    infrastructure failure costs. A killed step is `could-not-run`, and the
    signal travels beside it with the basis naming WHICH of the two channels
    reported it -- see `ended_by_signal`.

WHY A SCRIPT AND NOT AN INSTRUCTION. `reference/orchestrator.md` could tell the
orchestrator to bracket the gate, and it would -- most of the time. That is the
argument `journal-writes.py` makes against a prompt in its own docstring: a rule
depending on the model remembering holds until a session forgets, a harness runs
a different orchestrator, or somebody adds a gate by hand next year. The bracket
lives in code so the gate cannot be run without it.

  * DID IT TOUCH WHAT THE TASK OWNS? The third shape of the same
    design. Measured live: a UI vitest suite, two files, nine tests, all green,
    against a diff that was a one-value edit to a JSON manifest. Exit 0, a real
    non-zero count, and no relationship between what ran and what changed. The
    count above exists so a ZERO cannot pass for green; a non-zero count that
    overlaps the diff nowhere is the same false verdict with better cover. The
    paths the runner prints are intersected with the `files` the work under test
    declares -- the phase's tasks, or one task with `--task` -- and the answer is
    STATED.

WHAT IT DOES NOT DO. It does not narrow the gate to the task's files, and the
overlap above does not refuse -- it reports. That distinction is the whole of
this design's decision. Narrowing changes what a per-task gate MEANS for every manifest
already written; and the overlap is derived from paths a runner HAPPENS to print,
which is a heuristic, and a heuristic that refuses manufactures false refusals in
a guard people would then learn to route around. Where the runner prints no paths
at all the answer is "not knowable from this output" and never "no overlap" --
the same rule the check count follows, for the same reason. What this guarantees
is that no outcome is silent.

AND THE CHEAPEST GATE IS THE ONE THAT DOES NOT RUN TWICE. A phase signed off more
than once runs its gate again over bytes nothing has touched, and the ledger
beside it already holds what that gate answered - so a run whose tree content and
whose declared gate match a recorded one REPEATS that verdict instead of taking
it again. The identity is a content digest and never `testedState`, whose dirty
half records which paths were dirty and not what is in them; `REUSE_LIMIT` states
what a match does and does not establish, `--no-reuse` is the way back to a
measurement, and every surface that shows the verdict says it was repeated and
names the run it came from. A repeat is not a run, and nothing here lets a reader
read it as one.

`--tree DIR` MEASURES IN ANOTHER DIRECTORY AND RECORDS IN THE PROJECT: the
commands run in DIR and the digests are read from it, the row lands in the
project's ledger, and `testedState.tree` names DIR by a hash key, never a path.
It is refused with `--full` and `--reconcile`, and for a DIR that does not exist.
A recorded `--task` gate without `--tree` is refused when the task has a wave tree
registered under the project and not yet integrated: the project's checkout is
not where its work is.

Exit codes:
  0  every command passed, the tree is unchanged, and at least one check ran
  1  a command failed, or the gate mutated the tree, or nothing ran, or the OS
     ended a step, or a stop signal cut the run short before every step had
     reported
  2  the gate could not be asked (no manifest, no such phase)
"""
import argparse
import ast
import contextlib
import filecmp
import hashlib
import json
import os
import posixpath
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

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
import _worktrees  # noqa: E402  (list_worktrees/read_provenance: the task's wave tree, by its marker)
import _tree_stamp  # noqa: E402  (the ONE tree identity: porcelain + the three fields)
import _proc_group  # noqa: E402  (a child tree stopped whole; a stop signal as an exception)
import _evidence_io as _ev  # noqa: E402  (where a run is recorded, and the pointer)
import _verdict_binding as _vb  # noqa: E402  (code_key: the one content identity, recorder paths left out)
import _journal_io  # noqa: E402  (VALUE_TRUNCATED: the mark a row's clipped line ends in)
import _manifest_io as _mio  # noqa: E402  (dual-format loader: single file OR shards)
import _manifest_vocab as _vocab  # noqa: E402  (_strip_line_suffix: one reading of a
#                                  `files` entry's `:line-range` suffix, shared with
#                                  `commit-task-work.py` and `audit-task.py` rather
#                                  than re-parsed a fourth time here)
import _manifest_phases as _phases  # noqa: E402  (subject_of/is_suite_path/gate_entry_paths:
#                                  the one filename bound "is this path a test file" builds
#                                  on, moved out from under a leading underscore here rather
#                                  than copied; own_gate_entries: the entries `--own`
#                                  runs, which the executor brief asks too)
import _task_outputs as _touts  # noqa: E402  (`covers`: the one rule for whether a declared path holds a file)
import _fmt  # noqa: E402  (human_duration: a recorded durationMs, in the one spelling
#                           the terminal and the rendered report both print it in)
import _loader  # noqa: E402  (load_hooks_config: logs_dir/ensure_local_dir, for --own's
#                              raw log - the same self-ignoring local directory every
#                              hook already makes state and logs under)
import _status_facts  # noqa: E402  (CLOSED_BUG: the one reading of "not open", for a
#                                    mute whose bug is closed)
import _panel_write  # noqa: E402  (project_of_manifest: the project a named manifest is in)
import _runner_output as _ro  # noqa: E402  (every reading of what a test runner
#                                         printed: its summary, its failure lines)
import _affected_tests as _affected  # noqa: E402  (which suites a task's change
#                                     can break, by which arm, and the one
#                                     gathering of what that reads; this file
#                                     runs the steps its answer names)
import _invariants  # noqa: E402  (record_rels/is_record_path: the one definition of
#                                  which paths are the plan's records, shared with
#                                  integrate-task, audit-task and commit-task-work)
import _manifest_rules as _rules  # noqa: E402  (bound_validator: the plan revalidated with a held full run in place)
import _locks  # noqa: E402  (resource_lock: a gate step's machine resources)
import _config_rules  # noqa: E402  (phase_gate_only_split: the one reading of
#                                    executor.phaseGateOnly, the writer's too)
import _suite_command as _suite_cmd  # noqa: E402  (_suite_runner/_selects_cases/
#                                    _runs_whole_tree: the one reading of a step
#                                    that calls a suite runner with no path)
import _runner_collects as _collects  # noqa: E402  (collects: which suites that
#                                     runner's own collection rule takes)
import _gate_blocks  # noqa: E402  (select_blocks: the blocks of a changed
#                                  module's own staged suite a task gate runs)
import _impact  # noqa: E402  (suite_stems: the names a module's own suite goes by)
import _block_culprit  # noqa: E402  (red_blocks: the blocks a fix task's failing run
#                                    was red in, which its gate's cut keeps)
import _staged_cases  # noqa: E402  (stage_rows: whether a suite is staged at all)

E_OK, E_FAIL, E_ASK = 0, 1, 2
# A `--record` run (green or red) whose record in the plan could not be stored -
# for a task or phase run the shard record, for a `--full` run the plan's
# full-run record or a phase's holding of it - the only copy either has, since
# no evidence row is written beside it. Its own code because it is neither the work's failure (1) nor a
# usage error (2): the gate measured, and the record the caller asked for does
# not exist - so a pre-push or CI step reading the exit code must not read 0 as
# a pass, nor 1 as a recorded red. Without `--record` nothing changes.
E_UNRECORDED = 3

# --- what did not finish ------------------------------------------------------
# The two ways a step produces no verdict, kept APART because they are different
# repairs. Before this they were one: `_shell` caught `TimeoutExpired` and
# `FileNotFoundError` in one `except Exception` and reported exit 127 for both, so
# "the suite hung" and "the binary is missing" arrived identical.
#
# NOT SPELLED AS EXIT CODES. 124 and 127 are conventions a real command may also
# return on its own, so reading a category out of the number would let a child
# claim a category by exiting with it. The category comes from what the WRAPPER
# observed and travels beside the code.
TIMED_OUT = _ev.STEP_TIMED_OUT
# ...and `could-not-run` IS THE CLASS "this step produced no verdict, for a
# reason that is not the work's", which is WIDER than the sentence the schema
# used to carry for it ("the runner never started -- no interpreter, an
# unreadable command"). The widening is a deliberate decision and it is recorded
# here rather than only in a plan, because the next reader meets the word before
# they meet the reasoning:
#
#   * THE CLASS ALREADY HELD MORE THAN THE SENTENCE ADMITTED. `never_started`
#     below assigns this word off a POSITIVE ZERO - a runner that started, died
#     before its first test and printed a summary saying none ran - and
#     `render`'s own banner has described the class as "a missing command, A
#     RUNNER THAT DIED BEFORE ITS FIRST TEST, a port it could not bind" for as
#     long as that arm has existed. So the description lagged its own code, and
#     a killed child is a new MEMBER of an existing class rather than a new
#     class.
#   * THE WORD IS THE REPAIR, AND THE REPAIR IS THE SAME ONE. Fix the runner and
#     re-run; do not spend a retry on the task. That is correct verbatim for a
#     missing interpreter, for a sandbox that could not bind a port, and for an
#     out-of-memory reaper.
#   * THE PRECISION IS NOT LOST, IT IS PLACED. A verdict word is the coarse
#     summary a threshold reads; WHICH infrastructure failure this was is a
#     per-step observation, so it rides on the step as `signal` plus the basis
#     that says how it was known. This repo's rule is that a claim carries its
#     basis, not that every diagnostic distinction earns a word a gate switches
#     on.
#
# WHAT THE ALTERNATIVE WOULD HAVE COST, stated as a fact and not as the reason:
# a fourth no-verdict member reaches the schema enum, `_status_facts`, both
# renderers' label tables and sort orders, two stylesheets, `audit-status.py`'s
# condition help, `reference/orchestrator.md`, the README and the build guide -
# and a word shipped ahead of the two label tables is a verdict the panel and
# the report cannot name.
CANNOT_RUN = "could-not-run"

# ...and the third one, which is NOT a step's. A stop signal arrives at THIS
# process rather than at one command, so it has no step to hang off, and the step
# it cut short reported nothing: the run keeps the steps that FINISHED and stops
# there rather than inventing a row for work that never came back.
#
# THE WORD SHIPPED FOR RELEASES WITH NOTHING PRODUCING IT. It was in the plan
# schema's enum, in both renderers, and in two documents listing what gets
# written -- and `run_status` could only ever answer the four words above it. That
# made the fourth commit point of the negative-evidence policy, the sweep at
# `/audit:resume`, a sweep with nothing to sweep: an interrupted run left no
# record at all, which is the exact hole the policy was written to close.
CANCELLED = "cancelled"

# What a cancelled run names as its cause when the interrupt carried no name.
# REACHABLE, not defensive: `run_gate` is a library function, and a caller that
# never armed the handlers below meets Python's own bare `KeyboardInterrupt`. A
# `cancelled` status with no basis beside it is the one thing this record may not
# write, so the gap is filled by SAYING it is a gap.
UNNAMED_SIGNAL = "an unnamed interrupt"

DEFAULT_TIMEOUT_SECONDS = 3600

# How many characters of a sample a basis line may spend before `_output.some_of`
# stops and says how many it did not show. In CHARACTERS rather than elements,
# which is that helper's whole argument: a step name is short and a
# `node_modules/...` stack frame is not, so an element count says nothing about
# how long the line comes out. These strings are copied verbatim into a COMMITTED
# ledger row, so the budget is a size limit on the record and not only on a
# terminal - for every item after the first: `some_of` shows its first item
# whole whatever its length, so a sample whose item is a whole command passes a
# render that cuts it (`sample_name`).
SAMPLE_BUDGET = 160


def sample_name(name):
    """One step's name as a basis sentence samples it: whole when it fits
    `SAMPLE_BUDGET`, else cut to it, saying how much was left out. A step's
    name is its command, which the step itself carries whole; a gate whose
    step was a long sweep carried that command into its count's sentence
    entire."""
    text = str(name)
    if len(text) <= SAMPLE_BUDGET:
        return text
    return "%s... (%d more characters)" % (text[:SAMPLE_BUDGET],
                                           len(text) - SAMPLE_BUDGET)

# --- how much did it do -------------------------------------------------------
# Runners that report their own step count, and the words they end a step with.
# Read as a COUNT and never as a verdict - the verdict is the exit code's job, and
# what was missing is the SIZE of the thing behind it. A runner absent from BOTH
# tables below yields `None`, which is reported as "not knowable from this runner"
# and never as zero: guessing zero would refuse a passing gate, and guessing one
# would bless a skipped one.
_STEP_WORDS = {
    "pre-commit": ("Passed", "Failed", "Skipped"),
}

# ...AND THE TABLE ABOVE WAS ONE ENTRY WIDE, WHICH MADE A DOCUMENTED RULE
# UNREACHABLE. `reference/execute-task.md` step 4 asks a caller to tell
# "the gates ran and failed" apart from "the gates could NOT run: missing command,
# runner crash before tests, zero tests collected" -- and every real test runner
# answered `None` to "how many ran", so the zero that distinction turns on could
# not occur outside a `pre-commit` gate. Measured live: `mongodb-memory-server`
# could not bind a port in a sandbox, the suite died at exit 48 with no test
# executed, and the ledger recorded GATE RED against the task's name.
#
# SO THE RUNNERS' OWN SUMMARIES ARE READ TOO, and the tables that read them
# live in `_runner_output`, a module of its own because a second entry point
# asks the same output the same questions. `_STEP_WORDS` is still asked FIRST,
# so a `pre-commit` gate that wraps a test hook keeps counting hooks and not
# the tests inside one of them.
# The names below ARE that module's objects, not copies of them.
_SUMMARY_PAIR = _ro._SUMMARY_PAIR
_CSI_TEXT = _ro._CSI_TEXT
_SUMMARY_READERS = _ro._SUMMARY_READERS
summary_reader = _ro.summary_reader
summary_readers = _ro.summary_readers
summary_count = _ro.summary_count
_FAILURE_READERS = _ro._FAILURE_READERS
JEST_EXEC_ERROR = _ro.JEST_EXEC_ERROR
_JEST_SUITE_HEADER = _ro._JEST_SUITE_HEADER
_ANSI = _ro._ANSI
jest_failures = _ro.jest_failures
_VITEST_FAIL_LINE = _ro._VITEST_FAIL_LINE


# --- whose writes did the bracket catch ---------------------------------------
# THE REFUSAL LIVED ONLY IN THE EXIT CODE AND IN PROSE. `render` has printed
# `GATE MUTATED THE TREE` and returned E_FAIL for as long as the bracket has
# existed, and `reference/orchestrator.md` tells the model not to commit on such a
# run -- but `run_status` took no tree argument and had no tree arm, so the ROW
# said `passed` and `pointer_for` cached that word onto `task.testEvidence`. The
# live signal was right and the record was wrong, which is the worse half: the
# exit code is read once, by whoever was watching, and the record is what a reader
# consults a week later. `--fail-on failing-tests` read the record and passed the
# run.
#
# THE WORD NAMES THE ACTOR, not the event, and that is the whole content of the
# split below: `treeMutated` says WHAT moved, `owned` is the half attributable to
# the gate, and this is the word for that half. The event already had a spelling -
# the `tree-mutated` observation mark both surfaces render off the FULL set - and
# reusing it here would have put one string in two vocabularies, one of which
# cannot attribute anything.
GATE_MUTATED = "gate-mutated"


def _norm(path):
    """One spelling for a path, so two readings of one file compare equal."""
    text = str(path or "").replace("\\", "/").strip()
    while text.startswith("./"):
        text = text[2:]
    return text.rstrip("/")


def _declared_by(line, declared):
    """Whether a porcelain LINE names a path the work under test declares.

    Every path the line names is asked and not only the one that exists now
    (`_evidence_io.porcelain_paths`): a rename takes a declared file away under
    one name and brings it back under another, and either half is the gate
    rewriting its own subject.

    A DECLARED ENTRY IS ALSO TRIED AS A DIRECTORY PREFIX, which widens toward the
    refusing class on purpose. A manifest entry naming a directory means the
    files under it, and the direction a guard may be wrong in is claiming a path
    it might own rather than handing it to the half that only reports.
    """
    for path in _ev.porcelain_paths(line):
        path = _norm(path)
        for entry in declared:
            if _touts.covers(entry, path):
                return True
    return False


def classify_mutations(mutated, owns):
    """`(owned, foreign, basis)` - whose writes the tree bracket caught.

    `_tree_stamp.porcelain` describes the WHOLE repository with no pathspec, so
    the bracket
    sees every write that lands between its two snapshots and not only the
    gate's. `reference/orchestrator.md` encourages running tasks with disjoint
    `files` in PARALLEL, which makes a sibling executor's writes land inside that
    window as a matter of course. Measured live on a project whose gates are all
    read-only -- `eslint` with no `--fix`, `tsc --noEmit`, `vitest run`,
    `vite build` -- one run named a file owned by a DIFFERENT task, and another
    went red across dozens of paths and green on an identical re-run.
    `GATE MUTATED THE TREE` refuses the commit step whatever the gate's own exit
    code says, so a false positive there halts a correct run.

    THE REPAIR IS A CLASSIFICATION AND NEVER A MUTE. That same verdict correctly
    revealed a second session writing into one working directory on another
    project, and that has to keep working - so this is two sets with two meanings
    and two responses, not one set with the volume turned down.

    AND THE COST IS REAL, SO IT IS STATED HERE RATHER THAN FOUND LATER. The
    backend source files a docs task's `pre-commit run --all-files` gate
    rewrote land in `foreign` under `--task`, because those
    files are precisely what that task does not declare. Porcelain reports WHAT
    moved and never WHO moved it, so a gate writing outside its own subject and a
    sibling writing anywhere at all are indistinguishable from these two
    snapshots. That half is therefore reported with both readings named, and no
    longer refused. What still refuses is `owned`: a gate that rewrote the files
    it was grading has made its own verdict a claim about bytes it produced, and
    there is no benign reading of that one.

    NOTHING IS GUESSED WHERE NOTHING IS KNOWN. With no declared files there is no
    ownership to sort by, so both halves come back None and the basis says so;
    `render` then attributes the whole set to the gate, which is what it did
    before this existed and the direction a guard is allowed to be wrong in.
    """
    if mutated is None:
        return None, None, "no comparison was made, so nothing can be attributed"
    declared = [_norm(f) for f in (owns or [])
                if isinstance(f, str) and f.strip()]
    if not declared:
        return None, None, ("the work under test declares no files, so a changed "
                            "path can be attributed neither to it nor away from it")
    owned, foreign = [], []
    for line in mutated:
        (owned if _declared_by(line, declared) else foreign).append(line)
    return owned, foreign, ("%d of %d changed path(s) are declared by the work "
                            "under test" % (len(owned), len(mutated)))


def attributed_mutations(mutated, owned, foreign):
    """`(refused, reported)` - which changed paths refuse a verdict, and which
    may only be named beside one.

    ONE EXPRESSION, THREE READERS. `run_status`, `render` and `main`'s `--json`
    arm each had to decide what "the gate rewrote its own subject" meant, and two
    of them wrote the fallback out by hand while the third had no arm at all -
    which is how the record and the exit code came to disagree about the same
    run. A rule spelled once cannot let that happen.

    THE FALLBACK IS THE DIRECTION A GUARD MAY BE WRONG IN. `owned is None` means
    `classify_mutations` had no declared files to sort by, so nothing can be
    attributed either way; the whole set is then charged to the gate, which is
    what this verdict did before the split existed. `mutated is None` - no
    comparison was made at all - comes back as an empty refusal, because a
    comparison nobody made cannot refuse anything; `treeBasis` is what says so.
    """
    if owned is None:
        return list(mutated or []), []
    return list(owned), list(foreign or [])


# --- what the tree ALREADY carried, and the one red it excuses ----------------
# THE SNAPSHOT IS THE EARLIER ONE, AND THAT IS THE WHOLE FAULT. Everything above
# sorts `after - before`: what moved DURING the run. The row this exists for had
# `treeMutated == []` - the value that means KNOWN CLEAN - because the sibling
# executor's file was ALREADY half-written when the gate started, so nothing moved
# between the two snapshots and the bracket had nothing to attribute. The state
# that broke the gate was in `before` the whole time and no reader looked at it.
#
# WHAT WAS REPORTED. Three "false red" rows were brought by an operator; asked for
# the raw rows he withdrew two, which were real failures with counts in the
# thousands. The survivor was a task gate whose typecheck exited non-zero and
# whose jest step collected nothing, run in a shared tree while a sibling task's
# executor was editing files. `tsc` compiles the WHOLE PROGRAM, so a half-written
# file belonging to another task fails it regardless of whose file it is.
#
# NOTHING HERE EXCUSES ANYTHING ON ITS OWN. `unattributable_failure` below is the
# decision and every clause it asks is stated there with what goes wrong without
# it; these two functions only answer the questions it asks.


def dirty_outside(before, owns):
    """`(paths, basis)` - what the tree already carried that this work does not declare.

    THE SPLIT IS `classify_mutations`' AND IS NOT COPIED, because the question is
    the same question - does this porcelain line name a declared file - asked of
    a different set of lines. A second spelling of that would answer a rename or
    a git-quoted path differently the first time either was fixed in one place.

    NOTHING IS EXCUSED WHERE NOTHING CAN BE ATTRIBUTED, which is the direction
    this function has to be wrong in. With no declared files EVERY dirty path is
    trivially "outside the declared scope", so reading an empty scope as foreign
    dirt would excuse every failing run on every dirty tree - real failures turned
    into infrastructure, permanently, in a hash-chained row. `classify_mutations`
    already answers None for exactly that state and this keeps it a None.
    """
    if before is None:
        return None, ("git could not describe the tree before the run, so what "
                      "it already carried is not knowable")
    if not before:
        return [], "the tree carried no dirty path when the run started"
    _owned, foreign, _basis = classify_mutations(before, owns)
    if foreign is None:
        return None, ("the work under test declares no files, so a path that was "
                      "already dirty can be attributed neither to it nor away "
                      "from it")
    if not foreign:
        return [], ("every path dirty at run start is one the work under test "
                    "declares")
    return foreign, ("%d of %d path(s) dirty at run start name no file this work "
                     "declares: %s"
                     % (len(foreign), len(before),
                        _output.some_of(foreign, budget=SAMPLE_BUDGET)))


def _named_by_run(line, named):
    """Whether the run's own output mentioned a path this porcelain line names.

    BOTH OF THE LINE'S NAMES ARE ASKED, for `_declared_by`'s reason: a rename
    carries two, and a runner blaming either of them is blaming this line.

    `_PATHISH` over-matches on purpose and that is tolerable here for a narrower
    reason than the one `files_named` gives. A spurious token can only widen the
    excuse if it is spelled EXACTLY like a path git reports as dirty, which is a
    far smaller set than "any token that looks path-shaped".
    """
    if not named:
        return False
    spellings = set(_norm(p) for p in _ev.porcelain_paths(line))
    return any(_norm(tok) in spellings for tok in named)


def unattributable_failure(failed, ran_total, before, owns, named):
    """`(paths, basis)` for a red that is NOT this work's; `(None, None)` for one
    that is.

    EVERY CONJUNCT OR NEITHER, and the ones after the first are what keep this
    honest. A suite that collects nothing because THIS work left a syntax error
    in a test file, and a red-first test written against a module that does not
    exist yet, both measure exactly nothing and are both the work's own failure.
    Excusing those records no verdict, spends no retry on work that needs one,
    and hides the defect - real failures excused as infrastructure. So the zero
    moves nothing on its own.

    AND AMBIENT DIRT IS NOT EVIDENCE EITHER, WHICH IS THE THIRD CONJUNCT AND WAS
    MEASURED RATHER THAN REASONED. Driven end to end on a scratch project: the
    second run of the same gate was excused by the FIRST run's own bookkeeping -
    the manifest pointer, the evidence ledger and the journal, none of which a
    task declares and none of which can fail a typecheck. That is not a corner
    either: `reference/execute-task.md` step 2 edits the phase's manifest file
    (`status`, `attempts`, `startedAt`) before the executor is spawned, so the
    plan's own state is dirty and undeclared at EVERY gate run in the real
    workflow, and a rule reading tree state alone would excuse every red that
    measured nothing, permanently, and make the paragraph above unreachable.
    So the dirty path must be one the RUN ITSELF BLAMED: the reported row's
    typecheck printed `other/sibling.ts(2,1): error TS1005` - the very file the
    sibling executor was half way through writing. That is attribution evidence
    rather than a coincidence of timing, and it is the operation the excuse now
    reads instead of the weather.

    WHAT THAT COSTS, STATED RATHER THAN FOUND LATER: a runner that prints no
    paths, or prints them in a shape `files_named` does not recognise, never
    reaches this arm however dirty the tree was. Its red STANDS - which is the
    direction an excuse has to be wrong in, because the other one is a verdict
    nobody records and a retry nobody spends.

    IT ONLY EVER DISPLACES `failed`, so it is asked only where there is a red to
    attribute. A gate that came back green having measured nothing is
    `no-checks`, which blames nobody and names its own repair (the gate skipped
    everything - fix the gate), and a tree somebody else made dirty explains none
    of that.

    THE ZERO IS THE RUN'S, READ FROM `ran_total` AND NOWHERE ELSE. That is the
    same number `measured_state` reads one row down to write `nothing` on a step,
    and asking the two questions off two values is how a row and a verdict come
    to disagree about one run. It is a POSITIVE zero: `ran_total is None` means no
    runner in this gate published a count, which is not evidence that nothing ran
    - the rule `run_status` and `never_started` already follow.
    """
    if not failed or ran_total != 0:
        return None, None
    paths, basis = dirty_outside(before, owns)
    if not paths:
        return None, None
    blamed = [line for line in paths if _named_by_run(line, named)]
    if not blamed:
        return None, None
    return blamed, ("this gate measured nothing and came back red naming a file "
                    "that was already dirty when it started and that this work "
                    "does not declare, so its red is not evidence about this "
                    "work: %s; the run named %s"
                    % (basis, _output.some_of(blamed, budget=SAMPLE_BUDGET)))


# --- a red the base commit already carried ------------------------------------
# A TASK GATE RUNS ON ITS BASE PLUS ITS OWN WORK, so a suite the base already
# fails is red in every task gate started from that base, whatever each task
# did. The answer here is what the VERDICT SAYS about such a red, never whether
# it is one: the run keeps its `failed` status, `commit-task-work` still refuses
# it through `_verdict_binding`'s red arm, and only the owner's override passes
# it. The base is read from the ledger, never assumed: with no run recorded at
# the base commit the verdict says so and charges nothing either way.
BASE_RED_AT = "red at base too"
BASE_RED_ONLY = "red only where the base is red"
BASE_RED_INTRODUCED = "red the task introduced"
BASE_RED_NO_CHECK = "red with no failing check"
# The basis `failing_lines` and `failing_suites` give a list they cut at its
# bound: a case or a suite past the cut is on no row, so the list is not every
# one that failed. The phrase is `_evidence_io`'s, which the drive reads too.
CASES_CUT = _ev.LIST_CUT


def _base_step(base_steps, step):
    """`_evidence_io.base_step`: the base run's step answering for `step`,
    the one rule `base_unmeasured` reads a measured step by too - a base step
    that reached no verdict, or ran no check, answers for nothing."""
    return _ev.base_step(base_steps, step)


def _ran_no_check_why(step):
    """The one wording for a base step that exited having counted and named no
    check: `BASE_RAN_NO_CHECK`, the phrase the drive looks for in the unknown
    words."""
    return ("%s (exit %s, nothing counted or named)"
            % (_ev.BASE_RAN_NO_CHECK, step.get("exit")))


def _unmatched_base_why(same_named):
    """Why the base steps `same_named` - the base run's steps of a red step's
    name - answer for nothing: one exited having counted and named no check
    (`_evidence_io.step_measured`), one reached no verdict, or there is none."""
    ran_none = [st for st in same_named
                if _ev.step_answered(st) and not _ev.step_measured(st)]
    if ran_none:
        return _ran_no_check_why(ran_none[0])
    if same_named:
        return "the base run's step of that name reached no verdict"
    return "the base run has no such step"


def _case_key(line):
    """`(script, name, cut)` - what one failing line is compared by across two
    runs. A house case, `<script>: FAIL <label>` as
    `_runner_output.house_case_lines` writes it, is its script and its id - its
    whole label where it leads with none - since a label carries values a
    second run may print differently; any other runner's line is its text up
    to the ` - ` that opens its reason. `cut` says the line is a row's, clipped
    at a value's bound (`_journal_io.VALUE_TRUNCATED`), so its name is only the
    head of the one the runner printed."""
    text = str(line).strip()
    cut = text.endswith(_journal_io.VALUE_TRUNCATED.strip())
    if cut:
        text = text[:-len(_journal_io.VALUE_TRUNCATED.strip())].rstrip()
    script, sep, label = text.partition(": FAIL ")
    if sep:
        label = label.strip()
        case_id = _ro.house_case_id(label)
        return (script.strip(), case_id or label,
                cut and case_id is None)
    head = text.split(" - ", 1)[0].strip()
    return None, head, cut and head == text


def _escaped(line):
    """Whether a failing line is one of the house harness's fixed escape labels
    (`_runner_output.HOUSE_ESCAPES`): a body or a block that raised, or a case
    id given twice. The label is the same words whatever raised, so it names
    no case, and two different crashes would match on it."""
    _script, sep, label = str(line).partition(": FAIL ")
    return bool(sep) and any(m in label for m in _ro.HOUSE_ESCAPES)


def _suites_cut(step):
    """Whether a step's failing suites were cut at their bound, so a suite past
    the cut is on no row (`_evidence_io.suites_cut`)."""
    return _ev.suites_cut(step)


def _same_case(one, other):
    """Whether two `_case_key`s name one case: the same script and name, or -
    where a row clipped one of them - the clipped name the head of the other."""
    if one[0] != other[0]:
        return False
    if one[1] == other[1]:
        return True
    return ((one[2] and other[1].startswith(one[1]))
            or (other[2] and one[1].startswith(other[1])))


def step_cases(step):
    """`{suite: {"cases": set(case keys), "escaped": bool}}` - the failing
    cases a recorded step's lines name, each under the suite it belongs to
    (None for a line no suite of the step's claims), and whether a line of the
    suite was an escape label (`_escaped`), which is kept apart and never a
    case; or None when the lines are not that list: the basis says no runner
    named a case, the lines are a tail of output, or the list was cut at its
    bound (`CASES_CUT`), so a case past the cut is on no row."""
    basis = str(step.get("failingBasis") or "")
    lines = step.get("failing") or []
    if not lines or _ev.NAMED_FAILING not in basis or CASES_CUT in basis:
        return None
    suites = [str(p) for p in step.get("failingSuites") or []]
    out = {}
    for line in lines:
        key = _case_key(line)
        suite = key[0] if key[0] is not None else next(
            (p for p in suites if str(line).startswith(p)), None)
        entry = out.setdefault(suite, {"cases": set(), "escaped": False})
        if _escaped(line):
            entry["escaped"] = True
        else:
            entry["cases"].add(key)
    return out


# A SUITE THE SWEEP NAMED RED WITH NO FAILING CHECK IN IT. The sweep prints a
# `FAIL  <path>: <why>` line for a file it stopped at its bound, one that crashed
# before any case, or one that wrote outside its fixtures, and the row keeps the
# path (`failingSuites`) but not the why. Where the base step answering it was red
# too, on suites its runner named, the run's FAILING CHECKS are what tell the
# task's red from the base's - and a suite holding none of them is charged to the
# task only by being a member of a red step the base step was red on as well. So
# it is charged to nobody: `base_red` names it apart (`noCheck`) on a line of its
# own, and a reading whose every failing check is red at base stays `base-only` -
# still red, still binding as red. Without the why, a crash before any case reads
# the same as a stop at the bound; the price is that such a crash waits for the
# base to be fixed before it is charged. Only where the step's case list is complete, holds a case, and every
# line of it names its suite (`_no_failing_check`): a list cut at its bound, a tail
# of output, or a jest title naming no file cannot say that a suite holds no case.
# A base step that was green answers as before - the step went red with the task's
# work alone, so a red suite in it is the task's.
NO_CHECK = "no-check"


def _no_failing_check(step, suite):
    """Whether `step`'s failing lines are a complete list of cases, each under
    the suite it belongs to (`step_cases`), naming no line at all in `suite`."""
    cases = step_cases(step)
    return cases is not None and None not in cases and suite not in cases


def _no_check_said(suite):
    """The sentence a suite red with no failing check is named under."""
    return ("%s (the sweep named it red, but no failing check of this run is in "
            "it and the base run, red too, named its own failing suites without "
            "it, so its red is not charged to the task)" % (suite,))


def _suite_at_base(suite, step, answering):
    """`"at-base"`, `"introduced"` or the reason the base cannot say, for one
    suite `step` names as failing, against the base steps `answering` for it.

    The base is red on the suite only where an answering step's runner named
    it failing; there the suite is at base ONLY on case evidence: the base
    lines name every case the task's lines name in it (`step_cases`). "At
    base" stops the task with no writer session to look again, so every
    reading that is not that evidence cannot say - two suite verdicts with no
    case on either side (a jest suite's bare titles, a crash before any case),
    a case list cut at its bound, a task's run that raised before its cases
    ended (the escape label matches any other crash), and a base run that
    raised before naming a case the task's names. An answering step that is
    green, or names other suites, ran it green - unless it named only as many
    suites as its row carries, or none at all, when it cannot say. Where it
    named other suites and the task's complete case list names no line in this
    one, the answer is `NO_CHECK`: no failing check of the task's run is in it."""
    red = [st for st in answering if _ev._counts_as_failed(st)
           and suite in _ev.named_failing_suites([st])]
    if not red:
        failed = [st for st in answering if _ev._counts_as_failed(st)]
        if any(not _ev.named_failing_suites([st]) for st in failed):
            return ("%s (red at base too, and the base run named no failing "
                    "suite)" % (suite,))
        if any(_suites_cut(st) for st in failed):
            return ("%s (the base run's failing suites were cut at their "
                    "bound, so whether it was red there too is not known)"
                    % (suite,))
        if failed and _no_failing_check(step, suite):
            return NO_CHECK
        return "introduced"
    mine = (step_cases(step) or {}).get(suite)
    theirs = [(step_cases(st) or {}).get(suite) for st in red]
    if mine is None or any(t is None for t in theirs):
        return ("%s (red at base too, and %s named its failing cases)"
                % (suite, "neither of the two runs"
                   if mine is None and all(t is None for t in theirs)
                   else "only one of the two runs"))
    if mine["escaped"]:
        return ("%s (red at base too, and the task's run raised before its "
                "cases ended; the escape label is the same words whatever "
                "raised, so it matches no case)" % (suite,))
    seen = [key for t in theirs for key in t["cases"]]
    if all(any(_same_case(key, at) for at in seen) for key in mine["cases"]):
        return "at-base"
    if any(t["escaped"] for t in theirs):
        return ("%s (red at base too, and the base run raised before its "
                "cases ended, so a case it does not name may never have run "
                "there)" % (suite,))
    return "introduced"


def _charge_step(step, base_steps, per_suite=None):
    """`(at_base, introduced, unknown)` for one red step against the base run's
    steps (`_charge_words`), a suite red with no failing check said among the
    unknown - the reading for a caller that keeps three lists."""
    at_base, introduced, unknown, no_check = _charge_words(step, base_steps,
                                                           per_suite)
    return at_base, introduced, unknown + [_no_check_said(s) for s in no_check]


def _charge_words(step, base_steps, per_suite=None):
    """`(at_base, introduced, unknown, no_check)` for one red step against the
    base run's steps; `no_check` the suites `_suite_at_base` answers
    `NO_CHECK` for.

    A declared step is answered by the base step of its name (`_base_step`). A
    DERIVED step's name carries its suite list, so a base run spells the same
    suites under another name or runs them under a declared step: each of its
    suites is answered by the step of its own name when the base has one, else
    by every base step known to have run that suite
    (`_evidence_io.step_runs_suite`). A step whose runner named no suite is
    compared as a whole - introduced when the base step was green, NOT
    KNOWABLE when it was red too, because neither run says whether the same
    thing failed. A step whose suites were cut at their bound adds one
    not-knowable entry for the suites past the cut, which no row carries.

    A JOINED step (`_evidence_io.step_parts`) is read part by part: a suite one
    of its affected steps' names lists is answered as a derived step's, and
    any other is its declared entry's, answered by the base step of that
    entry's name.

    A DECLARED STEP MEASURED SUITE BY SUITE is read through `per_suite`, the
    base step answering each suite it named (`_per_suite_base`): a suite is
    answered by its own base step alone, and one no base step ran is not
    comparable - a base never answers for a suite it did not run."""
    named = _ev.named_failing_suites([step])
    same = None if per_suite is not None else _base_step(base_steps, step)
    declared, derived = _ev.step_parts(step.get("name"))
    joined = declared is not None and bool(derived)
    if same is None and per_suite is None and not (
            (_ev.is_derived_step(step.get("name")) or joined) and named):
        return [], [], ["%s (%s)" % (step["name"], _unmatched_base_why(
            [st for st in base_steps or [] if isinstance(st, dict)
             and st.get("name") == step.get("name")]))], []
    if not named:
        if not _ev._counts_as_failed(same):
            return [], [step["name"]], [], []
        return [], [], ["%s (red at base too, and neither run named its failing "
                        "suites)" % (step["name"],)], []
    at_base, introduced, unknown, no_check = [], [], [], []
    if _suites_cut(step):
        unknown.append("%s (its runner named more failing suites than the row "
                       "carries, so a suite past the cut is compared with "
                       "nothing)" % (step["name"],))
    listed = _ev.derived_step_suites(step.get("name"))
    for suite in named:
        if per_suite is not None:
            answering = [per_suite[suite]] if suite in per_suite else []
        elif same is not None:
            answering = [same]
        elif joined and _ev.resolve_named(suite, listed)[0] is None:
            entry = _base_step(base_steps, {"name": declared})
            answering = [] if entry is None else [entry]
        else:
            ran = [st for st in base_steps or []
                   if _ev.step_runs_suite(st, suite)]
            answering = [st for st in ran if _ev.step_measured(st)]
            silent = [st for st in ran if _ev.step_answered(st)
                      and not _ev.step_measured(st)]
            if silent and not answering:
                unknown.append("%s (%s)" % (suite, _ran_no_check_why(silent[0])))
                continue
        word = (_suite_at_base(suite, step, answering) if answering
                else "%s (no step of the base run ran it)" % (suite,))
        if word == "at-base":
            at_base.append(suite)
        elif word == "introduced":
            introduced.append(suite)
        elif word == NO_CHECK:
            no_check.append(suite)
        else:
            unknown.append(word)
    return at_base, introduced, unknown, no_check


def _timed_out_at_base(step, base_steps):
    """`(at_base, introduced, unknown)` for a step the task's run stopped at
    the gate's timeout, against the base run's steps: the same step stopped
    there too is at base - the base shows the same shape - and one the base
    ran green is the task's own; a base step that finished red is another
    failure than a hang, so not comparable, and none of its name is none."""
    name = str(step.get("name"))
    same = _ev.timed_out_base_step(base_steps, step)
    if same is None:
        return [], [], ["%s (%s)" % (name, _unmatched_base_why(
            [st for st in base_steps or [] if isinstance(st, dict)
             and st.get("name") == step.get("name")]))]
    if _ev.step_timed_out(same):
        return [name], [], []
    if same.get("exit") == 0:
        return [], [name], []
    return [], [], ["%s (the task's run stopped it at the gate's timeout; the "
                    "base run finished it red, which is another failure than "
                    "a step that does not finish)" % (name,)]


def base_red(steps, head, task_id, rows):
    """`{"run", "head", "task", "atBase", "introduced", "unknown", "verdict",
    "basis"}` - this run's red steps read against the newest run recorded at
    its base commit `head` (`_evidence_io.base_run`: a run on a clean tree at
    that commit, never one of `task_id`'s own), BY THE FAILING CASE: a suite
    is red at base too only when the base names every case this run names in
    it (`_charge_step`). A declared step measured suite by suite there is
    read against the per-suite base runs instead (`_per_suite_base`), and a
    reading that took more than one run names them under
    `BASE_RUNS_READ_KEY`.

    `verdict` is `base-only` when every red suite is red at base too,
    `introduced` when any red is the task's own, `not-knowable` when some red
    cannot be compared, and `no-base` when no such run is recorded at `head` -
    or `head` itself is unknown. None when nothing in `steps` is red.
    `base_reading` adds the one more word, `unreadable`.

    `noCheck`, present only when some suite is one, names the suites red with
    no failing check of the run in them where the base step was red too
    (`NO_CHECK`): charged to nobody and printed on a line of their own
    (`base_red_lines`). They never stand alone: the case lines that say no
    check is in them name the suites holding those checks, and each of those
    is read at base, introduced or not comparable itself. A row keeps the
    reading's fixed keys (`_evidence_io._base_red`), so not this one: what a
    row says of such a suite is that it charges it to nobody."""
    red = [st for st in steps or [] if _ev.base_asked(st)]
    if not red:
        return None
    out = {"run": None, "head": head, "task": None, "atBase": [],
           "introduced": [], "unknown": [], "verdict": "no-base"}
    if not head:
        out["basis"] = ("git named no HEAD for this run, so no run at its base "
                        "commit can be looked up")
        return out
    # A joined step's affected suites find a base the way a derived step's do,
    # and its declared entry is asked for by the entry's own name.
    base = _ev.base_row_for(red, head, task_id, rows)
    base_steps = [st for st in (base or {}).get("steps") or []
                  if isinstance(st, dict)]
    per_suite = [None if _ev.step_timed_out(step)
                 else _per_suite_base(step, head, task_id, rows, base_steps)
                 for step in red]
    used = [r for answers in per_suite if answers
            for r, _st in answers.values()]
    if base is None and not used:
        out["basis"] = ("no run of this gate is recorded at base %s on a clean "
                        "tree, so whether the base is red too is not known"
                        % (head,))
        return out
    runs = _base_runs_read(base, used)
    out["run"], out["task"] = runs[-1].get("runId"), runs[-1].get("taskId")
    if len(runs) > 1:
        out[BASE_RUNS_READ_KEY] = [r.get("runId") for r in runs]
    no_check = []
    for step, answers in zip(red, per_suite):
        if base is None and answers is None:
            unknown = ["%s (no run at base %s on a clean tree holds it)"
                       % (step.get("name"), head)]
            at, mine, bare = [], [], []
        elif _ev.step_timed_out(step):
            (at, mine, unknown), bare = _timed_out_at_base(step, base_steps), []
        else:
            at, mine, unknown, bare = _charge_words(
                step, base_steps, None if answers is None else dict(
                    (suite, st) for suite, (_r, st) in answers.items()))
        out["atBase"] += [s for s in at if s not in out["atBase"]]
        out["introduced"] += [s for s in mine if s not in out["introduced"]]
        out["unknown"] += unknown
        no_check += [s for s in bare if s not in no_check]
    if no_check:
        out["noCheck"] = no_check
    if out["introduced"]:
        out["verdict"] = "introduced"
    elif out["unknown"]:
        out["verdict"] = "not-knowable"
    else:
        out["verdict"] = "base-only"
    out["basis"] = "; ".join(
        "read against run %s%s at base %s, recorded %s"
        % (r.get("runId"), " (task %s)" % (r["taskId"],) if r.get("taskId")
           else " (scope %s)" % (r.get("scope"),), head, r.get("ts"))
        for r in runs)
    return out


# A DECLARED STEP MEASURED SUITE BY SUITE. A base run may run a red declared
# step's spelling over the suites that red named (`base_commands`), recorded
# under `_evidence_io.base_suites_step_name`; such a step answers only the
# suites it ran, and two of them at one commit answer a red naming the suites
# of both. A reading that took more than one run names them all under
# `BASE_RUNS_READ_KEY`, newest last - `run` is the newest - so `uncarried`
# asks every one whether it carried the recorder's writes.
BASE_RUNS_READ_KEY = "runs"


def _per_suite_base(step, head, task_id, rows, base_steps):
    """`{suite: (run, base step)}` for each suite the red DECLARED `step` named
    that a per-suite base step answers (`_evidence_io.suite_base_run`), or
    None when `step` is answered whole: a step of the base run `base_steps`
    answers it by name, or `_evidence_io.base_unmeasured`'s per-suite reading
    does not apply (`_suites_unmeasured`: derived or joined, no suite named,
    the list cut, or no per-suite base of its name at `head`) - the one rule
    both readers keep, so a measured red is never read unmeasured."""
    if _base_step(base_steps, step) is not None or \
            _ev._suites_unmeasured(step, head, task_id, rows) is None:
        return None
    out = {}
    for suite in _ev.named_failing_suites([step]):
        run = _ev.suite_base_run(rows, head, task_id, step, suite)
        if run is not None:
            out[suite] = (run, _ev.suite_base_step(run.get("steps"), step,
                                                   suite))
    return out


def _base_runs_read(base, used):
    """The runs a reading took - the whole-step base `base` and the per-suite
    runs `used` - once each, newest last (`_evidence_io.oldest_first`)."""
    by_id = {}
    for run in ([base] if base is not None else []) + list(used):
        by_id[str(run.get("runId"))] = run
    return _ev.oldest_first(list(by_id.values()))


def base_read_due(res):
    """Whether a task run's result `res` is read against its base: it
    measured (a repeated verdict carries its source run's reading) and a step
    failed or was stopped at the gate's timeout - only the base tells a hang
    the work caused from one it did not (`_evidence_io.base_asked`)."""
    if res.get(_ev.VERDICT_SOURCE) == _ev.REUSED:
        return False
    return bool(res.get("failed")) or any(
        _ev.step_timed_out(st) for st in res.get("steps") or [])


def base_reading(res, task_id, read_rows):
    """`base_red` for a gate result `res`, the ledger's rows read by
    `read_rows()`. A ledger that raises is said as that - verdict
    `unreadable`, the reason in the basis - and never as a base run that was
    not recorded, which is a claim about rows nobody read.

    The reading is advisory, so ANY error - from the ledger or from the
    comparison over what it returned - becomes an `unreadable` reading naming
    the error's type and text, and never a crash of a gate run whose own
    verdict is already decided (SECURITY.md's fail-open table)."""
    head = (res.get("testedState") or {}).get("head")
    try:
        rows, why = read_rows(), None
    except Exception as exc:                                   # noqa: BLE001
        rows, why = [], "%s: %s" % (type(exc).__name__, exc)
    try:
        found = uncarried(base_red(res.get("steps"), head, task_id, rows),
                          res, rows)
    except Exception as exc:                                   # noqa: BLE001
        return {"run": None, "head": head, "task": None, "atBase": [],
                "introduced": [], "unknown": [], "verdict": "unreadable",
                "basis": "could not read the base (%s: %s), so no base run "
                         "was looked up" % (type(exc).__name__, exc)}
    if found is not None and why is not None:
        found.update(verdict="unreadable", basis=(
            "could not read the ledger (%s), so no base run was looked up"
            % (why,)))
    return found


def base_red_lines(found):
    """The lines a red verdict carries about its base, from `base_red`."""
    if not isinstance(found, dict):
        return []
    if found.get("run") is None:
        return ["  base: %s" % (found.get("basis"),)]
    lines = []
    if found.get("atBase"):
        lines.append("  %s: %s - run %s" % (
            BASE_RED_AT, ", ".join(found["atBase"]), found["run"]))
    if found.get("introduced"):
        lines.append("  %s: %s" % (BASE_RED_INTRODUCED,
                                   ", ".join(found["introduced"])))
    for item in found.get("unknown") or []:
        lines.append("  not comparable with the base: %s" % (item,))
    if found.get("noCheck"):
        lines.append("  %s: %s" % (BASE_RED_NO_CHECK, "; ".join(
            _no_check_said(s) for s in found["noCheck"])))
    if found.get("verdict") == "base-only":
        lines.append("  verdict: %s - this run is still red and binds as red; "
                     "land the task that fixes the base first, or the owner "
                     "commits over it with a reason" % (BASE_RED_ONLY,))
    lines.append("  basis: %s" % (found.get("basis"),))
    return lines


# --- a red run's steps against the subject's last recorded run -----------------
# THE COMPARISON IS WITH THE SAME STEP OF THE SAME SUBJECT'S NEWEST EARLIER RUN
# THAT REACHED A VERDICT AND TIMED THAT STEP ITSELF, never with a mean over
# every run (`step_mean_ms` answers that question) and never with another
# subject's: a task's own record is its own, so a sibling's newer and slower run is no basis for it, and a phase's
# own gate is a subject of its own. A cancelled or killed run timed its steps
# for as long as they were let run, so it is no basis either, and a step a run
# copied from an earlier one (`step_repeated`) took no time there, so the next
# older run that did time the step is the one read.
def _own_rows(rows, phase_id, task_id):
    """The rows of one subject: a task's runs on any gate, or the phase's own
    gate when `task_id` is None - never a base or a `--full` run."""
    if task_id is not None:
        return [row for row in rows or [] if isinstance(row, dict)
                and str(row.get("taskId") or "") == str(task_id)
                and str(row.get("phaseId") or "") == str(phase_id)
                and row.get("scope") not in (_ev.BASE_SCOPE, "full")]
    return [row for row in rows or [] if isinstance(row, dict)
            and row.get("scope") == "phase" and not row.get("taskId")
            and str(row.get("phaseId") or "") == str(phase_id)]


def _step_ms(step):
    """The milliseconds a step took here, or None when it carries none or took
    none of its own (a repeated step)."""
    ms = step.get("durationMs") if isinstance(step, dict) else None
    if _ev.step_repeated(step) or not isinstance(ms, int) \
            or isinstance(ms, bool):
        return None
    return ms


def _last_measured(ordered_newest_first, name):
    """`(run, ms)` from the newest of `ordered_newest_first` whose step `name`
    took time of its own there, or None when no run measured it."""
    for row in ordered_newest_first:
        for step in row.get("steps") or []:
            if isinstance(step, dict) and str(step.get("name")) == name \
                    and _step_ms(step) is not None:
                return row.get("runId"), _step_ms(step)
    return None


def step_time_reading(res, rows, phase_id, task_id):
    """`{"run", "verdict", "steps", "basis"}` - this run's steps read against
    the subject's earlier runs that reached a verdict, among `rows`, each step
    against the newest run that timed THAT step itself: a run that repeated
    the step from an earlier one holds no time for it, so the next older run
    that did time it is the one asked. `steps` holds each step that took more than
    `STEP_TIME_FACTOR` times its last recorded time as `{"name", "durationMs",
    "lastMs"}`; `verdict` is `slower` when it holds one, `within` when steps
    were compared and none was over the bound, and `no-basis` - with the reason
    in `basis` - when nothing could be compared. `run` is the newest of the
    runs read against, and `basis` names the run each compared step was read
    against. A step with no time of its own here, or one whose last time was
    under a millisecond, is not compared."""
    own = [row for row in _own_rows(rows, phase_id, task_id)
           if row.get("status") in _ev.MEASURED_STATUSES]
    if not own:
        return {"run": None, "verdict": "no-basis", "steps": [],
                "basis": "no earlier run of %s reached a verdict, so no step "
                         "has a recorded time to be compared with"
                         % (task_id if task_id is not None else phase_id,)}
    newest_first = list(reversed(_ev.oldest_first(own)))
    slow, compared = [], []
    for step in res.get("steps") or []:
        now = _step_ms(step)
        then = _last_measured(newest_first, str(step.get("name"))) \
            if now is not None else None
        if then is None or not then[1]:
            continue
        compared.append((str(step["name"]), then[0]))
        if now > _ev.STEP_TIME_FACTOR * then[1]:
            slow.append({"name": str(step["name"]), "durationMs": now,
                         "lastMs": then[1]})
    if not compared:
        run = newest_first[0].get("runId")
        return {"run": run, "verdict": "no-basis", "steps": [],
                "basis": "no earlier run of this subject (the newest is %s) "
                         "timed any of the steps this run timed" % (run,)}
    ran = [name_run[1] for name_run in compared]
    run = next(r.get("runId") for r in newest_first if r.get("runId") in ran)
    return {"run": run, "verdict": "slower" if slow else "within",
            "steps": slow,
            "basis": "%d step(s) compared, each with the newest run that "
                     "timed it: %s" % (
                         len(compared),
                         "; ".join("%s with run %s" % pair
                                   for pair in compared))}


def step_time_or_none(res, phase_id, task_id, read_rows):
    """`step_time_reading` for a red gate result `res`, the ledger's rows read
    by `read_rows()`; None for a run with no red or no measurement of its own.
    The reading is advisory, so an error from the ledger or from the comparison
    is said as a `no-basis` reading naming the error, never a crash of a run
    whose verdict is decided (SECURITY.md's fail-open table)."""
    if not res.get("failed") or res.get(_ev.VERDICT_SOURCE) == _ev.REUSED:
        return None
    try:
        return step_time_reading(res, read_rows(), phase_id, task_id)
    except Exception as exc:                                   # noqa: BLE001
        return {"run": None, "verdict": "no-basis", "steps": [],
                "basis": "could not read the earlier runs (%s: %s)"
                         % (type(exc).__name__, exc)}


def _ratio_text(now_ms, last_ms):
    """`now_ms / last_ms` to one decimal, rounded UP in integer arithmetic: the
    rule a step is named under is "more than" a bound, so a ratio just over it
    must not print as the bound itself (a ratio of 2.04 is not "2.0x")."""
    tenths = -(-now_ms * 10 // last_ms)
    return "%d.%d" % (tenths // 10, tenths % 10)


def step_time_lines(found):
    """The lines a red verdict carries about its steps' times, from
    `step_time_reading`: one per slow step, one sentence when the comparison
    has no basis, and nothing for steps that were compared and found within
    the bound."""
    if not isinstance(found, dict):
        return []
    if found.get("verdict") == "no-basis":
        return ["  step times: the comparison has no basis - %s"
                % (found.get("basis"),)]
    return ["  step %s took %.1f s, %sx its last recorded %.1f s"
            % (s["name"], s["durationMs"] / 1000.0,
               _ratio_text(s["durationMs"], s["lastMs"]), s["lastMs"] / 1000.0)
            for s in found.get("steps") or []]


# --- a base that did not carry the recorder's own writes ----------------------
# THE RECORDER WRITES INSIDE THE TREE A TASK GATE MEASURES. The plan, its shards,
# the journal and the filed returns (`_evidence_io.recorded_paths`) hold the
# drive's own records - the start, the time record, a base run kept for a red -
# uncommitted while the task runs, so a project check that reads the plan reads
# them as well, and can go red on them alone. The reading above compares the
# red's tree with the base's, so the two must differ by the task's work alone:
# a base that lacks the recorder's writes the red's tree held reads a red those
# writes cause as one the task introduced.
#
# SO A BASE RUN CARRIES THEM, AND ONLY ONE THAT DID MAY CHARGE THE TASK. A base
# run lays the recorder's writes over its tree as they stand when it starts
# (`lay_recorder_writes`) - after the red it is measured for, so every write
# that red's tree held is in it - and leaves them out of its dirty digest, so
# the base still reads as its commit's clean tree. A base charges a suite to
# the task only when it carried them: it was measured for that red
# (`_evidence_io.BASE_OF_KEY`), or the red's tree held no recorder write at all
# (`RECORDER_HELD_KEY` False), when the base commit is the red's tree less the
# work. Any other base keeps what it says is red at base - that red stood with
# no more of the recorder's writes and without the work - and what it would
# charge to the task is not comparable (`uncarried`): the verdict is
# `not-knowable`, a kept base answers no such red (`kept_base_answer`), and the
# drive measures the base for it. The cost is that measurement, once per red
# the kept base would have charged to the task.
#
# A RECORDER PATH THE TASK ITSELF DECLARES IS THE TASK'S WORK, NOT THE
# RECORDER'S. A task may declare a plan shard or a filed return in its `files`,
# and an edit it makes there is what the base is to be read without; laid over
# the base, a red that edit causes would read as red at base too. So the
# overlay lays only the recorder paths the red's task does not declare, and a
# declared one keeps its base commit's content - with any recorder write in
# it, which a red then reads as the task's.
#
# THE OTHER SIDE WAS WEIGHED AND NOT TAKEN: measuring the task gate in a tree
# whose recorder paths hold their committed content. That changes what every
# gate step reads - a step validating the live plan would validate the last
# commit's - and a gate runs in the project's own tree, with its ignored
# dependencies, which no copy of it has.
RECORDER_HELD_KEY = _ev.RECORDER_HELD_KEY
# The suites `uncarried` moved: `kept_base_answer` reads them on the reading in
# memory, and the drive's `base_need` on the one the row keeps
# (`_evidence_io._base_red`).
UNCARRIED_KEY = _ev.BASE_UNCARRIED_KEY


def recorder_held(before, recorded):
    """Whether the porcelain lines `before` hold a write of the recorder's own:
    a line every path of which is under `recorded` - None when either is None.
    Asked of the dirty digest's own exclusion (`_tree_stamp.dirty_digest`), so
    the two never disagree about which line is a recorder write: the digest
    moves exactly when a line is left out."""
    if before is None or recorded is None:
        return None
    return (_tree_stamp.dirty_digest(before, excluded=recorded)[0]
            != _tree_stamp.dirty_digest(before)[0])


def _red_run_ids(red, rows):
    """The runs the red `red` is: its own id and, for a repeated verdict, the
    run it repeats (`_evidence_io.measured_row`) - empty for a gate result not
    yet recorded, which no base can have been measured for."""
    ids = set()
    if isinstance(red, dict) and red.get("runId"):
        ids.add(str(red["runId"]))
        source = _ev.measured_row(rows, red)
        if isinstance(source, dict) and source.get("runId"):
            ids.add(str(source["runId"]))
    return ids


def uncarried(found, red, rows):
    """`found` - `base_red`'s reading of the red `red` against `rows` - as a
    NEW dict with every suite it charges to the task moved to `unknown`, and
    named under `UNCARRIED_KEY`, when a base run it was read against - the one
    it names, or each of `BASE_RUNS_READ_KEY` when it took several - did not
    carry the recorder's writes `red`'s tree held; `found` itself when it
    charges nothing to the task, names no base run, or every such base carried
    them: it was measured for `red`, or `red`'s tree held no recorder write.
    Several runs are asked together, not suite by suite: a suite one carried
    run charges is moved beside one an uncarried run charges, and the base
    measured for this red then answers both."""
    if not isinstance(found, dict) or not found.get("introduced") \
            or not found.get("run"):
        return found
    held = (red or {}).get(RECORDER_HELD_KEY)
    if held is False:
        return found
    mine = _red_run_ids(red, rows)
    others = [(run, (_ev.row_by_run(rows, run) or {}).get(_ev.BASE_OF_KEY))
              for run in found.get(BASE_RUNS_READ_KEY) or [found["run"]]]
    others = [(run, of) for run, of in others if not (of and str(of) in mine)]
    if not others:
        return found
    run, measured_for = others[0]
    why = ("the base run %s was measured for %s, not for this run, so it did "
           "not carry the recorder's writes this run's tree %s - a red those "
           "writes alone cause is not told from one the task introduced until "
           "a base is measured for this run"
           % (run, ("run %s" % (measured_for,)) if measured_for
              else "no run it names",
              "held" if held else "may have held (nothing recorded what it held)"))
    moved = list(found["introduced"])
    out = dict(found, introduced=[], verdict="not-knowable",
               unknown=list(found.get("unknown") or [])
               + ["%s (%s)" % (suite, why) for suite in moved])
    out[UNCARRIED_KEY] = moved
    return out


def lay_recorder_writes(source, tree, rels, declared=()):
    """Make every recorder path `rels` (project-relative, `recorded_paths`) in
    `tree` what it is in `source`: a file copied over when its bytes differ, a
    directory mirrored file by file, a path `source` lacks removed - except a
    path an entry of `declared`, the red's own work's `files`, covers
    (`_task_outputs.covers`): that is the work's, so it keeps what `tree`
    holds, neither copied over nor removed. `(laid, problem)` - how many files
    were written or removed, and why the paths could not be laid (None when
    they were), the first error stopping it: a base half-laid is no base the
    red can be read against."""
    laid = 0
    try:
        for rel in rels:
            if _declared_rel(rel, declared):
                continue
            src = os.path.join(source, *rel.split("/"))
            dst = os.path.join(tree, *rel.split("/"))
            if os.path.isfile(src):
                laid += _lay_file(src, dst)
            elif os.path.isdir(src) or os.path.isdir(dst):
                laid += _mirror_dir(src, dst, rel, declared)
            elif os.path.lexists(dst):
                os.remove(dst)
                laid += 1
    except OSError as exc:
        return laid, "%s: %s" % (type(exc).__name__, exc)
    return laid, None


def _declared_rel(rel, declared):
    """Whether an entry of `declared` covers the project-relative `rel`."""
    return any(_touts.covers(entry, rel) for entry in declared or ())


def _lay_file(src, dst):
    """Copy `src` over `dst` when their bytes differ: 1 when it wrote, else 0."""
    if os.path.isfile(dst) and filecmp.cmp(src, dst, shallow=False):
        return 0
    parent = os.path.dirname(dst)
    if not os.path.isdir(parent):
        os.makedirs(parent)
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copyfile(src, dst)
    return 1


def _mirror_dir(src, dst, rel, declared=()):
    """`dst` made a copy of the directory `src` - absent, an empty one - file
    by file, but for a file `declared` covers (`rel` is the directory's
    project-relative path): how many files were written or removed."""
    laid = 0
    for here, _dirs, names in os.walk(src):
        sub = os.path.relpath(here, src)
        for name in names:
            if not _declared_rel(_rel_join(rel, sub, name), declared):
                laid += _lay_file(os.path.join(here, name),
                                  os.path.normpath(os.path.join(dst, sub, name)))
    for here, _dirs, names in os.walk(dst, topdown=False):
        sub = os.path.relpath(here, dst)
        for name in names:
            if _declared_rel(_rel_join(rel, sub, name), declared) \
                    or os.path.isfile(os.path.join(src, sub, name)):
                continue
            os.remove(os.path.join(here, name))
            laid += 1
    return laid


def _rel_join(rel, sub, name):
    """The project-relative path of `name` in `sub` of the directory `rel`."""
    return "/".join(p for p in [rel] + sub.replace(os.sep, "/").split("/")
                    + [name] if p and p != ".")


# --- what state was actually tested -------------------------------------------
# THE THREE IDENTITY FIELDS LIVE IN `_tree_stamp`, NOT HERE. They were written for
# this file and they are still what this file records; what changed is that the
# orchestrator needs the same fingerprint for a claim it carries in prose, and a
# second expression of "which tree was this" would BE a second tree identity. The
# module holds `porcelain()`, `HEAD_BASIS`, `scope_digest()`, `dirty_digest()` and
# `tested_state()` unchanged, plus the comparison this file never needed.


def _elapsed_ms(started):
    """Whole milliseconds since a `time.monotonic()` reading.

    Monotonic rather than wall clock because this measures a DURATION: a wall
    clock can step backwards mid-run and produce one that reads as negative.

    NO CLAMP, deliberately. `max(0, ...)` was here and guarded nothing a case
    could reach - `time.monotonic()` is non-decreasing by contract, so the branch
    was unreachable defence that would have read as covered. The mutation battery
    is what said so: deleting it changed no verdict.
    """
    return int((time.monotonic() - started) * 1000)


def wrapper_words(command):
    """The per-sub-run words `command`'s runner prints, or None if it wraps none.

    ONE TABLE, TWO QUESTIONS, AND THEY ARE THE SAME QUESTION. A runner
    earns a row in `_STEP_WORDS` precisely because its output is a LIST OF
    OTHER RUNS - `Passed` / `Failed` / `Skipped`, one line per hook - so the
    table that tells `ran_count` to tally lines is the table that tells
    `reached_a_verdict` that an end-of-run report inside this output belongs to
    a HOOK and not to the step. A second table naming "composite runners" would
    be a second answer to one question and the two would drift apart the first
    time either grew a row.
    """
    for name, tup in sorted(_STEP_WORDS.items()):
        if name in (command or ""):
            return tup
    return None


def ran_count(command, text):
    """How many checks a runner reported doing, or None when it does not say.

    TWO PROVENANCES BEHIND ONE NUMBER, AND `ended_by_signal` MUST NOT READ IT.
    Below `_STEP_WORDS` this counts LINES - it is this reader's own
    arithmetic over a runner that publishes no total - while `summary_count`
    returns the runner's. Both are honest counts and neither is a claim that the
    run reached its end, which is why the question "did the runner speak for its
    exit code" is asked by `reached_a_verdict` and not by looking at this.
    """
    words = wrapper_words(command)
    if words is None:
        return summary_count(text or "")
    passed, failed, _skipped = words
    ran = 0
    for line in (text or "").splitlines():
        stripped = line.rstrip()
        if stripped.endswith(passed) or stripped.endswith(failed):
            ran += 1
    return ran


# --- what that count SAYS, which is an observation and not a verdict ----------
# The reading of `ran`, spelled once as a word so that no reader has to spell it
# again. The answers are not points on a scale and a number cannot keep them
# apart on its own: a positive zero is a measurement that came back EMPTY, and a
# `None` is no measurement at all.
MEASURED_CHECKS = "checks"
MEASURED_NOTHING = "nothing"
MEASURED_UNKNOWN = "not-knowable"


def measured_state(ran):
    """Whether a step measured checks, measured nothing, or reports no count.

    `ran` ALREADY HOLDS THIS AND READERS STILL GET IT WRONG, which is the whole
    argument for a word beside the number. Every consumer that wants "did
    anything run" has to spell the distinction itself, and the shortest spelling
    - `not ran` - reads a runner that publishes no count as a runner that ran
    nothing. This file already refuses that merge one function at a time
    (`run_status` leaves the status alone on a `None`; `never_started` fires off
    a POSITIVE zero only); here it is refused once, for every reader of the row.
    Measured in the field: an operator holding a red row whose step had collected
    nothing reported it as a false red, and the rows he reported beside it had
    collected checks in the thousands and were real failures. The column that
    separated them was on the row the whole time, as a number nobody was reading
    as a three-way answer.

    DERIVED FROM `ran` AND FROM NOTHING ELSE, so it cannot disagree with the
    number it sits beside. That is also why no basis key travels with it: `ran`
    IS the basis and is already on the row, and a second copy of an observation
    is a thing that can contradict the first - the argument `run_gate` makes
    where it declines to write one beside `never_started`.

    AND IT IS AN OBSERVATION, DELIBERATELY NOT A VERDICT. "This step measured
    nothing" does not by itself say the gate is not red, because the verdict
    needs a second fact this function does not have: whether the failure is
    attributable to the work under test. A suite that collects nothing because
    this work left a syntax error in a test file is the work's own failure and
    reads identically here. So nothing in this file switches on this word, and
    whatever decides a verdict from it decides it elsewhere, on this plus that
    attribution. The schema draws the same line for the no-verdict class - which
    member it was "is a per-step observation in the ledger row's `steps[]` ...
    rather than a word of its own here, because a verdict word is what a gate
    switches on".
    """
    if ran is None:
        return MEASURED_UNKNOWN
    return MEASURED_NOTHING if ran == 0 else MEASURED_CHECKS


# --- which checks failed, or the sentence that none could be read ------------
# WHAT THIS IS FOR, reported three times by two projects: a red row carried the
# status, the failing gate ENTRY names and how many checks ran, and nothing about
# WHICH tests failed. Both operators wrote their own failing-test reporter around
# the gate, and one of them recovered the names twice out of a project artefact
# the next run overwrites - so the obvious reflex, re-run and read the output,
# destroys the evidence. The text was in hand the whole time: `_shell` merges
# stderr into stdout, `ran_count` reads it and `files_named` scrapes it, and then
# it reached neither the result nor the row. Which lines name a failing
# check, per runner, is `_runner_output._FAILURE_READERS`.


def _distinct(items):
    """`items` with repeats dropped, first occurrence order kept."""
    seen, out = set(), []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


# `jest-worker`'s own sentence for a worker that died with a request in flight,
# written only when the child exited on a signal.
_JEST_WORKER_SIGNAL = re.compile(
    r"was terminated by another process: signal=(SIG[A-Z0-9]+)")


def _jest_failure_name(title, suite, reason):
    """One failing entry: an assertion by its title, a failed-to-run by the
    suite it belongs to and why. `Test suite failed to run` repeated once per
    crashed suite named nothing a reader could act on.

    A worker's signal is the entry's FIRST word, because a committed row keeps
    each line only up to `_journal_io.MAX_VALUE_CHARS`: behind a monorepo's
    suite path, a signal anywhere later falls past that cut.
    """
    if title != JEST_EXEC_ERROR:
        return title
    name = "%s: %s" % (suite, title) if suite else title
    hit = _JEST_WORKER_SIGNAL.search(reason or "")
    if hit:
        name = "(signal=%s) %s" % (hit.group(1), name)
    return "%s - %s" % (name, reason) if reason else name


def jest_worker_signal(exit_code, text, command=None):
    """`(signal, basis)` when EVERY failure jest reports is a worker the OS
    terminated; `(None, None)` otherwise.

    THE THIRD CHANNEL FOR A KILL, and the only one that exists here. jest reaps
    its own workers, so a worker that died of SIGSEGV leaves the parent's exit
    status at 1 - the code carries no signal, and `ended_by_signal` rightly
    reads 1 as an answer. What does carry it is jest's report, which names the
    signal per suite. All of them or none: one real assertion failure beside
    a kill is a verdict about the work, and it stays one.
    """
    if wrapper_words(command) or summary_reader(text)[0] != "jest":
        return None, None
    found = jest_failures(text)
    if not found:
        return None, None
    killed = []
    for _title, suite, reason in found:
        # `reason` is read for a failed-to-run heading only, so an assertion
        # bullet has none and ends the question here.
        hit = _JEST_WORKER_SIGNAL.search(reason or "")
        if not hit:
            return None, None
        killed.append((suite or "(no suite path printed)", hit.group(1)))
    names = _distinct(sig for _suite, sig in killed)
    return names[0], ("jest's own report names every failing suite as a "
                      "worker terminated by %s - %s - read from its `%s` "
                      "lines, because exit %s carries no signal: jest reaps "
                      "its workers itself"
                      % (", ".join(names),
                         _output.some_of(_distinct(s for s, _g in killed),
                                         budget=SAMPLE_BUDGET),
                         JEST_EXEC_ERROR, exit_code))


# The count heading playwright prints above each list of tests it names.
_PLAYWRIGHT_HEADING = re.compile(
    r"^[ \t]*\d+ (failed|flaky|passed|skipped|interrupted|did not run)\b")


def playwright_listed(text, fate):
    """Every test playwright lists under its `N <fate>` heading, in order.

    A LISTED ENTRY BELONGS TO THE HEADING DIRECTLY ABOVE IT, and a line that is
    neither a heading nor an entry ends the block. The numbered failure
    reports earlier in the output name flaky tests and failed ones alike, so
    they answer neither question; the closing block is the one place the
    runner says which fate each test met.
    """
    out, current = [], None
    for line in _ro.plain_text(text).splitlines():
        heading = _PLAYWRIGHT_HEADING.match(line)
        if heading:
            current = heading.group(1)
            continue
        entry = _FAILURE_READERS["playwright"].match(line)
        if entry is None:
            current = None
        elif current == fate:
            out.append(entry.group(1))
    return _distinct(out)


# The file half of a playwright test name, behind an optional project.
_PLAYWRIGHT_FILE = re.compile(r"^(?:\[[^\]]+\] › )?(\S+?):\d+:\d+ › ")


def flaky_tests(text, limit):
    """`(names, basis)` of the tests a runner reported as FLAKY, or `(None,
    None)` when it reported none or is not a runner that says.

    AN OBSERVATION, NEVER AN OUTCOME. A flaky test failed and then passed on
    its retry, so the step's exit code is the runner's own green; recording
    that as `outcome` would make every tally that reads any outcome as
    not-passed count a pass as a failure. It is a pass with a named doubt,
    so it rides on the step beside the verdict and changes none of it -
    on a step that exited 0 as readily as on one that did not.
    """
    if summary_reader(text)[0] != "playwright":
        return None, None
    named = playwright_listed(text, "flaky")
    if not named:
        return None, None
    kept = named[:limit]
    if len(named) > len(kept):
        return kept, ("%d of the %d test(s) playwright named as flaky - failed, "
                      "then passed on retry; the rest are not carried"
                      % (len(kept), len(named)))
    return kept, ("the %d test(s) playwright named as flaky - failed, then "
                  "passed on retry - read from its own `flaky` block"
                  % (len(kept),))


def _named_failures(body, command=None):
    """`(runner, names)` - the checks a recognised runner NAMED as failing.

    `names` is empty when the runner is not recognised or named none, which is
    exactly when `failing_lines` says no case was readable. Asked by
    `failing_lines` for what to carry and by the mute rule for whether a
    failure was named at all, so the two cannot disagree about a run - and the
    mute rule reads only the runners of `_FAILURE_READERS`, so a sweep or house
    run being nameable leaves what a mute excuses as it was.

    THE SWEEP FIRST, as `_suite_candidates` reads it: its summary is the last
    line of its own run, and a red file's output it reprints above that line
    may carry another runner's summary that is not the step's. A house run is
    asked after the table's runners, which keep the precedence they had. Both
    are `_runner_output.house_case_lines`, each case carrying its script;
    `command` is the step's, the script a single suite's line names.
    """
    body = _ro.plain_text(body)
    swept = _ro.sweep_summary(body) is not None
    name = None
    if not swept:
        name, _joined, _words = summary_reader(body)
        # `.get`, NEVER `[name]`. The two tables are held together by a case
        # rather than by this line, and the case is the right mechanism - but a
        # KeyError here would abort `run_gate` mid-gate and lose the run, which
        # is a far worse answer to a drifted table than an empty list. `fl0` is
        # what reports the drift; this is only what survives it.
        if _FAILURE_READERS.get(name) is not None:
            return name, _table_failures(name, body)
    runner, lines = _ro.house_case_lines(body, _argv_of(command))
    if runner is not None:
        return runner, lines
    return name, []


def _table_failures(name, body):
    """The names one runner of `_FAILURE_READERS` gave the checks it failed.
    jest's failed-to-run heading is paired with its suite and reason;
    playwright's entries are read by the block they sit under; every other
    runner's line already names the check it failed."""
    body = _ro.plain_text(body)
    if name == "jest":
        return _distinct([_jest_failure_name(*f) for f in jest_failures(body)])
    if name == "playwright":
        return playwright_listed(body, "failed")
    return _distinct(_FAILURE_READERS[name].findall(body))


def _argv_of(command):
    """`command` split as the shell would, or None when it will not split."""
    try:
        return shlex.split(command) if command else None
    except ValueError:
        return None


# How a basis names the runner whose lines it read.
_RUNNER_WORDS = {_ro.HOUSE_RUNNER: "the house suite",
                 _ro.JUNIT_RUNNER: "the JUnit report",
                 _ro.MAESTRO_RUNNER: "Maestro's console summary"}


def maestro_failures(text, report_at, limit):
    """`(lines, basis)` - each failed flow Maestro's console summary names,
    with the failed step, its message and its screenshot from the debug run
    written since the step started (`_runner_output.maestro_failures`); or
    `([], None)` when the output names no failed flow. `report_at` is
    `report_failures`' `(cwd, started, home)`, None reading no directory.

    A fresh JUnit report the same run wrote wins over these lines: the
    caller hands the writer one source or the other, never both, so one
    failed flow is never handed over twice, and these lines are what is left
    when no readable report is."""
    cwd, started, home = report_at or (None, None, None)
    got = _ro.maestro_failures(text, started, home, cwd)
    if got is None:
        return [], None
    lines = _ro.junit_case_lines(got["cases"])
    kept = lines[:limit]
    cut = ("; %d of %d kept, %s" % (len(kept), len(lines), CASES_CUT)
           if len(lines) > len(kept) else "")
    return kept, "%s%s" % (got["basis"], cut)


def report_failures(command, report_at, limit):
    """`(lines, basis)` - the failing cases of the JUnit report the step's own
    argv names (`_runner_output.junit_report_path`), or `([], basis)` saying
    why there are none; `([], None)` when the argv names no report and runs no
    `maestro test` that could have written one.

    `report_at` is `(cwd, started, home)`: the directory the step ran in, which
    a relative report path is read against, the epoch second it started, and
    the home directory an artifact path is spelled relative to. None when the
    caller has no such facts, which reads no file. A `maestro test` run without
    `--format junit` gets the sentence naming the flags that would make its
    failures readable."""
    argv = _argv_of(command)
    hint = _ro.maestro_junit_hint(argv)
    path, how = _ro.junit_report_path(argv)
    if path is None or report_at is None:
        return [], hint
    cwd, started, home = report_at
    full = path if os.path.isabs(path) else os.path.join(cwd, path)
    got = _ro.read_junit_report(full, started, home, cwd, shown=path)
    if not got["cases"]:
        return [], "%s (%s)" % (got["basis"], how)
    lines = _ro.junit_case_lines(got["cases"])
    kept = lines[:limit]
    cut = ("; %d of %d kept, %s" % (len(kept), len(lines), CASES_CUT)
           if len(lines) > len(kept) else "")
    return kept, ("the failing case(s) %s named, read from %s (%s)%s"
                  % (_RUNNER_WORDS[_ro.JUNIT_RUNNER], got["basis"], how, cut))


def failing_lines(text, limit, step=None, command=None):
    """`(lines, basis)` - the failing checks a runner named, or none at all.

    THE LINES ARE NAMES OR THEY ARE NOTHING. Where a reader recognises the
    runner they are the names it gave the checks that failed - a sweep's and a
    house suite's each as `<script>: FAIL <label>` - and where none does, or
    the runner it recognised named none, `lines` is empty and the basis says
    no failing case was readable from step `step`. A tail of the output in
    their place is what this used to carry, and a sweep's tail is its summary
    and a run of PASS lines: handed to a writer as the failure, it is a list
    with nothing to fix in it. `limit` bounds the list - the row is
    hash-chained, so a field with unbounded content is a row with unbounded
    size - and the basis carries the count, so a cut announces itself rather
    than reading as all there was.

    Nothing here redacts. That is `_evidence_io`'s job, done at the moment the
    row is assembled, because the TERMINAL wants the operator's own absolute
    paths and the committed file may never carry them.
    """
    body = text or ""
    name, named = _named_failures(body, command)
    who = _RUNNER_WORDS.get(name, name)
    if named:
        kept = named[:limit]
        if len(named) > len(kept):
            return kept, ("%d of the %d check(s) %s named as failing; %s"
                          % (len(kept), len(named), who, CASES_CUT))
        return kept, ("the %d check(s) %s named as failing, read from its "
                      "own failure lines" % (len(kept), who))
    where = "no failing case readable from step %s" % (
        step if step is not None else "(unnamed)",)
    if not body.strip():
        return [], "%s: it printed nothing" % (where,)
    if name is None:
        return [], ("%s: no runner this gate reads wrote failure lines in its "
                    "output" % (where,))
    return [], "%s: %s's output named no failing check" % (where, who)


def progress_tail(text, limit, step=None):
    """`(lines, basis)` - the last `limit` lines a step that reached NO verdict
    printed, and a basis saying that is what they are; `([], None)` for one
    that printed nothing. A timed-out or killed step is not a failure, so it
    has no failing case to name, and its last lines are the only record of how
    far it got."""
    lines = [ln.rstrip() for ln in (text or "").splitlines() if ln.strip()]
    tail = lines[-limit:] if limit > 0 else []
    if not tail:
        return [], None
    return tail, ("step %s reached no verdict, so these are the last %d "
                  "line(s) of its output, showing how far it got - NOT a list "
                  "of failing checks" % (step, len(tail)))


def _suite_candidates(body):
    """`(runner, paths, source)` - every path a runner's failure lines name,
    BEFORE any filtering; `paths` is None for a runner that names no file.

    Unfiltered on purpose, and that is the one reason this is not inlined in
    `failing_suites`: the mute rule asks whether EVERY file a runner blamed
    is muted, and a blamed file `failing_suites` drops as a non-suite or a
    vendored path is still a failure no mute names.
    """
    # THE SWEEP FIRST: its summary is the last line of its own run, so it is the
    # outermost runner, and a red file's output it reprints in full above that
    # line may carry another runner's summary that is not the step's.
    body = _ro.plain_text(body)
    swept = _ro.sweep_failures(body)
    if swept is not None:
        return (_ro.SWEEP_RUNNER, [path for path, _why in swept],
                "its FAIL <path>: <why> line(s)")
    if _ro.sweep_summary(body) is not None:
        return _ro.SWEEP_RUNNER, None, None
    name, _joined, _words = summary_reader(body)
    if name == "jest":
        return name, [header.group(1)
                      for header in (_JEST_SUITE_HEADER.match(line)
                                     for line in body.splitlines())
                      if header and header.group(0).strip().startswith("FAIL")
                      ], "jest's FAIL <path> header(s)"
    if name == "vitest":
        return (name, _VITEST_FAIL_LINE.findall(body),
                "vitest's FAIL <file> line(s)")
    if name == "pytest":
        return name, [match.group(1).split("::", 1)[0]
                      for match in _FAILURE_READERS["pytest"].finditer(body)
                      ], "pytest's FAILED/ERROR line(s)"
    if name == "playwright":
        return name, [hit.group(1)
                      for hit in (_PLAYWRIGHT_FILE.match(test) for test
                                  in playwright_listed(body, "failed"))
                      if hit], "playwright's `failed` block"
    return name, None, None


def failing_suites(text):
    """`(paths, basis)` - the SUITE FILES a runner named as failing.

    `failing_lines` ALREADY ANSWERS "WHICH CHECK", NEVER "WHICH FILE", and the
    two are not the same question: a jest bullet's title is the assertion's own
    name (`_jest_failure_name`), and it carries no path at all unless the suite
    failed to run entirely. A red row that names only the check leaves a reader
    unable to point a failed-first fix task, the derived gate's last-failed arm
    or the shadow recall at anything - they all need the FILE.

    ONE READER PER RUNNER whose own failure lines NAME a file
    (`_suite_candidates`): jest's `FAIL <path>` header (`_JEST_SUITE_HEADER`,
    `FAIL` only - a `PASS` header is not a failure), vitest's
    `FAIL <file> > ...` line, pytest's path before `::` on a `FAILED`/`ERROR`
    line, the file half of each test in playwright's `failed` block, and the
    selftest sweep's `FAIL  <path>: <why>` lines (`_ro.sweep_failures`, asked
    first). Read off `summary_reader`'s own name, the
    same runner identity `failing_lines` uses, so the two can never disagree
    about which runner this output is.

    EVERY PATH BUT THE SWEEP'S IS ASKED TWO MORE QUESTIONS before it counts
    (each sweep FAIL line names a file the sweep ran as a suite, so all of
    them are kept): `_is_suite_path`
    (a runner can print a source file it merely PROCESSED, and that is not a
    suite), and `_VENDOR_DIRS` (a dependency nobody's task declares is not
    evidence about anybody's work, and jest especially prints its whole
    `node_modules` path when a suite crashes on import).

    `(None, basis)` FOR EVERY WAY THIS CAN COME UP EMPTY, and NEVER `([], ...)`:
    a reader who cannot tell an empty answer from nothing-to-tell would read a
    runner that named no file as a runner that found nothing wrong. mocha
    NUMBERS its failures and never names a file at all; an unrecognised runner
    answers the same way. (`failing_lines` does return an empty list, and only
    beside a basis saying no case was readable from the step.) The basis says
    `named as failing` only when the paths came off the runner's OWN failure
    lines - a learner can refuse anything else.
    """
    body = text or ""
    name, raw, source = _suite_candidates(body)
    if raw is None and name == _ro.SWEEP_RUNNER:
        return None, ("the sweep's FAIL lines do not account for every file its "
                      "summary line failed, so which files failed is not "
                      "knowable from this output")
    if raw is None and name is not None:
        return None, ("%s's failure lines name no file, only the check that "
                      "failed" % (name,))
    if raw is None:
        return None, ("no runner this gate can count recognised, so no suite "
                      "file could be named")
    # THE SWEEP'S FAIL LINE IS ITS VERDICT ON A FILE IT RAN AS A SUITE, so the
    # question the two filters answer - did the runner merely print a file it
    # processed - does not arise, and a red file under tools/ or hooks/ would
    # vanish under a basis still saying "named as failing" if they were asked.
    kept = _distinct(
        p for p in raw
        if name == _ro.SWEEP_RUNNER
        or (_is_suite_path(p)
            and not any(seg in _VENDOR_DIRS for seg in _segments(p))))
    if not kept:
        return None, "%s named no path this gate reads as a suite file" % (name,)
    if len(kept) > _ev.MAX_PATHS:
        cut = kept[:_ev.MAX_PATHS]
        return cut, ("%d of the %d suite file(s) %s named as failing, read "
                     "from %s; %s"
                     % (len(cut), len(kept), name, source, CASES_CUT))
    return kept, ("the %d suite file(s) %s named as failing, read from %s"
                 % (len(kept), name, source))


# --- did the runner get to the end of its run ---------------------------------
# The END-OF-RUN reports a machine-readable reporter writes, for runners whose
# exit status may itself be a count. Deliberately a WEAKER question than
# `_SUMMARY_READERS` asks: those have to parse arithmetic, and this only has to
# recognise that a terminal report is present - which is why it reaches shapes
# the counting readers cannot, and why it is allowed to.
#
# EVERY ONE OF THESE IS WRITTEN WHEN THE RUN ENDS. A JSON or xunit reporter
# buffers and emits its document at the end; a TAP harness closes with its
# tallies; `Test Count:` and `Checkstyle ends with` are last lines. So their
# presence is evidence the runner finished, which is exactly the claim being
# made - a marker a runner emitted mid-flight would let a killed step pass for
# one that answered.
#
# AND ONE OF THEM WAS EXACTLY THAT. The TAP row matched a bare `1..N`
# anywhere in the output, and a TAP PLAN is legal at EITHER end - the classic
# form prints it FIRST. Driven: a plan-first stream killed after its second
# test answered `reached_a_verdict` True, so a SIGKILLed run was graded `failed`
# rather than `could-not-run` and spent a retry on work never measured, which is
# exactly what this whole arm exists to prevent. The plan is still read, but
# only in the position that makes it a close.
_END_OF_RUN = (
    # mocha `--reporter json`, jest `--json`, vitest `--reporter=json`. This is
    # a measured case: `mocha --reporter json` at exit 139 carries a
    # full report and its `stats` object, and the counting readers see none of it.
    ("json-report",
     re.compile(r'"(?:failures|passes|numTotalTests|numFailedTests|'
                r'testsCompleted)"[ \t]*:[ \t]*\d+')),
    # mocha `--reporter xunit`, nunit's and pytest's junit-xml.
    ("xunit", re.compile(r'<testsuites?\b[^>]*\b(?:tests|failures)="\d+"')),
    # TAP, the tallies a harness closes with. These are written after the last
    # test by construction, wherever the plan sits.
    ("tap-tallies",
     re.compile(r'^[ \t]*# (?:fail|pass|tests)[ \t]+\d+[ \t]*$', re.M)),
    # ...and the TAP plan, ONLY as the last thing in the output. `done_testing()`
    # and every harness that counts as it goes print `1..N` at the end and no
    # tallies at all, so dropping the shape would lose them; matching it anywhere
    # read the CLASSIC form's opening line as a close. `\s*\Z` allows the
    # trailing newline and nothing else after it.
    ("tap-plan", re.compile(r'^[ \t]*1\.\.\d+[ \t]*\s*\Z', re.M)),
    # nunit3-console, whose exit status IS the failure count.
    ("nunit", re.compile(r'^[ \t]*Test Count:[ \t]*\d+', re.M)),
    # checkstyle, likewise - its status is the violation count.
    ("checkstyle", re.compile(r'Checkstyle ends with \d+ error')),
    # `dotnet test` / vstest, whose status is not a count but whose report is as
    # easy to recognise as the ones that are.
    ("vstest", re.compile(r'^[ \t]*Total tests:[ \t]*\d+', re.M)),
)


def reached_a_verdict(text, command=None):
    """Whether the runner's output carries an END-OF-RUN report.

    THE QUESTION `ended_by_signal` ACTUALLY NEEDS, asked on its own rather than
    borrowed from the counter. A process the OS ends does not finish, so it does
    not print the report it finishes with; a run that printed one has spoken for
    whatever exit status follows it, count or not.

    WHY IT IS NOT `ran is not None`, which is what stood here. That expression
    answers "did THIS READER count something", and the two directions it was
    wrong in were both measured:

      * `mocha --reporter json` answers None to every counting reader in this
        file, so exit 139 - which for mocha is 139 FAILING TESTS - was recorded
        `could-not-run`, landed in `_status_facts.NO_VERDICT_EVIDENCE` ("nothing
        about the work under test may be read into it"), and told the
        orchestrator not to spend a retry. Real failures became an infrastructure
        excuse, permanently, in a hash-chained row. `--reporter xunit` did the
        same, and `nunit3-console` and `checkstyle` also encode a count in their
        status.
      * ...and for `pre-commit` - the only entry in `_STEP_WORDS`, the shape the
        table exists for - the arm could never fire AT ALL, because `ran_count`
        counts LINES there and so never answers None. An OOM-killed
        `pre-commit run --all-files` that had logged one `Passed` hook was
        recorded `failed` against the task and spent a retry: the original
        incident this function exists to prevent, left unrepaired for this
        configuration until now. A line tally is not a verdict, and this
        function cannot be fooled by one.

    A COMPOSITE RUNNER SPEAKS FOR NO STEP BUT ITS OWN. `pre-commit` runs OTHER
    runners and prints one line per hook, so a
    pytest hook's `1 failed, 3 passed in 0.42s` is an end-of-run report for that
    HOOK and mid-flight for the step - the next hook has not started. Measured:
    that exact stream, killed with `mypy`'s line unfinished, made
    `summary_count` answer 4 and this function answer True, so an OOM-killed
    composite was graded `failed` and spent a retry - the same originating
    incident, reached this time through the summary arm rather than through
    the line tally. So for a runner `wrapper_words` knows, NOTHING in the output
    is a verdict for the step: not a summary, and not an `_END_OF_RUN` document
    a hook emitted either. `pre-commit` publishes no closing report of its own
    and its exit status is not a count, so nothing is lost by refusing to find
    one.

    THE RESIDUAL RISK, NAMED RATHER THAN ARGUED AWAY. No discriminator closes
    this: some runner somewhere encodes a count in its exit status and reports in
    a shape nothing here recognises, and for that runner a status in the
    terminating band is read as a kill. The error therefore falls toward
    `could-not-run` - a run that refuses, carries a word no surface may sign off,
    and costs a retry not spent. That is a stall a reader can see, never a green
    over red, and the repair is one row in `_END_OF_RUN`. The opposite error is
    real too and smaller: a runner that printed its report and was killed
    afterwards is graded `failed`, which spends a retry on something no code
    change fixes - it is bounded to the window between the last line and the
    exit, and the negative-code channel catches it whenever the shell did not
    stand in the way. The TAP plan keeps a sliver of that window all to itself:
    a run killed between its opening plan and its first test line has an output
    whose last line IS a plan, and there is nothing in the bytes to tell that
    from a harness that closed with one.
    """
    body = _ro.plain_text(text)
    if wrapper_words(command):
        return False
    if summary_count(body) is not None:
        return True
    return any(pattern.search(body) for _name, pattern in _END_OF_RUN)


# --- a step that said, in its own words, that it asked nothing ----------------
# `(what, exit codes, the diagnostic)`: the ways a command reports that it never
# reached a question, each bound to the exit code that diagnostic comes with.
# NEITHER HALF IS ENOUGH ALONE. 127 is a code a command may return by choice,
# and a diagnostic can be quoted inside a real report - so `no_verdict_signature`
# asks for both, and only of output that carries no end-of-run report. A row
# is here only when its tool's own output is a fixture a case reads. A plan
# command runs under `sh -c` on every platform, so a missing program is read
# off the shell's own diagnostic everywhere (`lc16`); cmd.exe's loose phrase at
# exit 1 has no capture here and is not read, which matters still for a
# command that starts cmd.exe itself.
_NO_VERDICT_SIGNATURES = (
    # `sh` as bash (`/bin/sh: x: command not found`), dash (`/bin/sh: 1: x: not
    # found`), zsh (`zsh:1: command not found: x`) and bash (`bash: line 1: x:
    # command not found`).
    ("the shell could not find the command", (127,),
     re.compile(r"^(?:\S*/)?(?:sh|bash|dash|zsh|ash|ksh)\b[^\n]*?"
                r"(?:command not found|: not found)[^\n]*", re.M)),
    # vitest, when the filter selects no test file and `passWithNoTests` is off.
    ("vitest found no test file to run", (1,),
     re.compile(r"^[ \t]*No test files found, exiting with code 1[^\n]*",
                re.M)),
)


# The exit the project's sweep (`_runner_collects.SWEEP_SCRIPT`) refuses its
# command line with, having run nothing: an option it does not know, a path it
# will not run, a live mutation marker. Its red is exit 1 with a summary.
SWEEP_USAGE_EXIT = 2


def sweep_usage_refusal(code, body, command):
    """The basis for reading a sweep step that exited `SWEEP_USAGE_EXIT` with
    no summary as `could-not-run`, or None: the sweep refused the command line
    it was handed - an older sweep handed an option it lacks among them - and
    graded nothing, so no red of it is the work's."""
    if code != SWEEP_USAGE_EXIT or not command:
        return None
    words = _phases.gate_entry_commands(command)
    if len(words) != 1 or not _suite_cmd._runs_sweep(words[0]):
        return None
    if _ro.sweep_summary(body) is not None:
        return None
    said = [ln.strip() for ln in body.splitlines() if ln.strip()]
    return ("the project's sweep refused its command line: exit %d, its usage "
            "code, and no summary - it ran nothing%s"
            % (code, " (%r)" % (said[-1][:160],) if said else ""))


# --- a red that names no failing check -----------------------------------------
# A SWEEP OR HOUSE RED THAT NAMES NO FAILING CHECK IS STILL A RED, AND ITS CAUSE
# IS UNATTRIBUTED: a suite the hang detector killed, a block that did not report,
# the sweep's deadline, a change in the checkout's `.claude/` no single suite can
# be blamed for, a sweep the project's own code crashed before its summary. The
# work makes every one of these - a block that calls `sys.exit` or hangs, a
# suite that writes into `.claude/`, a syntax error in a module the sweep imports
# - and so does a starved machine or another process. The output cannot tell
# them apart, so the step stays a red (`failed`, readable at base like any other)
# and carries `UNATTRIBUTED_KEY` with the rows that make it; the drive settles
# whose it is by measuring again and, if the shape holds, against the base.
# Graded `could-not-run` instead, the work's own hang or stray write could only
# ever be overridden or blocked, never sent back to be fixed.
#
# A sweep that dies before its summary with NO traceback out of the project's
# own code is different: nothing of the project was seen failing - a kill, a
# refusal to start - so it is `could-not-run` (`sweep_died_unseen`).
#
# Only for output of those shapes. Any other command that exits non-zero is a
# red of that command like any other, structured output or not.
UNATTRIBUTED_KEY = _ev.UNATTRIBUTED_KEY


def _sweep_step(code, text, command):
    """`(body, sweep)` for a non-zero step that is neither green nor a
    wrapper's: its plain text, and whether its command is the project's sweep
    alone. None for any other step."""
    try:
        code = int(code)
    except (TypeError, ValueError):
        return None
    if code == 0 or wrapper_words(command):
        return None
    words = _phases.gate_entry_commands(command) if command else []
    return (_ro.plain_text(text or ""),
            len(words) == 1 and _suite_cmd._runs_sweep(words[0]))


def sweep_died_unseen(exit_code, text, command=None, root=None):
    """The basis for reading a non-zero sweep step that printed no summary
    line and no traceback out of the project at `root`
    (`_runner_output.project_traceback`) as `could-not-run`, or None."""
    step = _sweep_step(exit_code, text, command)
    if step is None or not step[1] or _ro.sweep_summary(step[0]) is not None \
            or _ro.project_traceback(step[0], root) is not None:
        return None
    said = [ln.strip() for ln in step[0].splitlines() if ln.strip()]
    return ("the project's sweep exited %s with no summary line and no "
            "traceback out of the project's own code - it ended before it "
            "graded its files, and nothing of the project was seen failing%s"
            % (exit_code, " (%r)" % (said[-1][:160],) if said else ""))


def unattributed_red(exit_code, text, command=None, root=None):
    """The basis naming why a non-zero sweep or house-suite step's red is
    unattributed (`UNATTRIBUTED_KEY`), or None.

    A sweep step: every red row is one `_runner_output.sweep_unattributed`
    reads as naming no check, or the sweep printed no summary after a
    traceback out of the project at `root` (`_runner_output.project_traceback`).
    A house suite's own run: every failing label is a block that did not
    report (`_runner_output.house_unattributed`). `command` is the step's."""
    step = _sweep_step(exit_code, text, command)
    if step is None:
        return None
    body, sweep = step
    if sweep and _ro.sweep_summary(body) is None:
        crash = _ro.project_traceback(body, root)
        if crash is None:
            return None
        return ("the project's sweep exited %s with no summary line, after a "
                "traceback out of the project's own code at %s:%d - %s"
                % (exit_code, crash[0], crash[1], crash[2][:160]))
    rows = _ro.sweep_unattributed(body) if sweep else None
    if rows:
        return ("the sweep's red names no failing check - %s; the run does not "
                "show whether the work caused it (a hang, a block that exits "
                "before it reports, a write into .claude/) or the machine or "
                "another process did" % (_output.some_of(
                    ["%s: %s" % (path, why) for path, why in rows],
                    budget=SAMPLE_BUDGET),))
    labels = None if sweep else _ro.house_unattributed(body, _argv_of(command))
    if labels:
        return ("the suite's red names no failing case - every failing line "
                "is a block that did not report: %s" % (_output.some_of(
                    labels, budget=SAMPLE_BUDGET),))
    return None


def no_verdict_signature(exit_code, text, command=None):
    """The basis for reading a non-zero step as `could-not-run`, or None.

    A STEP THAT NEVER ASKED ITS QUESTION HAS NO ANSWER TO BE RED ABOUT. A gate
    entry that is not a command, and a filter that selects no test file, both
    exit non-zero having run nothing - and both were graded `failed`, so a
    ledger recorded a red against work no check had looked at.

    `reached_a_verdict` STAYS THE GUARD. A runner that printed its own
    end-of-run report has spoken for its exit code, whatever else its output
    quotes; and a wrapper's output belongs to the runs it wraps, so nothing in
    it speaks for the wrapper's step.
    """
    try:
        code = int(exit_code)
    except (TypeError, ValueError):
        return None
    body = text or ""
    if code == 0 or wrapper_words(command) or reached_a_verdict(body, command):
        return None
    refused = sweep_usage_refusal(code, body, command)
    if refused:
        return refused
    for what, codes, pattern in _NO_VERDICT_SIGNATURES:
        hit = pattern.search(body) if code in codes else None
        if hit:
            return ("%s: exit %d, no end-of-run report, and its own words - %r"
                    % (what, code, hit.group(0).strip()))
    return None


# --- what a count may be ADDED to, and what each step COST ---------------------
# Reported from a live audit. A project's `meta.buildCommands` mapped one
# entry to a plain runner invocation and another to the SAME runner with coverage
# on. The gate ran both, so the identical checks executed twice, and the TOTAL it
# printed was the suite counted twice - which the operator and the reviewer both
# read as thoroughness, because a bigger count reads as more assurance. The number
# that should have exposed the duplication is the number that concealed it.
#
# AND THE DUPLICATE STEP COULD ONLY COST. On a later sign-off the plain step
# PASSED and the coverage step came back RED on the identical checks - a flaky
# index-build race, not a threshold. A step that can only agree with another step
# or be flaky adds no assurance; it doubles the exposure to every nondeterminism
# in the suite and buys a re-run.
#
# WHERE THE WARNING LIVES, AND THE PLACES IT DELIBERATELY DOES NOT. Here, in the
# process that ran both commands, because the evidence that two entries are one
# suite is the OUTPUT - the count each printed and the suite files each named -
# and nothing but the run holds it.
#
#   * NOT `scripts/manifest/validate-manifest.py`. It sees the command STRINGS,
#     so the only comparison available to it is over the spelling: `vitest run`
#     and `vitest run --coverage` differ as text and are one suite, while
#     `npm test` in two workspaces is the same text and two suites. A check that
#     reads what a command SAYS instead of what it DOES is the class this plugin
#     keeps being repaired for, and here it would both miss the reported run and
#     refuse honest manifests.
#   * NOT the config reference. A sentence there is read once, when the manifest
#     is first written; the duplicate entry is added later, by somebody who is
#     not reading it. It would also enforce nothing, which is this repo's
#     definition of a rule that is absent.
#
# ONE OF THEM AND NOT TWO. A second copy of this warning somewhere that cannot
# see the run's output would disagree with this one the first time either moved,
# and the copy that cannot measure would be the one people learned to ignore.


def suite_paths(named):
    """The paths a runner printed AS TESTS IT RAN - what identifies a suite.

    NOT every path in the output, and that narrowing is the whole reason this
    comparison can be made at all. `--coverage` prints a table naming the
    SOURCES under a suite, so the two runs of one suite print different path
    sets while running identical tests; the suites they name are the same
    either way. `_is_suite_path` is this file's existing reading of "the runner
    printed this as a test", and asking it here keeps one answer to that
    question rather than a second one that can drift from it.

    EMPTY IS NOT AN ANSWER ABOUT THE SUITE, which is why the caller treats it as
    NOT KNOWABLE rather than as "ran nothing": a `pre-commit` gate names hooks,
    and an eslint run names the sources it linted, and neither has said which
    suite it was.
    """
    return frozenset(p for p in (named or ()) if _is_suite_path(p))


# What a pair of equal counts turned out to be. Spelled as words for
# `measured_state`'s reason: the answers are not points on a scale, and the
# difference between PROVEN and NOT ESTABLISHED is exactly the difference this
# change must not blur.
SAME_SUITE = "same-suite"
MAYBE_SAME = "not-established"


def shared_counts(steps, named):
    """Steps whose check counts are one measurement rather than two - or may be.

    `named` is parallel to `steps`: each entry is `files_named`'s answer for
    that step, so a set of paths or None.

    THREE READINGS OF ONE EQUALITY, and only the first may change the total:

      * the steps printed the SAME non-empty set of suite paths -> they ran the
        same suite, so the second count is the first count again and adding them
        would report a gate twice its size;
      * at least one of them printed NO suite path -> nothing here can compare
        what they ran. Reported as MAY BE the same and still ADDED, because
        de-duplicating on a resemblance would quietly delete a real count;
      * they printed DIFFERENT suite paths -> they are demonstrably different
        suites that happen to be the same size, which is an ordinary thing for a
        gate to be. Nothing is said and both are added.

    THE THIRD READING IS THE ONE THIS FUNCTION IS GRADED ON. Two suites of equal
    size are common, and a version that collapsed them would under-report every
    such gate - a lie in the opposite direction and a harder one to notice,
    since a total that is too small looks like caution. `sc5` is the allow case
    that goes red the moment the set comparison is weakened to a count
    comparison.

    A ZERO IS NEVER GROUPED. It is additively identical either way, so a group
    over it could only add noise to a run `NO CHECK RAN` already owns entirely.
    """
    by_count = {}
    for idx, step in enumerate(steps or ()):
        ran = step.get("ran")
        if not ran:
            continue
        by_count.setdefault(ran, []).append(idx)
    groups = []
    for ran in sorted(by_count):
        idxs = by_count[ran]
        if len(idxs) < 2:
            continue
        buckets, silent = {}, []
        for idx in idxs:
            suites = suite_paths((named or [])[idx]
                                 if idx < len(named or []) else None)
            if suites:
                buckets.setdefault(suites, []).append(idx)
            else:
                silent.append(idx)
        for suites in sorted(buckets, key=lambda s: sorted(s)):
            members = buckets[suites]
            if len(members) < 2:
                continue
            groups.append({"verdict": SAME_SUITE, "ran": ran,
                           "names": [steps[i]["name"] for i in members],
                           "files": sorted(suites), "silent": None})
        if silent:
            # EVERY STEP AT THIS COUNT, not only the quiet ones: a step that
            # named no suite could be the same run as ANY of the others, so a
            # group listing only the quiet ones would name the wrong parts.
            groups.append({"verdict": MAYBE_SAME, "ran": ran,
                           "names": [steps[i]["name"] for i in idxs],
                           "files": None,
                           "silent": [steps[i]["name"] for i in silent]})
    return groups


def additive_total(steps, shared):
    """`ranTotal`: the SIZE of the gate, with a proven duplicate counted once.

    None WHEN NO STEP ANSWERED, unchanged and load-bearing: a gate whose runners
    publish no count has not told us it ran nothing, and this function may not
    invent a zero to subtract from.
    """
    counts = [st.get("ran") for st in (steps or ()) if st.get("ran") is not None]
    if not counts:
        return None
    total = sum(counts)
    for grp in (shared or ()):
        if grp["verdict"] == SAME_SUITE:
            total -= grp["ran"] * (len(grp["names"]) - 1)
    return total


# A THIN ALIAS, NOT A COPY. The terminal was the only surface printing a step's
# cost; the rendered report shows the same field now, and `_fmt` is where a number
# two surfaces render lives -- that module exists because three copies of one
# magnitude table had already drifted. The name stays spelled here so every call
# site below, and the cases that drive them, keep reading the same word.
human_duration = _fmt.human_duration


def counts_basis(steps, shared):
    """Why `ranTotal` is the number it is - or why it is not a number at all.

    WRITTEN BY NOTHING BEFORE THIS, WHILE BEING READ BY FOUR THINGS.
    `observations.countsBasis` has been copied by `_evidence_io.row_for` since
    the ledger existed, and the panel and the report both render it - so every
    committed row carried `None` there and the panel printed a hard-coded
    sentence in its place. A three-valued count whose unknown arm ships without
    the basis that explains the unknown is precisely the shape this repo's own
    rule refuses: the claim went out and the thing that makes it checkable did
    not.

    THE PARTIAL CASE IS THE ONE WORTH THE FUNCTION. `ranTotal` is the sum over
    the steps that ANSWERED, so on a mixed gate it is a floor and not a size, and
    a reader with the number alone cannot tell that from a complete count.

    AND `shared` IS WHY THE TOTAL IS NOT ALWAYS THAT SUM (P46.5). Where two
    steps ran one suite the number below counts it once, and where this reader
    could not establish that it adds them and says so - see `shared_counts`. The
    clause is appended HERE rather than given a key of its own for `treeBasis`'s
    reason: the ledger, the report and the panel all render this string already,
    so a field of its own would reach a terminal and none of the three surfaces
    on which a committed row is read.
    """
    if not steps:
        return "no step reported, so there is no count to explain"
    counted = [st for st in steps if st.get("ran") is not None]
    silent = [str(st.get("name")) for st in steps if st.get("ran") is None]
    if not counted:
        basis = ("no step printed a summary this reader can count (%s), so the "
                 "size of this gate is not knowable from its output"
                 % (_output.some_of(silent, budget=SAMPLE_BUDGET,
                                    render=sample_name),))
    elif silent:
        basis = ("%d of %d step(s) printed a summary this reader counted; %s "
                 "did not, so this total is a floor and not a size"
                 % (len(counted), len(steps),
                    _output.some_of(silent, budget=SAMPLE_BUDGET,
                                    render=sample_name)))
    else:
        basis = ("counted from each runner's own summary line, over %d step(s)"
                 % (len(steps),))
    for grp in (shared or ()):
        names = _output.some_of(grp["names"], budget=SAMPLE_BUDGET,
                                render=sample_name)
        if grp["verdict"] == SAME_SUITE:
            basis += ("; %s each reported %d check(s) over the same suite "
                      "file(s), so that count is in this total ONCE and is not "
                      "added" % (names, grp["ran"]))
        else:
            basis += ("; %s each reported %d check(s) and %s named no suite "
                      "file, so they are ADDED here and may be one suite twice"
                      % (names, grp["ran"],
                         _output.some_of(grp["silent"], budget=SAMPLE_BUDGET,
                                         render=sample_name)))
    return basis


def never_started(exit_code, ran, outcome):
    """Whether a non-zero step never got as far as running a check.

    `execute-task.md` step 4 has always drawn this line -- "gates could NOT run
    ... zero tests collected where `tests.add` expects some -> this is NOT the
    task's failure" -- and nothing implemented it, so a runner that died before
    its first test was recorded as a red suite with the task's name on the row.
    That is a false red in a COMMITTED record, which outlives the session that
    could have explained it.

    READ FROM A POSITIVE ZERO ONLY, the rule `run_status` already follows: `ran
    is None` means the runner does not say, which is not evidence that nothing
    ran, and `None == 0` is False rather than a branch to write. A step that
    already carries an `outcome` keeps it: `_shell` observed something more
    specific than this can infer.
    """
    return not outcome and exit_code != 0 and ran == 0


# --- what ENDED the run, as opposed to what it answered -----------------------
# The signals whose DEFAULT DISPOSITION IS TO TERMINATE the process. Spelled as
# NAMES and resolved through `signal.Signals` on the machine the gate is running
# on, because the numbers are not portable: `SIGBUS` is 7 on linux and 10 on
# darwin, where 7 is `SIGEMT` - so a numeric table would name the wrong signal on
# one of the two platforms this plugin supports and there would be no way to see
# it from the other one.
#
# THE SET EXISTS TO NARROW THE CONVENTION ARM AND NOTHING ELSE. `128 + 28` is
# `SIGWINCH`, a signal that is IGNORED by default: nothing was ever killed by it,
# so a step exiting 156 chose that code and must keep it.
TERMINATING_SIGNALS = frozenset((
    "SIGHUP", "SIGINT", "SIGQUIT", "SIGILL", "SIGTRAP", "SIGABRT", "SIGBUS",
    "SIGFPE", "SIGKILL", "SIGUSR1", "SIGSEGV", "SIGUSR2", "SIGPIPE", "SIGALRM",
    "SIGTERM", "SIGXCPU", "SIGXFSZ", "SIGVTALRM", "SIGPROF", "SIGSYS",
))


def _signal_name(number):
    """This platform's name for signal `number`, or None when it names none.

    None rather than a number formatted as a name: a code outside the signal
    range is not a signal, and `ended_by_signal` reads that as "the child chose
    this code" rather than guessing at a kill."""
    try:
        return signal.Signals(number).name
    except (ValueError, AttributeError):
        return None


def ended_by_signal(exit_code, text, command=None):
    """`(name, basis)` for a step the OS ENDED; `(None, None)` for one that answered.

    `sh -c 'kill -9 $$'` and `sh -c 'exit 1'` were one row - both `!= 0`,
    both graded a failing test - while the signal sat on the record as
    `steps[].exit` the whole time.

    TWO CHANNELS WITH TWO DIFFERENT STANDINGS, AND THEY ARE NOT MERGED.

      * A NEGATIVE CODE IS AN OBSERVATION. `waitpid` reported the child as
        signalled and CPython negates the signal number, so `-9` is not a value
        any child CAN return. Nothing can claim this category by exiting with
        it, which is why this arm asks nothing else.
      * `128 + N` IS THE SHELL'S CONVENTION, and it is the only channel that
        exists for the case actually measured. Every step runs under
        `sh -c`, through `_proc_group.shell_argv`, so a runner two levels down
        that segfaults is reaped by
        `sh`, which then exits 139 - the negative code stops at the shell. A
        reader that took the observation alone would have left the field's own
        instances (2 of 10 recorded failures at exit 139) exactly as they were.

    SO THE CONVENTION ARM IS NARROWED TWICE RATHER THAN TRUSTED, because a code
    alone is not an observation: a real command may return 127 deliberately,
    and reading a category out of a number lets a child claim the category by
    exiting with it - which is why `no_verdict_signature` reads 127 only beside
    the shell's own diagnostic, and `nv2` pins the bare code as a failure. This
    arm fires only for
    a signal that TERMINATES by default, and only where the step's runner printed
    no END-OF-RUN REPORT for the code to be an answer to. A runner that reached
    its own last line has spoken for its exit code - which is what keeps mocha
    where it was, since mocha exits with the NUMBER OF FAILING TESTS and 139
    failures really is exit 139.

    AND THE SECOND NARROWING IS THE RUNNER'S OWN REPORT, NEVER THIS READER'S
    COUNT. It used to be `ran is not None`, which is a fact about whether
    the counting readers in this file recognised the output - a different
    question, wrong in both directions and measured in both:
    `mocha --reporter json` at exit 139 excused 139 real failures as
    infrastructure, and `pre-commit` could never reach this arm at all because
    its count is a tally of LINES and so is never None. `reached_a_verdict` is
    the question this actually needed, and it carries the residual risk it cannot
    close. `command` is handed to it rather than kept here: whether a marker in
    the output speaks for THIS step depends on whether the step is one runner or
    a wrapper around several, and that is a fact about the command.

    THE BAND IS DERIVED AND NOT PASTED, which is the difference between this and
    the two numbers a field report can hand you. The reported band is 128 to 165;
    what is asked here instead is whether `code - 128` names a signal ON THIS
    MACHINE that terminates by default, so the answer is narrower at the top (the
    upper reaches of that band name no signal at all) and narrower INSIDE it -
    `SIGCHLD`, `SIGCONT`, `SIGURG` and `SIGWINCH` all live in there and nothing
    is ever killed by one. `TERMINATING_SIGNALS` above is the whole of that
    judgement and `sk6` in `tests/test_run_test_gate.py` is what
    prints the accepted codes, so neither has to be taken on trust from a
    sentence here.

    AND THE REMAINING FALSE POSITIVE IS IN THE TOLERABLE DIRECTION, which is the
    honest way to state a heuristic's cost. A silent runner that chose exit 137
    on its own would be called infrastructure: the run still refuses, still
    carries a word no surface may sign off, and the loss is a retry not spent -
    a stall a reader can see, never a green over red.

    WHAT IT DOES NOT READ. On windows a crash arrives as an NTSTATUS in the exit
    code (an access violation is 3221225477, not 139) and this decodes none of
    them, so a crashed step there is still graded as a failing one. That is a
    stated gap with a case on it, not a silent one.
    """
    try:
        code = int(exit_code)
    except (TypeError, ValueError):
        return None, None
    if code < 0:
        name = _signal_name(-code) or "signal %d" % (-code,)
        return name, ("the OS reported this child as killed by %s; a child "
                      "cannot RETURN a negative code, so this is observed and "
                      "not inferred" % (name,))
    # `<= 128` and not `< 128`: 128 would be signal 0, which kills nothing.
    if code <= 128 or reached_a_verdict(text, command):
        return None, None
    name = _signal_name(code - 128)
    if name not in TERMINATING_SIGNALS:
        return None, None
    return name, ("exit %d is the shell's convention for a child killed by %s, "
                  "and this step's runner printed no end-of-run report of its "
                  "own for the code to be an answer to" % (code, name))


# --- what a SECOND attempt may change, and what it may not --------------------
# THE CLASSIFICATION ABOVE IS THE PRECONDITION AND THIS IS WHAT IT BUYS. A step
# the OS ended reached no verdict, so the run refuses and an operator re-runs it
# by hand - which is where a whole session of them went, one command at a time,
# for a cause the command itself declares.
#
# THE KNOB IS IN THE COMMAND. A parallel suite whose workers each start their own
# in-memory database is bounded by memory PER WORKER, and the same gate was
# answered at a lower worker count and killed at a higher one, run for run. So a
# second attempt at a lower bound asks a question the first attempt could not
# answer, rather than rolling the same dice again.
#
# AND IT MAY NEVER REACH A STEP THAT REPORTED. A non-zero exit BESIDE an
# end-of-run report is a measurement, and re-running a measurement until it comes
# back green is the fault the whole no-verdict vocabulary exists to prevent, one
# door along. `ended_by_signal` is the separation and nothing here re-decides it:
# the retry is keyed on the signal that function reports, never on an exit code,
# so a suite that spoke for its own status cannot be reached from here at all.
#
# The flags a runner is told its worker count through, and the runner name a
# SHORT spelling has to appear beside. A long flag names its own subject; one
# letter does not - `-n` is the worker count for pytest-xdist and the LINE COUNT
# for a pager, and a gate entry is as often a pipeline as it is one command. So a
# short spelling is read only where the command also names the runner that spells
# it that way, which is the narrowing `_STEP_WORDS` already makes for a different
# question. The direction that costs is stated where it is taken: a bound this
# reader cannot see is reported as one it cannot lower, never as a reduction it
# did not make.
_PARALLEL_FLAGS = (
    ("--jobs", None),
    ("-j", None),
    ("--numprocesses", None),
    ("-n", "pytest"),
    ("--maxWorkers", None),
    ("--max-workers", None),
    ("--workers", None),
)

# Where one program in a gate entry ends and the next begins. A gate entry is a
# SHELL STRING - `meta.nodePreamble` is joined onto the front of one with `&&`,
# and piping a runner into a pager is ordinary - so "the command names pytest"
# is not the same question as "THIS program is pytest", and only the second one
# licenses reading a one-letter flag as a worker count.
_SHELL_BREAK = re.compile(r"[|&;]+")


def _program_at(command, index):
    """The one program's worth of `command` that position `index` falls inside.

    NOT A SHELL PARSER AND IT DOES NOT NEED TO BE. A break character inside a
    quoted argument splits a segment that should not have been split, which can
    only make a flag fail to be attributed to its runner - the direction this
    whole reader is allowed to be wrong in, since the answer there is "no bound
    this reader can lower" and the command runs again unchanged.
    """
    text = command or ""
    start = 0
    for match in _SHELL_BREAK.finditer(text):
        if match.start() > index:
            return text[start:match.start()]
        start = match.end()
    return text[start:]


def parallelism_flags(command):
    """Every worker bound `command` declares: `(flag, value, start, end)`, in order.

    `value` IS THE RAW TOKEN and the span is where it sits in the string, so a
    caller lowers a number by splicing rather than by rebuilding the command.
    Splitting a shell command on whitespace and joining it back collapses the
    spacing inside a quoted argument, which would make the second attempt a
    differently-spelled command for a reason nobody asked for.

    EVERY HIT COMES BACK AND NONE IS PREFERRED. Which of two parallelism-shaped
    flags bounds the workers is not a question a string can answer, and the
    caller's answer to more than one is to lower neither and say so - a guess
    there rewrites a flag that may belong to a different program in the pipeline.
    """
    hits = []
    for flag, runner_name in _PARALLEL_FLAGS:
        # A long flag takes its value after a separator; a short one may carry it
        # with none at all (`-j4`). The lookbehind is what keeps `-j` from
        # matching inside `--jobs` and `-n` from matching inside
        # `--numprocesses`, so one spelling is never counted as two.
        gap = "[= \t]*" if len(flag) == 2 else "[= \t]+"
        pattern = "(?<![\\w=/.-])%s%s([^\\s]*)" % (re.escape(flag), gap)
        for match in re.finditer(pattern, command or ""):
            # THE RUNNER MUST BE THIS PROGRAM AND NOT MERELY SOMEWHERE IN THE
            # LINE. `pytest -q | head -n 20` names pytest and the `-n` belongs
            # to the pager; asking the whole string would have lowered the
            # pager's line count and called the result a smaller measurement.
            program = _program_at(command, match.start())
            if runner_name and runner_name not in program:
                continue
            hits.append((flag, match.group(1), match.start(1), match.end(1)))
    return sorted(hits, key=lambda hit: hit[2])


def lowered_parallelism(command):
    """`(command, basis)` - the same gate under a smaller bound, or None and why not.

    THE NUMBER IS DERIVED FROM WHAT THE COMMAND DECLARED, never chosen here. A
    figure written into this file would be a claim about somebody else's host -
    the ceiling is memory per worker, so it moves with the machine and with the
    suite - and it would stop being derived the moment either changed. Halving is
    the largest single step that still leaves the gate running in parallel, and a
    step down BY ONE from a large bound barely moves the memory it is the bound
    on.

    None IS A REAL ANSWER AND IT IS THE MAJORITY ONE. Four separate states reach
    it - no flag this reader knows, more than one candidate, a value that is not
    a number, and a bound with nothing below it that is still a run - and each
    says which it was, because "the second attempt ran the same command" and "the
    second attempt ran a smaller one" are different claims about what was
    measured and the caller has to be able to say which happened.
    """
    hits = parallelism_flags(command)
    if not hits:
        return None, ("this command declares no worker bound this reader can "
                      "see, so the second attempt ran it UNCHANGED - nothing "
                      "about the work was made smaller, only the moment it ran")
    if len(hits) > 1:
        # THE SPELLINGS ARE PRINTED AS WRITTEN AND NOT DE-DUPLICATED: one flag
        # appearing twice is the shape this arm exists for - a runner and a pager
        # in one pipeline agreeing on a letter - and collapsing the two would
        # print a sentence about "more than one" beside a single name.
        return None, ("this command carries %d parallelism-shaped flag(s) (%s), "
                      "so which of them bounds the workers is not knowable from "
                      "the string - the second attempt ran it UNCHANGED rather "
                      "than lowering one that may belong to another program in "
                      "the pipeline"
                      % (len(hits),
                         ", ".join("%s %s" % (hit[0], hit[1]) for hit in hits)))
    flag, value, start, end = hits[0]
    try:
        workers = int(value)
    except ValueError:
        return None, ("this command declares its parallelism as `%s`, whose "
                      "value is not a number this reader can lower, so the "
                      "second attempt ran it UNCHANGED" % (flag,))
    if workers <= 1:
        return None, ("`%s` is already %d here, and there is no bound below it "
                      "that is still a run - so the second attempt ran the "
                      "command UNCHANGED" % (flag, workers))
    lowered = workers // 2
    return (command[:start] + "%d" % (lowered,) + command[end:],
            "`%s` was lowered from %d to %d for the second attempt, so it "
            "measured the same gate under a smaller bound"
            % (flag, workers, lowered))


def retry_note(signal_name, change):
    """The sentence a retried step carries on every surface that shows its verdict.

    IT SAYS WHICH ATTEMPT THE VERDICT BESIDE IT IS, and that is the one fact a
    reader cannot recover from anything else on the row. `exit`, `ran`,
    `durationMs` and `outcome` all describe the attempt that produced them, and
    none of them says an earlier attempt was ended and thrown away - so a green
    line with nothing beside it reads as a gate that answered, when what happened
    is that a gate was killed and a different question was then asked.
    """
    return ("the OS ended the FIRST attempt of this step (%s), so it was run "
            "once more and the verdict beside this note is the SECOND "
            "attempt's: %s. A second attempt is a different measurement and not "
            "a confirmation of the first." % (signal_name, change))


# --- did it touch what the task owns ------------------------------------------
# Paths as a runner prints them. Deliberately not a general path grammar: a token
# is a candidate only if it carries a `/` or a dot-extension, which is what keeps
# `Passed`, `9 tests` and a hook's name out of the set. Over-matching here is
# harmless (a spurious path can only ADD overlap, and overlap is reported rather
# than enforced) but under-matching is not, which is why the empty result is
# reported as NOT KNOWABLE rather than as "nothing overlapped".
_PATHISH = re.compile(r"[A-Za-z0-9_.@/\\-]*[/][A-Za-z0-9_.@/\\-]*"
                      r"|[A-Za-z0-9_@-]+\.[A-Za-z][A-Za-z0-9]{0,8}")


def files_named(text):
    """The paths a runner's output mentions, POSIX-spelled, or None if it names none.

    None is NOT an empty set, for `_tree_stamp.porcelain`'s reason one module
    over: a
    runner that prints no paths has told us nothing about coverage, and rendering
    that as "none of them names a file this task owns" would be the false claim
    this whole file exists to prevent.

    ONLY A LEADING `./` COMES OFF, AND STRIPPING MORE DISGUISED THE PATH. The
    cut used to be a character-class strip, which takes every leading dot and
    separator - so `/Users/someone/proj/node_modules/x.js` arrived as
    `Users/someone/...`, a string that reads as repo-relative and is not, and
    `.claude/audit.config.json` lost the dot that names it. These paths reach a
    COMMITTED row through the coverage basis, where every reader downstream -
    the journal's redactor, the check that grades committed bytes - decides by
    asking whether the path is absolute. A separator this function removes is a
    separator none of them can ask about, which is how somebody's home directory
    became invisible to the check whose whole subject it is. Matching is
    unaffected: the comparison already relates a path to a suffix of itself.
    """
    found = set()
    for raw in _PATHISH.findall(text or ""):
        tok = raw.strip().strip(":,;\"'()[]").replace("\\", "/")
        while tok.startswith("./"):
            tok = tok[2:]
        if tok and tok != "." and not tok.endswith("/"):
            found.add(tok)
    return found or None


# Thin module aliases, not copies: these five names moved to `_manifest_phases.py`
# (beside `tests_add_path`, which asks the same "is this string a path" question of
# a different field) with one deliberate widening on `is_suite_path` alone - see its
# own docstring there. Kept under their historic underscored spellings so no caller
# here, and no case that already existed, had to change.
_TEST_MARKS = _phases.TEST_MARKS
_subject_of = _phases.subject_of
_TEST_DIRS = _phases.TEST_DIRS
_segments = _phases.path_segments
_is_suite_path = _phases.is_suite_path

# The directory names a vendored dependency tree wears. A path inside one is code
# NOBODY'S task declares, so it can never be evidence about the work under test -
# and on a failing jest run the stack frames under `node_modules` are the bulk of
# what `_PATHISH` harvests.
_VENDOR_DIRS = frozenset((
    "node_modules", "bower_components", "site-packages", "vendor", "venv",
    ".venv", ".tox",
))


def _extension(path):
    """The suffix a path is spelled with, lowercased - `""` when it carries none.

    Read off the BASENAME, so a dotted DIRECTORY cannot lend its suffix to a file
    that has none. A leading dot is a NAME and not a suffix: `.gitignore` has no
    extension, which is why the scan starts at the second character.
    """
    base = str(path or "").rsplit("/", 1)[-1]
    return base.rsplit(".", 1)[1].lower() if "." in base[1:] else ""


def _kinds(paths):
    """The extensions a path set is spelled with, ordered, `""` shown as itself."""
    return sorted(set(_extension(p) or "(no extension)" for p in (paths or ())))


def evidence_paths(owned, named):
    """The printed paths an EMPTY overlap could be negative evidence from.

    THE POPULATION TEST. It decides only what an empty overlap MEANS and never
    what matches - the match is untouched, because widening the stem match is
    what would make this check mean less: a false overlap tells a reader their
    work was exercised when it was not, which is the comfort `NO OVERLAP` exists
    to refuse.

    THE FAULT. `NO OVERLAP WITH THIS WORK` fired on roughly 20 of 30 runs in one
    jest repository, INCLUDING runs whose coverage was obvious, because jest
    prints the SUITE it ran while `task.files` lists the sources under it. The
    only bridge between the two is `_subject_of`'s naming convention, so where a
    suite is named for a feature rather than for a file the overlap is a real
    empty set over a real path set: literally true, and useless. A line that
    fires on two runs in three teaches a reader to skim the block a real finding
    appears in, which is the opposite of what it is for.

    SO THE QUESTION IS THE ONE NOBODY WAS ASKING: could a run that DID exercise
    this work have printed one of these paths AS the declared file? Three ways
    the answer is no, each with its own reason:

      * A VENDORED PATH is a dependency nobody declares - a stack frame under
        `node_modules` is not a file any task owns, so its presence says nothing
        either way.
      * A SUITE PATH OF THE WORK'S OWN KIND is exactly the failure mode above.
        Jest never prints the sources a suite exercised, so the naming
        convention was the only bridge and it missed - and what the empty
        overlap then measured is the naming convention.
      * ...WHILE A SUITE PATH OF A DIFFERENT KIND IS THE OPPOSITE, and it is the
        firing this keeps. A vitest UI suite, two `.test.js` files, nine tests
        green, against a one-value edit to a `.json` manifest, printed nothing
        spelled like that manifest at all. Those suites demonstrably are not
        about that file, and saying so IS the finding.

    ANYTHING ELSE IS A PATH THE RUNNER PROCESSED and is kept, which is the other
    firing that had to survive: eslint and tsc naming real `.ts` sources, none
    of them the `.md` that task owned - and so is the same runner against a
    `.ts`-owning task whose file it never linted. A
    rule reading extensions alone would have gone quiet on the second of those,
    which is why the suite/processed split is the primary reading and the
    extension only chooses between the two SUITE cases.

    THE LIMIT, STATED. A task declaring a TEST file of its own, measured by a
    runner naming other suites in the same language, comes back "not knowable"
    where "no overlap" would have been true. That is a weaker claim rather than
    a false one, and it is the direction this repair is allowed to be wrong in.
    """
    kinds = set(_extension(f) for f in (owned or ()))
    keep = []
    for path in (named or ()):
        if any(seg in _VENDOR_DIRS for seg in _segments(path)):
            continue
        if _is_suite_path(path) and _extension(path) in kinds:
            continue
        keep.append(path)
    return sorted(keep)


def _declared_files(task_files):
    """The non-blank strings in a declared `files` list. One reading, because the
    answer before the run and the answer after it must be drawn from the same
    set -- a filter spelled twice is two sets the day one of them learns
    something."""
    return [f for f in (task_files or []) if isinstance(f, str) and f.strip()]


def declared_coverage_answer(task_files):
    """`(overlap, basis)` when the coverage question is already settled by the
    DECLARATION alone, else None.

    THE COST WAS ENTIRELY ORDERING. A task that declares no files has nothing for
    a run to be related to, and that is knowable from the plan -- yet the sentence
    saying so was produced inside `coverage`, which runs after every gate command
    has finished. So an operator learned that this run could tell them nothing
    about coverage at the end of a long suite, having paid for the suite to find
    out. Both sides of the comparison were in hand before the first command
    started.

    ASKED IN TWO PLACES AND ANSWERED IN ONE. `coverage` below asks it first so
    the row and the printed line carry the identical sentence, and `main` asks it
    before the expensive step so the reader gets it then. A second wording for
    the early answer would be the same claim in two voices, and the day one moved
    the reader would have two different reasons for one fact.

    None MEANS THE RUN IS REQUIRED, not that coverage is fine: every other way the
    question ends -- a runner that printed no paths, paths that could not have
    named this work, a real overlap -- needs the run's own output, and saying so
    early would be inventing an answer the declaration cannot give.
    """
    if not _declared_files(task_files):
        return None, ("the work under test declares no files, so there is "
                      "nothing to relate a run to")
    return None


def _declared_stem(path):
    """A declared entry's basename without its extension or `:line-range`."""
    base = str(_vocab._strip_line_suffix(path)).rsplit("/", 1)[-1]
    return base.rsplit(".", 1)[0] if "." in base else base


def suite_breadth(task_files, named):
    """`"; breadth: ..."` when the run named suites this task has no claim to,
    else `""`.

    A TASK GATE WIDER THAN THE TASK IS A FACT, NOT A FAULT. A directory handed
    to jest runs every suite under it, so a task declaring one test file is
    graded by a dozen - green or red, the verdict is mostly about work the task
    never touched. Both counts are given so the reader can judge the ratio; it
    refuses nothing, for `coverage`'s reason: the paths are what a runner
    happened to print.

    A suite the task declares, or one NAMED AFTER a file it declares, is the
    task's own and not breadth. Vendored paths are nobody's.
    """
    owned = [_vocab._strip_line_suffix(f) for f in _declared_files(task_files)]
    stems = set(_declared_stem(f) for f in owned)
    suites = sorted(n for n in (named or ())
                    if _is_suite_path(n)
                    and not any(seg in _VENDOR_DIRS for seg in _segments(n)))

    def _theirs(path):
        return _ev.listed_by(path, owned) or _subject_of(path) in stems

    extra = [n for n in suites if not _theirs(n)]
    if not extra:
        return ""
    return ("; breadth: the run named %d suite path(s) and this task declares "
            "%d file(s), and %d of them are suites the task neither declares "
            "nor is named after (%s) - this gate asks more than the task "
            "changed; that is reported, not refused"
            % (len(suites), len(owned), len(extra),
               _output.some_of(extra, budget=SAMPLE_BUDGET)))


def _stem_subjects(named):
    """The `_subject_of` stems present in `named`, once.

    SHARED BY `coverage` AND `derived_step_gap` BELOW, which ask the same
    question of two different populations - a task's declared source files
    against a runner's paths, and a derived gate's listed suite files
    against one step's own paths - so the stem reading cannot drift between
    the two the day either one changes it.
    """
    return set(s for s in (_subject_of(n) for n in (named or ())) if s)


def _names_declared(f, named, subjects):
    """Whether `named` could have printed the declared/listed path `f`.

    Asked of the path the entry names, never of the entry's own spelling: a
    declared `a/b.py:12-34` is asking about `a/b.py`, and nothing a runner
    prints ever carries the `:line-range` suffix the schema allows on `f` -
    comparing the raw entry against `named` would silently drop every
    suffixed declaration into the complement, which reads as "declared but
    not named by the run" about a file the run named exactly.

    A declared DIRECTORY is named by a run that names a file under it
    (`_task_outputs.covers`, the one rule for what a declared path holds). A
    derived step's listing is suite files, which `covers` answers by equality
    alone - already `listed_by`'s answer - so `derived_step_gap`, which asks
    this same predicate, is unchanged for a listing of files and right for a
    directory entry should one appear in it.
    """
    path = _vocab._strip_line_suffix(f)
    return (_ev.listed_by(path, named) or _declared_stem(f) in subjects
            or any(_touts.covers(f, n) for n in named or ()))


def derived_step_gap(step, listed):
    """`(matched, total, missing)` for the derived-gate step, or None.

    `listed` is `phase.testGateDerived.tests` - the suite files this run was
    supposed to measure because `meta.phaseGate.mode` is `enforce`. A step
    that named fewer of them than it lists is a derived run whose own
    coverage claim does not hold: the caller's signal to grade it
    `could-not-run` rather than trust an exit code that answered a narrower
    question than the one the phase recorded.

    None when there is nothing declared to check the step against.
    """
    if not listed:
        return None
    named = step.get("named") or ()
    subjects = _stem_subjects(named)
    missing = sorted(f for f in listed if not _names_declared(f, named, subjects))
    return len(listed) - len(missing), len(listed), missing


def coverage(task_files, named, task_scope=False, reached=True):
    """`(overlap, basis)` -- which of the task's files the run actually named.

    `reached` is False when no step reached a verdict, and `task_scope` adds
    the one breadth clause `suite_breadth` writes; both are the caller's to
    know, because `named` alone carries neither.

    `basis` also carries the COMPLEMENT: the declared files the run did NOT
    name, sampled the same way `named` is above it, or the one sentence for
    "there was no complement" when the run named every one of them. See the
    comment above the `missing` line for why that lives in `basis` and not a
    return value of its own.

    A RUNNER THAT PRINTS ONLY SUITE PATHS STILL NAMES YOUR WORK. Two field
    reports disagreed about this line and both were right about their own run:
    one saw `NO OVERLAP` on 9 of 12 tasks because jest prints suite paths while
    `task.files` lists the sources under them, and the other called this line the
    best thing in the plugin because eslint and tsc named real files and none of
    them was the Markdown that task owned. The two are different situations that
    the old comparison rendered identically.

    The repair is the MATCH, never a threshold or a mute. `src/foo.test.ts` is
    related to `src/foo.ts` and is counted; `src/a.ts` is unrelated to `docs/x.md`
    and is not - so the first report's tasks report coverage they really had, and
    the second report's `NO OVERLAP` still fires exactly where it did.
    """
    settled = declared_coverage_answer(task_files)
    if settled is not None:
        return settled
    owned = _declared_files(task_files)
    if not reached:
        # A step that never answered printed diagnostics, not the paths of what
        # it exercised: the shell's own `/bin/sh` was once read as one.
        return None, ("no step reached a verdict, so nothing a runner printed "
                      "here is evidence about what the gate exercised - "
                      "coverage is NOT KNOWABLE from this run")
    if named is None:
        return None, ("this runner printed no file paths, so coverage is not "
                      "knowable from its output")
    subjects = _stem_subjects(named)
    hits = sorted(f for f in owned if _names_declared(f, named, subjects))
    wide = suite_breadth(owned, named) if task_scope else ""
    basis = ("the runner named %d path(s); the work under test declares "
             "%d file(s)" % (len(named), len(owned)))
    if subjects:
        basis += ("; %d of them are test paths, matched to the files they are "
                  "named after" % (len([n for n in named if _subject_of(n)]),))
    # TWO COUNTS ARE NOT A DIAGNOSIS. `NO OVERLAP WITH THIS WORK` was
    # reported firing on every gate run of one session, including tasks whose own
    # suite went green - and at that rate a line becomes noise people skip, which
    # is the opposite of what it is for. The reported cause was wrong: `named` is
    # not empty, it is UNRELATED. `_PATHISH` harvests `node_modules` stack frames,
    # `jest.config.js`, the echoed command line, URLs and dotted identifiers, so
    # the overlap is a real empty set over a real path set and the verdict is
    # literally true and practically useless. Naming a bounded sample is what
    # lets a reader see in one second that the runner printed config files and
    # stack frames rather than suites - the thing two counts can never show.
    basis += ("; among them: %s"
              % (_output.some_of(sorted(named), budget=SAMPLE_BUDGET),))
    # AN EMPTY OVERLAP IS ONLY EVIDENCE FROM PATHS THAT COULD HAVE NAMED
    # THIS WORK, and this is the one place the difference shows: a HIT needs no
    # population test at all, because a match is its own proof that the two sets
    # meet. So the question is asked here and nowhere else - see `evidence_paths`
    # for what it asks and for the two firings it deliberately keeps.
    if not hits and not evidence_paths(owned, named):
        return None, ("%s; and not one of those could have named this work - "
                      "every one is a suite of the kind the work itself is "
                      "spelled in (%s) or a vendored dependency, and a runner "
                      "that prints the suites it ran has not said which sources "
                      "they exercised. So whether this run touched the declared "
                      "work is NOT KNOWABLE from its output; it is not evidence "
                      "that it did not%s"
                      % (basis, _output.some_of(_kinds(owned),
                                                budget=SAMPLE_BUDGET), wide))
    # THE COMPLEMENT IS THE INTERESTING HALF, an operator said so unprompted:
    # a green gate that exercised a subset is the thing you want to see, and
    # this is the only frame that has both sets to subtract. `owned` is the
    # declaration and `hits` is what the run actually named; a print site
    # downstream sees only whichever of the two it is handed and would have
    # to be handed this too. Folded into `basis` rather than a field of its
    # own so every surface that already reads `coverageBasis` - the ledger,
    # the report, the panel - carries it without a plumbing change of its
    # own.
    #
    # AN EMPTY COMPLEMENT IS ITS OWN SENTENCE. "every declared file was
    # named" and "the work under test declares no files" (above, before a
    # run was even required) are different facts, and a reader comparing two
    # rows must not have to tell them apart from a basis that just stops.
    missing = sorted(set(owned) - set(hits))
    basis += ("; every declared file was named by the run" if not missing
              else "; declared but not named by the run: %s"
              % (_output.some_of(missing, budget=SAMPLE_BUDGET),))
    return hits, basis + wide


def owned_files(manifest, phase_id, task_id=None):
    """`(files, error)` -- what the work under test declares it owns.

    Computed for the PHASE by default and not only for a named task, because the
    phase gate is the call site this script actually has: `orchestrator.md` runs
    it as `<manifestPath> <phaseId>` at sign-off. A `--task` that nothing invokes
    would be a capability with no caller, which is a fact nobody reads.
    """
    for phase in (manifest.get("phases") or []):
        if not isinstance(phase, dict) or phase.get("id") != phase_id:
            continue
        tasks = [t for t in (phase.get("tasks") or []) if isinstance(t, dict)]
        if task_id is None:
            seen, union = set(), []
            for task in tasks:
                for f in (task.get("files") or []):
                    if f not in seen:
                        seen.add(f)
                        union.append(f)
            return union, None
        for task in tasks:
            if task.get("id") == task_id:
                return list(task.get("files") or []), None
        return None, "no task %r in phase %r" % (task_id, phase_id)
    return None, "no phase %r in this manifest" % (phase_id,)


def declared_test_files(manifest, phase_id, task_id):
    """The test files `task_id` declares under `tests.add`, in order, for the
    sweep's per-file counts to keep past their cut (`_evidence_io.sweep_cases`).
    Empty for no task, an unknown phase or task, and an entry naming no file -
    a run with nothing to keep reads the sweep exactly as before."""
    if task_id is None:
        return []
    for phase in (manifest.get("phases") or []):
        if not isinstance(phase, dict) or phase.get("id") != phase_id:
            continue
        for task in (phase.get("tasks") or []):
            if not isinstance(task, dict) or task.get("id") != task_id:
                continue
            tests = task.get("tests")
            added = tests.get("add") if isinstance(tests, dict) else None
            paths = [_phases.tests_add_path(e) for e in added or []]
            return [p for p in paths if p is not None]
    return []


def group_owned_files(manifest, phase_id, also):
    """`(files, error)` -- what a GROUP's one gate run owns: the union of `phase_id`'s
    files and every `also` member's, in that order.

    One run measures one tree, and phases built on one branch share it, so the run
    that grades them all has to own all of their files: owned by the carrier alone,
    a rewrite of a file only another member declares was reported beside a pass
    instead of refusing it. Every member must be a phase the plan carries - a
    member skipped here would be one the verdict claims and the run never owned.
    """
    union, seen = [], set()
    for pid in [phase_id] + list(also or []):
        files, err = owned_files(manifest, pid)
        if err:
            return None, "--also: %s" % (err,)
        for f in files:
            if f not in seen:
                seen.add(f)
                union.append(f)
    return union, None


def _phase_by_id(manifest, phase_id):
    """The phase dict named `phase_id`, or None - the same lookup `gate_of`
    and `owned_files` each inline, pulled out because the derived-gate
    checks below need it a second time without re-deriving either one's own
    reading of the manifest."""
    for phase in (manifest.get("phases") or []):
        if isinstance(phase, dict) and phase.get("id") == phase_id:
            return phase
    return None


def derived_gate_check(manifest, phase_id):
    """`{"entry", "tests"}` when THIS run must measure the phase's derived
    gate, else None.

    ENFORCE ONLY. In `shadow` mode `phase.testGateDerived` is recorded
    beside the wide gate and never replaces it - a step named after
    `entry` there is still measuring the wide gate's own declaration, and
    grading it against a narrower list it was never asked to run would
    refuse a run for not doing something nobody told it to do.
    """
    mode = ((manifest.get("meta") or {}).get("phaseGate") or {}).get("mode")
    if mode != "enforce":
        return None
    phase = _phase_by_id(manifest, phase_id)
    if phase is None:
        return None
    derived = phase.get("testGateDerived")
    if not isinstance(derived, dict):
        return None
    entry, tests = derived.get("entry"), derived.get("tests")
    if not entry or not tests:
        return None
    return {"entry": entry, "tests": list(tests)}


def narrowed_gate_claim(manifest, phase_id):
    """`{"listed", "full"}` for the NARROWED banner and the row, or None.

    Fires on `phase.testGateBasis == "derived"` with
    `testGateDerived.narrowed` true - the same two facts
    `derive-phase-gate.py` itself writes to say a narrower gate was really
    computed, never an unnarrowed default or an empty derivation standing in
    for one (`derived-empty` and the importers-word both read false here).

    `full` READS THE LISTING WHEN THERE IS ONE. `testGateDerived.listed` is
    what the listing command printed before narrowing further - a broader
    candidate set than `tests` whenever a listing ran at all - and falls
    back to `tests`'s own count when none did, which is the honest answer
    for a derivation this build cannot compare against anything wider.
    """
    phase = _phase_by_id(manifest, phase_id)
    if phase is None or phase.get("testGateBasis") != "derived":
        return None
    derived = phase.get("testGateDerived")
    if not isinstance(derived, dict) or not derived.get("narrowed"):
        return None
    tests = derived.get("tests") or []
    listing = derived.get("listed")
    full = len(listing) if isinstance(listing, list) and listing else len(tests)
    return {"listed": len(tests), "full": full}


def shadow_gate_claim(manifest, phase_id, steps):
    """`{"listed", "full", "missed"}` for the shadow line and the row, or
    None.

    SHADOW ONLY, AND ONLY OVER A REAL FAILURE. `meta.phaseGate.mode` must be
    `shadow` - `enforce` already ran the derived gate itself, so asking
    whether it "would have" caught a failure it just measured is a question
    with no content - and `phase.testGateBasis` must not already be
    `derived`, the same guard `narrowed_gate_claim` reads for the opposite
    reason. `missed` is bounded on the way into a committed row by
    `_evidence_io.row_for`, not here: this is the observation, not the
    write.
    """
    mode = ((manifest.get("meta") or {}).get("phaseGate") or {}).get("mode")
    if mode != "shadow":
        return None
    phase = _phase_by_id(manifest, phase_id)
    if phase is None or phase.get("testGateBasis") == "derived":
        return None
    derived = phase.get("testGateDerived")
    listed_tests = (derived or {}).get("tests") if isinstance(derived, dict) else None
    if not listed_tests:
        return None
    # A quarantined failure is not a catch the derived gate could miss, and a
    # step that passed or never reached a verdict names none - the one
    # reading `_evidence_io.named_failing_suites` holds for every learner.
    failing = sorted(set(_ev.named_failing_suites(steps)))
    if not failing:
        return None
    missed = [f for f in failing if not _ev.listed_by(f, listed_tests)]
    return {"listed": len(failing) - len(missed), "full": len(failing),
            "missed": missed}


def attempt_of(manifest, task_id):
    """Which attempt this run is, when the plan RECORDS one -- else None.

    THE ROW COPIES WHAT THE PLAN SAYS AND COUNTS NOTHING ITSELF. `attempts` is
    the orchestrator's field: it increments per execution, and two documented
    paths take it back DOWN -- a reverted increment after an infrastructure
    failure, and `/audit:run` resetting a blocked or re-opened task. A runner
    that added one of its own, or that read a recorded 0 as "surely at least
    one", would put a number on a committed record that no field of the plan
    holds. `_manifest_io.recorded_attempt` is where that reading lives, once.

    NO TASK IN QUESTION MEANS NO ANSWER, and that is the plan being read
    correctly rather than a gap: `attempts` is a TASK field
    (`_manifest_vocab.KNOWN_TASK`), so a phase-scope run has nothing to read and
    an absent `attempt` is the only true thing to say about it. The same holds
    for a `--task` naming something this manifest does not carry, which
    `owned_files` and `gate_of` have already refused by the time this is asked.

    WHAT IT DOES NOT EVIDENCE. This answers "was this task run more than once?"
    across the retries the orchestrator drives. It is NOT a red-then-green
    record: `reference/orchestrator.md` runs the recorded gate AFTER the executor
    subagent returns, so a correct TDD cycle records one row and it is green.
    Nothing downstream may read a failing attempt into its absence.
    """
    if task_id is None:
        return None
    return _mio.recorded_attempt(_mio.tasks_by_id(manifest).get(task_id))


def declared_gate(entries, build):
    """`[(name, command)]` - what the MANIFEST says this gate is, and nothing else.

    THE DECLARATION, SEPARATED FROM THE EXECUTION. `_resolved` puts the
    operator's preamble in front of each of these before a shell sees it, and the
    two are different things to compare: the preamble is a property of the
    machine the gate is being run on, and two machines running the same declared
    gate must not read as two different gates.

    A STEP WIDENED ONTO THE PHASE GATE is named `affected/phase-gate: <entry>`,
    and that name is no build key: its declaration is its ENTRY's command, as
    the step was built from it, so a remapped key is a different gate and the
    command is what `grades_left_out` reads.
    """
    return [(e, build.get(_declared_entry(e), _declared_entry(e)))
            for e in entries if isinstance(e, str) and e.strip()]


def plan_declared(manifest, phase_id):
    """`[(name, command)]` - every gate entry the plan declares for the phase
    (`declared_gate` over its `testGate`), then each `meta.buildCommands` key
    the phase's gate does not name: the entries a step derived from the phase's
    shape can descend from, whether or not this run's own gate lists them.

    NOT `_resolved`: the declaration carries no `nodePreamble`, and a derived
    step is spelled without one, so a preamble in front of the entry would
    stop the derived command beginning with it."""
    meta = manifest.get("meta") if isinstance(manifest, dict) else None
    build = (meta or {}).get("buildCommands")
    build = build if isinstance(build, dict) else {}
    phase = _phase_by_id(manifest, phase_id) or {}
    pairs = [(n, c) for n, c in declared_gate(_mio.gate_entries(phase, None)[0],
                                              build) if isinstance(c, str)]
    named = set(n for n, _c in pairs)
    return pairs + [(k, v) for k, v in sorted(build.items())
                    if isinstance(k, str) and isinstance(v, str)
                    and k not in named]


# The name a step widened onto the phase gate carries before its gate entry,
# spelled as that step is named where it is built.
_PHASE_GATE_STEP = "%s%s: " % (_ev.DERIVED_STEP_PREFIX, _ev.DERIVED_PHASE_GATE_ARM)


def _declared_entry(name):
    """The gate entry a step named `name` declares: the entry after the
    phase-gate arm's prefix for a step widened onto the phase gate, else the
    name itself."""
    if name.startswith(_PHASE_GATE_STEP) and name[len(_PHASE_GATE_STEP):].strip():
        return name[len(_PHASE_GATE_STEP):]
    return name


def _resolved(entries, build, preamble=None):
    """`[(name, command)]` - gate entries through `meta.buildCommands`, once.

    A THIN ALIAS, KEPT BECAUSE `gate_of` AND `own_gate_of` STILL CALL IT BY
    NAME. The resolution itself moved to `_evidence_io.resolved_commands` -
    `full_status` needs to ask the identical question of `meta.fullGate`, and
    `doctor.py`, the panel and the release guard all need the same answer
    without importing a hyphen-named entry point, which a second copy here
    could only ever answer for THIS script. `build` and `preamble` arrive
    already split out of the manifest at both call sites, so they are folded
    back into the small manifest shape that function reads - behaviour is
    byte-identical, only the home moved.
    """
    return _ev.resolved_commands(
        {"meta": {"buildCommands": build, "nodePreamble": preamble}}, entries)


def split_not_commands(commands, manifest):
    """`(commands, names)` - the gate with every review-only step taken out,
    and the names taken out, in order. A step is the `(name, command)` pair
    `gate_of` returns.

    JUDGED ON THE ENTRY AND ITS RAW `buildCommands` VALUE, never on the
    resolved command: a `nodePreamble` in front of that hides the prefix, and
    a shell handed the result chokes on the prose. The rule is
    `_manifest_vocab.review_only_entry`, the one `_evidence_io.full_gate`
    reads too, so an entry spelled out in `testGate` itself is caught the same
    as one resolved through `meta.buildCommands`."""
    meta = (manifest.get("meta") if isinstance(manifest, dict) else None) or {}
    build = meta.get("buildCommands") if isinstance(meta, dict) else None
    keep, left = [], []
    for name, command in commands or []:
        if _phases.review_only_entry(name, build):
            left.append(name)
        else:
            keep.append((name, command))
    return keep, left


def gate_of(manifest, phase_id, task_id=None):
    """`(commands, source, error)` -- the gate to run, and WHOSE it is.

    `source` is `"task"` or `"phase"`, and it is returned rather than inferred by
    the caller because the fallback must not be silent: a task that declares no
    gate of its own is measured by the PHASE's, and "this task's gate passed" and
    "the phase's gate passed while pointed at this task's files" are different
    claims for a record to make.

    ABSENT AND EMPTY ARE ONE ANSWER - UNLESS THE EMPTY ONE WAS CHOSEN. A task
    with no `tests` block and a task with `tests.gate: []` both declare no gate
    and fall back to the phase's. `tests.gateBasis: cleared` is different: it
    is what `--gate-clear` writes, and it says nothing here can grade this task,
    so at task scope it resolves EMPTY - `commands/task.md` promises exactly
    that, and borrowing the phase's gate would grade the task anyway. The
    phase's own gate still grades it at sign-off.

    AN UNKNOWN TASK IS AN ERROR, never a quiet fall back to the phase - the
    distinction `owned_files` already draws, and for its reason: "declares no
    gate" and "there is no such task" must not print the same way.
    """
    phases = [p for p in (manifest.get("phases") or [])
              if isinstance(p, dict) and p.get("id") == phase_id]
    if not phases:
        return None, None, "no phase %r in this manifest" % (phase_id,)
    build = ((manifest.get("meta") or {}).get("buildCommands") or {})
    if not isinstance(build, dict):
        build = {}
    # Read beside `buildCommands` because it is the same kind of declaration: what a
    # gate entry becomes before a shell sees it.
    preamble = (manifest.get("meta") or {}).get("nodePreamble")
    task = None
    if task_id is not None:
        tasks = [t for t in (phases[0].get("tasks") or [])
                 if isinstance(t, dict) and t.get("id") == task_id]
        if not tasks:
            return None, None, "no task %r in phase %r" % (task_id, phase_id)
        task = tasks[0]
    # WHICH DECLARATION is `_manifest_io.gate_entries`' answer, shared with
    # `commit-task-work`, which binds a task commit to this gate's verdict and
    # has to agree about whose gate that is.
    entries, source = _mio.gate_entries(phases[0], task)
    return _resolved(entries, build, preamble), source, None


def own_gate_of(manifest, phase_id, task_id):
    """`(commands, source, error)` for `--own` - the SAME shape `gate_of`
    returns, so `main` can hand it to the identical downstream code, but a
    narrower question: not "what measures this task" but "which of the
    entries that measure it are pointed at nothing but ITS OWN `tests.add`
    paths".

    WHICH ENTRIES ARE THE TASK'S OWN is `_manifest_phases.own_gate_entries`'
    answer, not this function's: the executor brief asks the same function
    whether to print `--own` at all, so the brief and this runner cannot
    disagree about whether there is anything to run. Its docstring holds the
    rule - none for a task measured by its phase's gate, and of the task's
    own, only entries that are not a bare build key and name nothing but
    its `tests.add` paths. This function resolves what it keeps.

    NONE LEFT IS AN ERROR, not the ordinary empty-gate state `gate_of`
    reports as itself: `--own` asked a narrower question and got no for an
    answer, which is not the same fact as a task or phase that declares no
    gate at all - a gate-only task hears the identical sentence, because it
    is in the identical state: nothing of its own points at its own tests.
    """
    phases = [p for p in (manifest.get("phases") or [])
              if isinstance(p, dict) and p.get("id") == phase_id]
    if not phases:
        return None, None, "no phase %r in this manifest" % (phase_id,)
    tasks = [t for t in (phases[0].get("tasks") or [])
             if isinstance(t, dict) and t.get("id") == task_id]
    if not tasks:
        return None, None, "no task %r in phase %r" % (task_id, phase_id)
    task = tasks[0]
    build = ((manifest.get("meta") or {}).get("buildCommands") or {})
    if not isinstance(build, dict):
        build = {}
    preamble = (manifest.get("meta") or {}).get("nodePreamble")
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    kept = _phases.own_gate_entries(manifest, phases[0], task)
    if kept:
        return _resolved(kept, build, preamble), "task", None
    basis = tests.get("gateBasis")
    basis = basis if isinstance(basis, str) and basis.strip() else "unset"
    return None, None, (
        "%s declares no gate entry pointed at its own tests.add paths "
        "(tests.gateBasis=%s) - there is nothing of its own to run"
        % (task_id, basis))


# --- what else a task's change can break --------------------------------------
# A task's own gate runs the tests it wrote; a change another task's test
# imports breaks that test with the task's gate green. `_affected_tests` picks
# the suites and gathers what it reads - the recorded listings' answers, the
# tree's suites, the sources - under its own bounds; this reads the changed
# paths and turns its answer into steps - for a task whose gate runs a
# `tests.add` suite of its own in a phase declaring a gate entry, only the
# suites one import from the change (`_affected_tests.keep_near`), run early:
# every selected suite, those included, is left to the phase gate, said, and
# named on the run's record (`_affected_tests.defer_to_signoff`). The
# phase gate's own run reads those records and runs each deferred suite its
# entries do not (`deferred_signoff_steps`).
def _git_text(tree, args):
    """git's stdout in `tree`, or None when it could not answer."""
    try:
        proc = subprocess.run(["git", "-C", tree] + args, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,
                              timeout=_affected.GIT_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.decode("utf-8", "replace") if proc.returncode == 0 else None


def member_records(project, manifest_path, manifest, phase_id, tree):
    """Git-root-relative record paths for a run over a task's own `tree`:
    `_invariants.record_rels` over the project's working index, plus the shards
    the index at `tree`'s HEAD names - the commit its changed paths are diffed
    against. Not a list of this runner's own, so a path is a record here
    exactly when it is one to integrate-task, which carried it in."""
    git_root = _invariants.git_root_for(manifest, project)
    index_rel = _invariants._rel(manifest_path, git_root)
    head_index = (_invariants.json_at(tree, "HEAD", index_rel)
                  if index_rel is not None else None)
    return _invariants.record_rels(
        manifest_path, _phase_by_id(manifest, phase_id), project, git_root,
        head_index=head_index)


def task_changed_paths(tree, declared, own_tree, records=()):
    """`(paths, why)` - what the task changed against the head its tree is at:
    `git diff -M HEAD` (a rename both paths, a deletion its old one) plus the
    untracked files, relative to `tree`. In the SHARED project tree a sibling's
    edits are there too, so only the paths a declared `files` entry covers
    (`_declared_rel`: the entry itself or anything under it) are kept; its own
    worktree holds nothing else of anybody's - but it does hold the phase
    tree's records, which the drive brings in before the gate, so a path that
    `_invariants.is_record_path` puts at or under one of `records` is left out
    there: it is the plan's bytes, not the task's work.

    `records` are git-root-relative (`member_records`) and the listed paths are
    `tree`-relative, so each path is spelled from `tree`'s checkout top through
    `_config.plan_to_git` before it is asked about - the same answer whether
    `tree` is the checkout's root or the project's directory inside it."""
    diff = _git_text(tree, ["diff", "--relative", "--name-status", "-z", "-M",
                            "HEAD"])
    others = _git_text(tree, ["ls-files", "-z", "--others", "--exclude-standard"])
    if diff is None or others is None:
        return None, "git could not list what this tree changed"
    paths = _affected.changed_paths(diff)
    paths += [p for p in others.split("\0") if p and p not in paths]
    if not own_tree:
        owned = _declared_files(declared)
        return [p for p in paths if _declared_rel(p, owned)], None
    return _without_records(tree, paths, records)


def _without_records(tree, paths, records):
    """`(paths, why)` - `paths`, listed relative to `tree`, less every one at or
    under one of the git-root-relative `records`."""
    if not records:
        return paths, None
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(tree)
    if top is None:
        return None, ("git could not say where this tree sits in its checkout, "
                      "so its records could not be told from its changes")
    # `tree` stands in the project's place: the listing is spelled from it.
    return [p for p in paths
            if not _invariants.is_record_path(hc.plan_to_git(p, top, tree),
                                              records)], None


def _affected_facts(tree, meta, changed, seen=None):
    """Every observation `_affected_tests.select` reads, measured in `tree` -
    `_affected_tests.gather_facts`' answer, into `seen` when the caller hands
    one in, so the gate-reach reading after it (`gate_reach`) reads the same
    answers rather than asking again."""
    return _affected.gather_facts(tree, meta, changed, seen=seen)


# THE MODULES WHOSE CODE IS PART OF A KEPT ANSWER'S KEY - the selection's and
# the gate reach's (`kept_key`): the answer is a function of them as much as of
# the tree, so a plugin upgraded between two asks is asked again rather than
# read an answer the old code made.
#
# THE LIST IS THE MODULES THAT DECIDE, NOT EVERY MODULE IMPORTED. Beside the
# selection's own modules (`_gate_blocks.py` among them: the one reading of
# what a module imports) and this file: the one that reads what a runner
# collected (`_runner_collects.py`), the vocabulary the plan's meta and the
# step names are read through (`_manifest_vocab.py`), the step-name grammar and
# the recorder paths the identity leaves out (`_evidence_io.py`), and the hooks'
# `_config.py`, which places git's directories and the checkout's top.
# `SELECTION_HOOK_CODE` is the part that lives under `hooks/`, which
# `_loader.script_path` does not search. A module added to either decides
# nothing until it is named here, and a name that resolves to no file would
# leave the key untaken (`kept_key` returns None), so the keeping would be
# off without a word - `scd2` asks every listed name to be a file.
SELECTION_CODE = ("_affected_tests.py", "_gate_derive.py", "_manifest_phases.py",
                  "_gate_blocks.py", "_runner_collects.py", "_manifest_vocab.py",
                  "_evidence_io.py", "run-test-gate.py")
SELECTION_HOOK_CODE = ("_config.py",)


def selection_code_paths():
    """The absolute path of every module `SELECTION_CODE` and
    `SELECTION_HOOK_CODE` name, the scripts' first, in the listed order."""
    return ([_loader.script_path(name) for name in SELECTION_CODE]
            + [os.path.join(_output.HOOKS_DIR, name)
               for name in SELECTION_HOOK_CODE])


def kept_key(project, manifest_path, tree, manifest, label, parts):
    """The identity an answer about `tree` is kept under (`label`, then
    `parts`), or None when one cannot be taken - and then nothing is kept or
    read.

    THE TREE'S IDENTITY IS THE REUSE IDENTITY'S: `_tree_stamp.content_digest`
    over the tree the commands run in, the project's recorder paths left out
    (`_evidence_io.recorded_paths`), hashed with `identity_of` - so a run the
    recorder itself wrote between two asks is not a move of the tree, and a
    change to any other file is. Beside it, what every kept answer reads that
    the tree does not hold: the plan's meta as the reuse key holds it
    (`meta_part`, which is where `meta.phaseGate` is), and the bytes of the
    modules that make the answer (`SELECTION_CODE`, and the hooks' one in
    `SELECTION_HOOK_CODE`). `parts` is what the one answer reads besides.

    CONTENT, NEVER TIME: no clock and no run id is in it, so a kept answer is
    served exactly when every input it was measured over reads the same, and a
    key that moved is a miss that measures. WHAT IT DOES NOT REACH is
    `_tree_stamp.CONTENT_LIMIT`'s: a listing that answers from the network, the
    clock or a package outside the tree answers the same here as it did when it
    was kept."""
    excluded, _unexcluded = _ev.recorded_paths(project, manifest_path)
    content, _basis = _tree_stamp.content_digest(tree, excluded=excluded)
    code = [_journal_io.file_hash(path) for path in selection_code_paths()]
    if content is None or None in code:
        return None
    return _tree_stamp.identity_of([label, content, meta_part(manifest), code]
                                   + [list(part) for part in parts])


def selection_key(project, manifest_path, tree, manifest, changed, names,
                  own):
    """The identity a task's affected selection is kept under (`kept_key`), or
    None. Beside the tree, the meta and the code, the selection reads the paths
    it is asked about (a task's declared files decide them, so they are in the
    key through here), the names of the task's own gate entries, and `own`,
    the suites they run whole (`_affected_tests.run_whole`), which `select`
    leaves out. `own` is in the key itself because it is read through the
    phase's path-scoped spelling - a sibling task's entry when the plan
    records none - which nothing else here holds: two runs leaving out
    different suites are two selections, and neither is served for the
    other."""
    return kept_key(project, manifest_path, tree, manifest, "selection",
                    [changed, names, own])


def reach_key(project, manifest_path, tree, manifest, entries, runs, asked,
              spelling):
    """The identity a task's gate reach is kept under (`kept_key`), or None.
    Beside the tree, the meta and the code, the reach reads the entries the run
    carries, the suites they run (`runs`), the declared files it asks about
    (`asked`, already told from directories on disk) and the phase's
    path-scoped spelling (`_affected_tests._spelling`, the one thing of the
    phase `path_reach` reads, through `steps_for`) - so a sibling task's entry
    that changes the spelling moves the key, and a status or a note does not."""
    return kept_key(project, manifest_path, tree, manifest, "reach",
                    [entries, runs, asked, list(spelling)])


def kept_answer(tree, key_of, measure):
    """`measure()`'s answer: read from the one kept under `key_of()` when there
    is one, else measured and kept - but only when the identity read after the
    measurement is the one read before it, because an answer measured while the
    tree moved says nothing about either tree. A `key_of()` of None measures
    every time and keeps nothing."""
    key = key_of()
    held = _affected.read_selection(tree, key)
    if held is not None:
        return held
    answer = measure()
    if key is not None and key == key_of():
        _affected.write_selection(tree, key, answer)
    return answer


def kept_selection(project, manifest_path, tree, manifest, changed, names, own,
                   meta, facts_for):
    """`select(changed, ...)`'s answer, kept per tree identity (`kept_answer`
    under `selection_key`); `facts_for()` is the gathering. No `project` or no
    plan to take the identity over measures every time."""
    return kept_answer(
        tree, lambda: (selection_key(project, manifest_path, tree, manifest,
                                     changed, names, own)
                       if project and manifest_path else None),
        lambda: _affected.select(changed, meta, facts_for(), exclude=own))


# The project's never-deferred suites, read where the brief reads them too.
task_gate_always_setting = _config_rules.task_gate_always_setting
task_gate_required_setting = _config_rules.task_gate_required_setting
task_gate_block_share_setting = _config_rules.task_gate_block_share_setting


# --- a changed module's own staged suite, run as the blocks its change reaches ---
# A TASK'S GATE RUNS A STAGED SUITE IT HOLDS FOR ITS CHANGE AS BLOCKS. A sweep
# step naming a staged suite (`_harness.staged_main` over a `STAGES` table) that
# is one of the task's changed files, or the own suite of a changed module
# (`_impact.suite_stems`), runs only the blocks `_gate_blocks.select_blocks`
# names for the change - each block with its stated relation to it - through
# the sweep's `--blocks PATH=LABEL,...`, so the sweep's scratch directories and its block pool still run them. Measured on
# the drive's own suite before this existed: a task touching the drive ran all
# of its blocks on every gate round, the largest share of every task gate's
# time. The phase gate never cuts (`args.task` is None there), and every suite
# a task gate cut is recorded as owed to it the way a deferred suite is
# (`owe_cuts`), so its run runs it whole over the final tree and sign-off
# refuses a run that did not; a plan whose phase gate could not be made to run
# it cuts nothing (`cut_owable`). A suite the reading cannot relate runs whole,
# said; the cut is in the reuse identity
# (`reuse_identity`'s `blocks`), so a cut verdict is never repeated as a whole
# suite's.
def _git_show(tree, rel):
    """HEAD's text of `rel`, relative to `tree`, or None when HEAD holds no
    such file or git could not answer."""
    return _git_text(tree, ["show", "HEAD:./%s" % (rel,)])


def _head_holds(tree, rel):
    """Whether HEAD holds `rel`, relative to `tree`: True, False, or None when
    git could not answer - what tells a file new at HEAD, which the cut reads
    as every name in it changed, from a copy `_git_show` could not read.
    `rev-parse --verify --quiet` exits 1, silent, for an object HEAD does not
    hold, and otherwise fails loud (128) - the two are told apart by code."""
    try:
        proc = subprocess.run(["git", "-C", tree, "rev-parse", "--verify",
                               "--quiet", "HEAD:./%s" % (rel,)],
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,
                              timeout=_affected.GIT_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return {0: True, 1: False}.get(proc.returncode)


def _tree_text(tree, rel):
    """The text of `rel` in `tree`, or None when it reads no file."""
    try:
        with open(os.path.join(tree, *rel.split("/")), encoding="utf-8",
                  errors="replace") as fh:
            return fh.read()
    except (IOError, OSError):
        return None


def sweep_suites(command):
    """The suite paths a step running the selftest sweep over suites alone
    names (`_suite_command.sweep_suites`), or None for any other step: a
    compound command, a sweep with an option, a bare sweep."""
    words = _phases.gate_entry_commands(command)
    if len(words) != 1:
        return None
    args = _suite_cmd._sweep_args(words[0])
    if not args or any(not a.replace("\\", "/").endswith(".py") for a in args):
        return None
    return _suite_cmd.sweep_suites(words[0])


def _owners(suite, modules):
    """The changed modules whose own suite `suite` is."""
    stem = posixpath.splitext(posixpath.basename(suite))[0]
    return [m for m in modules if stem in _impact.suite_stems(m)]


# The words the project's sweep's `--help` carries when it runs a cut
# (`tools/sweep-selftests.py`'s usage line for `--blocks`). A sweep at the tree
# under test that does not print them - an older runner, another project's - is
# never handed `--blocks`: it would refuse the option and grade nothing.
BLOCKS_USAGE = "--blocks PATH=LABEL"
# How long the `--help` question may take; it prints and exits.
BLOCKS_PROBE_SECONDS = 30


def blocks_supported(tree, command, seen):
    """`(True, None)` when the sweep `command` names runs a cut at `tree` - its
    `--help` names `BLOCKS_USAGE` - else `(False, why)`. Asked once per runner
    content: `seen` maps the runner file's digest to the answer, so a run asks
    each runner once however many steps name it."""
    words = (_phases.gate_entry_commands(command) or [[]])[0]
    prefix = _suite_cmd._interpreter_prefix(words) or []
    if len(words) <= len(prefix):
        return False, "the step names no runner to ask about --blocks"
    program = words[len(prefix)]
    path = program if os.path.isabs(program) else os.path.join(
        tree, *program.replace("\\", "/").split("/"))
    try:
        with open(path, "rb") as fh:
            key = hashlib.sha256(fh.read()).hexdigest()
    except (IOError, OSError):
        return False, "the runner %s cannot be read at the tree under test" % (
            program,)
    if key not in seen:
        try:
            done = subprocess.run(list(prefix) + [program, "--help"], cwd=tree,
                                  stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT,
                                  timeout=BLOCKS_PROBE_SECONDS)
        except (OSError, subprocess.SubprocessError) as exc:
            seen[key] = (False, "the runner %s could not be asked whether it "
                                "runs a cut (%s)" % (program,
                                                     exc.__class__.__name__))
        else:
            text = done.stdout.decode("utf-8", "replace")
            seen[key] = ((True, None) if done.returncode == 0
                         and BLOCKS_USAGE in text else (
                False, "the runner %s at the tree under test does not name "
                       "`%s` in its --help, so it cannot run a cut"
                       % (program, BLOCKS_USAGE)))
    return seen[key]


def staged_cuts(tree, commands, changed, share, owed=None):
    """`(commands, cuts, lines)` - the task gate's `commands` with each sweep
    step over a staged suite the change holds cut to that suite's blocks
    (`_gate_blocks.select_blocks`, `--blocks` appended), the cuts as
    `[[suite, [labels]]]` in step order, and the lines saying what each suite
    runs and why. `changed` is the task's changed paths, relative to `tree`;
    `share` is `executor.taskGateBlockShare`. A step naming no such suite comes
    back as it went in, and so does one whose runner at `tree` runs no cut
    (`blocks_supported`), said.

    `owed` is `{suite: [labels]}`, the blocks the run a fix task was opened
    from failed in (`failing_from_blocks`): each runs in that suite's cut
    whatever the change names, so a fix task's gate always runs the red it
    was filed for - a fix need not touch a name the red block reads."""
    # Every changed module but a suite: a test-support module under the
    # tests directory is one, and `_gate_blocks.select_blocks` relates each
    # the suite or its own module imports.
    modules = [p for p in changed or [] if p.endswith(".py")
               and not _impact.is_suite(p)]
    owed = owed or {}
    held = set(changed or []) | set(owed)
    out, cuts, lines, picked = [], [], [], {}
    texts, asked = {}, {}

    def texts_of(path):
        if path not in texts:
            texts[path] = (_git_show(tree, path), _tree_text(tree, path) or "")
        return texts[path]

    def unread(path):
        # A HEAD text of None is a file new at HEAD only when git says HEAD
        # holds no such file; a copy it could not read is never taken for one.
        return texts_of(path)[0] is None and _head_holds(tree, path) is not False
    for name, command in commands or []:
        flags = []
        for suite in sweep_suites(command) or []:
            owners = _owners(suite, modules)
            if suite not in held and not owners:
                continue
            if suite not in picked:
                text = _tree_text(tree, suite)
                rows = None if text is None else _staged_cases_rows(text)
                if rows is None:
                    continue
                able, why = blocks_supported(tree, command, asked)
                gone = [m for m in modules if unread(m)]
                if able and gone:
                    able, why = False, (
                        "HEAD's copy of %s could not be read and git did not "
                        "say HEAD holds no such file, so it cannot be read as "
                        "a new file" % (gone[0],))
                if not able:
                    picked[suite] = {"blocks": None}
                    lines.append("blocks: %s runs whole - %s" % (suite, why))
                    continue
                picked[suite] = _gate_blocks.select_blocks(
                    suite, _git_show(tree, suite), text,
                    [(m,) + texts_of(m) for m in modules], share=share,
                    owners=owners)
                lines.extend(picked[suite]["lines"])
                red = [lab for lab, _fn in rows
                       if lab in (owed.get(suite) or ())]
                if red and picked[suite]["blocks"] is not None:
                    picked[suite]["blocks"] = [
                        lab for lab, _fn in rows
                        if lab in red or lab in picked[suite]["blocks"]]
                    lines.append("blocks: %s also runs %s, red in the run "
                                 "this fix task was opened from"
                                 % (suite, ", ".join(red)))
            blocks = picked[suite]["blocks"]
            if blocks:
                flags += ["--blocks", "%s=%s" % (suite, ",".join(blocks))]
                cuts.append([suite, list(blocks)])
        out.append((name, "%s %s" % (command, " ".join(
            shlex.quote(f) for f in flags))) if flags else (name, command))
    return out, cuts, lines


def cut_owable(manifest, phase_id):
    """None when the phase gate can be made to run whatever a task gate cuts
    away - the phase declares a gate entry and the plan records the subset
    spelling (`_affected_tests.defers_everything`), the guarantee a deferred
    suite rests on - else the sentence saying why it cannot, and then no
    suite is cut."""
    phase = _phase_by_id(manifest, phase_id) or {}
    if _affected.defers_everything(_mio.gate_entries(phase, None)[0], phase,
                                   manifest.get("meta")):
        return None
    return ("the phase declares no gate entry or the plan records no subset "
            "spelling (meta.phaseGate.derived.spelling), so the phase gate "
            "could not be made to run the blocks a cut leaves out")


def owe_cuts(info, cuts):
    """The affected answer `info` with every suite of `cuts` (`staged_cuts`)
    added to what the run defers to the phase gate (`_evidence_io.DEFERRED_KEY`):
    a cut suite's left-out blocks are owed to it exactly as a deferred suite
    is - the phase gate's run runs each its entries do not
    (`deferred_signoff_steps`), and sign-off refuses one no run covered
    (`_affected_tests.deferred_signoff_refusal`)."""
    if not cuts:
        return info
    key = _ev.DEFERRED_KEY
    held = list((info or {}).get(key) or [])
    held += [suite for suite, _labels in cuts if suite not in held]
    return dict(info or {}, **{key: held})


def failing_from_blocks(project, manifest_path, task, tree):
    """`(owed, why)` - `{suite: [labels]}`, the staged blocks a fix task owes
    of the run it was opened from (its `tests.gateBasis` is
    `failing-from-run:<runId>`), and None: the blocks its
    `tests.failingBlocks` names (`_manifest_vocab.FAILING_BLOCKS_KEY`) - the
    red traced to the one task it fixes - else every block red in that run.
    `({}, None)` for a task opened from no run; `(None, why)` when that run
    cannot be read, or a failure of it no block can be named for - a linter,
    a JS run, a step that timed out - and then nothing is cut, since the red
    the task was filed for could be left out."""
    tests = (task or {}).get("tests") or {}
    basis = str(tests.get("gateBasis") or "")
    word, sep, run_id = basis.partition(":")
    if word != "failing-from-run" or not sep:
        return {}, None
    named = tests.get(_vocab.FAILING_BLOCKS_KEY)
    if isinstance(named, dict) and named:
        if not all(isinstance(v, list) and v and all(
                isinstance(x, str) for x in v) for v in named.values()):
            return None, ("tests.%s is not {suite: [label]}, so the blocks "
                          "this fix task owes cannot be read"
                          % (_vocab.FAILING_BLOCKS_KEY,))
        return dict((str(k), list(v)) for k, v in named.items()), None
    try:
        read = _ev.read_rows(project, manifest_path=manifest_path)
    except Exception as exc:                                   # noqa: BLE001
        return None, ("the recorded runs could not be read (%s) to find run %s "
                      "this fix task was opened from" % (exc, run_id))
    row = _ev.row_by_run(read["rows"], run_id)
    if row is None:
        return None, "run %s this fix task was opened from is not recorded" % (
            run_id,)
    blocks, unplaced = _block_culprit.red_blocks(
        row.get("steps"), lambda suite: _tree_text(tree, suite))
    if unplaced:
        return None, "run %s: %s" % (run_id, unplaced[0])
    owed = {}
    for one in blocks:
        owed.setdefault(one["suite"], []).append(one["label"])
    return owed, None


def _staged_cases_rows(text):
    """The `STAGES` rows of a suite's text, or None for a suite that is not
    staged - asked cheaply first, since most suites are not."""
    if "STAGES" not in text or "staged_main" not in text:
        return None
    return _staged_cases.stage_rows(text)


def affected_steps(tree, own_tree, manifest, phase_id, task_id, commands,
                   records=(), seen=None, project=None, manifest_path=None,
                   always=(), required=()):
    """`(steps, published, info)` - the steps that join a task's measured run,
    the manifest-published commands among them, and `{lines, suites, widen}`
    saying why. For a task whose gate runs a suite it declares under
    `tests.add` (`_affected_tests.defers_arms`) in a phase declaring a gate
    entry, only the suites one import from the change join
    (`_affected_tests.keep_near`) - and every selected suite, the near ones
    too, is said as left to the phase gate and named on the run's record
    (`_affected_tests.defer_to_signoff`), and the phase
    gate's run runs it (`deferred_signoff_steps`) - nor does a widening while
    the plan records the subset spelling. Nothing joins a gate
    that already carries the phase's wide one, no step joins whose suites a declared entry already runs unscoped, and a
    test-support change that entry covers does not widen to the phase gate
    (`_affected_tests.steps_for`). `records` is `member_records`' answer,
    git-root-relative, left out of what a task's own tree changed; `seen` is
    the gathering's shared answers (`_affected_facts`). `project` and
    `manifest_path`, handed together, let the selection be kept per tree
    identity (`kept_selection`): a second ask over the same identity reads it
    and gathers nothing, and then `seen` stays as it was handed in. `always`
    is `executor.taskGateAlways`' paths: a selected suite it names runs here
    even when the deferral would leave it to the phase gate
    (`_affected_tests.task_gate_split`),
    and every suite it names on a deferred widening; `required` is
    `executor.taskGateRequired`'s paths, each run here whatever the selection
    picked (`_affected_tests.keep_named`), and so is every suite the task's
    diff changed that an arm selected and its own entries do not run - a
    suite it declared to answer a reading among them, which its derived gate
    does not name. A reader nothing here runs and no arm deferred is owed to
    the phase gate on the run's record, or joins this run when the run
    defers nothing (`_affected_tests.answer_readers`). A
    widening that is not deferred runs the phase's gate in place of the
    selection."""
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    build = meta.get("buildCommands")
    build = build if isinstance(build, dict) else {}
    phase = _phase_by_id(manifest, phase_id) or {}
    task = ([t for t in (phase.get("tasks") or [])
             if isinstance(t, dict) and t.get("id") == task_id] or [{}])[0]
    phase_entries = _mio.gate_entries(phase, None)[0]
    names = [name for name, _command in commands]
    if _affected.already_wide(names, phase_entries):
        # NOT PRINTED: nothing joins and nothing changed, so a line on every
        # run of a wide task gate would be noise; `--json` still carries it.
        return [], [], {"lines": [], "suites": [], "widen": None,
                        "basis": "this task's gate already runs the phase's "
                                 "wide gate - nothing to add"}
    changed, why = task_changed_paths(tree, task.get("files"), own_tree,
                                      records=records)
    if changed is None:
        info = {"suites": [], "lines": [],
                "widen": "%s%s" % (why, _affected.WIDENS)}
    else:
        own = sorted(_affected.run_whole(_affected.gate_named_paths(names),
                                         phase, meta, tree, names))
        if changed:
            info = kept_selection(
                project, manifest_path, tree, manifest, changed, names, own,
                meta, lambda: _affected_facts(tree, meta, changed, seen))
        else:
            info = _affected.select(changed, meta, {}, exclude=own)
    defers = _affected.defers_arms(task,
                                   [command for _name, command in commands])
    phase_steps = _ev.phase_gate_steps(manifest, phase) if defers else []
    far = None
    if defers and info["widen"] is None \
            and _affected.defers_everything(phase_steps, phase, meta):
        # The suites one import from the change run here AND stay owed to
        # the phase gate beside `far` (`defer_to_signoff`).
        info, far = _affected.task_gate_split(info, always)
    steps, info = _affected.steps_for(info, phase, meta, tree, names)
    if defers:
        steps, info = _affected.defer_to_signoff(
            steps, info, phase_steps, phase, meta, far=far)
    if info["widen"] is None:
        # An edited path an arm selected, the selection's own word that a
        # runner collects it: a test-support file it did not select is a
        # widening, never a suite handed to the runner.
        picked = set(info.get(_ev.DEFERRED_KEY) or []) | set(
            x.get("path") for x in info.get("suites") or []
            if isinstance(x, dict))
        edited = [p for p in _affected.changed_suites(changed or [])
                  if p in picked]
        steps, info = _affected.keep_named(steps, info, always, required,
                                           phase, meta, tree, names,
                                           edited=edited)
        steps, info = _affected.answer_readers(
            steps, info, _phases.reader_suites(task), phase, meta, tree, names,
            defer=bool(defers) and _affected.defers_everything(
                phase_steps, phase, meta))
        return steps, [], info
    wide, _left = split_not_commands(
        _resolved([e for e in phase_entries if e not in names], build,
                  meta.get("nodePreamble")), manifest)
    steps = [(_PHASE_GATE_STEP + name, command)
             for name, command in wide]
    return steps, [command for _name, command in wide], info


def deferred_signoff_steps(manifest, phase_id, also, commands, tree):
    """`(steps, lines, why)` - what a phase-scope run of `commands` adds so it
    runs every suite the records of its phase's tasks, and of each `also`
    member's, deferred to the phase gate (`_affected_tests.deferred_owed`,
    `_affected_tests.signoff_steps`). The guarantee a task gate's deferral
    rests on is kept here, over the gate as it stands at the run, not as the
    task saw it. A gate of no entry runs nothing, so nothing is added and the
    line says what sign-off will name; `why` is the sentence when the suites
    cannot be spelled into a command."""
    phases = [p for p in (_phase_by_id(manifest, pid)
                          for pid in [phase_id] + list(also or [])) if p]
    owed = _affected.deferred_owed(phases)
    if not owed["suites"] and not owed["widen"]:
        return [], [], None
    if not commands:
        return [], ["deferred: the phase's tasks deferred %d suite(s)%s to a "
                    "phase gate that declares no entry, so no run here runs "
                    "them - a sign-off names each or is refused"
                    % (len(owed["suites"]), " and a widening"
                       if owed["widen"] else "")], None
    return _affected.signoff_steps(owed, commands, phases[0],
                                   manifest.get("meta"), tree)


# --- which declared files the run's suites reach ------------------------------
# A PASSED GATE RUN IS EVIDENCE ONLY FOR THE FILES ITS SUITES READ. A gate whose
# suites never open a document the task edits, or never import a tool it edits,
# stays green whatever that file now says, and the task closes on a measurement
# of nothing about it. So a task's measured run says which of the task's
# declared files no suite of THAT RUN reaches - its own gate, and the affected
# steps that joined it - printed beside the verdict and kept on the row it
# records, where a reader of the evidence finds it.
#
# READ HERE AND NOWHERE ELSE. The manifest verbs used to read it, and a verb
# that writes the plan then ran the project's listings: under the index lock,
# or after it with no teardown on a stop signal, or once per task of a batch.
# This run already gathers those facts for its affected steps, under the stop
# signals it arms, so the reading costs it only the listings a declared file
# needs asked alone (`_affected_tests.reach_answers`). It is read for a task
# with a gate of its own, never under `--own`, and only on a measured run - a
# repeated verdict observes nothing, so it carries the reading of the run it
# copies and names that run (`repeated_reach_lines`); the reuse identity holds
# the tree, the gate and the declared files that reading was made over. It is
# advisory, so it fails open: an exception in it is one line and leaves the
# verdict alone.
GATE_REACH_LEAD = "gate reach: "
# The line saying the reach was not read at all, and why: its own lead, so a
# reader counting gaps never counts the advisory's own failure as one.
GATE_REACH_NOT_ASKED_LEAD = "gate reach not asked: "
# The line counting the gaps past the ones printed: its own lead for the same
# reason, so a reader counting gap lines counts only gaps.
GATE_REACH_CUT_LEAD = "gate reach cut: "


def _declared_paths(task_files):
    """The task's `files`, line suffix dropped, each once, in order."""
    out = []
    for entry in _declared_files(task_files):
        path = _vocab._strip_line_suffix(entry).strip()
        if path and path not in out:
            out.append(path)
    return out


def _names_one_file(tree, path):
    """Whether a `files` entry names one file the derivation can be asked
    about: not a directory, by its trailing `/` or on disk. A `files` entry is
    never a pattern - `_task_outputs.entry_is_pattern` is the one reading - so
    `app/[slug]/page.tsx` is asked as the literal path it spells."""
    return not (_touts.entry_is_pattern("files", path)
                or path.endswith("/")
                or os.path.isdir(os.path.join(tree, *path.split("/"))))


# A STEP THAT TAKES NO PATH CAN STILL RUN EVERY SUITE. `gate_named_paths` reads the
# paths an entry names, so a sweep called bare names none, and a reach built on
# that alone reported a suite unrun while the same run's sweep ran it. A plan
# recording no path-scoped spelling has no `settled` answer to fall back on
# (`_affected_tests.path_reach`), which is where that report came from.
def _no_listing(_runner, _project):
    """A runner listing that lists nothing, so `_runner_collects.collects`
    answers from the runner's configuration read as text and starts nothing."""
    return None


def _bare_runner(command):
    """The `_runner_collects` name of the runner `command` calls with no path
    and no option that may select cases - `sweep` for the project's own sweep,
    `pytest` for `-m pytest` - or "" for a bare runner that table does not
    name; None when `command` is not one simple command calling a suite runner
    bare (`_suite_command._suite_runner`, `_selects_cases`)."""
    words = _phases.gate_entry_commands(command)
    read = _suite_cmd._suite_runner(words[0]) if len(words) == 1 else None
    if (read is None or read[2]
            or _suite_cmd._selects_cases(words[0], read[1])):
        return None
    if _suite_cmd._runs_sweep(words[0]):
        return _collects.SWEEP
    return "pytest" if read[0] == ("module", "pytest") else ""


def whole_tree_suites(tree, manifest, commands, suites):
    """The suites of `suites`, in order, once each, that a step of `commands`
    runs by running the whole tree.

    A step is such a run when it calls a suite runner with no path and no
    option that may select cases (`_bare_runner`). It runs a suite when that
    runner's own collection rule, read from `tree` as text, collects it
    (`_runner_collects.collects`): the sweep's `SWEEP_DIRS`, pytest's
    configuration. That reading is where the suites live, so a suite outside
    every sweep root stays unrun however the derivation named it. Only when the
    reading cannot tell, or the runner is one it does not name, does the plan's
    own spelling of that runner with suites of the suite's kind decide
    (`_suite_command._runs_whole_tree`, the premise `left_to_run` states for an
    unscoped call)."""
    bare = [(command, _bare_runner(command)) for command in commands or []]
    bare = [(command, runner) for command, runner in bare if runner is not None]
    if not bare:
        return []
    known = _suite_cmd.suite_taking_runners(manifest)
    out = []
    for suite in suites or []:
        if suite not in out and any(_bare_runs(tree, known, c, r, suite)
                                    for c, r in bare):
            out.append(suite)
    return out


def _bare_runs(tree, known, command, runner, suite):
    """Whether the bare step `command`, calling `runner`, runs `suite` - see
    `whole_tree_suites` for the order the two readings are asked in."""
    if runner:
        answer = _collects.collects(suite, runner, tree,
                                    lister=_no_listing)["answer"]
        if answer != _collects.COULD_NOT_TELL:
            return answer == _collects.COLLECTED
    return _suite_cmd._runs_whole_tree(command, known, suite)


def gate_reach(tree, manifest, phase_id, task_id, commands, extra, info, seen,
               project=None, manifest_path=None):
    """`{gaps}` - `[{path, why, suites}]` for each declared file no suite of the
    steps this run carries reaches; None when the task declares no file. A
    directory is handed over unanswered and named as not asked. The step names
    are not repeated here: the run's own steps carry them.

    What the run reaches is its declared entries, the suites the affected
    steps added (`info`, `affected_steps`' answer, beside `extra`, its steps),
    and - when the selection widened to the phase gate - the phase gate's own
    entries. Each declared file is asked alone (`_affected_tests.reach_answers`)
    over `seen`, the answers the run's affected gathering already holds; the
    comparison is `_manifest_phases.gate_reach_gaps`. A suite a step of the
    run reaches by running the whole tree (`whole_tree_suites`) is run, though
    no entry names its path.

    `project` and `manifest_path`, handed together, keep the answers per tree
    identity as the selection is (`kept_answer` under `reach_key`): a task's
    read-back measuring an entry that names the plan reads the reach its
    launch read over the same content, and gathers nothing."""
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    phase = _phase_by_id(manifest, phase_id) or {}
    task = ([t for t in (phase.get("tasks") or [])
             if isinstance(t, dict) and t.get("id") == task_id] or [{}])[0]
    files = _declared_paths(task.get("files"))
    if not files:
        return None
    info = info if isinstance(info, dict) else {}
    names = [name for name, _command in commands]
    entries = list(names)
    joined = []
    if extra and info.get("widen") is not None:
        entries += [e for e in _mio.gate_entries(phase, None)[0]
                    if e not in entries]
    elif extra:
        joined = [s.get("path") for s in info.get("suites") or []
                  if isinstance(s, dict) and s.get("path")]
    runs = _affected.gate_named_paths(entries)
    runs += [p for p in joined if p not in runs]
    asked = [p for p in files if p not in runs and _names_one_file(tree, p)]
    keyed = bool(asked and project and manifest_path)
    answers = kept_answer(
        tree, lambda: (reach_key(project, manifest_path, tree, manifest,
                                 entries, runs, asked,
                                 _affected._spelling(phase, meta))
                       if keyed else None),
        lambda: _affected.reach_answers(tree, meta, phase, entries, runs,
                                        asked, seen))
    build = meta.get("buildCommands")
    build = build if isinstance(build, dict) else {}
    # The run's own steps carry their commands; a phase-gate entry the
    # widening added above is a name, read through `buildCommands`.
    steps = [c for _n, c in list(commands) + list(extra or [])]
    steps += [build.get(e, e) for e in entries[len(names):]
              if isinstance(build.get(e, e), str)]
    open_suites = [s for a in (answers or {}).values()
                   if isinstance(a, dict) and not a.get("settled")
                   for s in a.get("suites") or []
                   if isinstance(s, str) and s not in runs]
    runs = runs + whole_tree_suites(tree, manifest, steps, open_suites)
    return {"gaps": _phases.gate_reach_gaps(files, runs, answers)}


def reach_or_why(*args):
    """`(reach, why)` - `gate_reach(*args)`'s answer and None, or None and why
    it could not be read. FAIL-OPEN: the reading is advisory and runs listing
    commands a project supplies, so an exception in it is said in one line and
    never turns the run that asked into an error. An interrupt is not an
    exception here and still stops the run."""
    try:
        return gate_reach(*args), None
    except Exception as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)


def stopped_before_run(exc, say):
    """`E_FAIL`, after one line naming the stop that ended a task's run in the
    armed windows before its first step - the affected gathering and the reach
    reading. `run_gate` turns a stop during the steps into a `cancelled` result
    and a row; here no step has run, so there is nothing to record, and the line
    says so rather than ending in a traceback. The exit is a stopped run's."""
    say("[run-test-gate] GATE CANCELLED: %s stopped this run before its first "
        "step - nothing was run and nothing was recorded"
        % (str(exc) or UNNAMED_SIGNAL,))
    return E_FAIL


def reach_lines(project, reach, why, origin=None):
    """The lines a task's run prints about its reach, beside the verdict: one
    per gap, or the one line saying it was not asked and why.

    BOUNDED AS THE ROW IS (`_evidence_io.gate_reach_record`): at most
    `MAX_PATHS` gap lines and one counting the rest, each path and reason
    through `redacted_text` - a widening's `cause` on its own, after the fixed
    clause - and a gap's suites named until `SAMPLE_BUDGET` is spent, with how
    many were not - counted over the whole selection, which this reads rather
    than the row's capped list.

    `origin` is the run a repeated verdict copies: its reading is that run's,
    so every line names it, and the gaps are what its row kept."""
    read_by = ("" if origin is None else
               " - read by run %s, whose verdict this repeats" % (origin,))
    if why is not None:
        return ["%s%s%s" % (GATE_REACH_NOT_ASKED_LEAD,
                            _ev.redacted_text(project, str(why)), read_by)]
    gaps = [g for g in (reach or {}).get("gaps") or [] if isinstance(g, dict)]
    lines = []
    for gap in gaps[:_ev.MAX_PATHS]:
        suites = [str(s) for s in gap.get("suites") or []]
        named = (": %s" % (_output.some_of(suites, SAMPLE_BUDGET),)
                 if suites else "")
        reason = _ev.redacted_text(project, str(gap.get("why") or ""))
        if gap.get("cause") is not None:
            reason = "%s: %s" % (reason,
                                 _ev.redacted_text(project, str(gap["cause"])))
        lines.append("%s%s -- %s%s; a passed run of this gate is no evidence "
                     "for it%s" % (GATE_REACH_LEAD,
                                   _ev.redacted_text(project,
                                                     str(gap.get("path") or "")),
                                   reason, named, read_by))
    dropped = (max(0, len(gaps) - _ev.MAX_PATHS)
               + _ev._dropped((reach or {}).get("gapsDropped")))
    if dropped:
        lines.append("%s%d more declared files no suite of this run reaches "
                     "are not printed; `--json` and the row keep the first %d"
                     % (GATE_REACH_CUT_LEAD, dropped, _ev.MAX_PATHS))
    return lines


def repeated_reach_lines(project, res):
    """The reach lines of a repeated verdict: the reading of the run it copies,
    naming that run (`reach_lines`), or - when that row holds no reading -
    one line saying the reach was not read on this run nor recorded by that
    one, rather than silence a reader would take for every file reached."""
    origin = (res.get("reusedFrom") or {}).get("runId")
    reach = res.get(_ev.GATE_REACH_KEY)
    why = res.get(_ev.GATE_REACH_NOT_ASKED_KEY)
    if reach is None and why is None:
        return ["%snothing ran here, and run %s, whose verdict this repeats, "
                "recorded no reach reading - re-run with --no-reuse to read it"
                % (GATE_REACH_NOT_ASKED_LEAD, origin)]
    return reach_lines(project, reach, why, origin=origin)

def affected_lines(info):
    """The lines a task-scope run prints about what joined its gate."""
    out = list(info.get("lines") or [])
    out.extend("affected: %s joins - %s" % (s["path"], s["basis"])
               for s in info.get("suites") or [])
    if info.get("widen") and info["widen"] not in out:
        out.append(info["widen"])
    return out


# --- a verdict already measured on these bytes --------------------------------
# WHAT MAKES TWO GATE RUNS THE SAME RUN. The things below, and the identity is
# the digest of all of them together:
#
#   * THE TREE'S CONTENT, through `_tree_stamp.content_digest`. Not
#     `testedState`: that block's dirty digest records WHICH paths were dirty and
#     never their contents, so keying on it would repeat a verdict across a real
#     edit to any file the work does not declare - a stale answer standing in for
#     a real one, which is the failure this runner has already been repaired for
#     from the other end.
#   * THE GATE THE MANIFEST DECLARES - `declared_gate`, the entries and what each
#     one names. NOT the executed string, which is what the row stores verbatim:
#     that string carries `meta.nodePreamble` in front of it, which is the shell
#     prelude the machine needs, and two operators whose preludes differ would
#     never match though they declared one gate between them. What an entry
#     RESOLVES to is in the comparison because an entry alone is a label: remap
#     `lint` and the label holds still while the gate becomes a different one.
#   * THE FILES THE WORK DECLARES, because they are not a label either. The
#     ownership split, the coverage answer and the excused red are all read
#     against that list, so two runs over one tree with different declared files
#     reach different verdicts and are not one run.
#   * THE PLAN'S META AS IT STANDS AT THE ASK (`meta_part`), because a step can
#     read the plan without naming it: a suite reading the live plan's meta, run
#     by a sweep that names no plan, is graded by bytes the tree half leaves out.
#     So an edit to any meta block measures every step. The keys a recorded run
#     writes into meta itself (`RECORDER_META`) are not an edit, or the run
#     after the first one recorded on a plan could never repeat.
#
# WHAT THE IDENTITY DOES NOT ESTABLISH IS PRINTED BESIDE IT, in `REUSE_LIMIT`.
REUSE_LIMIT = ("the tree's content, the gate the manifest declares and the "
               "plan's meta - not that the machine is the one that measured. A "
               "file git ignores, an installed package, an environment "
               "variable, the clock, the network and a check that answers "
               "differently twice are all outside it, and so are this plugin's "
               "own records: the manifest's phases and tasks, its shards, the "
               "trail and the filed returns are left out because this "
               "plugin's own writers rewrite them")

# THE META KEYS A RECORDED RUN WRITES ITSELF, held beside their writers
# (`_evidence_io.RECORDER_META_KEYS`): the evidence boundary, stamped once by the
# first recorded run on a plan, and a full run's record and measured run. Every
# other meta key is written by a verb: most are started by an operator, and
# `couple` (which writes `meta.coupling`) is also started by a red full run
# (`full-gate.py` runs it, and `bug-add`, as subprocesses). Each of those writes
# moves the key, so the run after one is measured though it could have been
# repeated - the safe direction.
RECORDER_META = _ev.RECORDER_META_KEYS

# WHICH VERDICTS SURVIVE BEING REPEATED, and it is a short list on purpose.
# `passed` and `failed` are statements about the work under test that the same
# bytes through the same commands have to reproduce. The other four are not:
#
#   * `could-not-run`, `timed-out` and `cancelled` are facts about the machine or
#     the operator - a missing interpreter, a load spike, a Ctrl-C. Repeating one
#     would cache an infrastructure failure the operator has probably just fixed,
#     and the fix is not in the tree.
#   * `gate-mutated` and `no-checks` are true of the tree, and repeating them
#     would still be a lie about THIS run: the first says the gate rewrote files
#     it was grading and nothing was rewritten here, the second says every step
#     reported zero checks and no step reported anything here.
#
# SPELLED AS TWO SETS RATHER THAN ONE AND A SUBTRACTION, so a word added to the
# runner's vocabulary lands in neither and is caught by the case that asks for
# the union, instead of falling into whichever half the arithmetic hands it.
REUSABLE_STATUS = frozenset(("passed", "failed"))
NOT_REUSABLE_STATUS = frozenset((GATE_MUTATED, "no-checks", TIMED_OUT,
                                 CANNOT_RUN, CANCELLED))


def subject_ids(phase_id, task_id, source):
    """The identity keys a run is filed under, spelled once.

    The lookup and the write have to agree about what "the same work" is: an
    answer computed twice is two answers, and the failure would be a verdict
    repeated from a run about somebody else's task.
    """
    ids = {"phaseId": phase_id}
    if source == "task" or task_id:
        ids["taskId"] = task_id
    return ids


# --- whether a gate entry names a path the identity leaves out -------------------
# The reading itself lives in `_evidence_io`, because the full run's content
# identity route asks the same question of a declared full gate there, and an
# entry point may not be imported by that module. These names are the same
# objects, kept so this module's callers and suites reach them as before.
UNREADABLE = _ev.UNREADABLE
plugin_script_names = _ev.plugin_script_names
grades_left_out = _ev.grades_left_out


def left_out_line(name, what):
    """The line saying why an entry naming a left-out path is measured, not
    repeated: the entry, and the path it names or the reason it was read as
    naming one. The gate's other entries may still be repeated
    (`part_reused_result`)."""
    if what.startswith(UNREADABLE):
        return ("[run-test-gate] %s cannot be read for the paths it names - %s - "
                "so it is treated as naming a path this identity leaves out, and "
                "this entry is MEASURED and not repeated. A guess the other way "
                "would repeat a verdict nobody measured" % (name, what))
    return ("[run-test-gate] %s names %s, which this identity leaves out, so "
            "this entry is MEASURED and not repeated. Whether the command reads "
            "that path is not established here; naming it is enough, because "
            "the other way round is a verdict that no longer describes the "
            "thing it graded" % (name, what))


def _grading_steps(commands, build):
    """`[(name, command)]` to read for left-out paths: each step under its
    declared command (`declared_gate`) AND under the command that runs - the
    preamble in front, a derived step's suites - so a path either one names
    grades the step. A step is named once in the answer."""
    steps = []
    for name, running in commands or []:
        steps.extend((name, text) for _n, text in declared_gate([name], build))
        steps.append((name, running))
    return steps


def meta_part(manifest):
    """`_evidence_io.meta_part`: the plan's meta as the reuse key holds it, spelled
    once in the module a reader of a recorded run shares with this writer."""
    return _ev.meta_part(manifest)


def plan_spellings(project, manifest_path):
    """Every project-relative name the plan is reached by, the one it was
    handed first: a plan that is a symlink is excluded under its target alone
    (`_evidence_io.recorded_paths` resolves it), and an entry naming the
    configured link reads the same bytes. The link's own directory is resolved
    so a project reached through a symlink spells it once. A name outside the
    project is not one."""
    if not manifest_path:
        return []
    root = os.path.realpath(project)
    handed = os.path.abspath(manifest_path)
    spelled = os.path.join(os.path.realpath(os.path.dirname(handed)),
                           os.path.basename(handed))
    names = []
    for path in (spelled, os.path.realpath(handed)):
        try:
            rel = _output.posix_rel(path, root)
        except ValueError:
            # Another drive than the project's, on Windows: not a name in it.
            continue
        if rel == "." or rel == ".." or rel.startswith("../") or rel in names:
            continue
        names.append(rel)
    return names


def _first_per_step(grading):
    """`grading` with each step named once, at its first path."""
    seen = set()
    kept = []
    for name, what in grading:
        if name not in seen:
            seen.add(name)
            kept.append((name, what))
    return kept


def reuse_identity(project, manifest_path, manifest, commands, owns, group=None,
                   tree=None, blocks=None):
    """`{key, content, wide, basis, limit, grading, unexcluded}` - what this run
    would have to match to be a repeat, and the entries that are measured
    whatever matches. `content` is the tree's content key the identity was
    built over (`_verdict_binding.code_key`), and `wide` the identity with the
    declared files left out, with the files it left out.

    `key` is None when the tree's content could not be established; the basis
    then says why, and a None never matches a None - `reuse_candidate` refuses an
    empty key outright, for `field_state`'s reason one module over.

    `grading` is non-empty when an entry names a path the identity leaves out:
    those entries are measured on every run, and the rest may still be
    repeated (`part_reused_result`). The key is computed and recorded either
    way, because the row has to carry what this run was taken on - a run that
    recorded no identity leaves the next one nothing to match.

    `unexcluded` is `recorded_paths`' own report of a write it could not turn
    into a project-relative exclusion. It travels on the identity for the same
    reason `grading` does: the caller printing this dict is the one place an
    operator meets the run, and a narrowing that silently failed to apply is not
    this function's to swallow.

    `group` is a group run's other members (`--also`), and it is part of the key
    when there are any: a group run and a solo run over the same files are two
    claims - the group's row says it owned each member - so neither may repeat
    the other. A solo run's key is exactly what it was before.

    `tree` is `--tree`'s directory: the exclusions are still the PROJECT's
    (they name the project's recorder paths, project-relative), and the content
    read is the tree's, because the tree is what the commands run over.

    `blocks` is the cut a task gate ran its staged suites under
    (`staged_cuts`), `[[suite, [labels]]]`: part of the key when there is one,
    so a verdict over some blocks of a suite is never repeated for a run of
    the whole suite, or of other blocks. A run with no cut keys as before.
    """
    code = _vb.code_key(project, manifest_path, tree=tree)
    excluded, unexcluded = code["excluded"], code["unexcluded"]
    content, cbasis = code["key"], code["basis"]
    build = ((manifest.get("meta") or {}).get("buildCommands") or {})
    if not isinstance(build, dict):
        build = {}
    gate = [[name, command] for name, command
            in declared_gate([n for n, _c in (commands or [])], build)]
    scope = _tree_stamp.declared_scope(owns)
    plans = plan_spellings(project, manifest_path)
    grading = _first_per_step(grades_left_out(
        _grading_steps(commands, build),
        excluded + [p for p in plans if p not in excluded],
        directories=[p for p in excluded
                     if os.path.isdir(os.path.join(project, p))],
        plan=plans))
    if content is None:
        return {"key": None, "basis": cbasis, "limit": REUSE_LIMIT,
                "grading": grading, "unexcluded": unexcluded}
    parts = _ev.reuse_parts(content, gate, scope, meta_part(manifest),
                            group=group, blocks=blocks)
    wide = _ev.reuse_key(_ev.reuse_parts(content, gate, _ev.ANY_SCOPE,
                                         meta_part(manifest), group=group,
                                         blocks=blocks))
    return {"key": _ev.reuse_key(parts),
            "content": content,
            "wide": ({"key": wide, "files": scope} if wide else None),
            "basis": "%s; over that, the %d gate command(s) this manifest "
                     "declares, the plan's meta and the %d file(s) the work "
                     "under test declares"
                     % (cbasis, len(gate), len(scope)),
            "limit": REUSE_LIMIT,
            "grading": grading,
            "unexcluded": unexcluded}


def record_failed(res):
    """True when `--record` was asked for and what it stores was not stored:
    a task or phase run's record in the plan (`_evidence_io.RECORD_KEY`, the
    run's only copy), or a full run's record in the plan
    (`_evidence_io.FULL_RECORD_KEY`, its only copy) or its holding by a phase.

    Read off `res["recorded"]`, which only `_record_run` and `_record_full_run`
    write: a run that never asked to record has no such key and is not failed.
    A full run whose record was written has `record` saying whether every
    phase's plan file it was offered to took it (`_hold_full_run`).
    """
    recorded = res.get("recorded")
    return isinstance(recorded, dict) and (recorded.get("recorded") is False
                                           or recorded.get("record") is False)


def unrecorded_line(res):
    """The verdict line a run prints in place of its banner's exit when what
    `--record` asked for was not stored. The verdict is still the measurement;
    the line says the record behind it is missing and which exit that earns -
    on a red run as on a green one, since no caller may read 0 or 1 off a run
    the plan holds no record of.

    ONE SENTENCE PER THING THAT CAN BE MISSING. A run whose record could not
    even be built (its answer has `recorded` False and no `record` key) is
    said apart from a full run whose record stands while a phase it was
    offered to holds none of it (`path` names the record's file). Otherwise
    the missing thing is the record, and then no file holds the run at all -
    said with the plan's own refusal when that is not a busy lock, since the
    repair is then the cause's, not a wait."""
    recorded = res.get("recorded") if isinstance(res.get("recorded"), dict) else {}
    if recorded.get("recorded") is False and "record" not in recorded:
        return ("GATE NOT RECORDED: the gate itself %s, but --record could "
                "not build the run's record (see the `evidence: NOT recorded` "
                "line), so nothing can later show this run happened. Exit %d, "
                "not %d - fix that and re-run."
                % ("failed" if _ev.row_is_red(res) else "passed", E_UNRECORDED,
                   E_FAIL if _ev.row_is_red(res) else E_OK))
    if recorded.get("path"):
        return ("GATE NOT RECORDED: the gate itself %s and the plan's full-run "
                "record is in %s, but a phase it was offered to holds no record "
                "of the run (see the `plan:` lines). Exit %d, not %d - re-run "
                "this gate with --record once the plan's index lock is free."
                % ("failed" if _ev.row_is_red(res) else "passed",
                   recorded["path"], E_UNRECORDED,
                   E_FAIL if _ev.row_is_red(res) else E_OK))
    # THE REPAIR IS THE CAUSE'S: a lock held past the wait clears by itself, so
    # waiting is the repair; any other refusal - a plan with no meta object, a
    # file that cannot be written - is fixed first, or the same run is refused
    # the same way again.
    why = recorded.get("reason")
    if why and not _ev.index_lock_busy(why):
        return ("GATE NOT RECORDED: the gate itself %s, but the plan holds no "
                "record of the run and no other file does - the plan refused "
                "it: %s. Exit %d, not %d - fix that, then re-run this gate "
                "with --record."
                % ("failed" if _ev.row_is_red(res) else "passed", why,
                   E_UNRECORDED, E_FAIL if _ev.row_is_red(res) else E_OK))
    return ("GATE NOT RECORDED: the gate itself %s, but the plan holds no "
            "record of the run and no other file does (see the `evidence: NOT "
            "recorded` line). Exit %d, not %d - re-run this gate with --record "
            "once the plan's index lock is free and its plan file can be "
            "written."
            % ("failed" if _ev.row_is_red(res) else "passed", E_UNRECORDED,
               E_FAIL if _ev.row_is_red(res) else E_OK))


def verdict_banners(res):
    """The banner names (`_evidence_io.ROW_BANNERS`) that `_render_verdict`
    prints for this measured run, for its row to keep.

    ASKED OF THE SAME TWO FACTS THE RENDERER READS, `attributed_mutations`'
    reported half and `overlap == []`, so a banner added there and forgotten
    here is a case, not a silence. None-valued observations print neither.
    """
    _owned, foreign = attributed_mutations(
        res.get("treeMutated"), res.get("treeMutatedOwned"),
        res.get("treeMutatedForeign"))
    found = []
    if res.get("overlap") is not None and not res["overlap"]:
        found.append(_ev.BANNER_NO_OVERLAP)
    if foreign:
        found.append(_ev.BANNER_TREE_CHANGED)
    return found


def reused_result(identity, row, elapsed_ms, newer=None):
    """`run_gate`'s shape for a verdict that was NOT taken here.

    THE SHAPE IS KEPT AND THE CLAIMS ARE NOT. Every observation a run makes is
    None on this dict with the sentence that says why, because nothing was
    observed: no command ran, so no tree bracket was taken, no runner named a
    path and no check was counted. An empty list in any of those places would be
    a measurement, and this run made none.

    `status` AND `failed` ARE COPIED, which is the one claim that crosses. They
    are the verdict being repeated - that is the whole point - and `reusedFrom`
    names the row they came from on the same dict, so a reader who doubts the
    copy has the original.
    """
    return {
        _ev.VERDICT_SOURCE: _ev.REUSED,
        "status": row.get("status"),
        "failed": list(row.get("failed") or []),
        "steps": [],
        "reusedFrom": {"runId": row.get("runId"), "ts": row.get("ts"),
                       "status": row.get("status")},
        # THE NEWER ROW FOR THIS IDENTITY, when there is one: a repeat that
        # names the row it copies owes the reader the row that sorts after it.
        "newerRow": (None if newer is None else
                     {"runId": newer.get("runId"), "ts": newer.get("ts"),
                      "status": newer.get("status"),
                      "repeat": newer.get(_ev.VERDICT_SOURCE) == _ev.REUSED}),
        _ev.REUSE_KEY: identity.get("key"),
        "reuseBasis": identity.get("basis"),
        "durationMs": elapsed_ms,
        "treeMutated": None,
        "treeBasis": "no command ran, so the tree was not bracketed",
        "treeMutatedOwned": None, "treeMutatedForeign": None,
        "ranTotal": None,
        "countsBasis": "no command ran, so nothing here counted a check",
        "sharedCounts": [],
        "notAttributable": None, "attributionBasis": None,
        "cancelledBy": None,
        "overlap": None,
        # THE REPEATED RUN'S BANNERS, copied like `status`: None when its row
        # predates the key, which `render_reuse` says rather than omits.
        "banners": _ev.banners_of(row),
        # THE REPEATED RUN'S REACH, copied like its banners: the reading it
        # made over the tree, the gate and the declared files this identity
        # holds, or the sentence saying it could not. Absent when its row holds
        # neither, which `repeated_reach_lines` says rather than omits.
        _ev.GATE_REACH_KEY: (row.get(_ev.GATE_REACH_KEY)
                             if isinstance(row.get(_ev.GATE_REACH_KEY), dict)
                             else None),
        _ev.GATE_REACH_NOT_ASKED_KEY: row.get(_ev.GATE_REACH_NOT_ASKED_KEY),
        "coverageBasis": ("no command ran, so no runner named a path here; the "
                          "run named above is where that question was asked"),
    }


# --- a repeat over a declared list that grew -----------------------------------
# A scope widened after a run - a task's own changelog fragment, a document it
# reads - changes the identity's declared-files part and nothing the gate reads,
# so the same suites over the same bytes were measured again. The run is
# repeated when the identity with the declared files left out matches and the
# files declared now hold every file it declared (`_evidence_io.widened_candidate`
# says why that cannot change the verdict). The repeat reads the declared files
# itself (`testedState`), so the committer binds it to the list as it stands, and
# it carries no copied reach: that reading was made over the shorter list. The
# reading is taken right after the identity and the tree's content read again
# after it (`widened_reading`): an edit between the two would bind the repeated
# verdict to bytes no run measured, so the repeat is refused and the gate runs.
def widened_repeat(ledger, source, ids, wide, named):
    """`(candidate, refusal)` - the run a repeat over a grown declared list
    may come from (`_evidence_io.widened_candidate`) and `reuse_refusal`'s
    answer for it under `named`."""
    candidate = _ev.widened_candidate(ledger, source, ids, wide.get("key"),
                                      wide.get("files"), REUSABLE_STATUS)
    return candidate, _ev.reuse_refusal(candidate, named)


def widened_reading(project, manifest_path, identity, where, owns, recorded,
                    tree=None):
    """`(state, None)` - the declared files' `testedState` read now over `owns`
    in `where`, for a repeat over a grown list - or `(None, why)` when the
    tree's content, read again after it, is no longer the content the identity
    was built over (`identity["content"]`): the reading may then hold bytes
    the repeated run never measured, and the run is measured instead."""
    state = _tree_stamp.tested_state(where, owns, _tree_stamp.porcelain(where),
                                     excluded=recorded, dirty_excluded=recorded)
    again = _vb.code_key(project, manifest_path, tree=tree)
    if not _vb.same_code_key(again, {"key": identity.get("content")}):
        return None, ("the tree's content moved while the repeat read the "
                      "declared files (%s), so the run is measured rather than "
                      "repeated" % (again.get("basis"),))
    return state, None


def widened_result(res, source, identity, state, tree_key=None):
    """`res`, a repeat of `source`, as a repeat over a declared list that grew:
    `state` its own `testedState` (`widened_reading`), with `tree_key` when
    the gate runs in a tree of its own, the files the list gained named in its
    basis, and no reach copied from a run that read fewer files."""
    was = [str(f) for f in ((source.get(_ev.REUSE_SCOPE_KEY) or {})
                            .get("files") or [])]
    gained = [f for f in (identity.get("wide") or {}).get("files") or []
              if f not in was]
    state = dict(state)
    if tree_key is not None:
        state["tree"] = {"key": tree_key}
    out = dict(res)
    out["testedState"] = state
    out["reuseBasis"] = (
        "%s; run %s declared %d file(s) and the work declares %d more now (%s) - "
        "the identity with the declared files left out matches, run %s moved "
        "nothing in the tree, and every file it declared is still declared"
        % (identity.get("basis"), source.get("runId"), len(was), len(gained),
           _output.some_of(gained, budget=SAMPLE_BUDGET), source.get("runId")))
    out[_ev.GATE_REACH_KEY] = None
    out[_ev.GATE_REACH_NOT_ASKED_KEY] = (
        "repeated run %s read the reach over the %d file(s) it declared, before "
        "the list grew, so it is not carried" % (source.get("runId"), len(was)))
    return out


# --- a gate repeated in part ---------------------------------------------------
# An entry naming a path the identity leaves out (the plan, the trail) grades
# bytes no repeat can vouch for, so it is measured on every run. The entries
# beside it grade the tree, which the identity does hold, so they are repeated
# from the newest row that measured them (`_evidence_io.reuse_candidate` with
# `steps`, then `reuse_refusal` against what was named) - the same rule a whole-run repeat follows, one step at a time.
def repeat_plan(commands, grading):
    """`(repeated names, measured commands)` for a gate whose `grading` entries
    name a path the identity leaves out: every other entry may be repeated, and
    only the grading ones run. Empty names when no entry is left to repeat.

    A JOINED step runs every entry it carries (`_evidence_io.step_parts`), so
    it is measured when any one of them grades - the identity's grading names
    are the steps before the join."""
    graded = set(name for name, _what in grading or ())

    def grades(name):
        declared, derived = _ev.step_parts(name)
        return any(part in graded
                   for part in [name, declared] + list(derived))
    return ([name for name, _command in commands if not grades(name)],
            [(name, command) for name, command in commands if grades(name)])


def repeated_step(stored, command, source):
    """A step copied from `source`'s row: its verdict fields (`STEP_KEYS`), the
    command as this run declares it, and `STEP_REUSED_KEY` naming the run. No
    duration - this run spent none on it - and `exit`/`ran` kept present, None
    where the stored step had none, because the step table reads both."""
    step = dict((key, stored[key]) for key in _ev.STEP_KEYS
                if key in stored
                and key not in ("durationMs", _ev.STEP_REUSED_KEY))
    step.setdefault("exit", None)
    step.setdefault("ran", None)
    step["command"] = command
    step[_ev.STEP_REUSED_KEY] = {"runId": source.get("runId"),
                                 "ts": source.get("ts")}
    return step


def part_reused_result(measured, source, repeated, commands):
    """`run_gate`'s answer over the grading entries alone, joined with the
    `repeated` steps copied from `source` into one run in declared order.

    THE VERDICT IS THE WORSE OF THE TWO KINDS, by `run_status`' own
    precedence: a repeated step that failed makes the run `failed`, which
    outranks every other word; otherwise the measured part's word stands. So a
    red is repeated as red - a second measurement of a tree step that came back
    green cannot replace a red nobody was shown - and a plan entry turned red
    by an edit the identity cannot see is red here too.

    WHAT WAS OBSERVED HERE STAYS THIS RUN'S: `durationMs`, the tree reading, the
    counts, the mutes and the selection are the measured steps' alone. Two
    readings join the source's: the coverage, since the runner-named paths of
    the repeated steps are as much this gate's answer as the measured ones'
    (None when either half has none), and the followers its steps owed.

    THE WORD AND THE COUNTS ARE THE MEASURED HALF'S ALONE, SO A RUN CAN READ
    LESS THAN THE SAME TREE MEASURED WHOLE: when the steps measured here ran no
    check, `measured["status"]` is `no-checks` and stays so, even though the
    repeated step passed and ran checks when it was measured - the whole gate
    run in one go would read `passed`. The repeated step's own count is not
    added in (`countsBasis` says so), because it ran nothing in this run; the
    consequence is a part-repeated run that is more cautious than a whole one,
    never one that is greener.
    """
    res = dict(measured)
    by_name = dict((s.get("name"), s) for s in source.get("steps") or []
                   if isinstance(s, dict))
    ran_here = list(measured.get("steps") or [])
    steps, copied = [], []
    for name, command in commands:
        if name in repeated:
            step = repeated_step(by_name.get(name) or {}, command, source)
            copied.append(step)
            steps.append(step)
            continue
        found = next((s for s in ran_here if s.get("name") == name), None)
        if found is not None:
            ran_here.remove(found)
            steps.append(found)
    steps.extend(ran_here)
    # The pre-gate ran ahead of the gate and is no entry of it, so it leads.
    steps = ([s for s in steps if s.get("name") == _ev.PRE_GATE_STEP]
             + [s for s in steps if s.get("name") != _ev.PRE_GATE_STEP])
    repeated_red = failed_steps(copied)
    red = set(repeated_red) | set(measured.get("failed") or [])
    res["steps"] = steps
    res["failed"] = [s["name"] for s in steps if s["name"] in red]
    if repeated_red:
        res["status"] = "failed"
        # The excuse an already-dirty tree gives a measured red says nothing
        # about a repeated one, which was measured on a tree it did not see.
        res["notAttributable"] = None
        res["attributionBasis"] = None
    prior_cover = (source.get("observations") or {}).get("coverage")
    if measured.get("overlap") is None or prior_cover is None:
        res["overlap"] = None
        res["coverageBasis"] = (
            "%s; run %s, which the repeated step(s) %s come from, %s, so the "
            "two halves cannot be joined" % (
                measured.get("coverageBasis") or "no coverage basis here",
                source.get("runId"), ", ".join(repeated),
                "recorded no coverage" if prior_cover is None
                else "recorded coverage this run's half has none to join"))
    else:
        res["overlap"] = sorted(set(measured["overlap"]) | set(prior_cover))
        res["coverageBasis"] = (
            "%s; joined with the paths run %s's repeated step(s) %s named"
            % (measured.get("coverageBasis") or "no coverage basis here",
               source.get("runId"), ", ".join(repeated)))
    res["countsBasis"] = (
        "%s; counted over the step(s) measured here only - the repeated "
        "step(s) %s ran no check in this run"
        % (measured.get("countsBasis") or "no count basis here",
           ", ".join(repeated)))
    owed = list(measured.get(_ev.FOLLOWERS_KEY) or [])
    owed.extend(f for f in source.get(_ev.FOLLOWERS_KEY) or [] if f not in owed)
    res[_ev.FOLLOWERS_KEY] = owed
    res[_ev.VERDICT_SOURCE] = _ev.PART_REUSED
    res["reusedFrom"] = {"runId": source.get("runId"), "ts": source.get("ts"),
                         "status": source.get("status")}
    return res


def part_reuse_line(res):
    """The line a part-repeated run prints in place of the whole-run repeat
    banner, which would claim nothing ran: which steps were repeated and from
    which run, which were measured here and what each took. It holds no `GATE`
    banner word, so a reader keying on those meets only the verdict line."""
    prior = res.get("reusedFrom") or {}
    repeated = [s["name"] for s in res.get("steps") or []
                if _ev.step_repeated(s)]
    measured = ["%s (%s)" % (s["name"], human_duration(s.get("durationMs"))
                             or "not timed")
                for s in res.get("steps") or [] if not _ev.step_repeated(s)]
    return ("[run-test-gate] part repeated: %s repeated from run %s (%s, "
            "recorded %s) - nothing ran for them here; measured here: %s. "
            "Re-run with --no-reuse to measure every step."
            % (", ".join(repeated), prior.get("runId"), prior.get("status"),
               prior.get("ts"), ", ".join(measured) or "nothing"))


EMPTY_GATE = "empty-gate"


def empty_gate_sentence(manifest, phase_id, task_id, source):
    """What an EMPTY gate means for this subject, as the one sentence every
    surface prints and the row carries.

    A task whose gate was cleared is graded at sign-off by its phase's
    `testGate` - unless that is empty too, and then by nothing but review.
    """
    if source != "task":
        return ("%s declares an EMPTY gate: nothing here can prove it done, so "
                "sign-off rests on review alone" % (phase_id,))
    phase_cmds, _src, _err = gate_of(manifest, phase_id)
    if phase_cmds:
        return ("%s declares an EMPTY gate (tests.gateBasis `cleared`): nothing "
                "here grades it at task scope, and phase %s's testGate at "
                "sign-off is what still does" % (task_id, phase_id))
    return ("%s declares an EMPTY gate (tests.gateBasis `cleared`), and phase "
            "%s's testGate is EMPTY too: nothing grades this task, and "
            "sign-off rests on review alone" % (task_id, phase_id))


def empty_gate_result(source, basis):
    """`run_gate`'s shape for a gate that declares no command.

    Every observation is None with the sentence that says why, for
    `reused_result`'s reason: nothing ran, so nothing was observed, and an
    empty list would be a measurement.
    """
    nothing = "no command is declared, so nothing ran"
    return {
        "status": EMPTY_GATE, "emptyBasis": basis, "gateSource": source,
        "failed": [], "steps": [], "durationMs": 0,
        "treeMutated": None, "treeBasis": "%s and the tree was not bracketed"
                                          % (nothing,),
        "treeMutatedOwned": None, "treeMutatedForeign": None,
        "ranTotal": None, "countsBasis": "%s and no check was counted"
                                         % (nothing,),
        "sharedCounts": [], "notAttributable": None, "attributionBasis": None,
        "cancelledBy": None, "overlap": None,
        "coverageBasis": "%s and no runner named a path" % (nothing,),
    }


# --- the pre-gate: the project's fast check, ahead of a task's gate -------------
# `meta.buildCommands.preGate` (`_manifest_vocab.pre_gate_command`) is run as a
# task-scope run's first step, recorded under `_evidence_io.PRE_GATE_STEP`, and
# a step of it that does not come back green stops the gate: every step after
# it is recorded under its own name as not run (`not_run_step`), so the row
# says what the red cost rather than reading short. A green one stands in for
# nothing - every declared step still runs and decides the verdict. A value
# that cannot be run is a step that could not run, so the run never reads
# green over a pre-gate the plan declared and nobody ran. The phase gate and
# `--full` take no stage: each runs what it declares, a `preGate` entry once.
PRE_GATE_NOT_RUN = ("not run: the pre-gate (%s) came back %s, so the gate "
                    "stopped before this step")


def pre_gate_stage(manifest, commands):
    """`(stage, said)` - the pre-gate a task-scope run of `commands` takes
    ahead of them, and the sentence to print about it, either None.

    `stage` is `(name, command, problem)`: the command resolved as a gate
    entry is (`meta.nodePreamble` in front) with no problem, or no command and
    the plan's sentence saying why its value cannot be run. No stage when the
    plan declares none, and none when one of `commands` already runs it - the
    entry named by the key, or one resolving to the same command - since a
    stage would run it a second time; `said` says so."""
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    raw, problem = _vocab.pre_gate_command(meta.get("buildCommands"))
    if problem is not None:
        return (_ev.PRE_GATE_STEP, None, problem), (
            "the plan's %s; recorded as a pre-gate step that could not run, so "
            "this run cannot read green" % (problem,))
    if raw is None:
        return None, None
    command = _ev.resolved_commands(manifest, [_vocab.PRE_GATE_KEY])[0][1]
    named = [name for name, step in commands or []
             if name == _vocab.PRE_GATE_KEY or step == command]
    if named:
        return None, ("the gate already runs the pre-gate as its entry `%s`, "
                      "so it runs there, once, and not again ahead of the gate"
                      % (named[0],))
    return (_ev.PRE_GATE_STEP, command, None), None


def pre_gate_stops(step):
    """What a pre-gate `step` came back as when it stops the gate - its
    no-verdict outcome, or `red` with its exit - or None when it is green.
    A mute it was excused by is a known failure, not a stop."""
    if step.get("outcome"):
        return step["outcome"]
    if step.get("exit") != 0 and not step.get("muted"):
        return "red (exit %s)" % (step.get("exit"),)
    return None


def not_run_step(name, command, why, stopped_by=None):
    """The row of a step a run did not start: no exit and no count, since it
    measured nothing, and `could-not-run` with `why` as its basis - so no
    reader counts it a failure or a pass.

    `stopped_by` names the step whose red stopped the gate before this one. It
    rides on the step in this process alone, as `signal` does - the row keeps
    `why` - so the verdict reads the step as the cost of that red and never
    as a runner that could not start, whose repair is not the task's."""
    step = {"name": name, "exit": None, "ran": None,
            "measured": measured_state(None), "outcome": CANNOT_RUN,
            "outcomeBasis": why}
    if command is not None:
        step["command"] = command
    if stopped_by is not None:
        step["stoppedBy"] = stopped_by
    return step


# --- last round's reds, beside a task's re-gate ---------------------------------
# A TASK'S RE-GATE AFTER A RED RUNS THAT RED'S SUITES AS A STAGE OF ITS OWN. The
# previous run is the task's newest recorded one (`last_task_row`); when it was
# red, each red step whose runner named its failing suites is run again over
# those suites alone, under its own name behind `RED_FIRST_PREFIX`
# (`red_first_stage`), and those suites are taken out of every gate step whose
# path list can be spelled without them (`red_first_beside`) - so the suite
# runs once. A step that cannot be spelled without them keeps them, said once.
# The stage runs BESIDE the gate's steps (`_run_beside`), so a green re-gate
# costs about the longer of the stage and the rest of the gate rather than the
# two added, ONLY WHERE THE TWO CANNOT SHARE STATE (`stage_alongside`): no gate
# step left keeps the stage's suites, and the runner that ran them is the
# selftest sweep, which runs every suite in scratch directories of its own. The
# second is read off the ledger, never off the command's path: the red step the
# stage was taken from recorded the sweep's own summary (`sweepCases`,
# `red_first_reading`). Anywhere else it runs AHEAD of the gate, as it did
# before it ran beside: two runs in one checkout collide wherever the runner
# keeps state in the tree - a test database created and dropped, a coverage
# file, a fixed port, a cache directory - and a step that keeps the suite would
# run it twice at once. THE LIMIT, said rather than hidden: the sweep is
# recognised by the summary line it prints, so another runner printing that
# same line would be trusted to isolate its children too. A red there stands
# for the whole gate as a red pre-gate does: beside it, the gate's step in
# flight is torn down; ahead of it, none of the gate's steps is started; either
# way every gate step is recorded under its own name as not run
# (`not_run_step`), stopped by the stage, so the red row says what it did not
# run. Green there runs the gate
# measured - no part of it repeated from an earlier run. A green stage the gate
# ran again leaves `steps`, which stay the gate's own, and rides on
# `redFirstStage` in this process; one whose suites a step was run without
# stays a step of the row, since its answer is that step's other half - and
# `declared_steps` reads past it, so the declared gate the row binds is the
# plan's either way. A red step that can only run whole runs in its place in
# the gate, said as that, since running it in the stage too would run it twice
# on a green. The narrowing is the one a base run takes
# (`_declared_suites_at_base`, `_derived_at_base`, `_joined_at_base`), and every
# red-first command is kept verbatim on the row, so a stopped run's base and the
# round after it run it as it ran.
RED_FIRST_PREFIX = _ev.RED_FIRST_STEP_PREFIX
# The two sentences a gate step stopped by the stage is recorded under. Each
# names the stage first: a row bounds a basis (`_evidence_io.redacted_text`),
# and what stopped the step is the part that must survive the cut.
RED_FIRST_NOT_RUN = ("not run: red-first (%s) - last round's red suites, run "
                     "beside the gate - did not come back green, so the gate "
                     "stopped this step before it answered")
RED_FIRST_SET_ASIDE = ("not run: red-first (%s) came back red beside this step, "
                       "which had answered (exit %s) - a red there stands for "
                       "the whole gate, so that answer is set aside")
# ...and the one a gate step is recorded under when the stage ran ahead of the
# gate (`stage_alongside`) and came back red before any gate step started.
RED_FIRST_NOT_STARTED = ("not run: red-first (%s) - last round's red suites, "
                         "run ahead of the gate - did not come back green, so "
                         "the gate's steps were not started")


def last_task_row(rows, phase_id, task_id):
    """The newest recorded run of task `task_id` in phase `phase_id` - a base
    run and a `--full` run are no run of the task - read through the run it
    repeats when it is a repeat (`_evidence_io.measured_row`); None when the
    ledger holds none, or a repeat's source is gone."""
    own = [row for row in rows or [] if isinstance(row, dict)
           and str(row.get("taskId") or "") == str(task_id)
           and str(row.get("phaseId") or "") == str(phase_id)
           and row.get("scope") not in (_ev.BASE_SCOPE, "full")]
    return _ev.measured_row(rows, _ev.newest_row(own)) if own else None


def _red_first_name(name, command, phase, meta):
    """The red-first step's name for a command the narrowing named `name`: a
    declared entry's name run over fewer of its paths says which, as a
    per-suite base step does (`_evidence_io.base_suites_step_name`)."""
    if _ev.step_parts(name) == (name, []) and not _ev.base_suites_of(name):
        paths = _affected.entry_paths(command, phase, meta)
        if paths:
            name = _ev.base_suites_step_name(name, paths)
    return RED_FIRST_PREFIX + name


def _red_suites_of(step, manifest, phase_id, tree):
    """`(commands, why)` - the commands running the red `step`'s failing
    suites alone in `tree`, each under the name the narrowing gave it, or
    why it runs whole in its place instead."""
    name = str(step.get("name"))
    named = _ev.named_failing_suites([step])
    if not named:
        return [], "its runner named no failing suite"
    if _suites_cut(step):
        return [], ("its failing suites were cut at the row's bound, so the "
                    "named ones are not all of them")
    if not all(_tree_suite(tree, suite) for suite in named):
        return [], ("a failing suite it named is no file of the tree by that "
                    "path")
    declared, parts = _ev.step_parts(name)
    if declared is not None and not parts:
        if not (isinstance(step.get("command"), str) and step["command"].strip()):
            return [], "its row keeps a digest of its command"
        narrowed = _declared_suites_at_base(step, manifest, phase_id, tree)
        if narrowed is None:
            return [], ("it is not the bare form of the plan's recorded "
                        "spelling, so it cannot be spelled over fewer suites")
        return [narrowed], None
    reader = _derived_at_base if declared is None else _joined_at_base
    commands, why = reader(step, manifest, phase_id, tree)
    return ([], why) if why else (commands, None)


def red_first_stage(rows, manifest, phase_id, task_id, tree):
    """`(stage, lines)` - `[(name, command)]` a task-scope run of `task_id`
    runs as a stage of its own, its previous run's red suites
    (`last_task_row`), and the sentences to print about it; `([], [])` when
    that run was not red or the ledger holds none (`red_first_reading`)."""
    reading = red_first_reading(rows, manifest, phase_id, task_id, tree)
    return reading["stage"], reading["lines"]


def _swept(step):
    """Whether a recorded step's output carried the selftest sweep's own
    summary - the one key `run_gate` writes for it alone (`sweepCases`)."""
    return isinstance(step.get(_ev.SWEEP_CASES_KEY), dict)


def red_first_reading(rows, manifest, phase_id, task_id, tree):
    """`{"stage", "lines", "isolated"}` - `red_first_stage`'s stage and
    sentences, and whether every stage step was taken from a red step that
    recorded the selftest sweep's summary (`_swept`): the ledger's word that
    the runner which ran those suites is the sweep, which runs each suite in
    scratch directories of its own. False for an empty stage, so nothing is
    vouched for that nothing read.

    A red-first step of that run is run again as it ran. The pre-gate is no
    red of the gate's: it runs first anyway. A red step whose suites cannot be
    run alone is said, and runs in its place in the gate."""
    last = last_task_row(rows, phase_id, task_id)
    if last is None or not _ev.row_is_red(last):
        return {"stage": [], "lines": [], "isolated": False}
    phase = _phase_by_id(manifest, phase_id) or {}
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    stage, lines, sources = [], [], []
    for step in last.get("steps") or []:
        if not isinstance(step, dict) or not _ev._counts_as_failed(step) \
                or step.get("name") == _ev.PRE_GATE_STEP:
            continue
        name = str(step.get("name"))
        if name.startswith(RED_FIRST_PREFIX) and isinstance(
                step.get("command"), str) and step["command"].strip():
            commands = [(name, step["command"])]
        else:
            narrowed, why = _red_suites_of(step, manifest, phase_id, tree)
            if why:
                lines.append("red-first: %s runs in its place in the gate, not "
                             "first: %s" % (name, why))
                continue
            commands = [(_red_first_name(n, c, phase, meta), c)
                        for n, c in narrowed]
        fresh = [c for c in commands if c not in stage]
        stage += fresh
        sources += [_swept(step)] * len(fresh)
    if stage:
        lines.insert(0, "red-first: run %s was red, so its red suites run as a "
                        "stage of their own (%s) - a red there stops the gate, "
                        "a green leaves the gate's verdict" % (
                            last.get("runId"), ", ".join(n for n, _c in stage)))
    return {"stage": stage, "lines": lines,
            "isolated": bool(sources) and all(sources)}


def _narrowed_published(commands, run_commands, declared, extra):
    """`[("", command)]` - each command `red_first_beside` narrowed whose
    whole spelling the row would have published (a declared command, or one
    of `extra`): the plan's recorded spelling over fewer of the same paths is
    the same published spelling, so the row keeps it verbatim as it keeps a
    per-suite base command, and the round after a red there can run it again.
    """
    whole = set([c for _n, c in declared or []] + list(extra or []))
    return [("", now) for (_n, was), (_m, now) in zip(commands or [],
                                                     run_commands or [])
            if now != was and was in whole]


def red_first_beside(stage, commands, manifest, phase_id):
    """`(commands, held, lines)` - the gate's `commands`, `[(name, command)]`,
    with the suites the red-first `stage` runs taken out of every step that is
    the plan's recorded spelling over a path list still holding another path
    once they are gone (`_affected_tests.spelled_entry` over the rest); `held`
    the stage steps some step now leans on, in stage order; `lines` the
    sentences to print.

    Every other step comes back as it went in. One whose path list holds
    nothing but the stage's suites, and the bare form of the spelling, which
    runs every suite and lists none to take out, keep them - each said once. A
    stage step that is no spelling over a path list takes nothing out of
    anything, said once too. A step that lists none of the suites is
    untouched and unsaid."""
    phase = _phase_by_id(manifest, phase_id) or {}
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    suites_of, lines = [], []
    for name, command in stage or []:
        paths = _affected.entry_paths(command, phase, meta)
        if paths:
            suites_of.append((name, paths))
        else:
            lines.append("red-first: %s is no spelling of the plan's over a "
                         "path list, so no gate step is run without its suites"
                         % (name,))
    every = []
    for _name, paths in suites_of:
        every += [p for p in paths if p not in every]
    out, held = [], []
    for name, command in commands or []:
        paths = _affected.entry_paths(command, phase, meta) or []
        gone = [p for p in paths if p in every]
        if not gone:
            if every and _affected.is_bare_entry(command, phase, meta):
                lines.append("red-first: %s keeps %s: it is the bare form of "
                             "the plan's spelling, which runs every suite and "
                             "lists no path to take one out of"
                             % (name, ", ".join(every)))
            out.append((name, command))
            continue
        left = [p for p in paths if p not in gone]
        spelled = _affected.spelled_entry(left, phase, meta) if left else None
        if spelled is None:
            lines.append("red-first: %s keeps %s: its path list holds nothing "
                         "else, so it cannot be spelled without them"
                         % (name, ", ".join(gone)))
            out.append((name, command))
            continue
        takers = [n for n, paths_of in suites_of
                  if any(p in paths_of for p in gone)]
        held += [n for n in takers if n not in held]
        out.append((name, spelled))
        lines.append("red-first: %s runs without %s - taken out of it, and run "
                     "beside it as %s" % (name, ", ".join(gone),
                                          ", ".join(takers)))
    return out, held, lines


# Why a stage runs ahead of the gate rather than beside it, each sentence
# opening the same way so a reader can grep the one decision.
_AHEAD = "red-first: the stage runs ahead of the gate, not beside it: "


def stage_alongside(stage, commands, isolated, manifest, phase_id):
    """`(alongside, line)` - whether the red-first `stage` may run beside the
    gate's `commands` (as `red_first_beside` narrowed them) in one working
    tree, and the sentence saying which and why; `(False, None)` for an empty
    stage, which runs nowhere.

    Beside only when nothing can be shared: every stage step is the plan's
    recorded spelling over a path list, no command still names one of those
    paths or is the bare spelling that runs every suite, and `isolated` -
    `red_first_reading`'s word that the runner is the selftest sweep - holds.
    Every other case runs the stage first, which is never wrong, only slower.
    """
    if not stage:
        return False, None
    phase = _phase_by_id(manifest, phase_id) or {}
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    every = []
    for name, command in stage:
        paths = _affected.entry_paths(command, phase, meta)
        if not paths:
            return False, (_AHEAD + "%s is no spelling of the plan's over a "
                           "path list, so which gate step keeps its suites "
                           "is not knowable" % (name,))
        every += [p for p in paths if p not in every]
    for name, command in commands or []:
        kept = [p for p in _affected.entry_paths(command, phase, meta) or []
                if p in every]
        if kept or _affected.is_bare_entry(command, phase, meta):
            return False, (_AHEAD + "%s keeps %s, so beside it the same suite "
                           "would run twice at once in one tree"
                           % (name, ", ".join(kept or every)))
    if not isolated:
        return False, (_AHEAD + "the run that went red recorded no selftest "
                       "sweep summary for these suites, so nothing says their "
                       "runner keeps its state - a database, a coverage "
                       "file, a port, a cache - out of the shared tree")
    return True, ("red-first: the stage runs beside the gate: no gate step "
                  "keeps its suites, and the run that went red recorded the "
                  "selftest sweep's summary for them - the sweep runs each "
                  "suite in scratch directories of its own")


def red_first_or_why(project, manifest_path, manifest, phase_id, task_id, tree):
    """`red_first_reading` over the ledger, or no stage and the sentence
    saying the ledger would not read - advisory, so a ledger that raises costs
    the stage and never the run (SECURITY.md's fail-open table)."""
    try:
        rows = _ev.read_rows(project, manifest_path=manifest_path)["rows"]
        return red_first_reading(rows, manifest, phase_id, task_id, tree)
    except Exception as exc:                                   # noqa: BLE001
        return {"stage": [], "isolated": False, "lines": [
            "red-first: the ledger could not be read (%s: %s), so no red of "
            "an earlier run is run first" % (type(exc).__name__, exc)]}


# --- what a task's run leaves to the phase gate ---------------------------------
# `executor.phaseGateOnly` names commands the project leaves to the phase gate.
# A task-scope run leaves out a step it names when the phase's own gate holds
# it - whichever arm proposed the step, a declared entry or the affected
# selection's widening - and runs one the phase gate lacks, saying why. The
# rule is `_config_rules.phase_gate_only_split`, the one the writer's prompt
# and the drive's view of a task's steps read, so the three agree. The phase
# gate itself never asks it.
def phase_gate_only_plan(commands, phase_commands, names):
    """`{run, left, unheld}` for a task-scope run of `commands` against its
    phase's own gate (`phase_commands`, `_ev.phase_gate_steps`) under the
    setting's `names`: the steps to run, in order; one row record
    (`_ev.left_to_phase_gate_record`) per step left to the phase gate; and
    `(name, command, matched)` per named step the phase gate does not hold,
    which stays in `run`."""
    split = _config_rules.phase_gate_only_split(commands, phase_commands, names)
    return {"run": split["kept"],
            "left": [_ev.left_to_phase_gate_record(
                name, matched, _config_rules.PHASE_GATE_ONLY_KEY)
                for name, _command, matched in split["left"]],
            "unheld": split["unheld"]}


def _narrow_reach(reach_args, commands):
    """`reach_args` with its step lists cut to the steps in `commands`."""
    if reach_args is None:
        return None
    ran = set(name for name, _command in commands)
    return reach_args[:4] + ([s for s in reach_args[4] if s[0] in ran],
                             [s for s in reach_args[5] if s[0] in ran]) + reach_args[6:]


def phase_gate_only_lines(plan, phase_id):
    """The line each left-out and each unheld step earns, in that order."""
    lines = ["[run-test-gate] %s is left to the phase gate: %s names %s and "
             "phase %s's gate runs it, so this task's run does not"
             % (rec["name"], rec["basis"], rec["matched"], phase_id)
             for rec in plan["left"]]
    lines += ["[run-test-gate] %s is named by %s (%s), but phase %s's gate does "
              "not hold it, so it runs here - left out, it would otherwise run "
              "nowhere" % (name, _config_rules.PHASE_GATE_ONLY_KEY, matched,
                           phase_id)
              for name, _command, matched in plan["unheld"]]
    return lines


def all_left_result(source, left, phase_id):
    """`run_gate`'s shape for a task gate whose every step is left to the phase
    gate: `no-checks`, the word a gate that counted nothing earns, with the
    reason in its basis - never `passed`, which would claim a measurement, and
    never `empty-gate`, which says the gate declares nothing when it declares
    entries another gate runs."""
    names = ", ".join(rec["name"] for rec in left)
    bases = []
    for rec in left:
        if rec.get("basis") and rec["basis"] not in bases:
            bases.append(rec["basis"])
    why = ("every step of this gate (%s) is left to the phase gate by %s, and "
           "phase %s's gate runs it at sign-off - nothing ran here"
           % (names, " and ".join(bases) or _config_rules.PHASE_GATE_ONLY_KEY,
              phase_id))
    return {
        "status": "no-checks", "gateSource": source,
        "failed": [], "steps": [], "durationMs": 0,
        "treeMutated": None, "treeBasis": "%s, so the tree was not bracketed"
                                          % (why,),
        "treeMutatedOwned": None, "treeMutatedForeign": None,
        "ranTotal": 0, "countsBasis": "%s, so no check was counted" % (why,),
        "sharedCounts": [], "notAttributable": None, "attributionBasis": None,
        "cancelledBy": None, "overlap": None,
        "coverageBasis": "%s, so no runner named a path" % (why,),
        _ev.LEFT_TO_PHASE_GATE_KEY: list(left),
    }


def render_reuse(res, out=print):
    """Print a verdict nothing here measured, and return the code it earns.

    THE BLOCK COMES FIRST AND THE BANNER STILL COMES. `reference/orchestrator.md`
    keys its arms on the banner literals, so a repeat printed under a banner of
    its own would be a line that document has never heard of and an orchestrator
    reading it would fall through - the same consequence chain a killed step's
    member was given its existing banner to avoid. So the reader meets "nothing
    ran" before they meet the verdict, and the machine still meets the word it
    switches on.
    """
    prior = res.get("reusedFrom") or {}
    # THE WAY BACK TO A MEASUREMENT IS ON THE FIRST LINE, because the reader
    # who most needs it - one holding a red they did not expect - is the one
    # who stops at the banner.
    out("GATE VERDICT REUSED (re-run with --no-reuse to measure it): nothing "
        "ran here. This verdict was MEASURED by run %s at %s, on a tree with "
        "the identity below, and is being repeated rather than re-taken."
        % (prior.get("runId"), prior.get("ts")))
    out("  identity: %s" % (res.get(_ev.REUSE_KEY),))
    out("  repeats:  run %s (%s, recorded %s)"
        % (prior.get("runId"), prior.get("status"), prior.get("ts")))
    newer = res.get("newerRow")
    if newer:
        out("  newer row: run %s at %s (%s) exists for this identity and was "
            "not taken: %s"
            % (newer.get("runId"), newer.get("ts"), newer.get("status"),
               "it is itself a repeat of a verdict, not a measurement, so the "
               "newest MEASURED row stays the one above" if newer.get("repeat")
               else "it sorts after the row above but is not a verdict this "
                    "gate may repeat"))
    out("  basis:    %s" % (res.get("reuseBasis"),))
    out("  says:     %s" % (REUSE_LIMIT,))
    if res["status"] == "failed":
        out("GATE RED: %s" % ", ".join(res.get("failed") or []))
        return E_FAIL
    if _ev.row_is_red(res):
        # REACHABLE THROUGH THIS FUNCTION AND NOT THROUGH `main`, which only ever
        # repeats a `REUSABLE_STATUS` word. Refusing loudly rather than falling
        # through to the green line is what stops a word added to one of those
        # sets and forgotten here from being printed as a pass.
        out("GATE COULD NOT RUN: the recorded verdict is %r, which is not a word "
            "this repeat knows how to state. Nothing was measured here and "
            "nothing may be read from it - re-run with --no-reuse."
            % (res["status"],))
        return E_FAIL
    # THE BANNERS THE MEASURED RUN PRINTED, under their original literals so the
    # caller that keys on them meets them on a repeat too. Said before the
    # verdict, as the measured run says them.
    banners = res.get("banners")
    if banners is None:
        out("  banners not recorded: run %s predates the row key that keeps "
            "them, so whether it printed any gate banner is not known here - "
            "re-run with --no-reuse to measure it."
            % (prior.get("runId"),))
    for name in banners or ():
        out("%s: repeated from run %s, which printed it when it measured this "
            "verdict; its row holds the paths and the basis." %
            (name, prior.get("runId")))
    if record_failed(res):
        out(unrecorded_line(res))
        return E_UNRECORDED
    out("GATE GREEN: verdict reused from run %s; no check ran here."
        % (prior.get("runId"),))
    return E_OK


def _spawn_kwargs():
    """Popen kwargs for one gate step: its output captured, and the process
    group `_proc_group.group_kwargs` gives, so the step's whole tree can be torn
    down on every path.

    NO `shell=True`. That is `cmd.exe` on Windows, which reads none of a plan's
    POSIX spellings; the shell is in the argv `_proc_group.shell_invocation`
    builds, and on POSIX that argv is the very one `shell=True` would have
    built. The environment is that call's too, so it is not set here."""
    kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
    kwargs.update(_proc_group.group_kwargs())
    return kwargs


# The teardown and the interrupt handling are `_proc_group`'s, shared with
# `stamp-verification.py red`; these names are that module's objects.
shares_our_group = _proc_group.shares_our_group
_tear_down = _proc_group.tear_down
_drain = _proc_group.drain
_drain_to_eof = _proc_group.drain_to_eof


# Characters after which an appended argument would not land on the command
# the step starts first: an operator splits the line, a comment swallows the
# rest of it.
_NOT_A_LONE_COMMAND = ("|", "&", ";", "<", ">", "(", ")", "`", "#", "\n")


def _declares_task_option(tree):
    """Whether a parsed script has an `add_argument` call naming `--task`."""
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == "add_argument"
               and any(isinstance(a, ast.Constant) and a.value == "--task"
                       for a in n.args)
               for n in ast.walk(tree))


def _task_option_gap(script, project):
    """None when the `audit-status.py` a gate step names declares `--task`,
    otherwise the reason it will not be given one (`could not be read (...)` or
    `does not declare --task`).

    THE QUESTION IS WHETHER THE SCRIPT THIS STEP RUNS TAKES THE OPTION, not
    whether it is the runner's own file: a project's in-repo copy is a different
    file and takes it, and an older release a project pins is a different file
    and rejects it (`unrecognized arguments`, exit 2). So the word is resolved
    the way the shell will resolve it - variables and `~` expanded, a relative
    name read from the project, which is where `_shell` runs a step - and the
    file is READ, as text parsed to a tree: nothing is run to ask it. A name
    the expansion cannot turn into a readable file is withheld with that
    reason, never read as an old copy."""
    named = os.path.expanduser(os.path.expandvars(script))
    if project is not None and not os.path.isabs(named):
        named = os.path.join(project, named)
    try:
        with open(named, "rb") as fh:
            tree = ast.parse(fh.read(), filename=named)
    except (OSError, SyntaxError, ValueError) as exc:
        return "could not be read (%s: %s)" % (type(exc).__name__, exc)
    return None if _declares_task_option(tree) else "does not declare --task"


def gate_task_step(command, task_id, project=None):
    """`(command, note)`: `with_gate_task`'s command, and `note` - one line - when
    the step is a lone `audit-status.py --gate` that was NOT given `--task`
    because the script it names does not declare that option or cannot be read
    (`_task_option_gap`). `note` is None when nothing was withheld for that
    reason, or the line saying a `--ci-job` was taken out of the command the
    task's gate runs (`command` then no longer carries it)."""
    if task_id is None or any(c in command for c in _NOT_A_LONE_COMMAND):
        return command, None
    try:
        argv = shlex.split(command)
    except ValueError:
        return command, None
    scripts = [a for a in argv if os.path.basename(a) == "audit-status.py"]
    has_task = any(a == "--task" or a.startswith("--task=") for a in argv)
    if not scripts or "--gate" not in argv or has_task:
        return command, None
    gap = _task_option_gap(scripts[0], project)
    if gap:
        return command, (
            "[run-test-gate] the task exemption was not applied: this step runs "
            "%s, which %s, so it is run as declared, without --task %s."
            % (scripts[0], gap, task_id))
    if "--ci-job" in argv:
        command, dropped = _without_ci_job(command)
        if not dropped:
            return command, (
                "[run-test-gate] the task exemption was not applied: this "
                "step carries --ci-job in a spelling that could not be taken "
                "out, and audit-status refuses it beside --task, so it is run "
                "as declared, without --task %s." % task_id)
        note = (
            "[run-test-gate] --ci-job was dropped from this step for task %s: "
            "a task's gate is never the CI job's own status step "
            "(audit-status refuses the flag beside --task), so it counts the "
            "bugs the CI cadence filed, as every gate but that step does."
            % task_id)
        return "%s --task %s" % (command, shlex.quote(str(task_id))), note
    return "%s --task %s" % (command, shlex.quote(str(task_id))), None


def _without_ci_job(command):
    """`(command, dropped)`: `command` with every `--ci-job` word taken out,
    and whether any was. The words are read raw - quotes kept, `$VAR` and `~`
    unexpanded - so the rest of the line is the one the plan wrote and only
    the flag leaves; a `--ci-job` inside a longer quoted word is that word's
    text, not a flag, and stays."""
    lexer = shlex.shlex(command, posix=False)
    lexer.whitespace_split = True
    words = list(lexer)
    kept = [w for w in words if w.strip("'\"") != "--ci-job"]
    if len(kept) == len(words):
        return command, False
    return " ".join(kept), True


def with_gate_task(command, task_id, project=None):
    """`command` with `--task <task_id>` appended when it is ONE invocation of
    an `audit-status.py` that declares `--task`, carrying `--gate` and no
    `--task` yet; otherwise `command` exactly as declared, and always so for a
    `task_id` of None. A copy that does not declare it, or cannot be read, gets
    no flag (`gate_task_step` says so). A `--ci-job` the step carries is
    dropped when `--task` is appended: that flag marks the CI job's own status
    step, which a task's gate is never, and `audit-status.py` refuses the two
    together (`gate_task_step` says so too).

    THE ARGV IS THE ONE CHANNEL. The task reaches the plan's gate step as a
    flag on that step's own command line because anything ambient - an
    environment variable - is inherited by every other `--gate` run sharing the
    shell or the CI job, sign-off among them, and would exempt bugs there.

    NARROW ON PURPOSE. A command holding an operator, a subshell or a comment
    is left alone, since the appended flag could land on a different command
    or nowhere; that gate then counts every open high bug, which is the
    direction a wrong guess must fall in. The step's recorded `command` stays
    the declared one; the task the gate graded is printed by `audit-status.py`
    (`GATE TASK ...`) in the step's output whenever it grades open-high-bugs."""
    return gate_task_step(command, task_id, project)[0]


def _say_on_stderr(line):
    sys.stderr.write(line + "\n")


def _communicate(proc, timeout, stop):
    """`(out, stopped)` - `proc`'s output once it ends within `timeout`
    seconds, raising `TimeoutExpired` past it as `communicate` does; with a
    `stop` event, read in slices of `STOP_POLL_SECONDS` and `(None, True)` as
    soon as it is set. A slice that times out loses no output: `communicate`
    keeps what it read and is asked again."""
    if stop is None:
        return proc.communicate(timeout=timeout)[0], False
    deadline = time.monotonic() + timeout
    while not stop.is_set():
        left = deadline - time.monotonic()
        try:
            return proc.communicate(
                timeout=max(0.0, min(left, STOP_POLL_SECONDS)))[0], False
        except subprocess.TimeoutExpired:
            if left <= STOP_POLL_SECONDS:
                raise
    return None, True


def _shell(project, command, timeout=None, stop=None):
    """`(exit, text, facts)` - one gate command, with its whole tree accounted for.

    `facts` is what the wrapper OBSERVED that the exit code cannot carry: which
    of the two no-verdict outcomes happened, the bound that was hit, and whether
    the teardown could be confirmed. `{}` for a step that simply ran and finished,
    which is the overwhelming majority and pays nothing for the rest.

    Whether a timed-out step's teardown is confirmed is
    `_proc_group.stop_and_drain`'s answer, given this module's `_tear_down`
    and `_drain_to_eof` so a case swapping those names reaches it; one it does
    not confirm is recorded as `teardown: unconfirmed`.

    `stop` is a `threading.Event` or None: once it is set the step's group is
    torn down the same way and the facts carry `TORN_DOWN` - the red-first
    stage came back red beside it (`_run_beside`), so it is no measurement.
    """
    timeout = DEFAULT_TIMEOUT_SECONDS if timeout is None else timeout
    argv, env, refusal = _proc_group.shell_invocation(command)
    if argv is None:
        return 127, "could not run: %s" % (refusal,), {"outcome": CANNOT_RUN}
    try:
        proc = subprocess.Popen(argv, cwd=project, env=env, **_spawn_kwargs())
    except Exception as exc:
        return 127, "could not run: %s" % (exc,), {"outcome": CANNOT_RUN}
    try:
        out, stopped = _communicate(proc, timeout, stop)
        if not stopped:
            return proc.returncode, (out or b"").decode("utf-8", "replace"), {}
        text, confirmed = _proc_group.stop_and_drain(proc, _tear_down,
                                                     _drain_to_eof)
        facts = {"outcome": CANNOT_RUN, TORN_DOWN: True}
        if not confirmed:
            facts["teardown"] = "unconfirmed"
        code = proc.returncode if proc.returncode is not None else 124
        return code, text, facts
    except subprocess.TimeoutExpired:
        text, confirmed = _proc_group.stop_and_drain(proc, _tear_down,
                                                     _drain_to_eof)
        facts = {"outcome": TIMED_OUT, "timeoutSeconds": timeout}
        if not confirmed:
            facts["teardown"] = "unconfirmed"
        code = proc.returncode if proc.returncode is not None else 124
        return code, text, facts
    except BaseException:
        # SIGINT and SIGTERM land here too, and the group has to go before this
        # leaves: an interrupted run that left its children running is the one
        # state in which every later answer this script gives is a guess.
        _proc_group.stop_and_drain(proc, _tear_down, _drain_to_eof)
        raise


# --- a quarantined suite: its failure recorded, and not blocking --------------
# `meta.muted` names suites whose failure is tracked by a bug and must not hold
# the gate while it is fixed. Every rule here narrows, because the direction a
# mute may be wrong in is hiding a failure nobody quarantined: it covers a step
# only when the runner NAMED every failing check and every file it blamed, and
# each of those files has an entry whose `until` still holds today.
MUTE_EXPIRED = "expired"
MUTE_UNREADABLE = "not a day this can read"


def _mute_record(entry):
    """The part of a mute a run carries: which suite, which bug, until when."""
    return {"test": str(entry.get("test")), "bugId": str(entry.get("bugId")),
            "until": str(entry.get("until"))}


def declared_mutes(manifest):
    """`meta.muted` as a list, `[]` when the plan declares none or the shape
    is not a list - the validator reports a malformed one, and a mute this
    cannot read is a mute it does not honour."""
    meta = (manifest or {}).get("meta") if isinstance(manifest, dict) else None
    muted = meta.get("muted") if isinstance(meta, dict) else None
    return list(muted) if isinstance(muted, list) else []


def withheld_mutes(manifest, task_id):
    """`{bugId: why}` - each bug whose mute this run may not honour, and the
    sentence saying why.

    A MUTE NEVER HOLDS INSIDE THE GATE OF ITS OWN BUG'S FIX TASK. A bug
    linked to the task under test (`--task`) - by
    `_status_facts.task_bug_ids`, the one definition of a task's bugs, which
    a task gate's high-bug exemption reads too - is the failure that task
    exists to clear, and a gate that quarantined it would go green whether
    the fix worked or not - the one verdict the task is graded on.

    NOR ONCE ITS BUG IS CLOSED. A mute is justified by an open bug; one whose
    EFFECTIVE status (`_manifest_io.effective_bug_status`) is in
    `_status_facts.CLOSED_BUG` has nothing left to justify it, and the
    validator warns about the entry with the command that lifts it.

    Every other mute is decided exactly as before, by `mute_decision`.
    """
    by_id = _mio.tasks_by_id(manifest if isinstance(manifest, dict) else {})
    own = set(_status_facts.task_bug_ids(manifest, task_id))
    withheld = {}
    for bug in (manifest or {}).get("bugs") or []:
        if not isinstance(bug, dict) or not bug.get("id"):
            continue
        bug_id = str(bug["id"])
        status = _mio.effective_bug_status(bug, by_id)
        if bug_id in own:
            withheld[bug_id] = (
                "not honoured: bug %s is the one task %s fixes, and a mute "
                "inside that task's own gate would hide the failure the fix "
                "must be seen to clear" % (bug_id, task_id))
        elif status in _status_facts.CLOSED_BUG:
            withheld[bug_id] = (
                "not honoured: bug %s is closed (%s), so the quarantine it "
                "justified is over - lift it with audit-task.py unmute"
                % (bug_id, status))
    return withheld


def declared_preamble(manifest):
    """`meta.nodePreamble` when it is a string, else None."""
    meta = manifest.get("meta") if isinstance(manifest, dict) else None
    lead = meta.get("nodePreamble") if isinstance(meta, dict) else None
    return lead if isinstance(lead, str) else None


def _distinct_records(records):
    """`records` with exact repeats dropped, first occurrence order kept."""
    seen, out = set(), []
    for record in records:
        key = tuple(sorted(record.items()))
        if key not in seen:
            seen.add(key)
            out.append(record)
    return out


# --- when a mute may be honoured at all: FAIL CLOSED --------------------------
# A mute excuses the failures a runner NAMED. It is honoured only when those
# names are provably the whole failure, and every question below narrows: a
# shape this cannot read refuses, because the alternative is a green over a
# failure nobody quarantined. Every marker was read off a real run.
#
# THE ALLOW-LIST: runner -> the exit code its "tests failed" run was seen to
# return. pytest 9.1.1, jest 30.5.2, vitest 4.1.10 and playwright 1.56.0 all
# exited 1 with failing tests and nothing else wrong; pytest reserves other
# codes for an interrupt, an internal error, a usage error and no tests. A
# runner not here - mocha among them, whose exit is its failure COUNT - never
# mutes.
#
# THE LIMIT, stated once: a mute holds only for a DIRECT runner call; a
# script, task runner or wrapper keeps the gate red. `npm test`, a shell
# script, `make`, `tox` and their kind can fail on a lint or type error that
# prints no second summary and moves neither the tally nor the exit code, so
# nothing in the output could tell it from the muted failure. And one failure
# stays invisible even to a direct call: a jest reporter whose `getLastError()`
# answers makes jest 30.5.2 exit 1 while printing nothing at all (captured on a
# green suite), so a mute beside it holds.
MUTE_RUNNERS = {"pytest": 1, "jest": 1, "vitest": 1, "playwright": 1}
# What a command may be, read token by token after any leading `VAR=value`.
# `npx`, `yarn exec` and `pnpm exec` run the package's own binary; `yarn X` and
# `pnpm X` run a same-named package script FIRST when one exists (probed on
# yarn 1.22.22 and pnpm 10.12.1 against a script and a binary both named
# `jest`), so those two are a script, not a launcher.
_PACKAGE_MANAGERS = frozenset(("npm", "yarn", "pnpm", "bun"))
_TASK_RUNNERS = frozenset(("make", "tox", "nox", "run-s", "run-p",
                           "npm-run-all", "turbo", "nx", "just", "task"))
_ENV_WORD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_PYTHON = re.compile(r"^python(?:3(?:\.\d+)?)?$")
# The words each runner's failure TALLY is read from. pytest's `error`s are
# failures too (a fixture that errors at setup), and under `-rf` its short
# summary names none of them.
_TALLY_WORDS = {"pytest": ("failed", "error", "errors")}
# A vitest failure line naming a TEST (`FAIL  <file> > <name>`), one per test.
_VITEST_FAILED_TEST = re.compile(r"^[ \t]*FAIL[ \t]+\S+ > ", re.M)
# States a runner reports beside its failures that are failures no name covers.
_PLAYWRIGHT_STRAY = re.compile(
    r"^[ \t]*(\d+) errors? (?:was|were) not a part of any test", re.M)
_PLAYWRIGHT_UNFINISHED = re.compile(r"(\d+) (interrupted|did not run)")
_VITEST_ERRORS = re.compile(r"^[ \t]*Errors[ \t]+(\d+) errors?\b", re.M)
_JEST_FAILURE_SUMMARY = re.compile(r"^Summary of all failing tests[ \t]*$",
                                   re.M)
# jest fails a run on an obsolete, removed or failed snapshot beside its test
# tally: `Snapshots:   1 obsolete, 1 passed, 1 total` (jest 30.5.2).
_JEST_SNAPSHOTS = re.compile(r"^Snapshots:(.*)$", re.M)
_JEST_SNAPSHOT_FAILS = re.compile(
    r"(\d+) (?:snapshots? )?(?:files? )?(obsolete|removed|failed)\b")
# An early stop: the part of the suite that never ran is not a pass.
# pytest `-x`/`--maxfail`: `!!!! stopping after 1 failures !!!!`; jest
# `--bail`: `Test Suites: 1 failed, 1 of 2 total`; vitest `--bail`:
# `Test Files  1 failed (2)` - counts that add up to less than the total.
_PYTEST_STOPPED = re.compile(r"stopping after \d+ failures?")
_JEST_PARTIAL = re.compile(r"^Test Suites:.*\b(\d+) of (\d+) total", re.M)
_VITEST_FILES = re.compile(r"^[ \t]*Test Files[ \t]+(.*?)\((\d+)\)[ \t]*$",
                           re.M)
# A coverage threshold the run failed: jest's `Jest: Coverage for lines (..)
# does not meet "global" threshold`, pytest-cov's `FAIL Required test
# coverage of 100% not reached`, vitest's `ERROR: Coverage for lines (..)
# does not meet global threshold`.
_COVERAGE_FAILED = re.compile(
    r"^(?:Jest: .*\bthreshold\b|FAIL Required test coverage\b"
    r"|ERROR: Coverage for .*\bthreshold\b).*$", re.M)


def _without_preamble(command, preamble):
    """`command` with the manifest's own `meta.nodePreamble` prefix read off.

    `_evidence_io.resolved_commands` joins the two with ` && `, so a gate with
    a preamble is two clauses by construction; only that exact prefix is
    removed, and anything else joined to the runner still counts.
    """
    lead = preamble.strip() if isinstance(preamble, str) else ""
    prefix = "%s && " % (lead,)
    text = command or ""
    return text[len(prefix):] if lead and text.startswith(prefix) else text


def command_runner(command):
    """`(kind, runner)` - what a preamble-stripped command calls.

    `kind` is None for a direct call, whose `runner` is the one it calls (or
    None when no runner is recognised); otherwise it names why the command is
    not one - a package script, a task runner or a script file - and
    `runner` is None.
    """
    try:
        words = shlex.split(command or "")
    except ValueError:
        return None, None
    while words and _ENV_WORD.match(words[0]):
        words = words[1:]
    if words[:1] == ["npx"]:
        words = words[1:]
    elif words[:2] in (["yarn", "exec"], ["pnpm", "exec"]):
        words = words[2:]
    elif words[:1] and words[0] in _PACKAGE_MANAGERS:
        return "a package script (`%s`)" % (" ".join(words[:2]),), None
    first = words[0] if words else ""
    if first in _TASK_RUNNERS:
        return "a task runner (`%s`)" % (first,), None
    if "/" in first or first.endswith((".sh", ".bash", ".py")):
        return "a script file (`%s`)" % (first,), None
    if _PYTHON.match(first) and words[1:3] == ["-m", "pytest"]:
        return None, "pytest"
    if first in ("pytest", "jest", "vitest"):
        return None, first
    if first == "playwright" and words[1:2] == ["test"]:
        return None, "playwright"
    return None, None


def _named_failure_count(runner, text):
    """How many failures `runner` NAMED, one per failure, never deduplicated -
    the number its tally has to equal."""
    text = _ro.plain_text(text)
    if runner == "jest":
        # Past `summaryThreshold` jest prints every failure a second time
        # under this heading (captured with more suites than the threshold),
        # so only the bullets above it are counted.
        return len(jest_failures(_JEST_FAILURE_SUMMARY.split(text, 1)[0]))
    if runner == "vitest":
        return len(_VITEST_FAILED_TEST.findall(text))
    if runner == "playwright":
        return len(playwright_listed(text, "failed"))
    return len(_FAILURE_READERS[runner].findall(text))


def _stopped_early(runner, body):
    """The marker saying `runner` stopped before the suite finished, or None."""
    body = _ro.plain_text(body)
    if runner == "pytest":
        hit = _PYTEST_STOPPED.search(body)
        return hit.group(0) if hit else None
    if runner == "jest":
        hit = _JEST_PARTIAL.search(body)
        if hit and int(hit.group(1)) < int(hit.group(2)):
            return hit.group(0).strip()
    if runner == "vitest":
        hit = _VITEST_FILES.search(body)
        if hit and sum(int(n) for n in re.findall(r"\d+", hit.group(1))
                       ) < int(hit.group(2)):
            return hit.group(0).strip()
    return None


def _other_failures(runner, joined, body):
    """A non-pass state `runner` reported beside its named failures, or None."""
    body = _ro.plain_text(body)
    if runner == "jest":
        line = _JEST_SNAPSHOTS.search(body)
        for count, word in _JEST_SNAPSHOT_FAILS.findall(
                line.group(1) if line else ""):
            if int(count) > 0:
                return ("jest's `Snapshots:` summary reports %s %s "
                        "snapshot(s), which fails a run beside its test tally"
                        % (count, word))
    if runner == "playwright":
        flaky = sum(int(n) for n, word in _SUMMARY_PAIR.findall(joined)
                    if word == "flaky")
        if flaky > 0:
            return ("playwright also reported %d flaky test(s), which fail the "
                    "run when `failOnFlakyTests` is set - in the config, where "
                    "the command cannot show it, or on the command" % (flaky,))
        for count, word in _PLAYWRIGHT_UNFINISHED.findall(joined):
            if int(count) > 0:
                return "playwright also reported %s %s" % (count, word)
        stray = _PLAYWRIGHT_STRAY.search(body)
        if stray and int(stray.group(1)) > 0:
            return ("playwright also reported %s error(s) not a part of any "
                    "test" % (stray.group(1),))
    if runner == "vitest":
        errors = _VITEST_ERRORS.search(body)
        if errors and int(errors.group(1)) > 0:
            return ("vitest also reported %s unhandled error(s) in its "
                    "`Errors` summary" % (errors.group(1),))
    return None


def mute_ineligible(command, code, text, preamble=None, runners=None):
    """Why no mute may excuse this step, or None when one may.

    FAIL CLOSED, in the order the questions narrow: the step is ONE runner
    invocation (no wrapper, no shell separator beyond the manifest's own
    preamble); its output carries exactly ONE runner's summary; the command
    is a DIRECT call of that runner (`command_runner`) and not a package
    script, task runner or script file; that runner is on `MUTE_RUNNERS`; it exited with its failed-tests code; its failure
    tally equals the failures it named and it reported no other non-pass
    state; and it neither stopped early nor failed a coverage threshold.
    """
    runners = MUTE_RUNNERS if runners is None else runners
    body = _ro.plain_text(text)
    bare = _without_preamble(command, preamble)
    if wrapper_words(bare):
        return ("the step wraps other runs and reports one line for each, so "
                "the runner the names came from is not the whole step")
    if _SHELL_BREAK.search(bare) or "\n" in bare or "\r" in bare:
        return ("the command is more than one shell clause, so one runner's "
                "names cannot be the whole step")
    found = summary_readers(text)
    if len(found) != 1:
        return ("the output carries summaries from %s (%s) - not exactly "
                "one, so no one runner's names are the whole failure"
                % ("more than one runner" if found else "no runner",
                   ", ".join(n for n, _j, _w in found) or "none"))
    runner, joined, _words = found[0]
    kind, called = command_runner(bare)
    if kind:
        return ("the command runs %s, which can fail on something beside %s "
                "that prints no summary of its own" % (kind, runner))
    if called != runner:
        return ("the command is not a direct call of %s%s, so its exit and "
                "output are not that runner's alone"
                % (runner, " (it calls %s)" % (called,) if called else ""))
    expected = runners.get(runner)
    if expected is None:
        return ("%s is not on the allow-list of runners whose failed-tests "
                "exit was read off a real run" % (runner,))
    if code != expected:
        return ("%s exited %s, not %s - the failed-tests code it uses"
                % (runner, code, expected))
    words = _TALLY_WORDS.get(runner, ("failed",))
    tally = sum(int(n) for n, word in _SUMMARY_PAIR.findall(joined)
                if word in words)
    named = _named_failure_count(runner, body)
    if tally != named:
        return ("%s tallied %d failure(s) and named %d, so a failure no mute "
                "names is among them" % (runner, tally, named))
    other = _other_failures(runner, joined, body)
    if other:
        return other
    stopped = _stopped_early(runner, body)
    if stopped:
        return ("%s stopped early (%s), so the rest of the suite never ran"
                % (runner, stopped))
    coverage = _COVERAGE_FAILED.search(body)
    if coverage:
        return "a coverage threshold failed: %s" % (coverage.group(0).strip(),)
    return None


def mute_decision(step, text, entries, today, preamble=None, runners=None,
                  withheld=None):
    """`(honoured, refused, unmatched)` - the mutes that excuse this step, the
    ones that name one of its failing suites and may not, and the ones that
    named no path the runner blamed at all.

    `withheld` is `withheld_mutes`' answer: an entry whose `bugId` it holds
    is refused with that sentence as its `why`, exactly as an expired one
    is, whatever its `until` says.

    `honoured` is non-empty ONLY when the whole step is excused: a step
    with one failing file no live entry names fails exactly as it did before
    mutes existed, and saying half of it was muted would read as an excuse.
    The same holds for any step `mute_ineligible` refuses - a wrapper, a
    compound command, an unlisted runner, a failure beyond the named ones:
    every live entry is then refused with that reason. `refused` carries `why` - expired, an `until` that is not a day,
    or that reason - which is the line the terminal owes an operator whose
    mute did not hold.

    `unmatched` is filled only when a blamed file has no entry at all, and
    names every entry that matched no blamed file: the usual cause is a
    runner that prints paths relative to its own directory while the mute
    spells them from the repository root, and silence there reads as a mute
    that should have held.

    THE DAY IS `_manifest_vocab`'s, parsed and graded there, so the validator
    that warns about an expired mute and this runner that stops honouring it
    read one clock and one spelling of a date.
    """
    if step.get("exit") == 0 or step.get("outcome") or not entries:
        return [], [], []
    runner, named = _named_failures(text or "", step.get("command"))
    _name, raw, _source = _suite_candidates(text or "")
    if runner not in _FAILURE_READERS or not named or not raw:
        return [], [], []
    paths = _distinct(_norm(p) for p in raw)
    entries = [e for e in entries if isinstance(e, dict)]
    honoured, refused, uncovered = [], [], []
    for path in paths:
        live, stale = None, []
        for entry in entries:
            if _norm(entry.get("test")) != path:
                continue
            until = _vocab.mute_until(entry.get("until"))
            held_back = (withheld or {}).get(str(entry.get("bugId")))
            if held_back:
                stale.append(dict(_mute_record(entry), why=held_back))
            elif until is None:
                stale.append(dict(_mute_record(entry), why=MUTE_UNREADABLE))
            elif _vocab.mute_expired(until, today):
                stale.append(dict(_mute_record(entry), why=MUTE_EXPIRED))
            elif live is None:
                live = _mute_record(entry)
        if live is None:
            refused.extend(stale)
            if not stale:
                uncovered.append(path)
        else:
            honoured.append(live)
    unmatched = []
    if uncovered:
        unmatched = [_mute_record(e) for e in entries
                     if _norm(e.get("test")) not in paths]
    if len(honoured) < len(paths):
        return [], refused, unmatched
    beyond = mute_ineligible(step.get("command"), step.get("exit"), text,
                             preamble, runners)
    if beyond:
        return [], [dict(m, why=beyond) for m in honoured], []
    return honoured, [], []


def failed_steps(steps):
    """The steps that ran to completion and came back non-zero.

    A STEP WITH A NO-VERDICT OUTCOME IS NOT ONE OF THEM, and that exclusion is the
    point. A timed-out step's exit code is an artefact of the kill that stopped it
    - `-9`, or 124 where the platform gave nothing better - and counting it as a
    failure would report "your tests are red" about a suite that never finished.

    NOR IS A STEP A MUTE EXCUSED (`mute_decision`), and that one keeps its
    exit and its failing names on the step: the failure is recorded, and it
    does not make the run fail.
    """
    return [st["name"] for st in steps
            if st["exit"] != 0 and not st.get("outcome")
            and not st.get("muted")]


def run_status(steps, failed, ran_total, cancelled_by, refused, unattributable):
    """The run's one word, from what its steps did, what stopped it, what it
    rewrote, and what the tree already carried.

    PRECEDENCE, AND WHY IT IS THIS ORDER. `failed` sits ABOVE the no-verdict
    words deliberately: a step that ran and exited non-zero is a CERTAIN red, and
    reporting that as "timed out" downgrades a finding a reader can act on into
    one they have to reproduce first. Nothing is lost by the ordering, because
    every step keeps its own `outcome` - a run that failed AND timed out says both,
    one level down. That is the same rule `render` already follows for a gate that
    failed and also rewrote the tree: two facts, two sentences, never one.

    `no-checks` sits below `failed` for that reason and above `passed` for the
    opposite one - it is exit 0 and it is still not a verdict.

    AND THAT REASONING EXTENDS TO AN INTERRUPT, WHICH IS WHY `cancelled` SITS AT
    THE BOTTOM OF THE NO-VERDICT GROUP. A signal does not retract a measurement
    that already completed, so a run whose first step failed and whose second was
    cut short is still `failed` - and the same holds one step weaker for the other
    two: a step that timed out and a runner that never started are each a finding
    with a repair attached (raise the bound or fix the hang; fix
    `meta.buildCommands`, and do not burn a retry). `cancelled` is the ONLY word
    in this set that names no repair and says nothing whatever about the work
    under test - it is a fact about the operator - so anything that does name one
    outranks it. What it does not sit below is `no-checks`: a count of zero taken
    over a TRUNCATED run is not the "the gate ran and skipped everything" claim
    that word makes, and reading it as one would sign off a gate that never
    finished. `cancelledBy` travels on the run for the same reason every step
    keeps its `outcome` - the fact the precedence hides is still on the record.

    AND IT IS READ FROM A POSITIVE ZERO ONLY. `ran_total is None` means the runner
    does not report a count; it is not evidence that nothing ran, so it leaves the
    status alone. Spelling that `not ran_total` would merge the two.

    AND `gate-mutated` SITS AT THE VERY BOTTOM, DIRECTLY ABOVE `passed`, BECAUSE
    IT REPLACES THAT WORD AND NO OTHER. Its claim is "every command ran and
    came back green, and the gate rewrote files the work under test declares" - so
    the first half of it is exactly `passed`'s claim, and every word above denies
    that half: `failed` came back red, `no-checks` counted nothing, and the three
    no-verdict words never finished. Ranking the rewrite above any of them would
    swap a fact about whether the suite ANSWERED for a fact about the tree, and
    tell a reader checks ran when none did. Two of those cannot co-occur with it
    at all: an interrupted or timed-out run sets `mutated` to None one function
    over, because a torn-down process group makes the comparison a race.

    Nothing is lost at the bottom either, which is the same reason the ordering
    above is safe: `treeMutated`, `treeMutatedOwned` and `treeBasis` all travel on
    the result whatever this word comes out as, `render` prints the rewrite as its
    own sentence even when the gate also failed, and both rendering surfaces carry
    it as an observation mark beside the badge. What may never happen again is
    `passed`.

    AND `failed` IS THE ONLY WORD `unattributable` DISPLACES, which is where the
    objection to excusing a real failure lands: a red excused is a verdict nobody records and a retry
    nobody spends, so the excuse is allowed exactly where the red says nothing
    about the work - `unattributable_failure` is the whole of that judgement and
    holds both halves of it. Every more specific no-verdict word above still wins
    on a run that is also one of them: `could-not-run` here names a run whose red
    cannot be read, and `timed-out` names the step that was stopped at its bound,
    which is the finding with the repair attached.

    `cancelled_by`, `refused` AND `unattributable` HAVE NO DEFAULT. There is one
    production caller,
    and an argument nobody has to pass is an argument a later caller forgets -
    which would spell an interrupted run `passed` and lose it silently, exactly
    the way a `run_status` that could not see the tree once recorded `passed`
    over its own `GATE MUTATED THE TREE`. Missing is a
    TypeError; an empty `refused` is the caller SAYING the gate rewrote nothing it
    owns. `refused` is `attributed_mutations`' first half, never `treeMutated`
    itself - the foreign half is the one nothing can attribute and refusing
    on it is what halted correct runs.
    """
    outcomes = [st.get("outcome") for st in steps]
    if failed and not unattributable:
        return "failed"
    if TIMED_OUT in outcomes:
        return TIMED_OUT
    if CANNOT_RUN in outcomes:
        return CANNOT_RUN
    if failed:
        # Reached only through the guard on the arm above, so this is the excused
        # red and nothing else: the two words between them describe a run this
        # one does not, and a red that was never excused has already returned.
        return CANNOT_RUN
    if cancelled_by is not None:
        return CANCELLED
    if ran_total == 0:
        return "no-checks"
    if refused:
        return GATE_MUTATED
    return "passed"


def observed_step(name, command, code, text, facts, duration_ms, sweep_keep=(),
                  report_at=None):
    """One step's row, from what the runner returned and from nothing else.

    A FUNCTION BECAUSE A STEP IS RUN MORE THAN ONCE. A step the OS ended is run a
    second time, and the second attempt has to be read by exactly the rules the
    first was: a copy of this arithmetic beside the retry would be a second
    answer to "what did this step do", and the first thing to drift would be the
    signal classification the retry is keyed on.

    `command` IS THE GATE'S OWN DECLARATION AND STAYS IT on both attempts. Where
    a second attempt lowered a worker bound, what changed is a number inside that
    string, and `retryBasis` names the flag and both values - so the row keeps
    the command the manifest published, which is the only spelling
    `_evidence_io` may store verbatim, and the change is stated beside it rather
    than substituted for it.

    `report_at` is `report_failures`' `(cwd, started, home)`: on a red step
    whose output named no failing case, the JUnit report its argv names is
    read for them.
    """
    step = {"name": name, "command": command, "exit": code,
            "ran": ran_count(command, text),
            "durationMs": duration_ms}
    step.update(facts or {})
    # READ OFF THE `ran` THE ROW WILL CARRY, never off a copy taken before the
    # wrapper's facts landed: this word is a reading of that number, and a
    # reading taken from a different value than the one recorded beside it is
    # exactly the disagreement `measured_state` exists to make impossible. Above
    # the outcome arms below, and not among them, because it takes part in none
    # of them - it says what was measured, never what the run is worth.
    step["measured"] = measured_state(step["ran"])
    # ON EVERY STEP, PASSING ONES INCLUDED - the name `summary_reader` gave this
    # output, or `none` when it recognised no test runner's summary at all.
    # WRITTEN RATHER THAN LEFT ABSENT so that a step recorded BEFORE this field
    # existed (the key simply missing) stays distinguishable from one this gate
    # looked at and could not place: `_evidence_io.suite_keys` reads exactly that
    # difference. A wrapper's own line tally (`_STEP_WORDS`) is read by `ran`,
    # never by this - `pre-commit run --all-files` measures hooks, and a hook
    # list is not a suite whatever `ran` says it counted.
    step["suiteReader"] = summary_reader(text)[0] or "none"
    # WHAT A SWEEP PRINTED ABOUT ITS CASES, beside `ran` and never into it
    # (`_evidence_io.SWEEP_CASES_KEY` says why): absent for output that is not
    # the sweep's, so the key's presence is the claim that a sweep printed one.
    # `sweep_keep` IS THE TASK'S DECLARED TEST FILES on a task-scope run: a
    # full sweep prints more files than the row keeps, and the proof's own
    # file must not be the one the cut takes.
    swept = _ev.sweep_cases(text, sweep_keep)
    if swept is not None:
        step[_ev.SWEEP_CASES_KEY] = swept
    # WHERE A SWEEP'S TIME WENT, off the seconds its own rows printed and over
    # every row rather than the cut list above: the sentence names the longest
    # files, and a long file past the per-file bound is still one of them.
    # Measurement only - no outcome, status or verdict is read from it - and
    # absent when no row printed seconds, so its presence says one did.
    time_basis = _ev.sweep_time_basis(text)
    if time_basis is not None:
        step[_ev.SWEEP_BASIS_KEY] = time_basis
    # ...and which blocks: a staged suite's row prints its blocks' sum, which
    # cannot tell one long block holding the wall clock from many sharing it.
    blocks = _ev.sweep_block_times(text)
    if blocks is not None:
        step[_ev.SWEEP_BLOCKS_KEY] = blocks
    # ON ANY STEP, WHATEVER ITS EXIT - a flaky test is a doubt about a pass as
    # much as a detail of a failure. Absent when the runner named none, so the
    # key's presence is itself the claim that somebody reported one.
    flaky, flaky_basis = flaky_tests(text, _ev.MAX_FAILING)
    if flaky is not None:
        step["flaky"] = flaky
        step["flakyBasis"] = flaky_basis
    # THIS SITS BETWEEN THE TWO FOR A REASON. The wrapper's own facts
    # outrank it: a timed-out step was killed by OUR teardown, so its `-15` is
    # this process's signal and not the OS ending the run, and reading it here
    # would relabel every timeout as infrastructure. `never_started` below is an
    # inference off two numbers, so it comes after something the OS reported. The
    # signal and its basis ride on the step because that is where a per-step
    # observation belongs; the LEDGER needs no copy of either, since it already
    # records `exit` and `outcome` and a claim a row can be read for is not
    # cached twice (`_evidence_io.row_for` makes that argument for
    # `treeMutatedOwned`).
    if not step.get("outcome"):
        # THE STEP'S TEXT AND NOT ITS `ran`. What the arm has to know is
        # whether the runner reached its own last line, and `step["ran"]` answers
        # a different question one of whose two provenances is a line tally this
        # reader did. The COMMAND goes with it: a marker in the output of
        # a step that wraps other runners belongs to one of them, not to the
        # step.
        sig_name, sig_basis = ended_by_signal(step["exit"], text, command)
        if not sig_name:
            # The kill jest's report names and its exit status cannot.
            sig_name, sig_basis = jest_worker_signal(step["exit"], text,
                                                     command)
        if sig_name:
            step["outcome"] = CANNOT_RUN
            step["signal"] = sig_name
            step["signalBasis"] = sig_basis
    if not step.get("outcome"):
        # The command's own words for "I asked nothing". The basis rides on the
        # step and on the row; the row keeps the output's last lines too, in
        # the `failing` tail below, since a step with no verdict names no case.
        said = no_verdict_signature(step["exit"], text, command)
        if said:
            step["outcome"] = CANNOT_RUN
            step["outcomeBasis"] = said
    root = report_at[0] if report_at else None
    if not step.get("outcome"):
        # A sweep that died before grading anything, with nothing of the
        # project seen failing. Asked apart from `no_verdict_signature`, whose
        # guard is a report at the end of the run.
        said = sweep_died_unseen(step["exit"], text, command, root)
        if said:
            step["outcome"] = CANNOT_RUN
            step["outcomeBasis"] = said
    if not step.get("outcome"):
        # A red that names no failing check stays a red; the marker says why
        # its cause is open, and the drive reads it (`UNATTRIBUTED_KEY`).
        said = unattributed_red(step["exit"], text, command, root)
        if said:
            step[UNATTRIBUTED_KEY] = said
    # AFTER the wrapper's own facts, never instead of them: `_shell` observed the
    # failure to spawn directly, and an inference must not overwrite an
    # observation. No basis key is written beside this because the step already
    # carries both halves of it - `exit` and a `ran` of zero ARE the evidence,
    # and a second copy could disagree with them.
    if never_started(step["exit"], step["ran"], step.get("outcome")):
        step["outcome"] = CANNOT_RUN
    # ON A STEP THAT DID NOT COME BACK ZERO, AND ON NO OTHER. The claim is "here
    # is what went wrong in this step", and a green step has nothing to say under
    # it - so carrying anything there would put an arbitrary slice of a passing
    # runner's output into a committed row on every run this plugin ever records.
    # `fl6` is the allow case that holds that line, and it is the direction an
    # over-firing version of this breaks in.
    #
    # `exit` AND NOT `failed_steps`, deliberately wider by two members: a step
    # the OS killed and a step stopped at its bound both printed whatever they
    # got to, and that text is the only thing on the row that says how far they
    # got. They are not failures and nothing here calls them one - the word stays
    # `outcome`'s, and their tail (`progress_tail`) is an observation beside it,
    # taken only when no reader named a failing case.
    if step["exit"] != 0:
        step["failing"], step["failingBasis"] = failing_lines(
            text, _ev.MAX_FAILING, name, command)
        flows, flows_basis = maestro_failures(text, report_at,
                                              _ev.MAX_FAILING)
        if flows:
            got, got_basis = report_failures(command, report_at,
                                             _ev.MAX_FAILING)
            if got:
                step["failing"], step["failingBasis"] = got, got_basis
            else:
                step["failing"] = flows
                step["failingBasis"] = (
                    "%s; %s" % (flows_basis, got_basis) if got_basis
                    else flows_basis)
        if not step["failing"]:
            got, got_basis = report_failures(command, report_at,
                                             _ev.MAX_FAILING)
            if got:
                step["failing"], step["failingBasis"] = got, got_basis
            elif got_basis:
                step["failingBasis"] = "%s; %s" % (step["failingBasis"],
                                                   got_basis)
        if not step["failing"] and step.get("outcome"):
            tail, tail_basis = progress_tail(text, _ev.MAX_FAILING, name)
            if tail:
                step["failing"], step["failingBasis"] = tail, tail_basis
        # NEVER ON A `could-not-run` STEP. A killed jest worker's `FAIL`
        # header is not a failing TEST - `jest_worker_signal` already read
        # exactly that report and answered `could-not-run` with it, and
        # naming that suite here again would tell a failed-first fix task or
        # the derived gate's last-failed arm to grade a suite nothing
        # measured.
        if step.get("outcome") != CANNOT_RUN:
            suites, suites_basis = failing_suites(text)
            if suites is not None:
                step["failingSuites"] = suites
                step["failingSuitesBasis"] = suites_basis
    return step


def _gate_step(project, name, command, runner, timeout, reading):
    """`(step, text, named)` - one gate command run through `runner` and read:
    its row (`observed_step`), retried once when the OS ended it, its derived
    gap and its mutes settled; `text` the output of the attempt the row is,
    `named` the paths that output named (`files_named`). `reading` holds what
    `run_gate` reads every step against - `task`, `say`, `derived_check`,
    `muted`, `today`, `preamble` and `withheld`, as `run_gate` takes them,
    and `resources` with the `declared` steps: the machine resources the step
    holds (`step_resources`) for the length of its run, never while read.

    A FUNCTION BECAUSE TWO THREADS RUN STEPS: the red-first stage's beside
    the gate's (`_run_beside`), and each step is read by exactly these rules
    whichever ran it. A step torn down by its runner's stop event carries
    `TORN_DOWN` and is no measurement; the caller decides what it records."""
    task, say = reading["task"], reading["say"]
    sweep_keep = reading["sweep_keep"]
    held = step_resources(name, command, reading.get("resources"),
                          reading.get("declared") or ())
    with contextlib.ExitStack() as locks:
        try:
            waited = hold_resources(locks, project, name, held, say,
                                    reading.get("launch"))
        except OSError as exc:
            step = observed_step(
                name, command, 127,
                "could not run: resource lock for %s: %s" % (
                    ", ".join(held), exc),
                {"outcome": CANNOT_RUN}, 0, sweep_keep,
                (project, time.time(), os.path.expanduser("~")))
            return step, "", None
        step, text = _held_step(project, name, command, runner, timeout,
                                task, say, sweep_keep)
    if waited is not None:
        step["waited"] = waited
    return _read_step(step, text, name, reading)


def step_resources(name, command, held, declared):
    """The sorted resources step `name` holds under `executor.gateResources`
    (`held`, entry name -> resources): its own entry's, else - for a step
    derived from a declared entry, such as the affected suites - the entry in
    `declared` (`[(name, command)]`) whose command its own begins with."""
    held = held or {}
    if name in held:
        return held[name]
    words = (command or "").split()
    for pair in declared:
        entry, spelled = pair[0], pair[1]
        base = (spelled or "").split()
        if entry in held and base and words[:len(base)] == base:
            return held[entry]
    return ()


def hold_resources(locks, project, name, resources, say, launch=None):
    """Take each of `resources` on `locks` (an `ExitStack`) in the sorted
    order they come in, waiting while another run holds one; the wait record
    `{resource, seconds, holder}` - the last resource waited behind, and the
    seconds spent waiting for all of them - or None when none was held."""
    # The worktree's directory name, never its path: the text is read back
    # into a waiter's step record, which is committed.
    holder = "pid %d, step %s in %s" % (
        os.getpid(), name, os.path.basename(os.path.realpath(project)))
    waits = []

    def said(resource, behind):
        say("[run-test-gate] step %s waits for %s, held by %s"
            % (name, resource, behind))
    for resource in resources:
        got = locks.enter_context(_locks.resource_lock(
            project, resource, holder, on_wait=said, waiter=launch))
        if got is not None:
            waits.append(got)
    if not waits:
        return None
    return {"resource": waits[-1]["resource"],
            "holder": waits[-1]["holder"],
            "seconds": round(sum(w["seconds"] for w in waits), 3)}


def _held_step(project, name, command, runner, timeout, task, say,
               sweep_keep):
    """`(step, text)`: the step run and observed while its resources are held;
    its clock and its timeout both start here, after any wait."""
    step_started = time.monotonic()
    report_at = (project, time.time(), os.path.expanduser("~"))
    gated, task_note = gate_task_step(command, task, project)
    if task_note:
        say(task_note)
    code, text, facts = runner(project, gated, timeout)
    step = observed_step(name, command, code, text, facts,
                         _elapsed_ms(step_started), sweep_keep, report_at)
    # ONE SECOND ATTEMPT, AND ONLY FOR A STEP THE OS ENDED. The key read
    # here is `signal`, never the exit code: a non-zero exit beside an
    # end-of-run report is a measurement, and a re-run of a measurement
    # is a red rolled again until it comes back green. ONE report is the
    # exception, and it is `jest_worker_signal`'s: jest's summary after
    # workers it names as killed - EVERY failure one - is jest reporting
    # the kill, not a measurement of the suites that died, and a worker
    # killed for memory is exactly what a lowered bound is for (`jr1`
    # pins the halved bound). Nor does a timeout or a runner that never started reach
    # this - our own teardown is not the OS ending the run, and a
    # missing interpreter answers the same way however many workers it
    # is asked for. What a kill has that neither of those has is a cause
    # the command declares a bound for.
    #
    # THE SECOND ATTEMPT REPLACES THE ROW AND CARRIES THE FIRST ON IT.
    # Its exit, its count and its duration are the ones a reader acts
    # on, and they are the SECOND attempt's - so the thing that cannot
    # be recovered from any of them is that there was a first, which
    # signal ended it, and whether the bound moved between the two.
    if step.get("signal"):
        retry_started = time.monotonic()
        report_at = (project, time.time(), report_at[2])
        lowered, change = lowered_parallelism(command)
        code, text, facts = runner(
            project, with_gate_task(lowered or command, task, project),
            timeout)
        first = step
        step = observed_step(name, command, code, text, facts,
                             _elapsed_ms(retry_started), sweep_keep,
                             report_at)
        step["retriedAfterSignal"] = first["signal"]
        step["retryBasis"] = retry_note(first["signal"], change)
    return step, text


def _read_step(step, text, name, reading):
    """`(step, text, named)`: the observed `step` read against the rules every
    step is read by - its named paths, its derived gap, its mutes."""
    derived_check, withheld = reading["derived_check"], reading["withheld"]
    muted, today = reading["muted"], reading["today"]
    preamble = reading["preamble"]
    # NAMED ONCE, HERE, so both `step_named` below and the
    # derived-gate check just after read the SAME reading of this
    # step's own output - a second call could not disagree with this
    # one, but a caller that read it twice from two different lines
    # is exactly the kind of copy this file's own rule refuses.
    named_now = files_named(text)
    # THE STEP CARRIES A SORTED LIST, NEVER THE SET. `files_named`
    # answers with a set, which JSON cannot spell, and a step is
    # dumped whole by every `--json` path; every reader of
    # `step["named"]` only iterates it. `step_named` below keeps
    # the set for `shared_counts`, which never leaves this process.
    step["named"] = None if named_now is None else sorted(named_now)
    if derived_check and name == derived_check.get("entry"):
        gap = derived_step_gap(step, derived_check.get("tests"))
        if gap is not None:
            matched, total, missing = gap
            if matched < total:
                # A DERIVED RUN THAT DID NOT NAME EVERY LISTED SUITE
                # answered a narrower question than the phase
                # recorded, so its exit code is not this run's
                # verdict - `run_status` reads `could-not-run` off
                # `outcome` below exactly as it does for a kill or a
                # missing interpreter, and the repair is the same
                # shape: re-derive and re-run, not retry the task.
                #
                # A MARKER, NEVER A STRING MATCH ON `outcomeBasis`.
                # `_render_verdict` needs to know this gap fired
                # without re-parsing the sentence below out of
                # whatever else already sits on the step.
                step["derivedGap"] = True
                gap_reason = (
                    "DERIVED RUN NAMED %d OF %d LISTED SUITES: %s"
                    % (matched, total,
                       _output.some_of(missing, budget=SAMPLE_BUDGET)))
                # KEEP WHAT WAS ALREADY THERE. A signal, a no-verdict
                # signature or `never_started` graded this same step
                # first, and each of those is its own observation -
                # overwriting it with the gap's reason would erase
                # the one that actually explains why nothing ran.
                if step.get("outcome") != CANNOT_RUN:
                    step["outcome"] = CANNOT_RUN
                if step.get("outcomeBasis"):
                    step["outcomeBasis"] = (
                        step["outcomeBasis"] + "; " + gap_reason)
                else:
                    step["outcomeBasis"] = gap_reason
    # LAST, AFTER EVERY OUTCOME IS SETTLED: a mute excuses a measured
    # failure and nothing else, so a step any arm above graded
    # `could-not-run` is never one it may touch.
    honoured, refused, unmatched = mute_decision(
        step, text, muted, today, preamble, withheld=withheld)
    if honoured:
        step["muted"] = honoured
    if refused:
        step["muteRefused"] = refused
    if unmatched:
        step["muteUnmatched"] = unmatched
    return step, text, named_now


# --- the red-first stage, run beside the gate or ahead of it ------------------
# WHERE IT IS SAFE (`stage_alongside`), THE STAGE RUNS IN A THREAD OF ITS OWN
# WHILE THE GATE'S STEPS RUN IN THIS ONE, because run ahead of the gate its wall
# is added to the gate's. Beside the gate, and with its suites taken out of
# every step that can be spelled without them (`red_first_beside`), a green
# re-gate costs about the longer of the two. A red there still stands for the
# whole gate: it sets the gate's stop event, so the step in flight is torn down
# by its own runner (`_shell`'s `stop`) and no later step starts. A runner
# handed in by a caller has no stop to read - its step runs to its end and its
# answer is set aside. EVERYWHERE ELSE THE STAGE RUNS FIRST, in this thread,
# and a red there leaves every gate step unstarted: two runs in one checkout
# are only safe when neither keeps state in it, and only the plan's evidence
# can say that.
STOP_POLL_SECONDS = 0.2
# The fact a runner's step carries when its stop event tore it down: no
# measurement, never on a row - `run_gate` records the step as not run.
TORN_DOWN = "tornDown"


def _stopping(runner, stop, stoppable):
    """`runner` made to tear its step down when `stop` is set - the default
    `_shell` handed the event - or `runner` itself when it is a caller's,
    which takes none."""
    if not stoppable:
        return runner
    return lambda project, command, timeout=None: _shell(project, command,
                                                         timeout, stop=stop)


def _wait_out(worker):
    """Join `worker` in slices: a join with no bound is not interrupted by a
    stop signal on every platform this runs on."""
    while worker.is_alive():
        worker.join(STOP_POLL_SECONDS)


def _run_beside(stage, commands, one, runner, stoppable, alongside=True):
    """`{"stage", "gate", "red", "cancelled"}` - the red-first `stage` run in a
    thread beside the gate's `commands` when `alongside`, else in this thread
    before the first of them, each step through `one(name, command, runner)`.
    `stage` and `gate` are `[(name, command, got)]` in their own order, `got`
    `one`'s answer or None for a gate step the stage's red stopped before it
    started; `red` the stage steps that did not come back green
    (`pre_gate_stops`), in order; `cancelled` the stop signal's name when one
    arrived, else None.

    Every stage step runs, red or not, so a stopped row keeps each of them;
    the first red sets the gate's stop. An interrupt stops both: the step in
    flight on either side gets no entry, as `run_gate`'s interrupt rule says,
    and a stage that raised is raised here once both have stopped."""
    halt, gate_stop = threading.Event(), threading.Event()
    stage_ran, gate_ran, red, crashed = [], [], [], []
    beside = alongside and bool(stage)

    def stage_steps():
        # Only a stage beside the gate is stopped from the other thread.
        run = _stopping(runner, halt, stoppable and beside)
        for name, command in stage:
            got = one(name, command, run)
            if got[0].get(TORN_DOWN):
                return
            stage_ran.append((name, command, got))
            if pre_gate_stops(got[0]) is not None:
                red.append(name)
                gate_stop.set()

    def run_stage():
        try:
            stage_steps()
        except BaseException as exc:                           # noqa: BLE001
            # Re-raised in the caller's thread, where it is loud.
            crashed.append(exc)
            gate_stop.set()

    worker = threading.Thread(target=run_stage, name="red-first-stage")
    worker.daemon = True
    if beside:
        worker.start()
    # With no stage beside it nothing sets the gate's stop while a gate step
    # runs, so its runner is left as handed: a gate step pays for no polling
    # it could never need.
    run = _stopping(runner, gate_stop, stoppable and beside)
    cancelled = None
    try:
        # Ahead of the gate, in this thread: an interrupt or a raise inside it
        # takes the arms below exactly as one inside a gate step does.
        if stage and not beside:
            stage_steps()
        for name, command in commands:
            gate_ran.append((name, command, None if gate_stop.is_set()
                             else one(name, command, run)))
        _wait_out(worker)
    except KeyboardInterrupt as exc:
        cancelled = str(exc) or UNNAMED_SIGNAL
        halt.set()
        gate_stop.set()
        _wait_out(worker)
    except BaseException:
        halt.set()
        gate_stop.set()
        _wait_out(worker)
        raise
    if crashed:
        raise crashed[0]
    return {"stage": stage_ran, "gate": gate_ran, "red": red,
            "cancelled": cancelled}


def run_gate(project, commands, runner=None, owns=None, timeout=None,
             recorded=None, task_scope=False, keep_text=False,
             derived_check=None, muted=None, today=None, preamble=None,
             withheld=None, task=None, say=print, selection_started=None,
             dirty_excluded=None, pre_gate=None, red_first=None,
             red_first_held=None, red_first_alongside=False, sweep_keep=(),
             resources=None, launch=None, plan_entries=None):
    """Run each command bracketed by a working-tree snapshot; return the answer.

    A dict rather than an exit code, for `verify-invariants.py`'s reason: a
    function that only returned a verdict could not be tested without building a
    repository around it, and `runner` is the seam the cases drive.

    `derived_check` is `derived_gate_check`'s answer - the step named after
    `phase.testGateDerived.entry` must name every one of `.tests`, or its
    outcome is corrected to `could-not-run` before `failed`/`status` are
    ever computed from it, so a derived run that skipped a listed suite can
    never read as `passed` however green its own exit code came back.

    NOTHING HERE WRITES. The snapshot pair and the verdict are complete before the
    caller records anything, which is what keeps a recorder out of the measurement
    it is recording - an evidence file written inside this function would appear in
    the very `git status --porcelain` it is being judged by.

    `task_scope` is whether the work under test is one task, which is the only
    scope a gate can be too WIDE for (`suite_breadth`).

    `resources` is `executor.gateResources` as `gate_resources_setting`
    reads it (entry name -> resources); a step holding one runs only while it
    holds that resource's lock (`hold_resources`). None holds nothing.
    `plan_entries` is `plan_declared`'s answer: the entries a derived step may
    descend from beyond this run's own `commands`, read by `step_resources`.
    `launch` is the drive's launch token, which names the wait record a step
    keeps while it waits for one, so the drive reads that wait; None names it
    by this process's pid.

    `sweep_keep` is the test files a task-scope run's task declares
    (`declared_test_files`): a sweep step's per-file counts keep them past the
    row's cut (`_evidence_io.sweep_cases`). Empty for every other scope.

    `keep_text` IS OFF BY DEFAULT AND COSTS NOTHING WHEN IT IS: an ordinary
    run reads a step's output to decide what happened and lets Python free
    it, exactly as it always has. `--own` is the one caller that needs every
    line of it AFTER this function returns - for a local log file, never for
    the row this run does not write - so it is asked for by name rather than
    kept on every run on the chance somebody wants it. `res["stepText"]` is
    ALWAYS on the row, `None` unless `keep_text` asked - the same shape
    `cancelledBy` already uses, and for the reason spelled beside that key
    below: a value written only conditionally, on a separate line, would
    change WHICH AST NODE this function returns, and this function's own
    return is what a producer/consumer scan (`_deps.dict_key_contracts`)
    reads to know this dict exists at all. When it is a list, it is
    `[(name, text)]` for every step that ran, in order, text UNREDACTED:
    the log this feeds is never committed.

    `muted` is `meta.muted` as the manifest holds it; `today` is the day an
    expiry is graded against, and None asks `_manifest_vocab.mute_today`
    rather than choosing a clock here. `preamble` is `meta.nodePreamble`,
    read off a command before the one-runner rule asks about separators.
    `withheld` is `withheld_mutes`' `{bugId: why}`, the mutes this run may
    not honour whatever their `until`.
    `res["muted"]` is every mute that excused a step, `[]` when none did.
    `task` is the task a task-scope run grades, or None: each command is run
    through `gate_task_step`, which is how the plan's own `gate` step learns
    whose gate it is grading, while the row keeps the declared command. A step
    that runs another copy of `audit-status.py` is run as declared and `say`
    gets one line, once per step, that the exemption was not applied.
    `selection_started` is the caller's `time.monotonic()` reading from when it
    began choosing what to run; `res["selectionMs"]` is the time from it to the
    reading `durationMs` starts from - taken after this function's own reading
    of the tree before the first command, so that reading is in the selection -
    and None when no caller timed a selection.

    `res[RECORDER_HELD_KEY]` is whether the tree held a write of the recorder's
    own (`recorded`) before the first command - read off the same snapshot -
    and None when no `recorded` was given or git could not describe the tree.
    `dirty_excluded` leaves those paths out of the dirty digest too: a base run
    alone passes it (`_run_base_of`), whose tree carries the recorder's writes
    on purpose and is the base commit apart from them.

    `pre_gate` is `pre_gate_stage`'s `(name, command, problem)`, or None: its
    command is run first, as a step like any other, and when that step does
    not come back green (`pre_gate_stops`) every one of `commands` is recorded
    as not run (`not_run_step`) instead of run. With no command, the step is
    recorded as one that could not run, its basis `problem`, and `commands`
    run as they would.

    `red_first` is `red_first_stage`'s `[(name, command)]`: run after the
    pre-gate - in a thread beside `commands` when `red_first_alongside`
    (`stage_alongside`'s word that the two cannot share state), and ahead of
    them otherwise (`_run_beside`), so a caller that says nothing gets the
    order that is never wrong. When any of them does not come back green
    (`pre_gate_stops`), the gate step in flight is torn down - ahead, none has
    started - and every one of `commands` is recorded as not run, stopped by
    the first red; when all of them do, each not named in `red_first_held`
    leaves `steps` and is `res["redFirstStage"]`, so the steps, their counts
    and the verdict are `commands`' own. `red_first_held` names the stage
    steps whose suites `commands` were narrowed to run without
    (`red_first_beside`): green, they stay steps of the row, at the head where
    a red one stands, since their answer is part of the gate's. `[]` when no
    stage ran green or every green one is held - a red one is in `steps`,
    where its red is.
    """
    # Only the default runner reads a stop event (`_stopping`).
    stoppable = runner is None
    runner = runner or _shell
    leaned = set(red_first_held or ())
    today = _vocab.mute_today() if today is None else today
    before = _tree_stamp.porcelain(project)
    # PRE-EXECUTION, and the placement is load-bearing: a fix-in-place gate
    # rewrites the very files it checks, so a fingerprint taken after the run
    # would describe what the gate PRODUCED rather than what it was asked to
    # judge. Both digests are spent from `before`, above the first command.
    # `recorded` is the paths the recorder writes (`_evidence_io.recorded_paths`),
    # left out of the scope digest because the pointer lands in one of them after
    # this is taken; `commit-task-work` grades the row with the same set.
    state = _tree_stamp.tested_state(project, owns, before, excluded=recorded,
                                     dirty_excluded=dirty_excluded)
    held = recorder_held(before, recorded)
    started = time.monotonic()
    # One clock, read at the one origin both figures share: the selection ends
    # exactly where `durationMs` begins, so neither holds any of the other.
    selection = (None if selection_started is None
                 else int((started - selection_started) * 1000))
    # THE WALL CLOCK BESIDE THE MONOTONIC ONE, and both are needed for different
    # questions. `started` measures how long this run took and is immune to a
    # clock that moves under it; `started_at` says WHEN it was happening, which
    # is the only thing an overlap question can be asked with -- a monotonic
    # reading cannot be compared against another process's.
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    # THE OUTPUT OF STEPS THAT ANSWERED, and nothing else, is what the coverage
    # question reads: a step that never reached a verdict printed a diagnostic,
    # and `files_named` read `/bin/sh` out of one as a path the run exercised.
    steps, texts = [], []
    # STRICTLY PARALLEL TO `steps`, which `texts` is not: it skips every step
    # that never answered. `shared_counts` indexes one list by the other, and a
    # list that can be off by one is a list that would attribute one step's
    # paths to another.
    step_named = []
    # STRICTLY PARALLEL TO `steps` TOO, and unlike `texts` it skips NOTHING -
    # `--own`'s log is meant to hold every step's whole output, verdict or
    # not, which is the one thing the bounded render never shows at all.
    # Built only when asked (`keep_text`): an ordinary run has nowhere this
    # would go and no reason to hold every byte of every step in memory for
    # the length of the run.
    step_text = [] if keep_text else None
    cancelled_by = None
    followers, followers_unread = [], 0
    stage = list(red_first or [])
    reading = {"task": task, "say": say, "derived_check": derived_check,
               "muted": muted, "today": today, "preamble": preamble,
               "withheld": withheld, "sweep_keep": sweep_keep,
               "resources": resources,
               "declared": list(commands) + list(plan_entries or ()),
               "launch": launch}

    def one(name, command, run):
        return _gate_step(project, name, command, run, timeout, reading)
    # Set once the pre-gate's own step has stopped the gate: the sentence
    # every step after it is recorded under, never run, and the step that
    # stopped it.
    stopped, stopper = None, None
    pre_ran, beside = [], {"stage": [], "gate": [], "red": []}
    try:
        if pre_gate is not None and pre_gate[1] is not None:
            got = one(pre_gate[0], pre_gate[1], runner)
            pre_ran.append((pre_gate[0], pre_gate[1], got))
            came_back = pre_gate_stops(got[0])
            if came_back is not None:
                stopped = PRE_GATE_NOT_RUN % (pre_gate[0], came_back)
                stopper = pre_gate[0]
    except KeyboardInterrupt as exc:
        # THE ONE THING THE INTERRUPT PATH DOES IS LET THE ROW BE WRITTEN. The
        # child's group is already gone - `_shell`'s own `except BaseException`
        # tears it down before re-raising, which is why the exception arrives here
        # with nothing still running - and what was missing was a verdict and a
        # write. So the exception is turned into a fact ON THE RESULT and the
        # function returns normally; `main` records it, and NOTHING HERE COMMITS.
        # Git durability arrives later, at the `/audit:resume` sweep. A commit made
        # while stopping is a half-made one nobody reviewed, on the one path where
        # nobody is going to look.
        #
        # THE STEP THAT WAS IN FLIGHT GETS NO ROW, and the steps after it get none
        # either. It reported nothing, so a row for it would be a fabricated entry
        # in the one record that exists to be true; `status` is what says the list
        # is short. `_run_beside` keeps the same rule for the stage and the gate.
        #
        # AND THE CATCH IS `KeyboardInterrupt`, NOT `BaseException`. `_shell` needs
        # the wide arm because its job there is teardown, which every escape owes;
        # this one assigns a MEANING, and calling a `MemoryError` or a `SystemExit`
        # "cancelled" would be the silent mislabel the rest of this file exists to
        # prevent. Anything else still escapes, loudly.
        cancelled_by = str(exc) or UNNAMED_SIGNAL
    if cancelled_by is None and stopped is None:
        beside = _run_beside(stage, list(commands), one, runner, stoppable,
                             alongside=red_first_alongside)
        cancelled_by = beside["cancelled"]
    stage_red = beside["red"]
    if pre_gate is not None and pre_gate[1] is None:
        laid = [(pre_gate[0], None, not_run_step(pre_gate[0], None,
                                                 pre_gate[2]))]
    else:
        laid = list(pre_ran)
    if stopped is not None:
        laid += [(name, command, not_run_step(name, command, stopped,
                                              stopped_by=stopper))
                 for name, command in stage + list(commands)]
    # A STAGE THAT RAN WHOLE AND GREEN IS NO STEP OF THE GATE - unless the gate
    # leaned on it (`red_first_held`): a step its suites were taken out of did
    # not run them, so the stage's answer is that step's other half and stays a
    # step of the row. One the gate ran again leaves the parallel lists, so the
    # counts, the coverage and the verdict below are the gate's steps' alone. A
    # stage that stopped the gate, or was cut short, stays a step of the row,
    # so what it printed is the row's.
    whole_green = (stage and not stage_red
                   and len(beside["stage"]) == len(stage)
                   and all(got[0].get("exit") is not None
                           for _n, _c, got in beside["stage"]))
    green_stage = []
    for name, command, got in beside["stage"]:
        if whole_green and name not in leaned:
            green_stage.append(got[0])
            continue
        laid.append((name, command, got))
    # A RED STAGE STANDS FOR THE WHOLE GATE: every gate step is recorded as not
    # run, stopped by the stage's first red - the one torn down in flight and
    # the one never started under one sentence, the one that answered before
    # the red came back under its own, its answer set aside.
    torn = []
    for name, command, got in beside["gate"]:
        if not stage_red:
            laid.append((name, command, got))
            continue
        answered = got is not None and not got[0].get(TORN_DOWN)
        if got is not None and not answered:
            torn.append(name)
        unrun = RED_FIRST_NOT_RUN if red_first_alongside \
            else RED_FIRST_NOT_STARTED
        why = (RED_FIRST_SET_ASIDE % (", ".join(stage_red), got[0].get("exit"))
               if answered else unrun % (", ".join(stage_red),))
        laid.append((name, command, not_run_step(name, command, why,
                                                 stopped_by=stage_red[0])))
        if answered:
            # A follower is owed by whatever step printed its line.
            owed, unread = _ev.followers_in(got[1])
            followers.extend(f for f in owed if f not in followers)
            followers_unread += unread
    for name, _command, got in laid:
        if isinstance(got, dict):
            steps.append(got)
            step_named.append(None)
            if step_text is not None:
                step_text.append((name, ""))
            continue
        step, text, named_now = got
        steps.append(step)
        # The attempt that ANSWERED, if one did: a retried step's first
        # attempt was ended by a signal, so only the second can speak here.
        if not step.get("outcome"):
            texts.append(text or "")
        if step_text is not None:
            step_text.append((name, text or ""))
        # APPENDED WITH THE ROW AND NEVER BEFORE IT, so the two lists cannot
        # come apart. Scraped per step rather than sliced out of the joined
        # text below, because which STEP printed a path is the whole
        # question here and the join throws that away.
        step_named.append(named_now)
        # A follower is owed by whatever step printed its line, answered or
        # not: the drive regenerates it from the record this run writes.
        owed, unread = _ev.followers_in(text)
        followers.extend(f for f in owed if f not in followers)
        followers_unread += unread
    after = _tree_stamp.porcelain(project)
    interrupted = (cancelled_by is not None
                   or any(st.get("outcome") == TIMED_OUT for st in steps))
    if torn and not interrupted:
        # Torn down by the red-first stage's red, as a timeout tears one down.
        mutated = None
        basis = ("a step was torn down when the red-first stage came back "
                 "red (%s), so a tree comparison would be a race"
                 % (", ".join(torn),))
    elif interrupted:
        # A torn-down group is not a stopped one: a descendant that escaped the
        # kill keeps writing, so comparing the two snapshots would be a race whose
        # answer changes with timing. `porcelain` already refuses to call a tree
        # it cannot describe clean; this is the same refusal, one cause over.
        mutated = None
        basis = "the run was interrupted, so a tree comparison would be a race"
    elif before is None or after is None:
        mutated = None
        basis = "git could not describe the tree, so mutation is UNKNOWN"
    else:
        mutated = sorted(after - before)
        basis = "git described the tree before and after"
    owned_changes, foreign_changes, own_basis = classify_mutations(mutated, owns)
    if mutated:
        # Appended to `treeBasis` rather than given a key of its own, because the
        # ledger, the report and the panel all render THAT string already: a
        # fourth field would reach the terminal and none of the three surfaces
        # where a committed row is read.
        #
        # AND ONLY WHERE SOMETHING MOVED. "0 of 0 changed path(s) are declared"
        # is a basis with no claim under it, which this file's own rule calls
        # noise - and it would be on the overwhelming majority of rows.
        basis = "%s; %s" % (basis, own_basis)
    named = files_named("".join(texts)) if texts else None
    overlap, cbasis = coverage(owns, named, task_scope=task_scope,
                               reached=bool(texts) or not steps)
    # THE TOTAL IS THE SIZE OF THE GATE AND NOT THE SIZE OF ITS RUNS. A
    # plain sum over the steps reported one suite twice as twice as much
    # assurance, which is the reading that concealed a duplicated command for a
    # whole audit. `shared_counts` decides what may be added; `additive_total`
    # does the adding, so the decision and the arithmetic cannot disagree.
    shared = shared_counts(steps, step_named)
    ran_total = additive_total(steps, shared)
    failed = failed_steps(steps)
    # THE VERDICT READS THE SAME LIST THE VERDICT LINE REFUSES ON. `render` and
    # `--json` take the other half of this pair; before this the status word took
    # neither and could only ever say `passed` over a gate that had rewritten its
    # own subject.
    refused, _reported = attributed_mutations(mutated, owned_changes,
                                              foreign_changes)
    # OFF `before`, NEVER OFF `mutated`. The bracket above answers what moved
    # DURING the run and the reported row's answer to that was `[]`; the paths
    # that broke that gate were already dirty when the first command started, and
    # `before` is the only snapshot that holds them.
    not_attributable, attribution = unattributable_failure(failed, ran_total,
                                                           before, owns, named)
    return {"steps": steps, "testedState": state,
            "treeMutated": mutated, "treeBasis": basis,
            # THE FULL SET STAYS `treeMutated`, and the split is additive: the
            # ledger keeps recording every path that moved, so nothing a reader
            # could have seen before this is lost, and a consumer that never
            # heard of the split reads exactly what it read before.
            "treeMutatedOwned": owned_changes,
            "treeMutatedForeign": foreign_changes,
            "ranTotal": ran_total, "countsBasis": counts_basis(steps, shared),
            # THE PARTS, SO THE TOTAL IS NEVER THE ONLY THING ON OFFER. The
            # basis above carries the same finding as a sentence for the three
            # surfaces that render it; this is the structured half, for `--json`
            # and for `render`, which prints each group beside the steps it is
            # about. `[]` on the ordinary run, not None: nothing was undecided,
            # which is a measurement rather than a missing one.
            "sharedCounts": shared,
            "durationMs": _elapsed_ms(started),
            "startedAt": started_at,
            # None when no caller timed a selection, so the row omits it.
            "selectionMs": selection,
            # THE PATHS AND THE SENTENCE TRAVEL TOGETHER OR NOT AT ALL. Both are
            # None on the ordinary run, which is this file's shape for a claim
            # nobody is making: a basis with no claim under it is noise, and a
            # verdict word with no basis beside it is the thing this whole file
            # exists to prevent.
            "notAttributable": not_attributable,
            "attributionBasis": attribution,
            "status": run_status(steps, failed, ran_total, cancelled_by,
                                 refused, not_attributable),
            # ALWAYS PRESENT, None WHEN NOTHING STOPPED THE RUN - the shape
            # `treeMutated` and `overlap` already use. A key that appeared only on
            # an interrupted run could not be told from a build that does not
            # write it, which is the reading that would let a `cancelled` row
            # arrive with no basis at all.
            "cancelledBy": cancelled_by,
            "overlap": overlap, "coverageBasis": cbasis,
            # ALWAYS PRESENT TOO, None UNLESS `keep_text` ASKED - the SAME
            # shape as `cancelledBy` and for the same reason: a key that
            # appeared on the literal only when a caller opted in could not
            # be told apart, by anything that scans this function's OWN
            # return statement (`_deps.dict_key_contracts`'s producer scan
            # included), from a key this function never writes at all. An
            # `if:` guard building the key on a separate line would make
            # this return a `Name` rather than a `Dict` node and drop
            # `run_gate` out of that scan in silence - the exact failure
            # the scan exists to catch, turned against its own subject.
            "stepText": step_text,
            # `[]` WHEN NOTHING WAS EXCUSED, the shape `sharedCounts` uses: a
            # run with no mute to honour measured that, it did not skip it.
            "muted": _distinct_records(m for st in steps
                                       for m in (st.get("muted") or ())),
            "followersOwed": followers, "followersUnread": followers_unread,
            # `RECORDER_HELD_KEY`, spelled out: this literal is what the
            # producer scan reads to know the key exists.
            "recorderHeld": held,
            # `[]` WHEN NO RED-FIRST STAGE RAN GREEN: a red one is in `steps`,
            # and so is a green one the gate leaned on (`red_first_held`).
            # NOT `redFirst`: that is the name of the filed return's TDD block,
            # which every other reader of a task takes, and a `--json` consumer
            # reading this key must not be able to mistake one for the other.
            "redFirstStage": green_stage,
            "failed": failed}


def _quiet_step(step):
    """True when a step's own line would say nothing past "it passed".

    Exit 0, no no-verdict outcome, no failing detail, no retry and no flaky
    test named: that is
    the whole of what a plain-pass line carries, and the totals `render`
    already prints once for the whole run say the same thing. A step missing
    any one of those stays on the quiet form's output, because each is a fact
    a plain pass does not have.
    """
    return (step["exit"] == 0 and not step.get("outcome")
            and step.get("failing") is None and not step.get("retryBasis")
            and not step.get("flaky"))


def _render_steps(res, out, quiet):
    """The per-step lines, shared by `render` and `render_quiet`.

    `quiet` drops the line for a step `_quiet_step` calls a plain pass; every
    other step prints exactly as the loud form always has, because a step
    carrying a failure, a no-verdict outcome or a retry is not the inventory
    line either form is for.
    """
    for step in res["steps"]:
        if quiet and _quiet_step(step):
            continue
        if _ev.step_repeated(step):
            # NOTHING RAN FOR IT HERE, so it prints no duration and no count
            # of its own - only the verdict it copies and where from.
            out("  %-12s exit %-3s %10s  repeated from run %s, not run here"
                % (step["name"], step.get("exit"), "(repeated)",
                   (step[_ev.STEP_REUSED_KEY] or {}).get("runId")))
            for line in step.get("failing") or ():
                out("      %s" % (line,))
            continue
        if step["exit"] is None:
            # NOTHING RAN FOR IT AT ALL (`not_run_step`): no exit, no time and
            # no count to print, only why.
            out("  %-12s exit %-3s %10s  %s" % (
                step["name"], "-", "(not run)",
                step.get("outcomeBasis") or "no basis was recorded"))
            continue
        ran = step["ran"]
        # WHAT THE STEP COST, ON THE STEP'S OWN LINE AND NOT AS A TOTAL (P46.5).
        # `durationMs` has been recorded per step and for the run since this
        # script existed, and the terminal printed neither - so "where does the
        # time go" needed somebody to decide to go and measure it, and a gate
        # running one suite twice looked exactly like a gate running two. Per
        # step and right-aligned in a column of its own, because the reading
        # that matters is one step against another.
        took = human_duration(step.get("durationMs"))
        out("  %-12s exit %-3d %10s  %s"
            % (step["name"], step["exit"], took or "(not timed)",
               "%d check(s) ran" % ran if ran is not None
               else "check count not knowable from this runner"))
        # UNDER THE STEP AND NOT UNDER THE VERDICT, because this is a per-step
        # fact and the step's own line is the only place it needs no attribution
        # written beside it. It also leaves the verdict banners below unbroken:
        # `reference/orchestrator.md` keys its arms on those literal lines, so a
        # dump interleaved among them changes a surface another document reads.
        #
        # RAW, where the row's copy is redacted. A terminal belongs to the
        # operator whose machine the paths name, and a path rewritten to the
        # outside token is one they cannot open; the committed file is the
        # surface where the opposite holds.
        if step.get("failing") is not None:
            for line in step["failing"]:
                out("      %s" % (line,))
            out("      basis: %s" % (step["failingBasis"],))
        if step.get(UNATTRIBUTED_KEY):
            out("      no failing check named: %s" % (step[UNATTRIBUTED_KEY],))
        for mute in step.get("muted") or ():
            out("      muted: %s failed (bug %s, until %s)"
                % (mute["test"], mute["bugId"], mute["until"]))
        for mute in step.get("muteRefused") or ():
            out("      muted: %s failed (bug %s), muted until %s - %s, so this "
                "failure blocks" % (mute["test"], mute["bugId"], mute["until"],
                                    mute["why"]))
        for mute in step.get("muteUnmatched") or ():
            out("      muted: the mute on %s (bug %s) matches no path the runner "
                "named - it named: %s"
                % (mute["test"], mute["bugId"],
                   _output.some_of(step.get("failingSuites") or [],
                                   budget=SAMPLE_BUDGET)))
        for name in step.get("flaky") or ():
            out("      flaky: %s" % (name,))
        if step.get("flaky"):
            out("      basis: %s" % (step["flakyBasis"],))


def _render_verdict(res, out):
    """Everything past the per-step lines: shared by `render` and
    `render_quiet` so the verdict itself can never be one form's alone. A
    quiet run is a second spelling of one run and not a second run - only the
    step inventory above this differs between the two.
    """
    # THE STATEMENT THAT NOTHING HERE COULD TELL A SUITE FROM A HOOK LIST,
    # above every other line this function prints - a caller reading a green
    # verdict off a lint-only gate that excluded its one test entry should not
    # have to open the ledger to learn that nothing here ran a suite at all.
    # `suiteReader`, NEVER `measured`: a `pre-commit`-shaped step that measured
    # real hook counts is not a test suite, which is exactly the conflation
    # `suiteReader` exists to refuse. A STATEMENT, not a refusal -
    # `GATE GREEN` still prints under it, and `reference/orchestrator.md`'s
    # banners are unchanged. `excludedGateKeys` is computed once in `main`
    # (the one arithmetic `phase_gate_default` owns) and carried on `res`,
    # never re-derived here from a re-opened manifest.
    excluded_keys = res.get("excludedGateKeys")
    if excluded_keys:
        steps = res.get("steps") or []
        if steps and not any(st.get("suiteReader", "none") != "none"
                             for st in steps):
            out("PHASE GATE RAN NO SUITE: the counts reader recognised no "
                "test runner's summary in any step (%s); meta.phaseGate."
                "exclude declares %s out of this gate"
                % (_output.some_of([st.get("name") for st in steps]),
                   _output.some_of(excluded_keys)))
    # THE PARTS, PRINTED WHERE THE TOTAL IS READ (P46.5). Above the verdict
    # banners and below the steps, because this is a statement about the steps
    # and `reference/orchestrator.md` keys its arms on the banner literals - a
    # line interleaved among those changes a surface another document reads.
    # NEITHER LINE IS A REFUSAL. `GATE GREEN` is still green with a duplicated
    # step in it: the duplication costs wall clock and exposure to flakiness,
    # and neither is evidence about the work under test. What it corrects is the
    # NUMBER, which was the thing being read as assurance.
    for grp in (res.get("sharedCounts") or ()):
        if grp["verdict"] == SAME_SUITE:
            out("SAME SUITE COUNTED ONCE: %s each reported %d check(s) over the "
                "same suite file(s) - %s - so the total below holds that count "
                "ONCE. A second command over the same suite can only agree with "
                "the first or be flaky, so it adds no assurance while doubling "
                "what a nondeterminism in that suite costs."
                % (", ".join(grp["names"]), grp["ran"],
                   _output.some_of(grp["files"], budget=SAMPLE_BUDGET)))
            manifest_path = res.get("manifestPath")
            if manifest_path:
                phase_id = res.get("subject")
                # EVERY ARGUMENT SHELL-QUOTED: a manifest path with a space in
                # it split into two words, and the printed command then named
                # a plan that does not exist. `shlex.quote` leaves a plain word
                # as it was, so the ordinary line reads unchanged.
                for name in grp["names"][1:]:
                    out('  remedy: python3 '
                        '"${CLAUDE_PLUGIN_ROOT}/scripts/manifest/audit-task.py"'
                        ' retarget %s --gate-drop %s '
                        '%s' % (shlex.quote(str(phase_id)), shlex.quote(name),
                                shlex.quote(manifest_path)))
        else:
            out("SAME COUNT, SAME SUITE NOT ESTABLISHED: %s each reported %d "
                "check(s), and %s named no suite file - so nothing here can "
                "compare what they ran. They MAY be one suite run twice; the "
                "total below ADDS them, which makes it an upper bound until "
                "somebody looks."
                % (", ".join(grp["names"]), grp["ran"],
                   _output.some_of(grp["silent"], budget=SAMPLE_BUDGET)))
    # ABOVE THE VERDICT AND NOT BESIDE THE STEP, because the reader this is for
    # is the one who scrolls to the banner. A retried step's own line carries the
    # exit, the count and the duration of the attempt that answered, and every
    # one of those reads as an ordinary measurement - so a run that comes back
    # `GATE GREEN` with nothing here would tell a reader the gate answered, when
    # what happened is that it was killed and then asked under a different bound.
    # The banner literals `reference/orchestrator.md` keys its arms on are left
    # unbroken, which is why this sits here rather than among them.
    for st in res["steps"]:
        if st.get("retryBasis"):
            out("RETRIED AFTER A SIGNAL: %s - %s" % (st["name"],
                                                     st["retryBasis"]))
    code = E_OK
    # THE SAME LIST THE STATUS WORD READS: the verdict line and
    # the record disagreeing about one run is the fault this file keeps being
    # repaired for, and `GATE RED` over a run whose row says `could-not-run` is
    # exactly that shape with the halves swapped.
    excused = res.get("notAttributable")
    if res["failed"] and not excused:
        out("GATE RED: %s" % ", ".join(res["failed"]))
        for line in base_red_lines(res.get(_ev.BASE_RED_KEY)):
            out(line)
        for line in step_time_lines(res.get(_ev.STEP_TIME_KEY)):
            out(line)
        code = E_FAIL
    # THE NO-VERDICT WORDS HAD NO ARM HERE AT ALL, and that was worth finding
    # before the count vocabulary widened to add these two members: with
    # `failed` empty, `treeMutated`
    # empty and `ranTotal` unknowable, a run whose step never STARTED fell all the
    # way through to `GATE GREEN` and exit 0. `run_status` had said `could-not-run`
    # the whole time and this function printed the opposite of it. Widening the
    # count without these two arms would have turned an exit-48 sandbox failure
    # from a false red into a false GREEN, which is strictly the worse of the two.
    # THE BANNER IS THE CLASS AND THE SENTENCE UNDER IT IS THE MEMBER, and
    # that division is load-bearing rather than cosmetic. `reference/
    # orchestrator.md` keys its infrastructure arm on this literal by name -
    # "`GATE COULD NOT RUN` is not the task's failure ... do NOT spend a retry" -
    # so a kill printed under a banner of its own would be a line the document
    # has never heard of, and an orchestrator following the document would fall
    # through to "gates RAN and are red" and burn all three `maxAttempts` on
    # something no code change can fix. That is the consequence chain this fault
    # is really about, so the fix has to reach the EXISTING rule rather than
    # invent a second one.
    #
    # AND THE MEMBER SENTENCE HAD TO SPLIT ANYWAY, because the old one was false
    # of half its own class: "never got as far as a check" is not true of a suite
    # the kernel killed mid-run, and "fix `meta.buildCommands`" is not the repair
    # a kill needs.
    killed = [st for st in res["steps"]
              if st.get("outcome") == CANNOT_RUN and st.get("signal")]
    # A step a red pre-gate stopped before it started is that red's cost, said
    # on its own line above, and never this banner's: the banner's repair is
    # the runner's, and the red is the task's.
    unstarted = [st["name"] for st in res["steps"]
                 if st.get("outcome") == CANNOT_RUN and not st.get("signal")
                 and not st.get("stoppedBy")]
    stalled = [st["name"] for st in res["steps"]
               if st.get("outcome") == TIMED_OUT]
    # THE THIRD MEMBER REACHES THE BANNER THE DOCUMENT ALREADY KEYS ON, which is
    # the whole of how it costs no retry: `reference/orchestrator.md` keys its
    # infrastructure arm on this literal - "`GATE COULD NOT RUN` is not the
    # task's failure ... do NOT spend a retry" - so a member printed under a
    # banner of its own would be a line that document has never heard of, and an
    # orchestrator following it would fall through to "gates RAN and are red" and
    # burn every `maxAttempts` on a tree state no code change fixes. Nothing here
    # touches `attempts`: this script never has, the signal member did not either,
    # and a second convention for the same decision is one that can disagree.
    #
    # AND IT IS A RUN-LEVEL MEMBER WHERE THE OTHER TWO ARE A STEP'S. The steps
    # that went red really did exit non-zero and each one's row still says so;
    # what cannot be attributed is the run, because the fact that excuses it is a
    # fact about the TREE the whole run was measured against.
    if unstarted or killed or excused:
        out("GATE COULD NOT RUN: %s reached no verdict. That is an "
            "INFRASTRUCTURE failure and not this work's, so it is not a red "
            "suite and must not be recorded as one. Fix the runner and re-run; "
            "do not spend a retry on the task."
            % (", ".join(unstarted + [st["name"] for st in killed]
                         + (res["failed"] if excused else [])),))
        if excused:
            out("  %s came back RED having measured nothing, and it named a "
                "file that was ALREADY dirty when the run started and that this "
                "work does not declare: %s. A whole-program check fails on "
                "somebody else's half-written file whatever the work under test "
                "is, so this red is not evidence about it. Re-run once nobody "
                "else is writing here."
                % (", ".join(res["failed"]),
                   _output.some_of(excused, budget=SAMPLE_BUDGET)))
            if res.get("attributionBasis"):
                out("  basis: %s" % (res["attributionBasis"],))
        if unstarted:
            out("  %s never got as far as a check - a missing command, a runner "
                "that died before its first test, a port it could not bind."
                % (", ".join(unstarted),))
            for st in res["steps"]:
                if st["name"] in unstarted and st.get("outcomeBasis"):
                    out("  basis: %s" % (st["outcomeBasis"],))
        for st in killed:
            # ONE SENTENCE PER KILLED STEP, carrying the signal AND the basis:
            # the two channels are not equally strong - one is what the OS
            # reported and one is a shell convention this reader chose to trust -
            # and a reader deciding whether to believe the word needs to know
            # which of the two they have.
            out("  THE OS ENDED %s (%s): the run did not answer, so nothing "
                "about the work under test may be read into it. An "
                "out-of-memory reaper, a crash inside the runner, a cgroup "
                "limit, or ANOTHER MEASUREMENT on this host starving this one "
                "of CPU." % (st["name"], st["signal"]))
            if st.get("signalBasis"):
                out("  basis: %s" % (st["signalBasis"],))
            if st.get("retriedAfterSignal"):
                # THE HONEST END OF A RETRY, and the sentence that says there is
                # no next one. A step ended by a signal twice - once under the
                # bound the gate declared and once under a smaller one - is a
                # host that cannot run this gate, which is a thing to repair and
                # not a thing to keep rolling for. Both attempts are named
                # because they are two observations and a reader deciding what
                # to fix needs both.
                out("  and the FIRST attempt was ended by %s, so this step has "
                    "been ended by a signal on BOTH attempts and there is no "
                    "third: re-running it again measures the host, not the "
                    "work." % (st["retriedAfterSignal"],))
        code = E_FAIL
    if stalled:
        out("GATE TIMED OUT: %s was stopped at its bound rather than answering. "
            "No verdict was reached, so this is neither green nor red - raise "
            "--timeout or fix the hang, and read nothing about the work into it."
            % (", ".join(stalled),))
        code = E_FAIL
    if res.get("cancelledBy") is not None:
        # SAID EVEN WHEN THE GATE ALSO FAILED, and printed from the FACT rather
        # than from the status word: `run_status` puts `failed` above `cancelled`,
        # so a run that is both says `failed` - and a reader who only saw that
        # would believe the remaining steps had their say. Two facts, two
        # sentences, which is the rule the mutated-tree line one block down has
        # followed all along.
        out("GATE CANCELLED: %s stopped this run. The steps after it never "
            "reported, so this record is SHORT, not green - nothing was measured "
            "past the signal and no verdict here covers it."
            % (res["cancelledBy"],))
        out("  the row is written locally and committed by nobody: git belongs to "
            "the orchestrator, and the state commit (commit-task-work.py "
            "--state) at the next /audit:resume is what makes this durable.")
        code = E_FAIL
    # TWO SETS, TWO MEANINGS, TWO RESPONSES - see `classify_mutations` for
    # what each one can and cannot claim, and `attributed_mutations` for the
    # fallback when there is no ownership to sort by. That fallback was written
    # out by hand here and again in `--json` while the status word had no arm at
    # all, which is what let one run carry two answers.
    owned_changes, foreign_changes = attributed_mutations(
        res["treeMutated"], res.get("treeMutatedOwned"),
        res.get("treeMutatedForeign"))
    if owned_changes:
        # Said even when the gate also failed: two different facts, and a reader
        # who fixed the failure would otherwise meet the rewrite afterwards.
        # `None` and `[]` are both silent HERE because neither names a file - the
        # difference between them is a claim about the tree, and it is printed by
        # the basis line below rather than being read out of a falsy value.
        out("GATE MUTATED THE TREE: %s" % ", ".join(owned_changes))
        out("  a gate is a measurement, and this one rewrote the very files it "
            "was grading. Do NOT commit on this run - the diff now carries work "
            "no review saw. Revert those files, then either use the read-only "
            "spelling of the check (`--check` rather than `--write`, `ruff "
            "check` rather than `ruff --fix`) or scope the gate to the task's "
            "own files.")
        code = E_FAIL
    if foreign_changes:
        out("TREE CHANGED OUTSIDE THIS WORK: %s" % ", ".join(foreign_changes))
        out("  none of those is a file the work under test declares, and this "
            "bracket cannot say who wrote them: a gate writing outside its own "
            "subject and a SIBLING writer - a parallel task's executor, or a "
            "second session in this working directory - move the same paths. "
            "NOT refused here, because refusing on the half that cannot be "
            "attributed is what halted correct runs. Check them against what "
            "else is running before you commit.")
    if (owned_changes or foreign_changes) and res.get("treeBasis"):
        out("  basis: %s" % res["treeBasis"])
    if res["ranTotal"] == 0 and not unstarted and not killed and not excused:
        # `unstarted` OWNS THIS SENTENCE WHEN IT FIRES. The claim below is "that
        # is exit 0", and a step that died at exit 48 having collected no test
        # makes it false - the same zero, a different fact, and the line above
        # already said which. `killed` is here for exactly that reason one cause
        # over: a runner that printed `0 passed` and was then SIGKILLed also
        # reaches a positive zero, and "that is exit 0" is false of `-9` too.
        # `excused` is the third: that zero sits beside a step that came back
        # RED, so "that is exit 0" is false of it as well, and the banner above
        # has already said what the zero means on this run.
        out("NO CHECK RAN: every step reported zero checks. That is exit 0 and it "
            "is not a verdict - a gate that skipped everything and a gate that "
            "verified everything are the same exit code, and this is the one that "
            "cannot sign anything off.")
        code = E_FAIL
    if res["treeMutated"] is None:
        # STRUCTURAL, not a string prefix. The old test read `treeBasis` for the
        # words "git could not", which stopped covering the case the moment a
        # second reason to skip the comparison existed - an interrupted run.
        # `None` IS the claim "no comparison was made"; the basis says which.
        out("  basis: %s" % res["treeBasis"])
    # SAID, NEVER ENFORCED, and said in three distinguishable ways: the
    # overlap is empty, the overlap is real, or the question could not be asked.
    # The third is not the first -- see `coverage`.
    if res.get("overlap") is None:
        if res.get("coverageBasis"):
            out("  coverage: %s" % res["coverageBasis"])
    elif not res["overlap"]:
        out("NO OVERLAP WITH THIS WORK: the gate ran, and none of the paths it "
            "printed is a file this task owns. That is not a failure and is not "
            "refused here - it is the third way a gate says nothing, after doing "
            "too much and doing nothing. Decide whether this gate can grade this "
            "work before signing it off.")
        out("  basis: %s" % res["coverageBasis"])
    else:
        out("  coverage: %d declared file(s) named by the run: %s"
            % (len(res["overlap"]), ", ".join(res["overlap"])))
        # THE OTHER HALF OF THE SAME LINE. `coverageBasis` now carries the
        # complement `coverage()` built from the same two sets this line's
        # own count comes from - printed beside the hit list rather than
        # only into the ledger, or the one place a green gate connects to
        # the files a phase claimed would keep the interesting half to
        # itself.
        out("  basis: %s" % res["coverageBasis"])
    if code in (E_OK, E_FAIL) and record_failed(res):
        # THE VERDICT STAYS A MEASUREMENT AND STOPS BEING A PASS. `GATE GREEN`
        # is what a pre-push step and the orchestrator switch on, and printing
        # it over a record that does not exist is the sentence this replaces.
        # A RED IS HELD TO THE SAME RULE: an exit 1 is read as "the plan holds
        # this run's failure", and a caller acting on it must find the record.
        out(unrecorded_line(res))
        code = E_UNRECORDED
    if code == E_OK:
        # THE TREE CLAUSE IS COMPUTED, because this line was making two claims it
        # had no basis for: `tree unchanged` printed unchanged over a run where
        # git could not describe the tree at ALL, and - once the split above
        # existed - over one where paths outside the work really had moved. A
        # green verdict is the last place a sentence may say more than was
        # measured.
        if res["treeMutated"] is None:
            tree = "tree NOT compared"
        elif foreign_changes:
            tree = "no declared file changed"
        else:
            tree = "tree unchanged"
        out("GATE GREEN: %s, %s%s"
            % (", ".join(s["name"] for s in res["steps"]) or "no commands", tree,
               "" if res["ranTotal"] is None
               else ", %d check(s) ran" % res["ranTotal"]))
    # AFTER THE VERDICT, ON PURPOSE - both lines say what this run did NOT
    # measure, and a reader who wants that has already read the banner by
    # the time either one prints.
    narrowed = res.get("narrowed")
    if isinstance(narrowed, dict):
        # A MEASUREMENT CLAIM NEEDS A MEASUREMENT UNDER IT. `derived_step_gap`
        # already graded this run `could-not-run` when the derived entry
        # named fewer of the listed suites than the phase records - see the
        # `GATE COULD NOT RUN` line above - so saying this same run
        # "measured the DERIVED gate" would claim, in the very next line,
        # exactly what the banner above just refused. The two sentences
        # cannot both be true of one run.
        if any(st.get("derivedGap") for st in (res.get("steps") or ())):
            out("NARROWED sign-off: the derived gate was declared for this "
                "phase, but this run did not name every listed suite, so it "
                "certifies nothing about that gate - see the GATE COULD NOT "
                "RUN line above for what it did not measure.")
        else:
            out("NARROWED sign-off: this run measured the DERIVED gate (%d of "
                "%d listed checks; basis on phase.testGateBasis). It is "
                "evidence about this phase's own tests and their recorded "
                "couplings. meta.fullGate was not run here and is owed "
                "before %s is whole."
                % (narrowed["listed"], narrowed["full"], res.get("subject")))
    shadow = res.get("shadow")
    if isinstance(shadow, dict):
        out("shadow: derived would have listed %d of %d failing suite(s)"
            % (shadow["listed"], shadow["full"]))
    return code


def render(res, out=print):
    """Print the answer and return the exit code it earns.

    THE LOUD FORM, UNCHANGED: every step gets its own line whatever it did,
    because a human bisecting a red run wants the inventory of what ran and
    not only what failed.
    """
    _render_steps(res, out, quiet=False)
    return _render_verdict(res, out)


def render_quiet(res, out=print):
    """`render`'s verdict, with a plain-passing step's own line left out.

    Measured across this release's agent transcripts, shell output is the
    largest single source of material entering an agent's context, and a
    line per step that only ever says "it passed" is exactly that cost paid
    again on every gate run - the same shape `sweep-selftests.py --quiet`
    already fixed on the file side. `_quiet_step` is the one predicate that
    decides what "plain passing" means, and everything past the step
    inventory - `_render_verdict` - runs identically to the loud form: this
    changes what prints above the verdict and never the verdict itself.
    """
    _render_steps(res, out, quiet=True)
    return _render_verdict(res, out)


# --- stopping this process ----------------------------------------------------
# `_proc_group` holds why a stop signal is turned into an exception here; these
# names are that module's objects.
INTERRUPT_SIGNALS = _proc_group.INTERRUPT_SIGNALS
_raiser = _proc_group.raiser
_arm_interrupt = _proc_group.arm_interrupt
_disarm_interrupt = _proc_group.disarm_interrupt


def runtime_claim(manifest):
    """What this plan's gates never observe, stated rather than left to be
    assumed.

    THE BOUNDARY IS REASONABLE AND WAS UNSTATED, which is the whole of this.
    `run_gate` runs commands and reads a working tree; it opens no browser and
    starts no server, and nothing in the gate set does. That is a defensible
    place to stop -- those things are slow, flaky and need a machine that has
    them -- but a reader meeting a green gate with no such sentence beside it
    reads broader coverage than was measured, and a plan signed off on that
    reading is signed off on a coverage claim nobody made.

    DERIVED FROM THE PLAN AND NEVER FROM THE COMMAND STRINGS. `meta.runtimeBoot`
    is the plan's own statement about whether anything boots the app, so it is a
    fact this can read. Guessing from what a gate entry is SPELLED like -- does
    it say `playwright`, does it say `serve` -- is the read-the-spelling class
    this plugin keeps being repaired for, and it would be wrong in both
    directions on the first project that wrapped its own runner.
    """
    block = ((manifest or {}).get("meta") or {}).get("runtimeBoot")
    if isinstance(block, dict) and block:
        return ("this plan declares a runtime boot check (`meta.runtimeBoot`), "
                "and phase sign-off is what runs it - not this gate. What runs "
                "here is commands.")
    return ("nothing in this plan boots the app: `meta.runtimeBoot` is not set, "
            "and this gate runs commands - it opens no browser and starts no "
            "server. A green verdict here is evidence about those commands and "
            "about nothing that only happens at runtime.")


def graded_by(task_id, phase_id, source):
    """The `graded by:` line for a task-scope run, or None at phase scope.

    A task borrowing its phase's gate and a task graded by its own print the
    same banner, and "this task's gate passed" is a different claim from "the
    phase's gate passed while pointed at this task's files".
    """
    if task_id is None:
        return None
    if source == "task":
        return "  graded by: %s's own tests.gate" % (task_id,)
    return ("  graded by: the testGate of phase %s - %s declares no gate of its "
            "own, so this verdict is the phase's gate pointed at its files"
            % (phase_id, task_id))


# The banners a verdict opens with. `GATE VERDICT REUSED` is not one of them: a
# repeat prints the banner it repeats underneath it.
_VERDICT_BANNERS = ("GATE RED:", "GATE GREEN:", "GATE COULD NOT RUN:",
                    "GATE TIMED OUT:", "GATE CANCELLED:",
                    "GATE MUTATED THE TREE:", "NO CHECK RAN:")


def _graded_by_after_banner(out, line):
    """`out`, printing `line` directly under the first verdict banner.

    Under the banner and never inside it: `reference/orchestrator.md` keys its
    arms on the banner literals, so the literal stays exactly what it was and
    the provenance is the line a reader meets next.
    """
    if not line:
        return out
    said = []

    def _out(text):
        out(text)
        if not said and str(text).startswith(_VERDICT_BANNERS):
            said.append(True)
            out(line)
    return _out


def _say_who_else_was_running(project, res, row, manifest_path, out=print):
    """Print who else was moving this machine while the run happened.

    TWO QUESTIONS WITH TWO REMEDIES, kept apart on purpose. A suite running
    OUTSIDE this gate in the same window means the verdict is contested and the
    answer is to re-run once it is finished; another GATE run in the window means
    two executors were invited onto one machine, and that answer belongs to
    whoever invited them. One line for each, and each says what it found.

    THE MACHINE LINE PRINTS ON EVERY RECORDED RUN, including the ordinary one
    that was alone: "this run had the machine to itself" is the sentence the
    parallel-safety rule never had, and a line that appeared only when something
    was wrong could not be told from a build that does not print it.

    THE ATTRIBUTION LINE IS FOR A RED, because that is the claim that was wrong:
    a passing run has nothing to attribute to anybody. It moves no exit code -
    `status` is what the commands answered and stays what they answered - which
    is the same division between a verdict and an observation beside it that the
    rest of this file draws.
    """
    try:
        rows = _ev.read_rows(project, manifest_path=manifest_path)["rows"]
    except Exception as exc:
        out("  machine:  who else was running could not be read (%s)" % (exc,))
        return
    # Where a merge re-chained the ledger, its chain records no writer's order;
    # not knowing whether one did is said beside the undecided runs below.
    seams, seam_why = _ev.merge_seams(project)
    # Another worktree of this repository gates on the same machine and keeps
    # its runs in a ledger of its own, so the line reads those too; one that
    # could not be read is named in the line, never taken as having been quiet.
    trees = _ev.other_tree_runs(project, window=_ev.window_of(row)[:2])
    foreign = trees["rows"]
    unread = _ev.unknown_trees_sentence(trees["unknown"])
    others, basis = _ev.shared_the_machine(rows, row, seams, foreign)
    if others is None:
        said = "not knowable - %s" % (basis,)
    elif others:
        said = ("%d other gate run(s) shared this window (%s). A full "
                "suite takes the cores, the ports and the scratch directories, "
                "so a red here may be the crowd rather than the work"
                % (len(others), ", ".join(_ev.run_label(o) for o in others)))
    else:
        # A run whose whole-second stamps cannot be placed either side of this
        # one is said as that, never counted as the crowd nor as solitude.
        unsure = _ev.undecided_neighbours(rows, row, _ev.RUNNER_GATE, seams,
                                          foreign)
        if unsure:
            said = ("whether %s ran alongside this run is not knowable - "
                    "their whole-second stamps meet this run's in one second, "
                    "in an order no writer's chain records, or they carry no "
                    "window at all%s"
                    % (", ".join(_ev.run_label(o) for o in unsure),
                       "" if seams is not None else
                       " (%s, so no chain was read as one writer's order)"
                       % (seam_why,)))
        elif unread:
            said = None
        else:
            said = "this run had the machine to itself"
    # ONE LINE: the record keeps the last machine line printed.
    out("  machine:  %s" % ("; ".join(x for x in (said, unread) if x),))
    # An EMPTY gate measured nothing, so there is no verdict to attribute.
    if res.get("status") in ("passed", EMPTY_GATE):
        return
    verdict = _ev.attribution_of(row, rows)
    if verdict["attributed"] is None:
        out("  claimed:  not knowable - %s" % (verdict["basis"],))
    elif verdict["attributed"]:
        out("  claimed:  this run's own verdict - %s" % (verdict["basis"],))
    else:
        out("  claimed:  CONTESTED - %s. Record says the red is not this gate's "
            "to attribute; re-run once that suite has finished"
            % (verdict["basis"],))


def _record_run(project, args, res, source, commands, manifest, out=print):
    """Record the run in its subject's shard and date the plan's first recording.

    THE RECORD IS THE ONLY COPY: no ledger row is appended and no journal row
    anchors one. The record in the plan (`lastRun`, its pointer beside it) is
    written under the plan-file lock every writer of the shard takes, after
    waiting out a live holder; one that still could not be written is exit 3
    on either verdict, and nothing else holds the run - so `evidence: recorded`
    is printed only once the record is in the shard.

    THE BOUNDARY IS PART OF THE RECORD'S WRITE. A plan that states none is
    stamped in the same locked write as the record (`write_record`), from the
    earliest run it holds and this one, so the record and the boundary land
    together or neither does. A stamp the plan already states is never moved.
    """
    ids = subject_ids(args.phase, args.task, source)
    # ABSENT IS AN ANSWER HERE, and `row_for` is what keeps it one: it drops an
    # identity key whose value is None, so a task whose plan records no attempts
    # leaves the field OFF the row instead of defaulting it to a number nobody
    # wrote. `sessionId` is spelled the same way one line up, for the same reason.
    identity = {"runId": _ev.new_run_id(), "via": "cli",
                "sessionId": os.environ.get("CLAUDE_CODE_SESSION_ID") or None,
                "attempt": attempt_of(manifest, args.task),
                # WHEN IT BEGAN, recorded rather than left to be derived. `ts` is
                # stamped when the row is BUILT and `durationMs` is monotonic, so
                # without this the ledger could say how long a run took and never
                # when it was happening - and an overlap question needs a window,
                # not a duration. `runner` is deliberately NOT set: absent means
                # the gate, which is what this run is, and `RUNNER_KEY`'s note
                # says why writing it on every row would cost the distinction.
                _ev.STARTED_KEY: res.get("startedAt"),
                # THE LAUNCH TOKEN on the record, which is how a caller that
                # started this run in the background finds it.
                _ev.LAUNCH_KEY: getattr(args, "launch", None)}
    # FROM `gate_of`, NEVER FROM THE STEPS. `published` is what decides whether a
    # command is stored verbatim or as a digest, and the steps carry the very
    # commands being judged - deriving it from them would make every command its
    # own permission and the rule vacuous. `commands` is the manifest-resolved
    # list by construction, which is exactly the claim the rule rests on.
    published = [command for _name, command in (commands or [])]
    try:
        row = _ev.row_for(project, res, source, ids, identity,
                          published=published)
    except Exception as exc:
        out("  evidence: NOT recorded - %s" % (exc,))
        return {"recorded": False, "pointer": False, "record": False,
                "boundary": None, "boundaryWritten": False}
    said = {}

    def _keep(line):
        # The machine and attribution lines are printed AND kept on the record,
        # so a reader of the record meets what the run's reader met.
        text = str(line)
        for key, lead in (("machine", "  machine:"), ("attribution", "  claimed:")):
            if text.startswith(lead):
                said[key] = text[len(lead):].strip()
        out(line)
    _say_who_else_was_running(project, res, row, args.manifest, out=_keep)
    record, stages = _run_record_of(project, args, ids, row, said)
    pointer = _ev.write_record(project, args.manifest, source, ids, record,
                               stages=stages, session_id=identity["sessionId"])
    if pointer["written"]:
        out("  evidence: recorded %s" % (identity["runId"],))
        out("  record %s" % (pointer.get("digest"),))
        write_receipt(args, identity["runId"], pointer.get("digest"), out)
        out("  pointer:  %s now names it" % (ids.get("taskId") or args.phase,))
    else:
        # THE RECORD IS THE ONLY COPY, so a record that could not be written is
        # not a pointer to catch up later: it is exit 3, and no file anywhere
        # holds this run - the verdict above is its only trace. The `pointer:`
        # line carries the plan's refusal: `drive-phase.py` reads that one line
        # (`GATE_RECORD_REFUSED`) to tell a busy index lock from any other.
        out("  evidence: NOT recorded - no file holds run %s"
            % (identity["runId"],))
        out("  pointer:  NOT updated - %s" % (pointer["reason"],))
        out("  record:   NOT written - re-run this gate with --record once the "
            "plan file can be written")
    # A LOCK THAT REFUSED TO BE GIVEN BACK IS ITS OWN LINE. It does not say the
    # pointer failed - it did not - it says another session held this phase while
    # the write was happening, which is a fact about everything written here and
    # not only about the pointer.
    if pointer.get("releaseRefused"):
        out("  lock:     %s" % (pointer["releaseRefused"],))
    # A WRITTEN RECORD CARRIED THE STAMP IN ITS OWN WRITE (`write_record`), so a
    # run is never held while the boundary stays undated. A refused one is asked
    # on its own terms: a plan with no such task says nothing about whether what
    # the plan already holds dates the boundary - and this run, which no file
    # holds, is offered to nothing.
    since = (pointer["since"] if pointer["written"]
             else _ev.write_evidence_since(project, args.manifest,
                                           ids.get("phaseId"),
                                           session_id=identity["sessionId"]))
    _say_boundary(since, out)
    return {"recorded": bool(pointer["written"]),
            "pointer": bool(pointer["written"]),
            "record": bool(pointer["written"]),
            "reason": None if pointer["written"] else pointer.get("reason"),
            "boundary": since["at"], "boundaryWritten": bool(since["written"])}


def _say_boundary(since, out):
    """The `boundary:` line for what a recorded run's write did with the plan's
    `meta.evidenceSince` (`since`, `{"written", "at", "reason"}`), and a lock
    that refused to be given back."""
    if since["written"]:
        out("  boundary: recording began %s - work finished before it could not "
            "carry evidence" % (since["at"],))
    elif since["at"] is not None:
        out("  boundary: %s, already stated by the plan" % (since["at"],))
    else:
        # THREE OUTCOMES, THREE SENTENCES. "Written now", "already there" and
        # "could not be written" are three different facts about the plan, and a
        # reader who saw one word for all three would have to open the manifest to
        # find out which.
        out("  boundary: NOT stamped - %s" % (since["reason"],))
    # THE SAME LINE THE POINTER GETS, for the same reason and on either verdict:
    # a lock that refused to be given back says another session held it while
    # this stamp was being written, which is a fact about the plan rather than
    # about whether the stamp landed.
    for refusal in (since.get("releaseRefused") or []):
        out("  lock:     %s" % (refusal,))


def _run_record_of(project, args, ids, row, lines):
    """`(record, stages)` for the run `row` (`_evidence_io.row_for`'s shape,
    built in memory and never written): its record,
    built from that row and the `lines` printed beside it, and - for a run of a
    task - the gate and selection stage it measured, for
    `_evidence_io.write_record` to put onto that task's timing in the locked
    write that records the run. The stage is appended there and nowhere else, so
    the drive that launched the run does not queue it a second time.

    A run that repeated another's verdict, in whole or in part, carries that
    run forward (`_evidence_io.record_carrying`), read from the ledger row or
    the record that holds it - the read the repeat was found by, so the run
    carried is the one it copied; when neither is read here, `write_record`
    looks again, under its lock, in the record it replaces, and a record that
    still has no copy says so (`REPEAT_UNREAD_KEY`)."""
    record = _ev.record_carrying(project, row, lines=lines,
                                 launch=getattr(args, "launch", None),
                                 manifest_path=args.manifest)
    stages = []
    if ids.get("taskId") is not None:
        stages, _gaps = _ev.record_stages(
            row, "run %s's record (run-test-gate --record)" % (row.get("runId"),))
    return record, stages


def _own_log_dir(manifest_path, project_dir):
    """The directory `--own`'s raw log lands in, made and self-ignoring.

    `_evidence_io.project_config_for` is the SAME resolution the evidence
    ledger already uses - a project-dir override, else
    `_output.project_of_manifest` - asked again here so the log and the
    evidence it is deliberately NOT part of are sited by one rule and not
    two that could disagree about where "this manifest's project" is. They
    did disagree once: this log fell back to the manifest's own directory,
    so the first hand-run gate made `docs/audit/.claude/`, and the ledger's
    walk then took that marker for the project's root.

    NOT UNDER THE EVIDENCE DIRECTORY, on purpose: that directory is
    COMMITTED (`_evidence_io`'s own module docstring), and this log is
    exactly the opposite kind of artifact - the whole, unredacted output of
    every step, on the operator's own machine, for as long as they want it
    there. `hooks/_config.ensure_local_dir`'s own docstring says as much:
    never call it on `docs/audit`, because the journal there is tracked on
    purpose. `logs_dir` is the config's own answer to "where does a plugin
    that is NOT the journal put a local file", and `ensure_local_dir` is
    what makes the directory self-ignoring the moment it exists, so a repo
    whose own `.gitignore` has never heard of this path is still safe.
    """
    log_project, log_config = _ev.project_config_for(manifest_path, project_dir)
    hooks_cfg = _loader.load_hooks_config()
    return hooks_cfg.ensure_local_dir(
        hooks_cfg.logs_dir(Path(log_project), log_config) / "gate-raw")


def own_log_name(run_id):
    """The file name `--own`'s raw log is written under, for `run_id`.

    NOT THE RUN ID VERBATIM. Its time stamp carries colons, and a colon is not
    a legal character in a Windows file name - so every `--own` run there died
    on `open` before its log existed. Anything outside a portable file-name
    alphabet becomes `-`; the id itself is not touched, so the ledger's `runId`
    reads exactly as it did.
    """
    return "%s.log" % (re.sub(r"[^A-Za-z0-9._-]", "-", run_id),)


def _write_own_log(manifest_path, project_dir, step_text):
    """Write every step's WHOLE output to `<logsDir>/gate-raw/<name>.log`,
    `<name>` being `own_log_name` of a fresh run id; return the path.

    ONE FILE PER RUN, named by `_evidence_io.new_run_id()` - the same
    generator a recorded run's `runId` comes from, reused here for the one
    property that matters to a log file and not to a ledger row: a name
    nothing else on this machine is writing to right now. Nothing here
    reads it back and nothing here writes a ledger row beside it; the id is
    spent once, on a filename, and forgotten.

    UNREDACTED, DELIBERATELY: `failing_lines` and `_step`'s own redaction
    exist because the row they bound is COMMITTED and goes to a client. This
    file is neither - it is the operator's own machine, self-ignored the
    moment `ensure_local_dir` makes its directory - so the one copy of the
    truth an executor can still ask for is not the one with the paths
    filed off it.
    """
    directory = _own_log_dir(manifest_path, project_dir)
    path = directory / own_log_name(_ev.new_run_id())
    with open(str(path), "w", encoding="utf-8", errors="replace",
              newline="\n") as fh:
        for name, text in step_text:
            fh.write("=== %s ===\n" % (name,))
            fh.write(text or "")
            if text and not text.endswith("\n"):
                fh.write("\n")
    return str(path)


# --- a red task run's base, measured ---------------------------------------------
# A TASK GATE'S RED IS READ AGAINST A RUN THAT TESTED ITS BASE COMMIT, and a task
# gate is never one: it runs on HEAD plus the work, so its row is dirty, and a
# ledger holding only task runs answers `no-base` for every task. `--base-of
# <runId>` takes the measurement that question lacks: the red steps of that
# recorded run - their names and commands as its row keeps them, a declared
# step in the bare form of the plan's recorded spelling run over the failing
# suites it names alone (`_declared_suites_at_base`), and a derived step's
# command spelled again for the failing suites it names, since its row keeps a
# digest (`base_commands`) - run again in `--tree`, a checkout of the
# base commit, with no task id, and recorded under `_evidence_io.BASE_SCOPE`,
# which no pointer is written for and no subject's evidence is read from. What it
# answers is the run read against its base again (`base_reading`), which a later
# run of the same task at that head finds too; a red step that cannot be run
# again is named in the answer's `notRun` with its reason. A recorded base run
# is also kept on the red task's record in the plan (`_evidence_io.keep_base`),
# and a red whose every red step a kept or recorded run of its commit already
# measured is answered from that run with nothing run (`kept_base_answer`) -
# `--kept-only` asks for that answer alone, and needs no tree. A run lays the
# recorder's writes of `--recorder-from` - the tree the red ran in, the project
# when it is not given - over `--tree` first, and a kept run measured for
# another red answers no red it would charge to the task (`uncarried`).
def base_of_refusal(args, tree):
    """Why `--base-of` refuses these arguments, or None."""
    if args.task is not None:
        return ("--base-of measures the base of a recorded task run and takes "
                "no --task: the run it names is the task's, and the base run is "
                "no task's")
    for flag, given in (("--full", args.full), ("--own", args.own),
                        ("--also", args.also), ("--reconcile", args.reconcile)):
        if given:
            return "--base-of is refused with %s" % (flag,)
    from_dir = getattr(args, "recorder_from", None)
    if from_dir is not None and not os.path.isdir(from_dir):
        return "--recorder-from %s is not a directory" % (from_dir,)
    if tree is None and not getattr(args, "kept_only", False):
        return ("--base-of needs --tree, a checkout of the base commit: the "
                "project's own tree holds the task's work, so a run there is "
                "not a run of the base")
    return None


def _derived_at_base(step, manifest, phase_id, tree):
    """`(commands, why)` - the commands that run a red DERIVED step's failing
    suites in `tree`, spelled by the derivation that spelled the step on the
    task's run (`_affected_tests.entries_for`), or why there are none.

    A derived step's row keeps a digest of its command, never the command, so
    it is spelled again - for the suites its runner NAMED failing, which is
    what its failing cases are recorded under, rather than every suite its
    name lists. A step whose runner named none has nothing to spell; one of an
    arm the selection does not spell for (the phase-gate arm carries a gate
    entry, kept verbatim like any declared step's) has no derivation here.

    EACH NAMED SUITE IS SPELLED AS THE STEP'S NAME LISTS IT. The derivation at
    HEAD spelled the paths in the name, from the repository root; a runner may
    print a suite relative to its own directory, and that spelling run at the
    base names a file that is not there, or another one. So each named suite
    is mapped to the one name-listed path it matches (`_ev.resolve_named`,
    `listed_by` path by path), and a suite matching none, or several, leaves
    the step unrun with the reason."""
    arm = str(step.get("name"))[len(_ev.DERIVED_STEP_PREFIX):].partition(": ")[0]
    if arm not in _affected.ARMS:
        return [], ("its arm `%s` is not one the affected selection spells "
                    "suites for, and its row keeps a digest of the command"
                    % (arm,))
    named = _ev.named_failing_suites([step])
    if not named:
        return [], ("its runner named no failing suite, so no suite of it can "
                    "be run again at the base")
    listed = _ev.derived_step_suites(str(step.get("name")))
    suites, unmatched = [], []
    for suite in named:
        path, why = _ev.resolve_named(suite, listed)
        if path is None:
            unmatched.append("%s (%s)" % (suite, why))
        elif path not in suites:
            suites.append(path)
    if unmatched:
        return [], ("a failing suite its runner named is not one path its "
                    "name lists, so it cannot be spelled as the derivation "
                    "spelled it: %s" % ("; ".join(unmatched),))
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    commands, why = _affected.entries_for(
        [{"path": path, "arm": arm} for path in suites],
        _phase_by_id(manifest, phase_id) or {}, meta, tree)
    if why:
        return [], "its suites cannot be spelled again: %s" % (why,)
    if not commands:
        return [], ("the plan's path-scoped spelling gave no command for %s"
                    % (", ".join(suites),))
    return commands, None


def base_commands(row, manifest, phase_id, tree):
    """`(commands, published, left)` - `(name, command)` for every red step of
    the recorded `row` that can run again in `tree`, the ones among them the
    row keeps verbatim, and `{name, reason}` for every red step that cannot.

    A step whose command the row keeps verbatim runs as recorded - unless it
    is a declared step in the bare form of the plan's recorded spelling whose
    runner named its failing suites, which runs over those suites alone
    (`_declared_suites_at_base`). A derived step's command is spelled again
    for its failing suites (`_derived_at_base`) and stays unpublished, as it
    was on the task's run. Any other red step keeps only a digest, which
    nothing can run again."""
    commands, published, left = [], [], []
    for step in row.get("steps") or []:
        if not _ev.base_asked(step):
            continue
        name = str(step.get("name"))
        if isinstance(step.get("command"), str) and step["command"].strip():
            narrowed = _declared_suites_at_base(step, manifest, phase_id, tree)
            if narrowed is not None:
                commands.append(narrowed)
                published.append(narrowed[1])
                continue
            commands.append((name, step["command"]))
            published.append(step["command"])
            continue
        declared, parts = _ev.step_parts(name)
        if _ev.is_derived_step(name) or (declared is not None and parts):
            reader = (_derived_at_base if declared is None
                      else _joined_at_base)
            derived, why = reader(step, manifest, phase_id, tree)
            commands += derived
            if why:
                left.append({"name": name, "reason": why})
            continue
        left.append({"name": name, "reason": "its row keeps a digest of the "
                                             "command, which cannot be run again"})
    return commands, published, left


# A RED DECLARED STEP IS MEASURED AT ITS BASE OVER THE SUITES IT NAMED, not
# whole, when the measurement is the same check over fewer suites: the step is
# the bare form of the plan's RECORDED spelling (`_affected_tests.
# is_bare_entry`) - the runner with no path, which runs every suite it would
# run over any list - so that spelling over the named suites
# (`spelled_entry`) runs them as the step did. It is recorded under the
# per-suite base step's name (`_evidence_io.base_suites_step_name`), which
# answers those suites and no other. The whole step runs instead when the
# runner named no failing suite, named more than the row carries
# (`suites_cut`), or named one that is not a file of the base tree by its own
# repository-relative path - a suite printed from another directory, a suite
# the task created - since a spelling over it would run another file or none.
def _declared_suites_at_base(step, manifest, phase_id, tree):
    """`(name, command)` running the red declared `step` over the suites its
    runner named, in `tree`, or None when it runs whole."""
    name = str(step.get("name"))
    named = _ev.named_failing_suites([step])
    if _ev.step_parts(name) != (name, []) or not named or _suites_cut(step) \
            or not all(_tree_suite(tree, suite) for suite in named):
        return None
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    phase = _phase_by_id(manifest, phase_id) or {}
    if not (_affected.is_bare_entry(name, phase, meta)
            and _affected.is_bare_entry(step["command"], phase, meta)):
        return None
    spelled = _affected.spelled_entry(named, phase, meta)
    narrowed = _ev.base_suites_step_name(name, named)
    if spelled is None or _ev.base_suites_of(narrowed) != (name, named):
        return None
    return narrowed, spelled


def _tree_suite(tree, suite):
    """Whether `suite` is a file of `tree` by its own repository-relative,
    normalized path."""
    rel = str(suite)
    if not rel or os.path.isabs(rel) or "\\" in rel \
            or os.path.normpath(rel).replace(os.sep, "/") != rel \
            or rel.split("/")[0] == "..":
        return False
    return os.path.isfile(os.path.join(tree, *rel.split("/")))


def _joined_at_base(step, manifest, phase_id, tree):
    """`(commands, why)` - the commands that run a red JOINED step's failing
    suites in `tree`, each under the part of the step that ran it
    (`_evidence_io.step_parts`), or why there are none.

    A suite one of its affected steps' names lists is spelled again under that
    step, as `_derived_at_base` spells a derived step's. A suite of the
    declared entry's own paths is run under the declared entry, spelled by the
    plan's recorded spelling over those suites - the spelling the entry was
    joined in. A suite neither lists, or a runner that named none, leaves the
    step unrun with the reason."""
    declared, derived = _ev.step_parts(str(step.get("name")))
    named = _ev.named_failing_suites([step])
    if not named:
        return [], ("its runner named no failing suite, so no suite of it can "
                    "be run again at the base")
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    phase = _phase_by_id(manifest, phase_id) or {}
    own_paths = _affected.entry_paths(declared, phase, meta) or []
    owed, mine, unmatched = {}, [], []
    for suite in named:
        part = next((p for p in derived if _ev.resolve_named(
            suite, _ev.derived_step_suites(p))[0] is not None), None)
        if part is not None:
            owed.setdefault(part, []).append(suite)
            continue
        path, why = _ev.resolve_named(suite, own_paths)
        if path is None:
            unmatched.append("%s (%s)" % (suite, why))
        elif path not in mine:
            mine.append(path)
    if unmatched:
        return [], ("a failing suite its runner named is not one path its "
                    "affected steps or its declared entry list, so it cannot be "
                    "spelled as the joined step was: %s" % ("; ".join(unmatched),))
    commands = []
    if mine:
        spelled = _affected.spelled_entry(mine, phase, meta)
        if spelled is None:
            return [], ("its declared entry's suites cannot be spelled again: "
                        "the plan records no subset spelling")
        commands.append((declared, spelled))
    for part in derived:
        if part not in owed:
            continue
        more, why = _derived_at_base(dict(step, name=part, failingSuites=owed[part]),
                                     manifest, phase_id, tree)
        if why:
            return [], why
        commands += more
    return commands, None


def _base_run_row(project, res, published, out=print):
    """A `BASE_SCOPE` run as `_evidence_io.row_for` builds it - no ids, no
    pointer and no evidence boundary: it is no subject's evidence. Built in memory and never written as a row:
    the red's record keeps it (`_evidence_io.keep_base`). `published` are the
    commands the run they were read off kept verbatim, kept verbatim again; a
    derived step's command, spelled again, is kept as a digest as it was on
    the task's run. The row, or None when it could not be built."""
    identity = {"runId": _ev.new_run_id(), "via": "cli",
                "sessionId": os.environ.get("CLAUDE_CODE_SESSION_ID") or None,
                "attempt": None, _ev.STARTED_KEY: res.get("startedAt")}
    try:
        return _ev.row_for(project, res, _ev.BASE_SCOPE, {}, identity,
                           published=list(published))
    except Exception as exc:                                   # noqa: BLE001
        out("  evidence: NOT recorded - %s" % (exc,))
        return None


def replaced_base_of(rows, run_id):
    """The refusal for `--base-of` a run a later run of its subject replaced,
    or None when no record names `run_id` as replaced (`replaced_run`). A
    subject keeps one run, so the answer is the run it holds now: its red,
    named so that red's base can be asked for - or the word that no red of it
    stands."""
    hit = _ev.replaced_run(rows, run_id)
    if hit is None:
        return None
    _entry, now = hit
    subject = now.get("taskId") or now.get("phaseId")
    if _ev.row_is_red(now):
        return ("run %s was replaced: %s keeps one run, and the run it holds "
                "now, %s, is red - ask --base-of %s for the red that stands"
                % (run_id, subject, now.get("runId"), now.get("runId")))
    return ("run %s was replaced: %s keeps one run, and the run it holds now, "
            "%s, is %s, so no red of it stands to measure at its base"
            % (run_id, subject, now.get("runId"), now.get("status")))


def _run_base_of(project, args, manifest, tree, out=print):
    """`--base-of`: measure the red steps of the recorded run `args.base_of`
    in `tree`, keep the run on the red's record with `--record`, and answer
    the task run read against the recorded runs with it. The exit is the
    recording's - 3 when `--record` kept it on no record - never the base
    run's verdict: a red base is the answer asked for, not a failure."""
    refused = base_of_refusal(args, tree)
    if refused:
        out("[run-test-gate] %s" % (refused,))
        return E_ASK
    try:
        read = _ev.read_rows(project, manifest_path=args.manifest)
    except Exception as exc:                                   # noqa: BLE001
        out("[run-test-gate] --base-of: the recorded runs could not be read "
            "(%s)" % (exc,))
        return E_ASK
    row = _ev.row_by_run(read["rows"], args.base_of)
    if row is None:
        out("[run-test-gate] --base-of: %s" % (
            replaced_base_of(read["rows"], args.base_of)
            or _ev.run_not_found(project, read, args.manifest, args.base_of),))
        return E_ASK
    kept, unmeasured = kept_base_answer(args.base_of, row, read["rows"])
    if kept is not None:
        return _say_base_answer(kept, args, [], "read from the base run kept "
                                "for this commit and step set", out)
    if args.kept_only:
        out("[run-test-gate] --base-of %s --kept-only: no base run kept for "
            "its commit and step set answers it (%s), so nothing is answered "
            "and nothing is run" % (args.base_of, "; ".join(unmeasured or [])
                                    or "nothing in it is red"))
        return E_ASK
    commands, published, left = base_commands(
        row, manifest, row.get("phaseId") or args.phase, tree)
    if not commands:
        # NOTHING RAN, AND THAT IS AN ANSWER, not a refusal: under --json it is
        # printed in the answer's shape, each red step in `notRun` with its
        # reason, so a caller can tell a base no command can measure from a
        # run that failed or was cut - which it cannot from the exit alone.
        if args.as_json:
            out(json.dumps({"baseOf": args.base_of, "recorded": False,
                            "runId": None, "head": None, "status": None,
                            "notRun": left, "steps": [],
                            _ev.BASE_RED_KEY: None}, indent=2, sort_keys=True))
            return E_ASK
        out("[run-test-gate] --base-of: run %s has no red step that can run "
            "again at its base%s" % (args.base_of, "".join(
                "; %s: %s" % (n["name"], n["reason"]) for n in left)))
        return E_ASK
    say = _say_on_stderr if args.as_json else out
    # THE BASE CARRIES THE RECORDER'S WRITES (`uncarried`): the red's tree held
    # them, so a base without them would differ from it by more than the
    # task's work. Left out of the dirty digest as they are of the scope one,
    # so the base still reads as its commit's clean tree, its basis counting
    # them.
    recorded = _ev.recorded_paths(project, args.manifest)[0]
    source = args.recorder_from or project
    # ...BUT NONE THE RED'S OWN WORK DECLARES: an edit the task made there is
    # what the base is read without, so that path keeps its commit's content.
    declared, unread = owned_files(manifest, row.get("phaseId") or args.phase,
                                   row.get("taskId"))
    if unread is not None:
        out("[run-test-gate] --base-of: the files run %s's work declares could "
            "not be read (%s), so which recorder paths are its own work is not "
            "known and none could be laid over %s; nothing ran"
            % (args.base_of, unread, tree))
        return E_ASK
    laid, problem = lay_recorder_writes(source, tree, recorded, declared)
    if problem is not None:
        out("[run-test-gate] --base-of: the recorder's writes in %s could not "
            "be laid over %s (%s, after %d file(s)), so the base would not be "
            "the red's tree less the task's work; nothing ran"
            % (source, tree, problem, laid))
        return E_ASK
    previous = _arm_interrupt()
    try:
        res = run_gate(tree, commands, timeout=args.timeout,
                       resources=gate_resources_of(args), launch=args.launch,
                       recorded=recorded, dirty_excluded=recorded,
                       muted=declared_mutes(manifest),
                       preamble=declared_preamble(manifest), say=say)
    finally:
        _disarm_interrupt(previous)
    if isinstance(res.get("testedState"), dict):
        res["testedState"]["tree"] = {"key": _ev.tree_key(tree)}
    res[_ev.BASE_OF_KEY] = args.base_of
    base_row = _base_run_row(project, res, published, say) \
        if args.record else None
    # Read against the runs as they stood plus this run's own, so the answer
    # does not hang on a second read of a plan other writers write.
    measured = base_row if base_row is not None else _ev.row_for(
        project, res, _ev.BASE_SCOPE, {}, {"runId": "unrecorded"},
        published=published)
    reading = base_reading(row, row.get("taskId"),
                           lambda: read["rows"] + [measured])
    kept_on = None
    if base_row is not None:
        # KEPT WHERE THE RED'S READING LIVES - the base run's only record - so
        # the next red at this commit reads it from the plan with nothing
        # measured again (`keep_base`).
        kept_on = _ev.keep_base(
            project, args.manifest, row, base_row,
            session_id=os.environ.get("CLAUDE_CODE_SESSION_ID") or None)
        if kept_on["written"]:
            say("  evidence: recorded %s (a base run, kept on %s's record)"
                % (base_row["runId"], row.get("taskId")))
        else:
            say("  evidence: NOT recorded - %s" % (kept_on["reason"],))
    held = bool(kept_on and kept_on["written"])
    answer = {"baseOf": args.base_of, "recorded": held,
              "runId": base_row.get("runId") if held else None,
              "kept": None,
              "head": (res.get("testedState") or {}).get("head"),
              "status": res.get("status"), "notRun": left,
              "steps": [{"name": st.get("name"), "exit": st.get("exit")}
                        for st in res.get("steps") or []],
              _ev.BASE_RED_KEY: reading}
    if kept_on is not None:
        answer["keptOn"] = {"written": kept_on["written"],
                            "reason": kept_on["reason"]}
    code = E_UNRECORDED if args.record and not held else E_OK
    _say_base_answer(answer, args, left, "%d red step(s) measured in %s"
                     % (len(commands), tree), out)
    return code


def kept_base_answer(run_id, row, rows):
    """`(answer, unmeasured)` - `--base-of`'s answer for the recorded red run
    `row` when the runs `rows` already hold a clean-tree run of every red step
    at its commit (`_evidence_io.base_unmeasured`), read against it with
    nothing run and nothing recorded; else `(None, the red steps no run
    measured)`, None for those when nothing in `row` is red.

    ONE MEASUREMENT PER COMMIT AND STEP SET: the base of a red is the same
    clean tree whichever red of that commit asks, so a run of the same steps
    there measures nothing new. A red step set the kept runs do not cover is
    measured, all of it, as a first red is - and so is a red a kept run would
    charge to the task without having carried the recorder's writes its tree
    held (`uncarried`), the moved suites then standing in `unmeasured`."""
    head = (row.get("testedState") or {}).get("head")
    missing = _ev.base_unmeasured(row.get("steps"), head, row.get("taskId"),
                                  rows)
    if missing is None or missing:
        return None, missing
    reading = base_reading(row, row.get("taskId"), lambda: rows)
    moved = (reading or {}).get(UNCARRIED_KEY)
    if moved:
        return None, ["%s (the kept base %s did not carry the recorder's writes "
                      "this red's tree held)" % (suite, reading.get("run"))
                      for suite in moved]
    base = (reading or {}).get("run")
    return {"baseOf": run_id, "recorded": False, "runId": base, "kept": base,
            "head": head, "status": (_ev.row_by_run(rows, base) or {}).get(
                "status"),
            "notRun": [], "steps": [], _ev.BASE_RED_KEY: reading}, []


def _say_base_answer(answer, args, left, how, out):
    """Print `--base-of`'s answer: whole under `--json`, else its lines -
    `how` it was reached, each red step not run, the reading. E_OK; a caller
    whose exit says more returns its own."""
    if args.as_json:
        out(json.dumps(answer, indent=2, sort_keys=True))
        return E_OK
    reading = answer.get(_ev.BASE_RED_KEY)
    out("[run-test-gate] base of %s at %s: %s" % (args.base_of, answer["head"],
                                                 how))
    for name in left:
        out("  not run: %s (%s)" % (name["name"], name["reason"]))
    for line in base_red_lines(reading):
        out(line)
    kept_on = answer.get("keptOn")
    if isinstance(kept_on, dict) and not kept_on.get("written"):
        out("  kept on no record: %s" % (kept_on.get("reason"),))
    out("  verdict: %s" % ((reading or {}).get("verdict"),))
    return E_OK


# --- what a landed task's commit can break: --landed ---------------------------
# A TASK RUN ASKS WHAT THE TREE CHANGED AGAINST HEAD, so over a clean checkout of
# the commit it landed in it sees nothing, and it leaves a `tests.add` task's
# affected suites to the phase gate. This mode asks the commit itself and runs
# what it reaches there and then: no gate of the task is carried, nothing is
# deferred, and nothing the project leaves to the phase gate is left out.
def landed_refusal(args):
    """Why `--landed` refuses these arguments, or None."""
    for flag, given in (("--task", args.task is not None), ("--full", args.full),
                        ("--own", args.own), ("--also", args.also),
                        ("--reconcile", args.reconcile),
                        ("--base-of", args.base_of is not None),
                        ("--reuse-only", args.reuse_only),
                        ("--receipt", args.receipt is not None),
                        ("--launch", args.launch is not None)):
        if given:
            return "--landed is refused with %s" % (flag,)
    return None


def landed_commit(manifest, phase_id, task_id):
    """`(commit, why)` - the commit the task's record names, or why there is no
    commit to measure."""
    phase = _phase_by_id(manifest, phase_id) or {}
    found = [t for t in (phase.get("tasks") or [])
             if isinstance(t, dict) and t.get("id") == task_id]
    if not found:
        return None, "no task %s in phase %s" % (task_id, phase_id)
    commit = str(found[0].get("commit") or "").strip()
    if not commit:
        return None, ("task %s records no commit, so there is no landed change "
                      "to select suites for" % (task_id,))
    return commit, None


def _not_at_commit(tree, commit, recorded):
    """Why `tree` is not a clean tree at `commit`, or None."""
    head = (_git_text(tree, ["rev-parse", "--verify", "HEAD"]) or "").strip()
    full = (_git_text(tree, ["rev-parse", "--verify",
                             commit + "^{commit}"]) or "").strip()
    if not head or not full:
        return "git could not resolve %s and the head of %s" % (commit, tree)
    if head != full:
        return "%s is at %s, not at the commit %s" % (tree, head[:12], commit)
    digest, basis = _tree_stamp.dirty_digest(_tree_stamp.porcelain(tree),
                                             excluded=recorded)
    if digest != _ev.CLEAN_DIRTY_DIGEST:
        return "%s is not clean (%s)" % (tree, basis)
    return None


def landed_steps(tree, manifest, phase_id, commit, records=()):
    """`(steps, published, info, why)` - the steps over every suite `commit`
    can reach, selected in `tree` through `_affected.select` and
    `_affected.steps_for` with no gate entry excluded and nothing deferred; a
    widening runs the phase's gate. `why` is the sentence when git could not
    say what the commit changed."""
    diff = _git_text(tree, ["diff", "--relative", "--name-status", "-z", "-M",
                            commit + "^", commit])
    if diff is None:
        return [], [], None, ("git could not list what %s changed against its "
                              "parent" % (commit,))
    changed, why = _without_records(tree, _affected.changed_paths(diff),
                                    records)
    if why:
        return [], [], None, why
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    phase = _phase_by_id(manifest, phase_id) or {}
    facts = _affected_facts(tree, meta, changed) if changed else {}
    steps, info = _affected.steps_for(_affected.select(changed, meta, facts),
                                      phase, meta, tree, [])
    if info["widen"] is None:
        return steps, [command for _name, command in steps], info, None
    build = meta.get("buildCommands")
    wide, _left = split_not_commands(
        _resolved(_mio.gate_entries(phase, None)[0],
                  build if isinstance(build, dict) else {},
                  meta.get("nodePreamble")), manifest)
    return ([(_PHASE_GATE_STEP + name, command) for name, command in wide],
            [command for _name, command in wide], info, None)


def _append_landed(project, res, published, task_id, say=print):
    """Append the run `res` to the evidence ledger as a `BASE_SCOPE` row naming
    no task or phase, so no plan record is written and `base_run` takes it for
    any task ordered at that commit -> `{"written", "reason", "runId"}`."""
    row = _base_run_row(project, res, published, say)
    if row is None:
        return {"written": False, "runId": None,
                "reason": "the run's row could not be built"}
    try:
        _ev.append_row(
            project, row,
            session_id=os.environ.get("CLAUDE_CODE_SESSION_ID") or None)
    except Exception as exc:                                   # noqa: BLE001
        say("  evidence: NOT recorded - %s" % (exc,))
        return {"written": False, "runId": None, "reason": str(exc)}
    say("  evidence: recorded %s (a base run of %s's commit)"
        % (row["runId"], task_id))
    return {"written": True, "runId": row["runId"], "reason": None}


def _run_landed(project, args, manifest, tree, out=print):
    """`--landed TASK`: run what the task's commit can reach, in `tree` or in
    the project, either of them clean at that commit; with `--record`, append
    the run as a base run (`_append_landed`), the task's own record left as it
    is. Nothing to run is never green."""
    task_id = args.landed
    refused = landed_refusal(args)
    if refused is None:
        commit, refused = landed_commit(manifest, args.phase, task_id)
    if refused:
        out("[run-test-gate] %s - nothing was run" % (refused,))
        return E_ASK
    where = tree or project
    recorded = _ev.recorded_paths(project, args.manifest)[0]
    refused = _not_at_commit(where, commit, recorded)
    if refused:
        out("[run-test-gate] --landed %s: %s; give --tree a clean checkout of "
            "that commit - nothing was run" % (task_id, refused))
        return E_ASK
    say = _say_on_stderr if args.as_json else out
    previous = _arm_interrupt()
    try:
        commands, published, info, why = landed_steps(
            where, manifest, args.phase, commit,
            records=member_records(project, args.manifest, manifest,
                                   args.phase, where))
        if why:
            out("[run-test-gate] --landed %s: %s - nothing was run"
                % (task_id, why))
            return E_ASK
        for line in affected_lines(info):
            say("[run-test-gate] %s" % (line,))
        if not commands:
            out("NO CHECK RAN: nothing selects a suite for what %s (task %s) "
                "changed, and no phase gate command stands in. That is not a "
                "verdict, and nothing was recorded." % (commit, task_id))
            return E_FAIL
        res = run_gate(where, commands, timeout=args.timeout,
                       resources=gate_resources_of(args), launch=args.launch,
                       plan_entries=plan_declared(manifest, args.phase),
                       recorded=recorded, dirty_excluded=recorded,
                       muted=declared_mutes(manifest),
                       preamble=declared_preamble(manifest), say=say)
    except KeyboardInterrupt as exc:
        return stopped_before_run(exc, say)
    finally:
        _disarm_interrupt(previous)
    if isinstance(res.get("testedState"), dict):
        res["testedState"]["tree"] = {"key": _ev.tree_key(where)}
    code = E_OK if res.get("status") == "passed" else E_FAIL
    if args.record:
        # A COPY: `row_for` reads keys only a subject's run sets, and the lint
        # `dict_key_violations` would judge those reads against this chain's
        # `run_gate` keys alone if it could follow the result into the row.
        res["recorded"] = _append_landed(project, dict(res), published, task_id,
                                         say)
        if not res["recorded"]["written"]:
            code = E_UNRECORDED
    if args.as_json:
        out(json.dumps(res, indent=2, sort_keys=True))
    else:
        (render_quiet if args.quiet else render)(res, out=out)
    return code


# --- the third place: --full, against the whole product -----------------------
def _record_full_run(project, args, manifest, res, commands, run_id,
                     out=print):
    """Record a full run as the plan's full-run record
    (`_evidence_io.write_full_record`), then offer it to every phase it can
    certify (`_hold_full_run`). No evidence row is appended.

    THE RECORD IS THE RUN'S ONLY COPY, whatever its verdict: the newest full
    run - red, dirty or one that counted nothing as well as one a phase can
    hold - with its steps, its observations and its selection miss, which is
    what `full-gate.py --learn-from` and the selection-miss remedy's
    `--basis-run` read it back for. Beside it the plan names the newest
    MEASURED full run (`measured_full_summary`), which bounds the next run's
    selection miss. A record that could not be written is exit 3 on either
    verdict, and the phases are offered nothing.

    NO POINTER. `write_pointer` caches a verdict onto ONE phase or task's own
    runtime fields, and a full run names neither - `subject_ids` for this scope
    is `{}`. THE BOUNDARY IS THE RECORD'S OWN WRITE, as a subject's record's is:
    a plan that states no `meta.evidenceSince` is stamped in the same save, since
    no ledger row is left to date it from.

    RECORDED STRICTLY BEFORE THE SUMMARY IS PRINTED, for the same reason the
    phase/task path already keeps that order: a long full run can be cut off
    by an operator's own tool timeout after `run_gate` returns and before this
    process would otherwise finish printing, and a run that happened is worse
    lost than a run whose summary the operator never saw.

    `run_id` is minted by the caller, which names it in a remedy it prints.

    THE PHASES HOLD THE RUN TOO, after the record is written: each phase it can
    certify keeps it under `_evidence_io.FULL_GATE_RUNS_KEY`. A plan file that
    refused it makes `record` False, so the run exits 3 like any run whose
    record in the plan was not stored.
    """
    identity = {"runId": run_id, "via": "cli",
                "sessionId": os.environ.get("CLAUDE_CODE_SESSION_ID") or None,
                "attempt": None, _ev.STARTED_KEY: res.get("startedAt")}
    published = [command for _name, command in (commands or [])]
    try:
        row = _ev.row_for(project, res, _ev.FULL_SCOPE, {}, identity,
                          published=published)
    except Exception as exc:
        out("  evidence: NOT recorded - %s" % (exc,))
        return {"recorded": False}
    got = _ev.write_full_record(
        project, args.manifest, _ev.run_record(row),
        measured=_ev.measured_full_summary(row, published),
        session_id=identity["sessionId"])
    if got.get("releaseRefused"):
        out("  lock:     %s" % (got["releaseRefused"],))
    if not got["written"]:
        # THE RECORD IS THE ONLY COPY: no file anywhere holds this run, and the
        # verdict above is its only trace.
        out("  evidence: NOT recorded - no file holds run %s" % (run_id,))
        out("  record:   NOT written - %s" % (got["reason"],))
        return {"recorded": False, "record": False, "reason": got["reason"]}
    out("  evidence: recorded %s" % (run_id,))
    _say_boundary(got["since"], out)
    held = _hold_full_run(project, args.manifest, manifest, row, published,
                          out)
    # THE PLAN FILE AS THE REPOSITORY SPELLS IT: the verdict line names it to
    # a person, and an absolute path names this machine's checkout.
    return {"recorded": True, "record": held,
            "path": _journal_io.repo_relative_or_token(project, got["path"])}


def _hold_full_run(project, manifest_path, manifest, row, published, out):
    """Offer the recorded full run `row` to the plan's phases
    (`_evidence_io.hold_full_run`), the plan revalidated with the published
    schema bound in, and print what each phase did with it. False when a plan
    file refused it or could not be read, True otherwise."""
    validator = _rules.bound_validator()
    got = _ev.hold_full_run(project, manifest_path, row, published,
                            _invariants.git_root_for(manifest, project),
                            validator, _rules.SCHEMA_CODE_PREFIX)
    if got["held"]:
        out("  plan: run %s held by %s" % (got["runId"], ", ".join(got["held"])))
    if got["notHeld"]:
        out("  plan: %s" % (got["notHeld"],))
    elif not got["held"] and not got["refused"]:
        out("  plan: run %s held by no phase - every phase offered it (%s) "
            "already holds what it answers from" % (
                got["runId"], ", ".join(got["kept"]) or "none"))
    for label, reason in got["refused"]:
        out("  plan: NOT written to %s - %s" % (label, reason))
    return not got["refused"]


def _miss_remedy(miss, run_id, head, manifest_path, project):
    """The two `audit-task.py` commands that file what a miss taught, in the
    spelling its parser accepts - or the sentence saying why one cannot be
    printed. Printed, never run: `full-gate.py` is what acts on a miss.

    ANY EXPLANATION COMES BEFORE THE COMMANDS, inside `remedy (...):`, so
    everything after the colon is commands alone, joined by `; ` and safe
    to paste. `--sources` is bounded by `_evidence_io.MAX_PATHS`, the same
    cut the row takes; past it no couple is printed, and the line points at
    the row and the plan instead of printing an unbounded argument.

    RUNNABLE AS PRINTED, from any directory: the interpreter is spelled out,
    the script is the absolute path `_loader.script_path` resolves by
    basename, and the plan and project are named - a bare `audit-task.py` is
    'command not found' in a shell. Every argument is shell-quoted.

    THE SUITE IS THE PINNED PATH: `miss["test"]` is what
    `_evidence_io.selection_miss` pinned the runner's spelling to
    (`pin_suite`), so the coupling and the bug name a file the plan can open.
    """
    test = miss["test"]
    phases = ", ".join(miss["phases"])
    if run_id is None:
        return ("remedy: none printed - this run was not recorded, so no "
                "--basis-run could name it; re-run with --record")
    lead = "python3 %s" % (shlex.quote(_loader.script_path("audit-task.py")),)
    tail = " %s --project-dir %s" % (
        shlex.quote(os.path.abspath(manifest_path)),
        shlex.quote(os.path.abspath(project)))
    bug = ("%s bug-add %s --severity med --description %s --files %s%s"
           % (lead, shlex.quote("SELECTION MISS: %s" % (test,)),
              shlex.quote("full run %s at %s failed %s, and no derived "
                          "sign-off gate in %s listed it"
                          % (run_id, head, test, phases)),
              shlex.quote(test), tail))
    sources = miss["sources"]
    if not sources:
        return ("remedy (no couple: the tasks of %s declare no files to "
                "couple the suite to): %s" % (phases, bug))
    if len(sources) > _ev.MAX_PATHS:
        return ("remedy (no couple: the tasks of %s declare %d source "
                "files, past the %d one printed sources argument carries; run %s's "
                "selectionMiss keeps the first %d with sourcesDropped, and "
                "the full list is those tasks' files in the plan): %s"
                % (phases, len(sources), _ev.MAX_PATHS, run_id,
                   _ev.MAX_PATHS, bug))
    return ("remedy: %s couple --test %s --sources %s --basis-run %s "
            "--basis-head %s --phases %s%s; %s"
            % (lead, shlex.quote(test), shlex.quote(",".join(sources)),
               shlex.quote(str(run_id)), shlex.quote(str(head)),
               shlex.quote(",".join(miss["phases"])), tail, bug))


def selection_lines(selection, run_id, head, manifest_path, project):
    """What a full run's post-pass (`_evidence_io.selection_miss`) prints.

    One SELECTION MISS line per suite the runner named that no counted
    phase's derived gate listed, with its remedy; one not-learned line per
    failed step whose runner named no suite, with the basis the step carries;
    and a line for every reason the question could not be put at all -
    `reasons` and each `unasked` subject - so a silent post-pass means no
    failure the runner named. `run_id` is None when the run was not
    recorded.
    """
    lines = ["SELECTION MISS: %s failed at the third place and no derived "
             "sign-off gate in %s listed it. %s"
             % (miss["test"], ", ".join(miss["phases"]),
                _miss_remedy(miss, run_id, head, manifest_path, project))
             for miss in selection.get("misses") or []]
    lines.extend("not learned: the runner did not name the failing suites "
                 "(basis: %s)" % (basis,)
                 for basis in selection.get("unnamed") or [])
    lines.extend("SELECTION MISS not asked: %s" % (reason,)
                 for reason in selection.get("reasons") or [])
    lines.extend("SELECTION MISS not asked of %s: %s" % (subject, sentence)
                 for subject, sentence in selection.get("unasked") or [])
    return lines


def _run_full(project, args, manifest, out=print):
    """The `--full` path: `meta.fullGate`, measured against the whole product.

    SCOPE `full`, IDS `{}` - the subject is `testedState.head`, which the row
    already records, and neither a phase nor a task is asked about. `owns` is
    EMPTY for the same reason: no coverage question is asked of a whole-product
    run, and the declared-coverage line `_render_verdict` would otherwise print
    for an empty declaration is suppressed here (`res["coverageBasis"] = None`)
    rather than printed as if this run had nothing to relate to - it has
    everything to relate to, and the question does not apply.

    THE DIRTY-TREE OBSERVATION IS TAKEN BEFORE THE FIRST COMMAND, off the SAME
    `dirty_outside` a phase/task run uses for its own excused-red question -
    but asked with the RECORDER'S OWN PATHS as the owned set
    (`_evidence_io.recorded_paths`), because a full run owns nothing of its
    own to exclude a dirty path by. A non-empty answer is printed immediately
    and carried onto the row as `observations.dirtyOutside`: the run still
    happens and is still recorded, it just cannot bear WHOLE
    (`_evidence_io._full_disqualification` reads exactly this key).
    """
    # THE RUNNABLE FULL GATE, the one list every reader counts a recorded run
    # against - so the row this run records is whole-bearing for all of them.
    gate = _ev.full_gate(manifest)
    commands, not_commands = gate["commands"], gate["reviewOnly"]
    for name in not_commands:
        # SAID, NEVER RUN, NEVER RED - the same rule the phase/task path holds:
        # a review-only value handed to a shell is a syntax error that would
        # record a red full run and keep phases provisional.
        if not getattr(args, "as_json", False):
            out("[run-test-gate] %s is not a command (it declares itself "
                "review-only) - not run, and not a failure. Remedy: drop it "
                "from meta.fullGate; the reviewer is asked it instead."
                % (name,))
    if not commands and not_commands:
        # A DECLARED GATE WITH NOTHING TO RUN IS NOT A USAGE ERROR. Every
        # reader answers it as no third place, so exiting 2 here would block
        # a push over a run nothing can record.
        out("[run-test-gate] meta.fullGate names only review-only entries - "
            "no runnable full gate is declared, so there is nothing to run "
            "and nothing to record")
        return E_OK
    if not commands:
        out("[run-test-gate] no meta.fullGate declared - this plan names no "
            "third place")
        return E_ASK
    recorded_excl, _unexcluded = _ev.recorded_paths(project, args.manifest)
    # TAKEN BEFORE THE FIRST COMMAND RUNS - `run_gate` below takes its OWN,
    # later snapshot for the ordinary tree-mutation bracket, and this is a
    # separate question asked of the SAME moment: what the tree already
    # carried when this run started, against the recorder's own paths rather
    # than against `owns` (which is empty for a full run).
    before = _tree_stamp.porcelain(project)
    dirty_paths, dirty_basis = dirty_outside(before, recorded_excl)
    # THE TREE'S CONTENT IS READ HERE TOO, before a command can rewrite it: the
    # identity a run is recorded under is a statement about the tree it started
    # on. A dirty start reads nothing, because it records no identity.
    content, content_basis = ((None, "the tree was dirty when the run started")
                              if dirty_paths is None or dirty_paths else
                              _tree_stamp.content_digest(
                                  project, excluded=recorded_excl))
    # WHICH DIRECTORY THE CONTENT COVERS, read off git beside it: a reader
    # comparing two commits diffs this directory, not its own `gitRoot`.
    prefix = _git_text(project, ["rev-parse", "--show-prefix"])
    identity = _ev.full_run_identity(content, content_basis, commands,
                                     manifest, recorded_excl, dirty_paths,
                                     dirty_basis,
                                     prefix=None if prefix is None
                                     else prefix.rstrip("\r\n"))
    previous = _arm_interrupt()
    try:
        res = run_gate(project, commands, owns=[], timeout=args.timeout,
                       resources=gate_resources_of(args), launch=args.launch,
                       recorded=recorded_excl, task_scope=False,
                       keep_text=False, muted=declared_mutes(manifest),
                       preamble=declared_preamble(manifest),
                       withheld=withheld_mutes(manifest, None))
    finally:
        _disarm_interrupt(previous)
    res["dirtyOutside"] = dirty_paths
    res["dirtyOutsideBasis"] = dirty_basis
    res["subject"] = None
    # NAMED ABSENT, NOT LEFT UNSET. Every one of these is a claim only a
    # phase- or task-scope row can make - which gate provenance graded it
    # (`gateSource`), which other phases one group run owned (`groupWith`),
    # what the resolved gate digests to (`_ev.GATE_DIGEST_KEY`), whether this
    # row repeats an earlier verdict (`_ev.VERDICT_SOURCE`, `reusedFrom`), or a
    # derived gate's own coverage (`narrowed`, `shadow`). A full run is none
    # of those, so this SAYS so rather than leaving `row_for` to read an
    # absent key off a result nothing here ever populates.
    res["gateSource"] = None
    res["groupWith"] = None
    res[_ev.GATE_DIGEST_KEY] = None
    res[_ev.VERDICT_SOURCE] = None
    res["reusedFrom"] = None
    res["narrowed"] = None
    res["shadow"] = None
    # THE ONE KEY A FULL RUN CARRIES, and only a CLEAN run's. It is recorded so
    # a later reader can match a tree by content; this run still measures, and
    # nothing here makes a full run repeat. A run with none says why on the
    # row (`reuseParts`) as well as on the screen.
    res[_ev.REUSE_KEY] = identity["key"]
    res["reuseBasis"] = identity["basis"]
    res[_ev.REUSE_PARTS_KEY] = identity["parts"]
    head = (res.get("testedState") or {}).get("head")
    if dirty_paths:
        out("FULL RUN ON A DIRTY TREE: certifies nothing about %s" % (head,))
    # SUPPRESSED, NOT ANSWERED. `declared_coverage_answer([])` reads "the work
    # under test declares no files" - true of the DECLARATION, and false of
    # what a full run means: it is the whole product's own claim, not an
    # empty one.
    res["coverageBasis"] = None
    # THE POST-PASS, BEFORE THE ROW IS BUILT so the row can carry what it
    # found, and over the runs the plan and the ledger held BEFORE this run was
    # recorded - "the newest earlier measured full run" that bounds the work
    # since must not be this one. The run id is minted here for the same
    # reason: the remedy names it. The WHOLE read goes in, lost lines
    # included: a ledger file read with losses may hold the bounding run, and
    # the post-pass then asks nothing and names the file rather than bound by
    # an older one.
    run_id = _ev.new_run_id()
    ledger = _ev.read_rows(project, manifest_path=args.manifest)
    selection = _ev.selection_miss(
        res.get("steps"), manifest.get("phases") or [], head, project,
        ledger["rows"], [c for _name, c in commands],
        unreadable=_ev.unreadable_names(ledger, project))
    # `selectionMiss` is what `row_for` allow-lists onto the row;
    # `selectionPass` is the whole answer, for `--json` alone.
    res["selectionMiss"] = selection["misses"]
    res["selectionPass"] = selection
    if args.record:
        # STRICTLY BEFORE render()/render_quiet() PRINT ANYTHING - see
        # `_record_full_run`'s own docstring for why.
        res["recorded"] = _record_full_run(project, args, manifest, res,
                                           commands, run_id, out=out)
    if args.as_json:
        out(json.dumps(res, indent=2, sort_keys=True))
        # `row_is_red` is the one reading of "did this run pass".
        if _ev.row_is_red(res):
            return E_FAIL
        return E_UNRECORDED if record_failed(res) else E_OK
    out("[run-test-gate] full gate: %d command(s)" % (len(commands),))
    # SAID EITHER WAY: a run with no identity is told why on the screen, so the
    # absence is never mistaken for a row that forgot to write one.
    out("[run-test-gate] full run identity: %s" % (
        identity["key"] if identity["key"] is not None else identity["basis"],))
    code = (render_quiet if args.quiet else render)(res, out=out)
    recorded = (res.get("recorded") or {}).get("recorded")
    for line in selection_lines(selection, run_id if recorded else None, head,
                                args.manifest, project):
        out(line)
    if code == E_UNRECORDED:
        out("FULL GATE NOT RECORDED at %s" % (head,))
    else:
        out("FULL GATE GREEN at %s" % (head,) if code == E_OK
            else "FULL GATE RED")
    return code


# The statements a run prints beside a green verdict that the caller must still
# read: each says what the verdict does not cover, or what was not recorded.
# A success carrying any of them prints in full rather than as one line.
_STATEMENT_OPENINGS = ("PHASE GATE RAN NO SUITE", "SAME SUITE COUNTED ONCE",
                       "SAME COUNT, SAME SUITE NOT ESTABLISHED",
                       "RETRIED AFTER A SIGNAL", "TREE CHANGED OUTSIDE THIS WORK",
                       "NO CHECK RAN", "NO OVERLAP WITH THIS WORK",
                       "NARROWED sign-off", "evidence: NOT recorded",
                       "banners not recorded",
                       "pointer:  NOT updated", GATE_REACH_LEAD,
                       GATE_REACH_NOT_ASKED_LEAD, GATE_REACH_CUT_LEAD)
_ALONE = "machine: this run had the machine to itself"


# WHY A MATCHING ROW WAS MEASURED RATHER THAN REPEATED, one line per run, naming
# the row so a row planted in the plan is visible.
_REFUSED_WHY = {
    "unnamed": "no --reuse-only names it",
    "digest": "the record digest differs from the one named - the record was "
              "rewritten after it was recorded",
}


def write_receipt(args, run_id, digest, out=print):
    """Write `RUNID:DIGEST` to `--receipt`'s path when one was given. A receipt
    that could not be written is said and goes past: the caller then names
    nothing and its next run measures, which costs time and repeats nothing."""
    path = getattr(args, "receipt", None)
    if not path or not digest:
        return
    try:
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        _mio.atomic_write_text(path, "%s:%s\n" % (run_id, digest))
    except Exception as exc:                                   # noqa: BLE001
        out("  receipt:  NOT written - %s" % (exc,))


# The file a run given `--receipt` writes beside that path as it begins,
# `{"pid", "at"}`: the drive's wait reads it to tell a launch nobody started
# from one that runs or ran (`drive-phase.py`'s `gate_started`, which mirrors
# the suffix, since an entry point may not import another). Whether the run
# may be started at all is its launcher's claim, made before this process
# exists (`drive-phase.py`'s `claim_run_launch`); this file is the run's own word
# that it began.
STARTED_SUFFIX = ".started"


def write_started(args):
    """Write this run's start beside `--receipt`'s path when one was given,
    before anything is measured. One that could not be written is said on
    stderr, which keeps `--json`'s stdout whole, and goes past: the drive
    then reads the launch as not started, or - when a launcher claimed it -
    as launched and not started, which it never launches again."""
    path = getattr(args, "receipt", None)
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        _mio.atomic_write_text(path + STARTED_SUFFIX, json.dumps(
            {"pid": os.getpid(), "at": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime())}) + "\n")
    except Exception as exc:                                   # noqa: BLE001
        sys.stderr.write("[run-test-gate] started: NOT written - %s\n" % (exc,))


def unnamed_reuse_line(candidate, refused, named=None):
    """The line a run that measured prints when a recorded row matched its
    identity but `_evidence_io.reuse_refusal` refused it (`refused`); a digest
    refusal names both digests, the one named (`named`) and the one the row
    reads as now."""
    why = _REFUSED_WHY.get(refused, refused)
    if refused == "digest":
        why += " (named %s, reads %s)" % (
            (named or {}).get(str(candidate.get("runId") or "")),
            candidate.get(_ev.RECORD_DIGEST_KEY))
    return ("[run-test-gate] measured, not repeated: run %s matches this "
            "identity, but %s" % (candidate.get("runId"), why))


def _say_refused(args, out, candidate, refused, named):
    """Print `unnamed_reuse_line` where this run prints its notes - stderr
    under `--json`, whose stdout is the one JSON object - when a row matched
    and was refused; nothing when no row matched."""
    if refused is None or refused == "none":
        return
    (_say_on_stderr if args.as_json else out)(
        unnamed_reuse_line(candidate, refused, named))


def success_line(lines):
    """A green run's one line: its verdict, the run it recorded and the
    pointer that names it, or the raw log an `--own` run wrote.

    None - the long form - for anything but a plain green: a verdict other than
    `GATE GREEN`, or any statement in `_STATEMENT_OPENINGS` beside it.
    """
    said = [ln.strip() for ln in lines if ln.strip()]
    verdicts = [ln for ln in said if ln.startswith("GATE GREEN:")]
    if len(verdicts) != 1 or any(ln.startswith(_STATEMENT_OPENINGS)
                                 for ln in said):
        return None
    # The `machine:` line is read beside the verdict (`reference/orchestrator.md`
    # names it): a run that did not have the host to itself, or could not say,
    # is told in full.
    if any(ln.startswith("machine:") and " ".join(ln.split()) != _ALONE
           for ln in said):
        return None
    records = [" ".join(ln.split()) for ln in said
               if ln.startswith(("evidence: recorded ", "record ",
                                 "pointer: ", "raw log: ",
                                 "[run-test-gate] measured, not repeated"))]
    return _output.success_line("[run-test-gate] %s" % (verdicts[0],),
                                "; ".join([""] + records) if records else "")


# The name `testedState.tree.key` is written under is `_evidence_io`'s, the one a
# stored verdict is compared on: a second spelling here would agree with it only
# until one of them changed. The name stays on this module for its readers.
tree_key = _ev.tree_key


def tree_of(args, project):
    """`(tree, error)` - the directory `--tree` names, or `(None, None)` when the
    run measures the project itself. A tree that is the project is no tree.

    `--full` and `--reconcile` have no single tree to measure and are refused
    by name; a directory that does not exist is refused rather than measured as
    an empty one (a gate run in a missing cwd would read as a command failure).
    """
    if args.tree is None:
        return None, None
    if args.full or args.reconcile:
        return None, ("--tree measures one phase or task in another "
                      "directory; it is refused with %s"
                      % ("--full" if args.full else "--reconcile"))
    if not os.path.isdir(args.tree):
        return None, "--tree %s is not a directory" % (args.tree,)
    if os.path.realpath(args.tree) == os.path.realpath(project):
        return None, None
    return args.tree, None


# The file `integrate-task.py` keeps in the phase tree's git directory, one
# entry per task it carried in; pinned against its `STATE_NAME` by a case.
INTEGRATION_STATE_NAME = "audit-wave-integration.json"


def wave_marker_of(project, task_id):
    """`(path, record)` of the worktree whose marker names `task_id` under
    `project` - the marker's whole record, `baseMoves` included - or
    `(None, None)` when the task has none (or git cannot say)."""
    listing = _worktrees.list_worktrees(project)
    if listing["error"]:
        return None, None
    for rec in listing["trees"]:
        if rec.get("isMain") or not rec.get("path"):
            continue
        prov = _worktrees.read_provenance(rec["path"], expect_task=str(task_id))
        if prov["ours"] is True:
            return rec["path"], prov["record"] or {}
    return None, None


def bases_stood_on(record):
    """The bases a task tree's marker says the tree has stood on: the one it
    stands on now, then each base a move took it from (`baseMoves`), newest
    first. A move (`_worktrees.advance_task_tree`) carries the uncommitted
    work to the phase head byte for byte and rewrites the marker's `base`, so
    an integration recorded before the move names a base the marker no longer
    holds - and still describes the work this tree holds."""
    record = record if isinstance(record, dict) else {}
    moves = [m for m in record.get("baseMoves") or [] if isinstance(m, dict)]
    bases = [record.get("base")] + [m.get("from") for m in reversed(moves)]
    return [b for b in bases if isinstance(b, str) and b]


def wave_integrated(project, task_id, record):
    """True when `integrate-task.py` recorded `task_id` as carried into the
    project for a base the tree whose marker `record` is has stood on
    (`bases_stood_on`): the project now holds the task's work, and a gate taken
    on it measures that work.

    THE INTEGRATION RECORD IS THE AUTHORITY, read for this tree. An entry whose
    status is not `done` - `reopened` by a new start, `writing` by a placement
    cut short - is not integrated, and neither is one for a base this tree
    never stood on: that is an earlier attempt's tree. Reading the marker's
    current base alone refused the drive's own re-gate on every pass once the
    drive had moved the tree to the phase head after integrating it, the
    entry naming the base the tree was cut at."""
    where = _git_text(project, ["rev-parse", "--git-path", INTEGRATION_STATE_NAME])
    if not where or not where.strip():
        return False
    path = where.strip()
    path = path if os.path.isabs(path) else os.path.join(project, path)
    try:
        with open(path, encoding="utf-8") as fh:
            entry = (json.load(fh).get("tasks") or {}).get(str(task_id)) or {}
    except (OSError, ValueError, AttributeError):
        return False
    return entry.get("status") == "done" and entry.get("base") in bases_stood_on(
        record)


def wave_tree_refusal(project, args):
    """The sentence refusing a RECORDED task gate that names no `--tree` while the
    task has a wave tree registered under the project and its work is not in the
    project yet, or None.

    A task registered by `manage-worktrees.py task-add` does its work in that
    tree, and the project's checkout does not hold it until `integrate-task.py`
    has carried it in. A gate taken here without `--tree` would measure the
    project's bytes and file the verdict - green or red - as the task's evidence,
    with a `testedState` that names no tree to tell the two apart. So the run is
    refused, naming the tree to pass. Three runs are not asked: `--own`, which
    writes no row; a task with no registration; and the re-gate on the phase tree
    after integration, which is how the drive checks the carried-in work.

    ONE PREDICATE, TWO ASKERS: the drive asks this same function of every gate
    line before it prints one (`drive-phase.handout_refusal`), so a line this
    run would refuse is never handed out.
    """
    if args.tree is not None or args.task is None or args.own \
            or not args.record or args.full or args.reconcile:
        return None
    tree, record = wave_marker_of(project, args.task)
    if tree is None or wave_integrated(project, args.task, record):
        return None
    return ("%s has a wave tree registered under this project (%s) whose work "
            "is not integrated, and a recorded gate without --tree would "
            "measure the project's checkout and file that as the task's "
            "evidence. Remedy: pass `--tree %s`." % (args.task, tree, tree))


def _all_left(project, args, manifest, source, subject, declared, left,
              out=print):
    """A task run whose every step is left to the phase gate: recorded as
    `no-checks` (`all_left_result`) under the declared gate's digest, said,
    and red - a run that measured nothing is not a verdict to commit on."""
    res = all_left_result(source, left, args.phase)
    res["subject"] = subject
    res[_ev.GATE_DIGEST_KEY] = _ev.gate_digest(
        [name for name, _command in declared or []],
        (manifest.get("meta") or {}).get("buildCommands"))
    if args.record:
        res["recorded"] = _record_run(project, args, res, source, declared,
                                      manifest, out=out)
    code = E_UNRECORDED if record_failed(res) else E_FAIL
    if args.as_json:
        out(json.dumps(res, indent=2, sort_keys=True))
        return code
    out("NO CHECK RAN: %s. That is not a verdict, and it cannot sign this task "
        "off - give the task a gate entry of its own that runs here, or take "
        "the command out of %s." % (res["countsBasis"],
                                    _config_rules.PHASE_GATE_ONLY_KEY))
    if code == E_UNRECORDED:
        out(unrecorded_line(res))
    return code


def build_parser():
    """The argument parser, separated so a case can read the printed spellings
    through it without driving a gate."""
    p = argparse.ArgumentParser(prog="run-test-gate.py", add_help=True)
    p.add_argument("manifest")
    # OPTIONAL, because `--full` names no phase at all - it asks about the
    # whole product, and the third arm below refuses whichever side left the
    # other out.
    p.add_argument("phase", nargs="?", default=None)
    p.add_argument("--project-dir", dest="project_dir", default=None)
    p.add_argument("--json", action="store_true", dest="as_json")
    # ASKS ONLY WHETHER THE LINE WOULD BE REFUSED at its door (`refusal_only`),
    # measuring nothing: the drive's question before it hands a gate line out.
    p.add_argument("--refusal-only", dest="refusal_only", action="store_true")
    # THE THIRD PLACE. `meta.fullGate`, measured against the whole product and
    # recorded with `scope=full` - never one phase's or one task's claim, so it
    # takes no `phase` and refuses `--task` outright rather than silently
    # narrowing to either.
    p.add_argument("--full", dest="full", action="store_true")
    # NARROWS the coverage question to one task. Without it the question is asked
    # of the PHASE, which is where this script is invoked from - a task-level
    # gate needs this flag, since one with no caller states nothing.
    p.add_argument("--task", dest="task", default=None)
    # A GROUP's one run: the other phases built on the same branch, whose files
    # this run owns beside `phase`'s. Additive - absent, nothing here changes.
    p.add_argument("--also", dest="also", default=None, metavar="PHASE,...")
    # The bound a step is held to, recorded on the row that reports a timeout so
    # "timed out" carries the number that makes it actionable rather than leaving
    # a reader to guess which limit was hit.
    p.add_argument("--timeout", dest="timeout", type=int,
                   default=DEFAULT_TIMEOUT_SECONDS)
    # RECORDING IS OPT-IN FOR NOW. The orchestrator is what will pass it; until
    # that instruction exists, a flag nothing sets is better than a default that
    # writes into every repository the gate has ever been run in.
    p.add_argument("--record", dest="record", action="store_true",
                   help="store the run as its record in the plan, the only "
                        "copy kept - a task or phase run on its subject, a "
                        "--full run as the plan's full-run record, none of "
                        "which writes an evidence row (a --landed run is one "
                        "row and no record); a run (green or red) that "
                        "could not be stored exits 3 "
                        "(0 passed, 1 failed, 2 usage, 3 not recorded on "
                        "either verdict)")
    # THE OPERATOR'S WAY BACK TO A MEASUREMENT even over a run named by
    # `--reuse-only`: a cache with no override is a cache that gets deleted by
    # hand. It suppresses the LOOKUP and not the identity - the
    # record this run writes still carries one, or a forced run would leave
    # nothing for the next one to match.
    p.add_argument("--no-reuse", dest="no_reuse", action="store_true")
    # THE ONLY WAY A TASK OR PHASE RUN REPEATS A VERDICT: the caller names the
    # run it saw recorded, by run id and by the `record <digest>` the recorder
    # printed (`_evidence_io.reuse_refusal`). A row nobody named is measured,
    # since the plan is a file a session can rewrite.
    p.add_argument("--reuse-only", dest="reuse_only", action="append",
                   default=[], metavar="RUNID:DIGEST")
    # A CALLER THAT CANNOT READ THIS RUN'S OUTPUT - the drive, for a run it
    # launched to the background - names a file for the run's own word on what
    # it recorded: `RUNID:DIGEST`, written after the record (`write_receipt`).
    p.add_argument("--receipt", dest="receipt", default=None, metavar="PATH")
    # A CALLER THAT STARTED THIS RUN IN THE BACKGROUND names it with a token of
    # its own, kept on the run's record (`_evidence_io.RECORD_KEY`), so it finds
    # the record of exactly this run rather than of whichever run came last.
    p.add_argument("--launch", dest="launch", default=None, metavar="TOKEN")
    # A CALLER THAT STARTS ANOTHER PROCESS BESIDE THIS RUN - the drive, for a
    # red-first proof launched with a task gate - says the cores are shared, so
    # the run sets no unattended mark (`marks_unattended`) and a runner reading
    # it keeps its default width.
    p.add_argument(SHARE_CORES_FLAG, dest="share_cores", action="store_true")
    # The repair a refused pointer names. It runs the ledger against the plan and
    # nothing else - no gate, no subprocess - so it is safe to hand a human who
    # has just been told their pointer did not land.
    p.add_argument("--reconcile", dest="reconcile", action="store_true")
    # THE INVENTORY, MADE OPTIONAL. `render`'s per-step line for a step that
    # simply passed says nothing the verdict below does not already say once
    # for the whole run - an agent calling this gate over and over pays for
    # that line every time. `--json` already carries the full row for a
    # machine reader, so this is for the caller reading text who does not
    # want the inventory either; a human bisecting a red run still gets it,
    # because nothing here changes what `render` alone does.
    p.add_argument("--quiet", dest="quiet", action="store_true")
    # AN EXECUTOR'S OWN TESTS, THROUGH THE RUNNER RATHER THAN BARE BASH - the
    # one path whose whole output never has to reach the caller's context,
    # because this file's own render is already bounded and a log on disk
    # takes the rest. Named `--own` and not `--also`: `--also
    # <phase,...>` is a DIFFERENT flag on this same parser, and the two must
    # never collide.
    p.add_argument("--own", dest="own", action="store_true")
    # MEASURE IN ONE TREE, RECORD IN ANOTHER. The commands, the tree bracket
    # and the digests are taken over DIR; the row, the pointer and the
    # boundary are written where they always are - the project the manifest
    # names. Orthogonal to how the project is resolved: it only ever adds a
    # directory to measure in.
    p.add_argument("--tree", dest="tree", default=None, metavar="DIR")
    # THE BASE OF A RECORDED TASK RUN, measured in `--tree` (`_run_base_of`).
    p.add_argument("--base-of", dest="base_of", default=None, metavar="RUN_ID")
    # WHAT A TASK'S COMMIT CAN BREAK, NOTHING DEFERRED (`_run_landed`).
    p.add_argument("--landed", dest="landed", default=None, metavar="TASK",
                   help="run every suite the commit TASK records can reach, "
                        "deferring none, in --tree or the project, clean at "
                        "that commit; with --record, appended to the evidence "
                        "ledger as a base run, the task's own record left as it "
                        "is")
    p.add_argument("--recorder-from", dest="recorder_from", default=None,
                   metavar="DIR",
                   help="with --base-of: the tree the red ran in, whose "
                        "recorder writes the base carries (default: the "
                        "project)")
    p.add_argument("--kept-only", dest="kept_only", action="store_true",
                   help="with --base-of: answer only from a base run already "
                        "kept for that commit and step set, and run nothing "
                        "(no --tree needed); refused when none is kept")
    return _claude_home.attach_usage_hint(p)


# THE UNATTENDED MARK, and this is its source. A project's own runner may read it
# by name, so the name and its value are a published contract
# (`PLUGIN-BUILD-GUIDE.md`); this repository's sweep is one such reader.
UNATTENDED_ENV = "AUDIT_GATE_UNATTENDED"
UNATTENDED_VALUE = "true"
# The flag a caller passes when a process of its own runs beside this one.
# `drive-phase.py` mirrors the spelling, since an entry point may not import
# another, and its `pb15` case parses the drive's own launch with this parser.
SHARE_CORES_FLAG = "--share-cores"


def marks_unattended(args):
    """Whether this run sets `UNATTENDED_ENV`: it was passed `--launch` or
    `--receipt`, which only the drive passes a gate run it makes - nobody is
    typing at that run - and not `SHARE_CORES_FLAG`, which the drive passes a
    gate it launches with a red-first proof beside it, whose processes would
    otherwise be stacked on a runner that took every core."""
    drive = args.launch is not None or args.receipt is not None
    return drive and not args.share_cores


@contextlib.contextmanager
def unattended_mark(unattended):
    """`UNATTENDED_ENV` set in this process's environment for the block when
    `unattended`, so every command the run starts inherits it, and put back as
    it was afterwards. Otherwise the environment is left as it came, a mark the
    caller exported included."""
    if not unattended:
        yield
        return
    held = os.environ.get(UNATTENDED_ENV)
    os.environ[UNATTENDED_ENV] = UNATTENDED_VALUE
    try:
        yield
    finally:
        if held is None:
            os.environ.pop(UNATTENDED_ENV, None)
        else:
            os.environ[UNATTENDED_ENV] = held


# THE DRIVE'S SUBJECTS, and this is their source: what the drive that launched
# this run writes its own files under while it runs - the phase, the task and
# the launch's receipt, each spelled the ways the drive spells a file name. The
# project's sweep excuses a change in the checkout's `.claude/` under one of
# them (`CLAUDE_DRIVE_WRITES` in `tools/sweep-selftests.py`, which mirrors the
# name) and no other, so a suite that reaches the real checkout and writes
# there with subjects of its own is still a finding. Set only for a run the
# drive launched (`--launch` or `--receipt`, as `marks_unattended` reads).
DRIVE_WRITES_ENV = "AUDIT_GATE_DRIVE_WRITES"


def drive_subjects(args):
    """The words `DRIVE_WRITES_ENV` carries for this run, sorted, or `()`
    when no drive launched it: the phase and the task, each as given and
    with every character a file name may not hold replaced by the drive's
    two spellings (`_` in a task's hand-out name, `-` in the phase's), and
    the receipt's own file name."""
    if args.launch is None and args.receipt is None:
        return ()
    words = set()
    for subject in (args.phase, args.task):
        if subject:
            words.update((str(subject),
                          re.sub(r"[^A-Za-z0-9._-]", "_", str(subject)),
                          re.sub(r"[^A-Za-z0-9._-]", "-", str(subject))))
    if args.receipt:
        words.add(os.path.basename(str(args.receipt)))
    return tuple(sorted(w for w in words if w.strip() and " " not in w))


@contextlib.contextmanager
def environ_word(name, value):
    """`name` set to `value` in this process's environment for the block
    when `value` is not empty, so every command the run starts inherits it,
    and put back as it was afterwards."""
    if not value:
        yield
        return
    held = os.environ.get(name)
    os.environ[name] = value
    try:
        yield
    finally:
        if held is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = held


def gate_resources_of(args):
    """`executor.gateResources` of the project `args` names, read by
    `gate_resources_setting`; a value of the wrong shape stops the run with
    a line naming the key rather than running every step unlocked."""
    held, problem = _config_rules.gate_resources_setting(
        _ev.project_config_for(args.manifest, args.project_dir)[1])
    if problem:
        print("[run-test-gate] %s - which steps share a machine resource "
              "cannot be told; fix the config key, or remove it" % (problem,))
        raise SystemExit(E_ASK)
    return held


def main(argv, out=print):
    try:
        args = build_parser().parse_intermixed_args(argv)
    except SystemExit as exc:
        return E_ASK if exc.code else E_OK
    if args.refusal_only:
        return refusal_only(args, out)
    write_started(args)
    with unattended_mark(marks_unattended(args)), \
            environ_word(DRIVE_WRITES_ENV, " ".join(drive_subjects(args))):
        return _answer(args, out)


def refusal_only(args, out):
    """`--refusal-only`: whether a run of this same command line would be
    refused at its door for the tree it names or the wave tree its task has
    registered (`tree_of`, `wave_tree_refusal`) - `E_ASK` with the refusal's
    sentence, or `E_OK` with a line saying it would not be. Nothing is
    measured, recorded or marked.

    The drive asks this of every task gate line before printing it
    (`drive-phase.handout_refusal`): an entry point may not import another,
    so the predicate is shared through this flag rather than copied into the
    drive, where a copy would agree with this one only until one changed."""
    project = args.project_dir or _panel_write.project_of_manifest(args.manifest)
    _tree, refusal = tree_of(args, project)
    refusal = refusal or wave_tree_refusal(project, args)
    if refusal:
        out("[run-test-gate] %s" % (refusal,))
        return E_ASK
    out("[run-test-gate] this command line is not refused at the door: "
        "nothing was measured")
    return E_OK


def _answer(args, out):
    """The exit code of the run `args` asks for, printed through `out`."""
    # THE THIRD ARM, BEFORE ANYTHING ELSE IS ASKED. `--full` asks about the
    # whole product rather than one phase or one task, so a phase positional
    # beside it and a `--task` beside it are both a caller asking two
    # different questions in one invocation - refused rather than one side
    # silently winning. Its ABSENCE, symmetrically, still needs a phase: this
    # positional was optional only so `--full` could omit it.
    if args.full and args.phase is not None:
        out("[run-test-gate] --full asks about the whole product and takes "
            "no phase - drop %r or drop --full" % (args.phase,))
        return E_ASK
    if args.full and args.task is not None:
        out("[run-test-gate] --full and --task are refused together - the "
            "whole product is never one task's claim")
        return E_ASK
    if not args.full and args.phase is None:
        out("[run-test-gate] a phase is required unless --full is given")
        return E_ASK
    if args.own:
        # THREE REFUSALS, EACH NAMED, BEFORE ANYTHING ELSE IS ASKED. `--task`
        # is not optional: an executor's own tests are a TASK's claim, never
        # a phase's, and `own_gate_of` has no phase-scope reading to fall
        # back to. `--record` and `--reconcile` are refused because there is
        # nothing here that either one could act on - this run writes no row
        # and no pointer, so recording one is not merely skipped, it is a
        # flag asking for a write this path never makes.
        if args.task is None:
            out("[run-test-gate] --own requires --task - an executor's own "
                "tests are a task's claim, never a phase's")
            return E_ASK
        if args.record:
            out("[run-test-gate] --own refuses --record - this run writes "
                "no row and no pointer, ever")
            return E_ASK
        if args.reconcile:
            out("[run-test-gate] --own refuses --reconcile - there is no "
                "pointer from this path for it to repair")
            return E_ASK
    # THE PLUGIN'S ONE ANSWER to which project a named manifest belongs to
    # (`_output.project_of_manifest`, re-exported by `_panel_write` and asked
    # through it here and by `full-gate.py`) - never
    # a count of directories, which is right only for `<T>/docs/audit/<file>`
    # and records anywhere else into a plan outside the project.
    project = args.project_dir or _panel_write.project_of_manifest(
        args.manifest)
    tree, tree_err = tree_of(args, project)
    if tree_err:
        out("[run-test-gate] %s" % (tree_err,))
        return E_ASK
    wave_err = wave_tree_refusal(project, args)
    if wave_err:
        out("[run-test-gate] %s" % (wave_err,))
        return E_ASK
    try:
        manifest = _mio.load_manifest(args.manifest)
    except Exception as exc:
        out("[run-test-gate] cannot read the manifest: %s" % exc)
        return E_ASK
    if args.kept_only and args.base_of is None:
        out("[run-test-gate] --kept-only answers a --base-of question and "
            "is refused without one")
        return E_ASK
    if args.recorder_from is not None and args.base_of is None:
        out("[run-test-gate] --recorder-from names the tree a red ran in, "
            "for a --base-of run to carry its recorder writes, and is refused "
            "without one")
        return E_ASK
    if args.landed is not None:
        return _run_landed(project, args, manifest, tree, out=out)
    if args.base_of is not None:
        return _run_base_of(project, args, manifest, tree, out=out)
    if args.full:
        return _run_full(project, args, manifest, out=out)
    if args.reconcile:
        report = _ev.reconcile(project, args.manifest,
                               session_id=os.environ.get("CLAUDE_CODE_SESSION_ID"))
        out("[run-test-gate] reconcile: %d subject(s) in the ledger and the "
            "plan's records" % (report["subjects"],))
        for line in report["moved"]:
            out("  moved:    %s" % (line,))
        for line in report["already"]:
            out("  already:  %s" % (line,))
        for line in report["refused"]:
            out("  REFUSED:  %s" % (line,))
        if report["unreadable"]:
            out("  %d unreadable row(s) were skipped - a torn line is counted "
                "here rather than dropped in silence" % (report["unreadable"],))
        for label in report.get("unreadablePlanFiles") or []:
            out("  UNREAD:   %s would not read, so no record it holds was "
                "reconciled" % (label,))
        for label in report.get("unreadableRecords") or []:
            out("  UNREAD:   %s - no pointer is derived from it, and it was "
                "left as it is" % (label,))
        return E_FAIL if report["refused"] or report.get(
            "unreadablePlanFiles") or report.get("unreadableRecords") else E_OK
    if args.own:
        commands, source, err = own_gate_of(manifest, args.phase, args.task)
    else:
        commands, source, err = gate_of(manifest, args.phase, args.task)
    if err:
        out("[run-test-gate] %s" % err)
        return E_ASK
    commands, not_commands = split_not_commands(commands, manifest)
    for name in not_commands:
        # SAID, NEVER RUN, NEVER RED. A `review-only:` value is a read of the
        # diff for the sign-off reviewer; handed to a shell it is a syntax error
        # that reddens every gate carrying it. `--json` keeps stdout parseable.
        if not args.as_json:
            out("[run-test-gate] %s is not a command (it declares itself "
                "review-only) - not run, and not a failure. Remedy: re-derive "
                "the gate so it leaves the entry out (`audit-task.py retarget "
                "%s --gate-drop %s`, or `scope <task> --gate-drop %s`); the "
                "reviewer is asked it instead."
                % (name, args.phase, name, name))
    also = [p.strip() for p in (args.also or "").split(",") if p.strip()]
    if also and args.task is not None:
        out("[run-test-gate] --also groups PHASES for one phase-scope run, and "
            "--task narrows it to one task - the two answer different questions")
        return E_ASK
    if also:
        _group, gerr = group_owned_files(manifest, args.phase, also)
        if gerr:
            out("[run-test-gate] %s" % (gerr,))
            return E_ASK
    subject = args.task if source == "task" else args.phase
    if not commands and args.task is None:
        for line in deferred_signoff_steps(manifest, args.phase, also, commands,
                                           tree or project)[1]:
            (_say_on_stderr if args.as_json else out)(
                "[run-test-gate] %s" % (line,))
    if not commands:
        # The EMPTY gate is a designed state (`audit-task.py:_phase_gate`), so it
        # is reported as itself rather than as a pass: saying "green" here would
        # claim a measurement nobody made. WHOSE empty gate it is decides the
        # sentence: a task whose gate was cleared is still graded by its phase
        # at sign-off - when that phase HAS a gate - while an empty phase gate
        # leaves review alone.
        said = empty_gate_sentence(manifest, args.phase, args.task, source)
        res = empty_gate_result(source, said)
        res["subject"] = subject
        # RECORDED, because an EMPTY answer is an answer: without a row a done
        # task reads as work that never carried evidence, and
        # `--fail-on no-test-evidence` names it with a repair (run the gate)
        # that has nothing to run.
        if args.record:
            res["recorded"] = _record_run(project, args, res, source, [],
                                          manifest, out=out)
        code = E_UNRECORDED if record_failed(res) else E_OK
        if args.as_json:
            out(json.dumps(res, indent=2, sort_keys=True))
            return code
        out("[run-test-gate] %s" % (said,))
        if code == E_UNRECORDED:
            out(unrecorded_line(res))
        return code
    owns, terr = (group_owned_files(manifest, args.phase, also) if also
                  else owned_files(manifest, args.phase, args.task))
    if terr:
        out("[run-test-gate] %s" % terr)
        return E_ASK
    # THE PRE-GATE, A TASK-SCOPE STAGE ALONE (`pre_gate_stage`), asked of the
    # declared gate before anything joins it. `--own` runs the task's own
    # suites and nothing ahead of them.
    pre_stage = None
    if args.task is not None and not args.own:
        pre_stage, pre_said = pre_gate_stage(manifest, commands)
        if pre_said:
            (_say_on_stderr if args.as_json else out)(
                "[run-test-gate] %s" % (pre_said,))
    pre_steps = ([pre_stage[:2]] if pre_stage is not None
                 and pre_stage[1] is not None else [])
    # THE SELECTION'S CLOCK: on a measured run, from here to the first step -
    # gathering the affected suites, the identity and the reuse lookup, the
    # reach reading, and `run_gate`'s reading of the tree before its first step
    # - is `selectionMs` (`_evidence_io.SELECTION_KEY`), read by `run_gate`
    # where its own step clock starts; on a repeat, which runs no step, from
    # here to the identity, whose time and the lookup's are the repeat's
    # `durationMs`. The two never overlap on either path.
    selection_started = time.monotonic()
    # THE TASK'S OWN GATE, AND WHAT ITS CHANGE CAN BREAK. The declared part is
    # what the gate digest binds a commit to, while the affected steps are
    # measured, never declared.
    published_extra = []
    affected_info = None
    reach, reach_why = None, None
    # What the reach reading is handed, once the gathering has run; None when
    # this run reads no reach at all.
    reach_args = None
    # A task borrowing its phase's gate (`source == "phase"`) runs the wide gate
    # already, so it is not asked.
    if args.task is not None and not args.own and source == "task":
        always, always_problem = task_gate_always_setting(
            _ev.project_config_for(args.manifest, args.project_dir)[1])
        required, required_problem = task_gate_required_setting(
            _ev.project_config_for(args.manifest, args.project_dir)[1])
        for problem in (always_problem, required_problem):
            if problem:
                out("[run-test-gate] %s - this task's run cannot tell which "
                    "suites the project never defers; fix the config key, or "
                    "remove it" % (problem,))
                return E_ASK
        block_share, share_problem = task_gate_block_share_setting(
            _ev.project_config_for(args.manifest, args.project_dir)[1])
        if share_problem:
            out("[run-test-gate] %s - fix the config key, or remove it for the "
                "default" % (share_problem,))
            return E_ASK
        gate_records = (member_records(project, args.manifest, manifest,
                                       args.phase, tree)
                        if tree is not None else ())
        # ARMED AROUND THE GATHERING TOO: its listings are project commands in
        # sessions of their own, so a SIGTERM with no handler would leave them
        # running. Armed, a stop signal surfaces as an interrupt that tears each
        # one down on its way out; nothing has run yet, so nothing is recorded,
        # and the stop is said as that (`stopped_before_run`).
        seen = {}
        previous = _arm_interrupt()
        try:
            extra, published_extra, affected_info = affected_steps(
                tree or project, tree is not None, manifest, args.phase,
                args.task, commands, records=gate_records, seen=seen,
                project=project, manifest_path=args.manifest, always=always,
                required=required)
        except KeyboardInterrupt as exc:
            return stopped_before_run(
                exc, _say_on_stderr if args.as_json else out)
        finally:
            _disarm_interrupt(previous)
        reach_args = (tree or project, manifest, args.phase, args.task,
                      commands, extra, affected_info, seen, project,
                      args.manifest)
        commands = commands + extra
        if not args.as_json:
            for line in affected_lines(affected_info):
                out("[run-test-gate] %s" % (line,))
    # THE PHASE GATE'S RUN RUNS WHAT ITS TASKS DEFERRED (`deferred_signoff_steps`),
    # each suite its entries do not run as a step of its own, published so the
    # record keeps the command sign-off reads back. One that cannot be spelled
    # stops the run before anything runs: a green here would be sign-off's
    # evidence over suites nothing ran.
    if args.task is None:
        extra, deferred_said, deferred_why = deferred_signoff_steps(
            manifest, args.phase, also, commands, tree or project)
        if deferred_why is not None:
            out("[run-test-gate] REFUSED: %s - nothing was run, since a green "
                "of this gate would back a sign-off over suites no run ran"
                % (deferred_why,))
            return E_ASK
        for line in deferred_said:
            (_say_on_stderr if args.as_json else out)(
                "[run-test-gate] %s" % (line,))
        commands = commands + extra
        published_extra = [command for _name, command in extra]
    # READ BACK THE WAY THE COMMITTER READS A ROW. Which of these steps are the
    # declared gate is `_ev.declared_steps`' answer - the one `commit-task-work`
    # gives over the recorded row - so the digest below is taken over exactly
    # the part a later comparison recovers, never over a second split of it.
    declared_commands = commands[:len(_ev.declared_steps(
        [name for name, _command in commands])[0])]
    # WHAT THIS TASK'S RUN LEAVES TO THE PHASE GATE (`phase_gate_only_plan`),
    # asked after the affected steps joined, so a step any arm proposed is
    # weighed, and after the declared part was read, so the digest above stays
    # the declared gate's - the binding compares it with the plan. Everything
    # below - the identity, the reach, the steps run - is taken over what is
    # left to run. A task-scope recorded or plain run only: the phase gate
    # ignores the setting, and `--own` runs the task's own suites alone.
    left_plan = None
    if args.task is not None and not args.own:
        _cfg_project, config = _ev.project_config_for(args.manifest,
                                                      args.project_dir)
        named, problem = _config_rules.phase_gate_only_setting(config)
        if problem:
            out("[run-test-gate] %s - this task's run cannot tell which of its "
                "commands the project leaves to the phase gate; fix the config "
                "key, or remove it to run every command" % (problem,))
            return E_ASK
        if named:
            left_plan = phase_gate_only_plan(
                commands, _ev.phase_gate_steps(
                    manifest, _phase_by_id(manifest, args.phase)), named)
            say = _say_on_stderr if args.as_json else out
            for line in phase_gate_only_lines(left_plan, args.phase):
                say(line)
            commands = left_plan["run"]
            reach_args = _narrow_reach(reach_args, commands)
    if left_plan is not None and left_plan["left"] and not commands:
        return _all_left(project, args, manifest, source, subject,
                         declared_commands, left_plan["left"], out=out)
    # ONE CALL FOR THE DECLARED ENTRY AND THE AFFECTED STEPS, when both are the
    # plan's recorded spelling over different paths (`_affected.joined_steps`).
    # Joined AFTER the split above, so what the setting leaves to the phase
    # gate is decided step by step as each arm proposed it, and after the
    # declared part was read, so the digest is the declared gate's. The
    # identity below is taken over the steps as they stood before the join:
    # the same two lists are the same gate whichever way they are called.
    # A CHANGED MODULE'S OWN STAGED SUITE RUNS AS THE BLOCKS ITS CHANGE
    # REACHES (`staged_cuts`), on a task-scope run of the task's own gate: the
    # phase gate's run never cuts, so whatever a task gate left out runs at
    # sign-off. Cut after the declared part was read, so the digest stays the
    # declared gate's, and before the identity, which carries the cut.
    cuts, cut_published = [], []
    if affected_info is not None:
        gate_task = ([t for t in _phase_by_id(manifest, args.phase)
                      .get("tasks") or [] if isinstance(t, dict)
                      and t.get("id") == args.task] or [{}])[0]
        changed, changed_why = task_changed_paths(
            tree or project, gate_task.get("files"), tree is not None,
            records=gate_records)
        owed, owed_why = failing_from_blocks(project, args.manifest, gate_task,
                                             tree or project)
        if changed is None or owed is None:
            cut_said = ["blocks: no staged suite is cut - %s, so each runs "
                        "whole" % (changed_why or owed_why,)]
        else:
            cut_commands, cuts, cut_said = staged_cuts(
                tree or project, commands, changed, block_share, owed=owed)
            owable = cut_owable(manifest, args.phase) if cuts else None
            if owable is not None:
                cut_said = ["blocks: no staged suite is cut - %s, so each runs "
                            "whole" % (owable,)]
            else:
                cut_published = [now for (_n, now), (_m, was)
                                 in zip(cut_commands, commands) if now != was]
                commands = cut_commands
                affected_info = owe_cuts(affected_info, cuts)
        if not args.as_json:
            for line in cut_said:
                out("[run-test-gate] %s" % (line,))
    unjoined = commands
    if affected_info is not None:
        commands, joined_said = _affected.joined_steps(
            commands, _phase_by_id(manifest, args.phase) or {},
            manifest.get("meta"))
        # Printed as the affected lines above are, and withheld from `--json`
        # with them: the joined step's name in the steps says the same.
        if not args.as_json:
            for line in joined_said:
                out("[run-test-gate] %s" % (line,))
    # THE HALF OF THE OVERLAP QUESTION THAT NEEDS NOTHING FROM THE RUN, asked
    # here rather than at the end of one. Both sides of it - the files the work
    # declares, and the fact that an empty declaration can be related to nothing -
    # are in hand before the first command starts, so paying for a whole suite to
    # be told this is a cost entirely of ordering. `render` still prints the same
    # sentence off the row afterwards; this is the reader getting it in time to
    # act on it.
    settled = declared_coverage_answer(owns)
    if settled is not None:
        out("[run-test-gate] coverage, before anything runs: %s. Nothing this "
            "gate does can change that answer, so it is said now rather than "
            "after the wait." % (settled[1],))
    # ASKED BEFORE THE GATE AND WHATEVER THE ANSWER IS. The identity is what the
    # row this run writes has to carry, so a `--no-reuse` run computes one too -
    # a forced measurement that recorded no identity would leave the next run
    # nothing to match, which turns one operator's override into everybody's.
    #
    # `--own` ASKS NONE OF THIS. It writes no row, ever, so there is no
    # identity for a LATER run to match and no earlier row here to repeat -
    # `reuse_identity` and the lookup it feeds are both a cost this run has
    # no question to spend them on.
    started = time.monotonic()
    named, bad_names = _ev.parse_reuse_only(args.reuse_only)
    if bad_names:
        # Where `_say_refused` prints: stderr under `--json`, whose stdout is
        # the one JSON object.
        (_say_on_stderr if args.as_json else out)(
            "[run-test-gate] --reuse-only takes RUNID:DIGEST, the run id and "
            "the `record` digest a recorded run printed; not that shape, so "
            "named nothing: %s" % (", ".join(bad_names),))
    # `(source row, repeated names, commands to measure)` when only some of the
    # gate is to run (`repeat_plan`), else None.
    part = None
    if args.own:
        identity = {"key": None,
                    "basis": "--own is never recorded, so nothing here is "
                             "ever repeated"}
        prior = None
        newer = None
    else:
        # `group=also`: a group run and a solo run over the same files are two
        # claims, so the members a run owns are part of what a repeat must match.
        # The pre-gate is in what a repeat must match, and a pre-gate grading
        # a path the identity leaves out is measured on every run, as an entry
        # would be.
        identity = reuse_identity(project, args.manifest, manifest,
                                  pre_steps + unjoined, owns, group=also,
                                  tree=tree, blocks=cuts)
        if identity.get("unexcluded"):
            # A NARROWING THAT DID NOT APPLY, SAID RATHER THAN LEFT FOR A COUNT TO
            # IMPLY. `recorded_paths` tried to leave this plugin's own writes out of
            # the tree's content identity and could not, for one of these; the
            # identity below still includes the path as source, so it will keep
            # changing on every recorded run and no repeat will ever fire for it.
            for path, why in identity["unexcluded"]:
                out("[run-test-gate] %s is a path this plugin writes, but it %s - "
                    "so it stays inside the content identity rather than being "
                    "left out of it, and a run that changes it can never be "
                    "matched by a later one." % (path, why))
        prior = None
        newer = None
        widened = None
        if identity.get("grading"):
            # THE ONE SUBJECT THIS IDENTITY CANNOT SPEAK FOR. Driven before this
            # line existed: a gate whose single entry validates the plan reported
            # GREEN over a plan that no longer validated, because the plan is among
            # the paths the identity leaves out. The refusal is printed rather than
            # silent, and it names the entry - an operator who sees a gate measure
            # every time is owed the reason, or the next reader removes the cache.
            for name, path in identity["grading"]:
                out(left_out_line(name, path))
            # ...AND IT IS THE ENTRY THAT IS MEASURED, NOT THE WHOLE GATE. The
            # entries beside it grade the tree the identity holds, so each is
            # repeated from the newest row that measured it, exactly as a whole
            # gate is below, and only the grading entries run.
            repeatable, graded_commands = repeat_plan(commands,
                                                      identity["grading"])
            if repeatable and not args.no_reuse:
                candidate = _ev.reuse_candidate(
                    _ev.read_rows(project,
                                  manifest_path=args.manifest)["rows"], source,
                    subject_ids(args.phase, args.task, source),
                    identity["key"], REUSABLE_STATUS, steps=repeatable)
                refused = _ev.reuse_refusal(candidate, named)
                if refused is None:
                    part = (candidate, repeatable, graded_commands)
                _say_refused(args, out, candidate, refused, named)
        elif not args.no_reuse:
            ledger = _ev.read_rows(project,
                                   manifest_path=args.manifest)["rows"]
            candidate = _ev.reuse_candidate(
                ledger, source, subject_ids(args.phase, args.task, source),
                identity["key"], REUSABLE_STATUS)
            refused = _ev.reuse_refusal(candidate, named)
            if refused is None:
                prior = candidate
            elif refused == "none" and identity.get("wide"):
                candidate, refused = widened_repeat(
                    ledger, source, subject_ids(args.phase, args.task, source),
                    identity["wide"], named)
                if refused is None:
                    reading, moved = widened_reading(
                        project, args.manifest, identity, tree or project, owns,
                        _ev.recorded_paths(project, args.manifest)[0], tree=tree)
                    if moved is None:
                        prior, widened = candidate, candidate
                    else:
                        (_say_on_stderr if args.as_json else out)(
                            "[run-test-gate] run %s is not repeated over the "
                            "grown list: %s" % (candidate.get("runId"), moved))
            _say_refused(args, out, candidate, refused, named)
            newer = _ev.newer_for_identity(ledger, identity["key"], prior)
    # LAST ROUND'S REDS, AS A STAGE OF THEIR OWN (`red_first_stage`): a
    # task-scope run that measures, when the task's previous run was red. A
    # stage taken measures the whole gate - no part of it repeated from an
    # earlier run - so a green stage leaves a verdict that is all this run's
    # own. Its suites are taken out of the gate's steps that can be spelled
    # without them (`red_first_beside`), so they run once; `commands` stays the
    # declared gate, and `run_commands` is what runs. It runs beside the gate
    # only where the two cannot share state (`stage_alongside`), else first.
    stage, leaned_on, run_commands, alongside = [], [], commands, False
    if prior is None and args.task is not None and not args.own:
        stage_read = red_first_or_why(project, args.manifest, manifest,
                                      args.phase, args.task, tree or project)
        stage, stage_said = stage_read["stage"], stage_read["lines"]
        for line in stage_said:
            (_say_on_stderr if args.as_json else out)(
                "[run-test-gate] %s" % (line,))
        if stage and part is not None:
            (_say_on_stderr if args.as_json else out)(
                "[run-test-gate] red-first: the steps an earlier run measured "
                "are measured again rather than repeated from run %s, since "
                "this run follows a red" % (part[0].get("runId"),))
            part = None
        if stage:
            run_commands, leaned_on, beside_said = red_first_beside(
                stage, commands, manifest, args.phase)
            alongside, where = stage_alongside(
                stage, run_commands, stage_read["isolated"], manifest,
                args.phase)
            for line in beside_said + [where]:
                (_say_on_stderr if args.as_json else out)(
                    "[run-test-gate] %s" % (line,))
    if prior is not None:
        # A REPEAT'S TWO FIGURES SPLIT ONE WINDOW AT `started`, read off one end
        # reading: its selection is the gathering, up to the identity, and its
        # `durationMs` the identity and the lookup that found the row it repeats -
        # so the two add up to the time from the start of gathering to here and
        # neither holds any of the other.
        ended = time.monotonic()
        chose = int((started - selection_started) * 1000)
        res = reused_result(identity, prior,
                            int((ended - selection_started) * 1000) - chose,
                            newer=newer)
        if widened is not None:
            res = widened_result(res, widened, identity, reading,
                                 tree_key=(_ev.tree_key(tree) if tree is not None
                                           else None))
        res[_ev.SELECTION_KEY] = chose
    else:
        # ARMED AROUND THE MEASUREMENT AND NOWHERE ELSE. This is the window a stop
        # signal actually lands in - a gate step is where the wall clock goes - and
        # arming it wider would mean holding a handler over the recording below, where
        # a second Ctrl-C should be free to stop a session that is already stopping.
        previous = _arm_interrupt()
        try:
            # THE REACH IS READ HERE, ON A MEASURED RUN ALONE: a repeat runs
            # nothing, so it observes nothing and starts none of the listings
            # the reading may need - it carries its source run's reading
            # (`reused_result`). Read before the first step, inside the same
            # armed window, so a stop during it is a stop before anything ran.
            if reach_args is not None:
                try:
                    reach, reach_why = reach_or_why(*reach_args)
                except KeyboardInterrupt as exc:
                    return stopped_before_run(
                        exc, _say_on_stderr if args.as_json else out)
            res = run_gate(tree or project,
                           run_commands if part is None else part[2],
                           owns=owns,
                           timeout=args.timeout,
                           recorded=_ev.recorded_paths(project,
                                                       args.manifest)[0],
                           task_scope=args.task is not None,
                           keep_text=args.own,
                           derived_check=(
                               derived_gate_check(manifest, args.phase)
                               if args.task is None else None),
                           muted=declared_mutes(manifest),
                           preamble=declared_preamble(manifest),
                           withheld=withheld_mutes(manifest, args.task),
                           task=args.task,
                           selection_started=selection_started,
                           # `--json` keeps stdout parseable, so its note goes
                           # to stderr instead of being dropped.
                           say=(_say_on_stderr if args.as_json else out),
                           pre_gate=pre_stage, red_first=stage,
                           red_first_held=leaned_on,
                           red_first_alongside=alongside,
                           sweep_keep=declared_test_files(
                               manifest, args.phase, args.task),
                           resources=gate_resources_of(args),
                           plan_entries=plan_declared(manifest, args.phase),
                           launch=args.launch)
        finally:
            _disarm_interrupt(previous)
        if part is not None:
            res = part_reused_result(res, part[0], part[1], commands)
        # ON THE MEASURED RUN AND NOT ON THE REPEAT'S SOURCE. `run_gate` takes no
        # manifest and must not: it is the function the cases drive without a
        # repository around it, and an identity computed inside it would be a
        # second reading of the tree taken after the first command had already
        # had its chance to rewrite one.
        res[_ev.REUSE_KEY] = identity["key"]
        res["reuseBasis"] = identity["basis"]
        res[_ev.REUSE_SCOPE_KEY] = identity.get("wide")
        if tree is not None and isinstance(res.get("testedState"), dict):
            res["testedState"]["tree"] = {"key": _ev.tree_key(tree)}
        # PHASE-SCOPE ONLY, and asked of THIS run's own steps - a task-scope
        # run is narrowed by its own `tests.gate`, whose rules are
        # `_invariants`' and not `meta.phaseGate`'s, so neither claim is one
        # this run was ever measured against.
        if args.task is None:
            narrowed = narrowed_gate_claim(manifest, args.phase)
            if narrowed is not None:
                res["narrowed"] = narrowed
            shadow = shadow_gate_claim(manifest, args.phase, res.get("steps"))
            if shadow is not None:
                res["shadow"] = shadow
    # THE LOG IS WRITTEN HERE - AFTER `run_gate` RETURNS, OUTSIDE ITS TREE
    # BRACKET, and only for `--own`. `res.pop`, not a peek: the render below
    # takes only the bounded step lines, `_evidence_io.MAX_FAILING` failing
    # lines per step and the verdict - `stepText` carries the WHOLE thing,
    # and leaving it on `res` would put it in `--json` too, which is exactly
    # the unbounded reach this whole feature exists to close off.
    raw_log_path = None
    if args.own:
        step_text = res.pop("stepText", None)
        if step_text is not None:
            raw_log_path = _write_own_log(args.manifest, args.project_dir,
                                          step_text)
    # `gateSource` IS RECORDED AND `subject` IS NOT, and the split is the rule
    # about a cached claim rather than an oversight. Provenance is not
    # recoverable from the row - `_evidence_io.row_for` carries the reasoning -
    # while the subject is: it is the `taskId` the row already holds whenever
    # `gateSource` is `task`, and the `phaseId` otherwise. So one crosses into the
    # ledger and the other stays a fact of this process's own output.
    res["gateSource"] = source
    res["subject"] = subject
    if left_plan is not None and left_plan["left"]:
        res[_ev.LEFT_TO_PHASE_GATE_KEY] = left_plan["left"]
    if res.get(_ev.VERDICT_SOURCE) != _ev.REUSED:
        res["banners"] = verdict_banners(res)
    if also:
        # WHICH MEMBERS THIS ONE RUN OWNED, on its row: a group member's copied
        # pointer is checked against it, and the carrier's row alone could not
        # say whose files its coverage and its tree bracket covered.
        res["groupWith"] = list(also)
        # ...and in the coverage basis, by member, so the files another member
        # declares are not read as the carrier's own declaration.
        mine = set(owned_files(manifest, args.phase)[0] or [])
        theirs = []
        for member in also:
            files = [f for f in (owned_files(manifest, member)[0] or [])
                     if f not in mine]
            if files:
                theirs.append("%s declared by %s (group member)"
                              % (", ".join(files), member))
        if theirs:
            res["coverageBasis"] = "%s; one run for the group: %s" % (
                res.get("coverageBasis") or "no coverage basis was recorded",
                "; ".join(theirs))
    # THE REMEDY LINE'S OWN GATE. `_render_verdict` composes a `retarget
    # --gate-drop` call for a duplicated phase-scope suite, and it needs the
    # manifest PATH to do it - but `gateSource` alone cannot say whether this
    # was a phase-scope run: a task borrowing its phase's gate ALSO carries
    # `gateSource == "phase"` (`graded_by`'s own check is this one -
    # `args.task is None`). So the path is carried only when this run is
    # genuinely phase-scope, and a task-scope run - borrowed gate or its own -
    # never gets a phase retargeted out from under it.
    if args.task is None:
        res["manifestPath"] = args.manifest
    # The resolved gate, as a digest the row carries: what `commit-task-work`
    # compares so a `meta.buildCommands` edit after a green is a changed gate.
    if affected_info is not None:
        res["affected"] = affected_info
    # THE REACH, AN OBSERVATION OF THIS RUN: on the result for `--json` and for
    # the row `_record_run` writes in the row's bounded shape, and printed
    # beside the verdict below from the whole reading, bounded as it prints.
    if reach is not None:
        res[_ev.GATE_REACH_KEY] = _ev.gate_reach_record(project, reach)
    if reach_why is not None:
        res[_ev.GATE_REACH_NOT_ASKED_KEY] = reach_why
    # A TASK RUN'S RED, READ AGAINST ITS BASE - measured runs only: a repeated
    # verdict already carries the reading its source run made. Advisory, so a
    # ledger that will not read is said in the basis rather than raised.
    if args.task is not None and base_read_due(res):
        found = base_reading(res, args.task,
                             lambda: _ev.read_rows(
                                 project, manifest_path=args.manifest)["rows"])
        if found is not None:
            res[_ev.BASE_RED_KEY] = found
    # A RED RUN'S STEPS READ AGAINST THE SUBJECT'S LAST RECORDED RUN, on a run
    # that measured: the ledger is read here, before this run is written to it,
    # so the run compared with is always an earlier one.
    timed = step_time_or_none(
        res, args.phase, args.task,
        lambda: _ev.read_rows(project, manifest_path=args.manifest)["rows"])
    if timed is not None:
        res[_ev.STEP_TIME_KEY] = timed
    res[_ev.GATE_DIGEST_KEY] = _ev.gate_digest(
        [name for name, _command in (declared_commands or [])],
        (manifest.get("meta") or {}).get("buildCommands"))
    # STRICTLY AFTER THE VERDICT, and that placement is the whole of it: the
    # evidence file, the journal and the manifest all live inside the repository
    # this run has just described with `git status --porcelain`, so a write above
    # this line would appear in the very comparison it is being judged by. Every
    # measurement `run_gate` makes is complete before anything here writes.
    if args.record:
        res["recorded"] = _record_run(
            project, args, res, source,
            declared_commands + [("", c) for c in published_extra]
            + [("", c) for c in cut_published]
            + [("", c) for _n, c in pre_steps]
            + [("", c) for _n, c in stage]
            + _narrowed_published(commands, run_commands, declared_commands,
                                  published_extra),
            manifest, out=out)
    if args.as_json:
        out(json.dumps(res, indent=2, sort_keys=True))
        # ONE TERM, BECAUSE THE STATUS NOW CARRIES BOTH FACTS. This read
        # the owned writes as a SECOND term beside the word, which is precisely
        # the shape of the fault: the exit code refused a run the record called
        # `passed`, and only the exit code was ever right. `run_status` answers
        # `gate-mutated` for exactly the set this expression used to add on, so
        # a `passed` here is now a run that rewrote nothing it owns - by
        # construction rather than by a second opinion that can drift.
        #
        # The overlap is absent from this expression ON PURPOSE: it is reported,
        # not enforced, and a machine reader that wants to act on it has the
        # field. Folding it in here would make the decision this entry declined.
        # `treeMutatedForeign` is absent for the same reason and a second one -
        # it is the half nothing can attribute. `row_is_red` is the one reading
        # of "did this run pass", so this exit and the ledger's agree - and a
        # run the plan holds no record of answers neither 0 nor 1.
        if record_failed(res):
            return E_UNRECORDED
        return E_FAIL if _ev.row_is_red(res) else E_OK
    # WHOSE gate ran is printed, not left to be inferred from the id: under
    # `--task` a task with no gate of its own is measured by the PHASE's, and a
    # reader who assumed otherwise would credit the wrong declaration. So a
    # task-scope run names both ids here, and says it again under the banner.
    if args.task is None:
        out("[run-test-gate] %s: %d command(s), phase gate%s"
            % (args.phase, len(commands),
               " - one run for the group with %s, owning all of their files"
               % (", ".join(also),) if also else ""))
    else:
        out("[run-test-gate] task %s in phase %s: %d command(s), %s"
            % (args.task, args.phase, len(commands),
               "its own gate" if source == "task"
               else "the phase's gate - %s declares none of its own"
               % (args.task,)))
    out = _graded_by_after_banner(out, graded_by(args.task, args.phase, source))
    # WHAT THE GATE SET NEVER MEASURES, beside what it did. A reader meeting a
    # green verdict with no such sentence reads broader coverage than was taken,
    # and this is the one place the sentence can be both true and cheap: the plan
    # is open, so it is derived rather than guessed. Printed before the table so
    # it is read with the verdict rather than after the reader has left.
    out("  covers:   %s" % (runtime_claim(manifest),))
    # THE DECLARED FILES NO SUITE OF THIS RUN REACHES, with the verdict: a green
    # beside one of these lines is no evidence for that file. Each opens a
    # statement (`_STATEMENT_OPENINGS`), so the short form never clips it away.
    # A repeat of a run that would read it prints the reading it copies, named.
    if res.get(_ev.VERDICT_SOURCE) == _ev.REUSED:
        said_reach = (repeated_reach_lines(project, res)
                      if reach_args is not None else [])
    else:
        said_reach = reach_lines(project, reach, reach_why)
    for line in said_reach:
        out("  %s" % (line,))
    # BEFORE THE VERDICT, so the reader who wants every line never has to
    # scroll past a red banner to find where they are - and printed only
    # when the log was actually written, which is the shape every other
    # optional line in this function already takes.
    if raw_log_path is not None:
        out("  raw log: %s" % (raw_log_path,))
    # THE GATE PRINTS THE DECLARED NARROWING, under its header and phase-scope
    # only - a task-scope run is narrowed by its OWN tests.gate, whose rules
    # are `_invariants`' and not `meta.phaseGate`'s, so naming an exclusion
    # here would describe a declaration this run was never measured against.
    # `_phases.phase_gate_default` is the ONE answer to "what a gate built
    # TODAY from meta.phaseGate would drop" - and that is NOT
    # the same claim as "was not run here". `meta.phaseGate.exclude` can be
    # edited after a phase's `testGate` was written, so a phase whose
    # `testGate` still carries a now-excluded key RUNS that key regardless -
    # `phase_gate_default` alone cannot see that, because it never looks at
    # what THIS RUN actually resolved. `commands`, from `gate_of` above, is
    # what did - so the claim this line makes is filtered against it.
    if args.task is None:
        default_excluded = _phases.phase_gate_default(
            manifest.get("meta")).get("excluded") or []
        ran_keys = set(name for name, _command in (commands or []))
        excluded = [k for k in default_excluded if k not in ran_keys]
        if excluded:
            out("  excluded: %s - meta.phaseGate.exclude declares them out "
                "of this phase's gate; they were not run here"
                % (_output.some_of(excluded),))
            # CARRIED ON THE RESULT, so `_render_verdict`'s "PHASE GATE RAN NO
            # SUITE" line reads the SAME filtered list rather than re-opening
            # the manifest to ask `phase_gate_default` a second time - and
            # never the unfiltered one, for the reason above.
            res["excludedGateKeys"] = excluded
    if identity["key"] is None:
        # THE MISSING BASIS IS THE THING TO SAY. Every other run records an
        # identity and this one cannot, so no verdict taken here will ever be
        # repeated and no earlier one could have been - and silence would leave
        # a reader wondering why their repeat did not fire, with nothing in the
        # output to read it off.
        out("  identity: NOT established - %s. Nothing measured on this tree "
            "can be repeated, in either direction." % (identity["basis"],))
    # A REPEAT IS NOT A RUN AND IS NOT RENDERED AS ONE. `render` prints a step
    # table, a tree comparison and a count, and a repeat has none of those to
    # print - filling them with the earlier run's would be this process stating
    # observations it never made.
    if res.get(_ev.VERDICT_SOURCE) == _ev.REUSED:
        return render_reuse(res, out=out)
    # A PART-REPEATED RUN IS A RUN, rendered as one, with the line saying which
    # steps it copied ahead of the table that marks them.
    if res.get(_ev.VERDICT_SOURCE) == _ev.PART_REUSED:
        out(part_reuse_line(res))
    return (render_quiet if args.quiet else render)(res, out=out)


if __name__ == "__main__":
    from _output import safe_stdio
    safe_stdio()
    # `--full` keeps its long form, and streams it: `full-gate.py` hands this
    # run's lines to an operator watching a pre-push hook as they arrive.
    raise SystemExit(_output.terse_cli(main, sys.argv[1:], success_line,
                                       long_form=("--full",)))
