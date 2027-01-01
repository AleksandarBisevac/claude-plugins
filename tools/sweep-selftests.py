#!/usr/bin/env python3
"""
Run every `--selftest` in the tree, in parallel, under the STRICTEST of the three
sweeps that used to exist.

    tools/sweep-selftests.py                     # the sweep, all cores but two (every core under CI=true or an unattended gate)
                                                 # - off CI, a budget shared with every other sweep on the machine
    tools/sweep-selftests.py PATH [PATH ...]     # only these suites, repo-relative; any other path is refused
    tools/sweep-selftests.py --shard 2/3         # the second of three cost-balanced parts
    tools/sweep-selftests.py PATH --blocks PATH=LABEL,LABEL   # only those blocks of a named staged suite
    tools/sweep-selftests.py --record-costs .github/sweep-costs.json   # write per-file timings
    tools/sweep-selftests.py --costs-from-log LOG --platform win32 --record-costs .github/sweep-costs.json
                                                 # ...or read them off a saved CI log
    tools/sweep-selftests.py --jobs 1            # serial, for a bisect
    tools/sweep-selftests.py --encoding cp1252   # the sweep again on a legacy code page: stdio codec AND, where faithful, a non-UTF-8 locale
    tools/sweep-selftests.py --encoding cp1252 --encoding-subjects   # ...over only the suites that pass is about, derived from what it sets
    tools/sweep-selftests.py --quiet             # failures and totals; no per-file lines
    tools/sweep-selftests.py --spaced            # TMPDIR and interpreter under a spaced symlink
    tools/sweep-selftests.py --encoding cp1252 --spaced   # both conditions in one execution
    tools/sweep-selftests.py --selftest          # this file's own cases

WHY THIS EXISTS. The sweep was written twice - once in `tools/verify.sh` and once
inlined in `.github/workflows/ci.yml` - and the two copies did not check the same
things. `verify.sh` asserted the EXIT CODE and nothing else. CI additionally
required the `N/M cases passed` contract, applied the `--covered` skip, and carried
the trap that a migrated file must NOT print the contract. So a file that exited 0
having asserted nothing at all was GREEN locally and RED in CI - the exact "passes
locally, fails in CI" class this repo keeps a whole skill about, living inside the
tool built to stop forgotten steps.

Two copies of a procedure is one copy and one lie. This is the one copy: both
callers run this file, so a rule added here is added to both at once.

AND IT IS PARALLEL, which is why replacing the loop beat tightening it. Measured
before this file existed: 181 files, 56.3s end to end, because `<python> <file>
--selftest` is a process start plus an import graph and the serial loop paid both
181 times while thirteen cores idled. The work is subprocess-bound, so THREADS are
the right pool - the GIL is released across `subprocess.run`, and a process pool
would only add a second layer of interpreter starts.

`sys.executable`, not `python3` or `python`. The two old copies disagreed about
that too: `verify.sh` said `python3` and CI said `python`, so on a machine where
those are different interpreters the local sweep and the CI sweep were not testing
the same thing. The child is whatever is running this file.

OUTPUT IS COLLECTED AND PRINTED SORTED, never interleaved. A parallel runner whose
log is in completion order is a log you cannot diff against yesterday's, and
"which file was it" is the first question a red sweep has to answer.

AND EVERY CHILD RUNS IN AN EMPTY DIRECTORY IT IS EXPECTED TO LEAVE EMPTY. A
suite is run with its cwd AND `TMPDIR` pointed at a scratch directory holding one
file it did not put there, and the file is red if anything was added to that
directory, or the file that was already in it was removed or rewritten. Suites here
had been leaking git fixtures into whatever directory `TMPDIR` named for a long
time, and none of the gates could see it because `TMPDIR` is normally the system
temp. `run_one` and `scratch_debris` say what each half of that buys.

AND THE HOME DIRECTORY IS A SECOND WATCHED DIRECTORY. `TMPDIR` closes the
channel a leaked `mkdtemp` uses; an absolute path under `$HOME` was still invisible,
and this product's state lives exactly there - a config tree, a usage ledger, a
panel pidfile - so a suite that resolves one of them wrongly writes somewhere no
gate was looking. `HOME` is therefore pinned per child alongside every other name a
home lookup reads, and what a child leaves there is reported by its own channel.
`home_env` is the table and says why setting one of them is not enough. The day it
landed it found a suite shelling out to the real Azure CLI, which wrote into the
operator's home directory on any machine with `az` installed - CI's ubuntu runner
among them.

AND THE CHECKOUT'S OWN `.claude/` IS A THIRD, WATCHED BY LOOKING: neither directory
above is one a suite that finds its project by its own location ever touches, so a
suite doing that wrote its restore points and ignore lines into the real checkout
with the cwd and the home both spotless. It is read before the pool starts and after
it drains, and a write is pinned on a suite only when exactly one suite's run holds
the moment it happened - otherwise it is reported unattributed, naming every
candidate. A removal or a directory made with something in it has no time of its
own to read, so a removal is reported unattributed and the directory is reported
through what is in it. The run REFUSES TO START when its temp directory has a `.git`
above it (`scratch_refusal`), which is the prevention half of this watch; the
snapshot is the detection half. The comment above `CLAUDE_CHANNEL` has the rest,
including what is left out and why.

AND THE INTERPRETER'S BYTECODE CACHE IS SENT SOMEWHERE ELSE, which is not a detail:
macOS's system python writes a shadow cache under the HOME it is given for every
script it runs, so a suite that started a grandchild by the bare name `python3`
dirtied the watched directory through no fault of its own. `PYTHONPYCACHEPREFIX`
moves every interpreter's cache - rather than one platform's spelling of it - out of
both watched trees, which is the same move `TMPDIR` makes and is the alternative to
an exemption whose premise would have to be re-checked per platform. It also makes
this file's older claim true: the sweep really cannot damage the checkout it is
testing, where before it wrote a `__pycache__` into every directory it swept. Shared
across the run rather than allocated per child, because a cache nobody may reuse is
not a cache - on a cold tree the compile lands once instead of once per file.
"""
import ast
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from concurrent import futures

try:
    import fcntl
except ImportError:
    # Windows has no `fcntl`; the sweep then takes its own budget as it always
    # did, and says so (`machine_pool`).
    fcntl = None

# The path bootstrap, adapted: this file lives in tools/, outside scripts/, so the
# anchor is found by the known layout rather than by walking up for `_output.py`.
# Same shape as `tools/where.py`, and for the same reason.
_here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(_here)
_scripts = os.path.join(REPO, "plugins", "audit", "scripts")
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)

import _output  # noqa: E402

_output.install_path()

# The coverage classifier is development code under `tools/lints/`, which
# `install_path()` never puts on the path.
_lints = os.path.join(REPO, "tools", "lints")
if _lints not in sys.path:
    sys.path.insert(0, _lints)

import _output_lints  # noqa: E402  (selftest_coverage: which modules have a suite)
import _runner_output  # noqa: E402  (plain_text: the one reading of a run's line ends)
import _loader  # noqa: E402  (load_hooks_config: the writer-session marker's name)
import _journal_io  # noqa: E402  (DRIVE_ORIGIN_ENV: the drive's origin mark)

# THE UNATTENDED MARK, read by its published name as any project's runner reads
# it. `run-test-gate.UNATTENDED_ENV` is the source, and it is not loaded here:
# that import would give every suite reaching this file an edge into the gate
# runner and all it imports, and the per-task selection reads those edges. The
# `um` cases in `tests/test_run_test_gate.py` fail when the two part.
UNATTENDED_ENV = "AUDIT_GATE_UNATTENDED"
UNATTENDED_VALUE = "true"
# The subjects a drive names for the gate it launched, read the same way and
# pinned equal to `run-test-gate.DRIVE_WRITES_ENV` by its `dw` cases;
# `CLAUDE_DRIVE_WRITES` says what they excuse.
DRIVE_WRITES_ENV = "AUDIT_GATE_DRIVE_WRITES"


def child_text(raw):
    """A child's captured bytes as text, in `\\n`-ended lines on every platform.

    A child's stdout is decoded here without universal newlines, so a Windows
    child's `\\r\\n` would reach every reader of a row's output intact - the
    replay line a staged suite prints is counted, `\\n` included, and would
    never be found. Every place this file turns a child's bytes into text reads
    them through here, so the lines are `\\n`-ended once, where the text
    enters."""
    return _runner_output.plain_text(raw.decode("utf-8", "replace"))

# The directories a sweep covers. A tuple so nothing can append to it at runtime.
#
# `tools/` IS ONE OF THEM, and that was the fix for a class rather than a file.
# Three tools here carried no cases at all - they printed a sentence saying a tool
# under `tools/` needs none - and nothing noticed, because the sweep walked only the
# plugin. That is the same silence CI's globbed sweep was written to end for
# `scripts/`: adding a file and adding a line to a list are two acts, and only one of
# them was ever enforced. A tool without a suite now fails this sweep by name.
#
# It also means every tool suite runs HERE and nowhere else. `verify.sh` and `ci.yml`
# each carried a `--selftest` line per tool for a while; the sweep covers them on
# both sides, and one path to a check beats two.
# `.claude/hooks/` IS ONE OF THEM TOO, for the same reason one step later. This
# repository's own hooks - the release guard whose docstring calls itself fail-loud
# because what it protects is irreversible, and the hook that asks a commit for its
# claims - each carried a suite that nothing ran: the sweep walked the plugin and
# `tools/`, so a change that broke either shipped green. Nothing compares this
# tuple with the documents that enumerate the roots; a root added here owes its
# mention in each of them to its author.
#
# THE SHIPPED PLUGIN IS NOT ONE OF THEM ANY MORE, and that is the point of this tuple
# losing two rows: a shipped module answers no `--selftest`, so there is nothing to run
# there. What the sweep asks of `hooks/` and `scripts/` is the question that stays
# true - does every module have a suite in `tests/`, or a named exemption - and
# `coverage_findings` asks it.
SWEEP_DIRS = (
    "tests",
    "tools",
    os.path.join(".claude", "hooks"),
)

# The contract every swept suite must print.
CONTRACT = re.compile(r"(\d+)/(\d+) cases passed")
# The line a suite prints above its contract line when it skipped a case
# (`_harness.SKIPPED_LINE`): a skip is counted as a pass in the contract, so this is
# the only place the sweep can learn the suite did not run every case it counted.
SKIPPED = re.compile(r"^skipped: (\d+)[ \t]*$", re.M)

# A file that has not finished by then is reported as a TIMEOUT rather than waited
# on forever. Neither old copy had one, so a hung selftest was indistinguishable
# from a slow machine and the sweep simply never returned.
DEFAULT_TIMEOUT = 300

# --- one concurrency budget ---------------------------------------------------
# The sweep runs files side by side, and a STAGED suite (one whose `__main__` is
# `_harness.staged_main`) runs its own blocks side by side as well. Two pools
# sized apart from each other were sized for two different machines: the sweep's
# for every core, the suite's for a share of the cores as if nothing else ran.
# On a four-core CI runner that let a staged suite be squeezed onto two cores
# while three sweep workers held the rest, and run 38370435884 killed
# `test_drive_phase.py` at the per-file cap on windows that way. So there is ONE
# budget - the sweep's `jobs` slots. A staged suite whose `STAGES` table the
# sweep reads has every block run as a job of its own, one slot each (`blocks,
# not suites`, below). One whose table it cannot read is run whole and holds
# several slots at once: up to `stage_grant(jobs)` of them, admitted in
# submission order with what is free when its turn comes (`slot_gate`), and the
# number it holds goes to the child in `STAGE_GRANT_VAR`, which
# `_harness.stage_workers()` reads. The name and the cap are `_harness.py`'s
# too; case bg0 fails when the two copies part.
STAGE_GRANT_VAR = "SWEEP_STAGE_GRANT"
FILE_TIMEOUT_VAR = "SWEEP_FILE_TIMEOUT"
STAGE_GRANT_MAX = 6
# THE PER-JOB TIMEOUT IS A HANG DETECTOR, calibrated per file - and per block
# of a staged suite - from the cost table rather than one cap for every job:
# `DEFAULT_TIMEOUT` (or `--timeout`) is the floor, and a job the table records
# as heavy gets this many times its recorded slot-seconds over the slots it
# holds now (`file_timeout`, `block_timeout`). So the table decides two
# things, the shard split and these timeouts, and a stale one can cost both:
# balance, and a timeout too tight for a job that grew past this factor of its
# entry. It cannot cost coverage, and staleness by OMISSION cannot tighten
# anything - a staged suite the table does not time is given the largest
# timeout any entry would get, an ordinary file the floor. The table is
# recorded from windows logs (`--costs-from-log`), the platform that binds, and
# keeps the longer timing when the logs carry a job twice - the plain and the
# cp1252 leg - so its seconds already carry that platform's slowness and the
# factor covers only how one windows run differs from another. That spread has
# grown: across runs 38379717433 and 38382182020 no file timed at 20s or more
# varied by more than 1.51x between its four timings; within run 40549328014
# a file's plain and cp1252 timings differed by up to 1.87x and within run
# 40715565769 by up to 1.68x; and across those two runs the four timings of
# `tools/prove-gates.py` spanned 3.22x, the slowest of them 2.44x the figure
# the table recorded from the second run. A factor of three still sits over
# that last ratio, which is the one a timeout has to fit; it is no longer
# twice the spread. Re-recorded from run 41322244766's windows logs on
# 2026-11-02: a plain and a cp1252 timing of one entry differed by up to 8.2x,
# but only on entries the new table leaves at the floor - on those it sizes
# above it, by up to 1.59x; a timing of an entry the previous table sized above
# the floor was at most 1.33x that table's figure; and no job that table timed
# used more than 0.48 of the larger of the floor and the factor times its
# figure there. Re-derive the comparison when the table is re-recorded:
# `costs_from_render` over each saved leg's logs, then the largest ratio
# between the timings of each file above 20s, and of each timing to the
# figure the table holds.
TIMEOUT_PER_COST = 3
# ...AND THE SWEEP NAMES A HUNG FILE BEFORE THE CI RUNNER KILLS THE JOB. A
# runner that reaches the job's `timeout-minutes` cancels it and names no
# step, let alone a file, so on a CI runner (`sweep_deadline`) every file's
# timeout is cut to what is left of `SWEEP_DEADLINE` seconds from the sweep's
# start: a file that starts late, behind a staged suite that held the slots,
# is given only the remainder. The arithmetic, against the `selftests` job's
# `timeout-minutes: 33` in ci.yml = 1980s: `CI_SETUP_ALLOWANCE` for what the
# cell does besides the sweep - checkout of the whole history, setup-python,
# the post steps, and this runner's own discovery and render (the windows
# cells of runs 38379717433 and 38382182020 spent 12-18s before the sweep
# step and under 5s after it; those of run 40715565769 spent 15-41s before
# it) - leaves 1860s, and the deadline sits 60s under that, so the render that
# names the hung file has a minute to print it. The deadline in turn sits
# above the heaviest calibrated timeout the table gives (tt5 prints it, with
# the job it belongs to and its basis), so it cuts a hang and never a heavy
# job's margin. Once the table timed blocks one by one that job was a single
# block, `ar-block` of `test_drive_phase.py`, whose figure on the table of
# 2026-10-28 called for 1789s - which is what moved the deadline from 1380s
# and the job from 26 minutes to 33, while each part's own run is estimated
# well under the old bound (ci.yml's `longest selftests` line carries that
# estimate and its basis). A lighter heaviest block is what lets both come
# back down. Case tt5 reads the job's
# figure out of ci.yml and the table off disk, and fails when any of the
# three stops fitting. The other side is tools/gate-parity.py's: a job ci.yml
# declares held by this deadline may carry a bound up to the smallest whole
# minute these two sum strictly under, read out of this file's AST
# (`sweep_deadline_basis`) - so both stay whole-number literals assigned here,
# under these names, or that check reports it cannot read them.
SWEEP_DEADLINE = 1800
CI_SETUP_ALLOWANCE = 120
# ...AND PAST IT NO JOB STARTS, except a replay, which is given at least this
# many seconds however little of the deadline is left. A replay runs on the
# slot its suite's last block held, a suite none of whose blocks started is
# not replayed, and no block starts past the deadline - so the replays past it
# are no more than the slots, run side by side, and together take at most this
# out of the minute the render is left. On 2026-10-27, on macOS, a replay of
# each of the four costliest staged suites over an empty list took 0.12-0.58s
# in two runs five seconds apart (`time python3 tests/<suite> --selftest
# --replay <file holding []>` re-derives it); this is ample over that for a
# slower windows runner without eating the render's minute.
REPLAY_RESERVE = 10

# THE SPACED LEG. A user's temp directory, home or virtualenv can sit under a path
# holding a space, and a path reached through a link is spelled two ways by
# `realpath`. Every suite here had only ever run under a space-free temp root, so a
# fixture that built a shell command from an unquoted path was a different command
# on such a machine and nothing here could say so. `--spaced` runs the whole sweep
# with `TMPDIR` (and its two Windows spellings) under a path holding a space that is
# reached through a symlink whose target is NOT the link's own suffix-extension -
# `/tmp` -> `/private/tmp` is the shape macOS already tests, and it is the easy one
# - and with the interpreter itself launched through a spaced path, which is how a
# virtualenv under a spaced directory looks to a child that re-runs `sys.executable`.
#
# A FILE EXEMPT FROM THE LEG NAMES WHY: `{path: reason}`, the reason being the
# product defect or the fixture that makes the suite red under a spaced path. A
# row is a debt with its cause written down, and it leaves the table when the
# cause does. Each row is checked to still name a swept file, and a table that
# holds a row again has to be named in `gate-parity.py`'s audited tables, whose
# derivation sees only a table with rows in it.
SPACED_EXEMPT = {}


# --- discovery ----------------------------------------------------------------
def sweep_files(repo=None):
    """Every `.py` under the swept directories that carries its own suite, repo-relative,
    sorted.

    Delegates to `_output.py_files`, which is the same recursive walk the lints and
    `selftest_coverage()` use. A second implementation here is how CI's old flat
    glob came to disagree with the classifier about which files exist - a file in a
    subdirectory stopped being swept and nothing went red.

    The development modules whose cases live in `tests/` (`tools/lints/`, the demo
    generators and the top-level tools `_output_lints.DEV_FILES` names) are left
    out: they answer no `--selftest`, and `coverage_findings` is what accounts for
    them.
    """
    repo = repo or REPO
    out = []
    for rel_dir in SWEEP_DIRS:
        directory = os.path.join(repo, rel_dir)
        if not os.path.isdir(directory):
            continue
        for rel, _path in _output.py_files(directory):
            out.append("%s/%s" % (rel_dir.replace(os.sep, "/"), rel))
    elsewhere = set(_output_lints.suite_elsewhere_paths(repo))
    return sorted(p for p in out if p not in elsewhere)


# WHERE A SUITE USED TO LIVE, and may not again. The suites left the plugin because the
# installed copy of it must carry none, so a `.py` that reappears under the old
# directory is a suite that ships in every install AND one this sweep no longer
# walks: green, and not run. A directory that is only listed in `SWEEP_DIRS` cannot
# say that - a walk that does not look somewhere reports nothing about it - so the
# retired roots are named and asked about directly.
RETIRED_SUITE_DIRS = (
    os.path.join("plugins", "audit", "tests"),
)


def retired_suite_files(repo):
    """Every `.py` still (or again) under a `RETIRED_SUITE_DIRS` root, repo-relative.

    A retired directory that is merely EMPTY is not a finding: an installed copy
    left behind by a checkout that predates the move holds `__pycache__` and
    nothing else, and a lint that fired on it would be one the next maintainer
    deletes.

    `repo` is REQUIRED, and not for tidiness: a function that takes no argument
    and walks the tree is read by `prove-gates.py` as a load-bearing gate owing
    rows in both of its tables, and this is a precondition `main()` refuses on,
    not a lint the tree's own rules grade.
    """
    out = []
    for rel_dir in RETIRED_SUITE_DIRS:
        directory = os.path.join(repo, rel_dir)
        if not os.path.isdir(directory):
            continue
        for rel, _path in _output.py_files(directory):
            out.append("%s/%s" % (rel_dir.replace(os.sep, "/"), rel))
    return sorted(out)


def retired_suite_refusal(retired):
    """The refusal naming `retired` (`retired_suite_files()`'s answer), or None
    when there is nothing under a retired directory."""
    if not retired:
        return None
    return ("sweep-selftests: %s - a `.py` under a directory suites left, which "
            "this sweep does not walk, so it would be green and never run; move "
            "it under %s" % (", ".join(retired), ", ".join(
                d.replace(os.sep, "/") for d in SWEEP_DIRS)))


def coverage_findings(coverage=None):
    """`(findings, total)`: one line per module the repository carries without a suite
    of its own and without a named exemption, and how many modules were looked at.

    THIS IS THE SWEEP'S HALF OF THE SHIPPED PLUGIN. It does not run a shipped module
    and does not read one for a contract line; it asks `selftest_coverage()` - the one
    classifier - and reports every defect class it names (`uncovered`, `stale_exempt`,
    `orphans`, `collisions`). `total` rides with the findings so that "no findings"
    and "looked at nothing" cannot read the same: `main` refuses a total of zero.

    `coverage` is the classifier's answer, handed in by a case that builds a tree of
    its own; None asks about this checkout.
    """
    found = coverage if coverage is not None else _output_lints.selftest_coverage()
    return list(found["defects"]), found["total"]


# --- the scratch directory a child is run in ----------------------------------
# A suite reached outside its own temp directory and destroyed what was there.
# The suite that was blamed had no `subprocess` in it at all - what it had was a
# fixture root allocated with `tempfile.mkdtemp()` and never removed. That is
# invisible on a developer's machine, because `mkdtemp` answers to `TMPDIR` and
# `TMPDIR` is the system temp, where a stray `.git/` and `docs/` tree joins
# thousands of others. Point `TMPDIR` at the directory you are working in - which an
# agent sandbox does, and which this runner now does deliberately - and the same
# suite deposits a git repository beside your files and leaves it there.
#
# THE FILE PLACED BEFORE THE RUN IS THE DESTRUCTIVE HALF. A directory checked only
# for strays reports a suite that DELETED what was already in it as perfectly clean,
# and deleting a developer's work is the sharper of the two failures. So something
# is put there first, and it has to come back with its bytes intact.
SENTINEL = "left-by-the-runner"
SENTINEL_BYTES = b"a selftest must not write outside the fixtures it makes itself\n"

# Every variable a temp allocator reads. All three, because `tempfile` reads TMP and
# TEMP on windows and TMPDIR everywhere else, and a variable left unpinned is a
# lookup that quietly finds the shared directory again.
TEMP_VARS = ("TMPDIR", "TMP", "TEMP")

# ...and every variable that answers "where does this user keep their things". The
# reasoning for each is in `home_env`, which is also where the windows pair that
# cannot simply be listed gets derived.
HOME_VARS = ("HOME", "USERPROFILE", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
             "XDG_CACHE_HOME", "XDG_STATE_HOME", "APPDATA", "LOCALAPPDATA")


def write_file(path, data):
    """Write `data` - bytes as they are, text as UTF-8 - and close the handle
    before returning. An unclosed handle is closed at once only on an
    interpreter that counts references; elsewhere a planted file read back
    before the collector runs would be judged on bytes not yet flushed."""
    if isinstance(data, bytes):
        with io.open(path, "wb") as fh:
            fh.write(data)
        return
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(data)


def home_env(home):
    """`home` under every name a home-directory lookup reads.

    ONE SETTING IS NOT ENOUGH, which is the whole reason this is a table rather than
    a line. `HOME` alone leaves the `XDG_*` roots pointing at the real home on linux
    - they are set independently there - `USERPROFILE` pointing at it on windows,
    and `HOMEDRIVE`/`HOMEPATH`, which git for windows joins by hand, pointing at it
    on both. Each of those is a lookup that walks straight past the directory this
    runner is watching, and the suites run on ubuntu AND windows.

    THE WINDOWS PAIR IS DERIVED FROM THE PATH rather than listed, so the two halves
    cannot disagree: joining them gives `home` back by construction. On POSIX the
    split yields an empty drive and the whole path, and nothing reads either name
    there - setting them is inert rather than wrong, and one code path beats a
    platform branch nobody runs on the other platform.
    """
    out = dict((name, home) for name in HOME_VARS)
    drive, tail = os.path.splitdrive(home)
    out["HOMEDRIVE"] = drive
    out["HOMEPATH"] = tail
    return out


# --- what a child inherits from the caller, which is not a directory ----------
# THE DIRECTORIES ABOVE WERE NOT THE WHOLE OF THE AMBIENT STATE. The rest of the
# caller's environment went through untouched, and what was in it made a local
# sweep green over suites CI's ubuntu runner turned red: the Claude session a sweep
# is usually typed from, which the lock and journal code read as a live holder and
# an actor; git's SYSTEM configuration, which on a mac pins a default branch no bare
# runner has; and git's habit of guessing an identity from the hostname when none
# is configured, which a runner with no hostname identity refuses. A suite that
# leaned on any of them passed here and failed there.
#
# THE SESSION FAMILY IS DERIVED BY PREFIX, not listed, because the harness adds
# members to it and a list would be one release behind. The names outside the
# prefix are listed with their reason: `CLAUDECODE` is the harness's own marker that
# a process was spawned by it, `AUDIT_LOCK_TOKENS` is how a lock holder hands
# its claims to its children - a sweep typed from inside a held run would hand
# every suite a claim it never took - and the writer-session marker is how the
# runner tells a session's hooks it started that session, so a sweep typed from
# inside one would hand every hook a suite starts a writer's verdict. That name is
# read off the hooks' `_config`, the one place it is spelled for a hook, rather
# than written a third time here. The drive's origin mark is how a drive the
# owner typed names itself on the journal rows written under it, so a sweep that
# drive started would hand every suite its actor; that name is read off
# `_journal_io`, which is what reads the mark. The session subject says which task
# or phase a runner-started session is for, so a sweep typed inside one would hand
# every hook a suite starts that task; its name is read off the hooks' `_config`.
# The unattended mark of a drive's gate run is one of the family too: it says who
# started THIS run, and a suite's own sweep or gate run must not read it.
# Nothing is allowed through by name:
# CI's runners carry none of this family, and a suite that needs one of them sets it.
SESSION_PREFIX = "CLAUDE_"
SESSION_NAMES = ("CLAUDECODE", "AUDIT_LOCK_TOKENS",
                 _loader.load_hooks_config().WRITER_SESSION_ENV,
                 _loader.load_hooks_config().SESSION_SUBJECT_ENV,
                 _journal_io.DRIVE_ORIGIN_ENV,
                 UNATTENDED_ENV, DRIVE_WRITES_ENV)

# AN IDENTITY THE CALLER EXPORTS IS AMBIENT TOO. Refusing git's guess closes only
# half of it: a developer with one of these exported hands every suite an identity
# a bare runner never has, and a suite that commits without configuring its own
# goes green here and red there. The list is the "Git Commits" section of `git(1)`,
# exactly - the other `GIT_*` names (`GIT_DIR`, `GIT_TERMINAL_PROMPT`, ...) are not
# identity and pass through. Only what THIS runner inherits is filtered: a suite
# that sets one of these for its own child builds that child's environment itself.
GIT_IDENTITY_NAMES = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE",
                      "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL",
                      "GIT_COMMITTER_DATE", "EMAIL")

# NO DEFAULT BRANCH AND NO IDENTITY ARE PINNED, deliberately. Refusing the host's
# answers is the whole move; supplying the runner's own would hide a suite that
# still leans on the host behind a value only this runner provides. The host's
# global config is out of reach already - HOME is a scratch directory with no
# `.gitconfig` in it. `GIT_CONFIG_COUNT` rather than a file planted in that home,
# because a planted file is one more thing the home channel would have to excuse;
# the one git these pairs cannot reach gets a file outside it, below the table.
#
# NO BACKGROUND HOUSEKEEPING EITHER, and this is the one place that reaches every
# git a suite starts. A commit, merge or fetch ends by spawning a DETACHED
# `git maintenance run --auto` that outlives the command, so it can still be
# working in a fixture repository while the suite reads or deletes it. A fixture
# prefix switches it off only for the suites that use the prefix, and many call
# bare `git`. `maintenance.auto` stops the spawn - `gc.auto` alone does not - and
# `gc.auto` stops the direct `gc --auto` an older git runs instead. The protocol
# these pairs travel by is read by git 2.31 and later; the selftest asks the
# child's own git to read `maintenance.auto` back, so a runner with an older git
# fails there rather than housekeeping in silence.
GIT_ENV = (("GIT_CONFIG_NOSYSTEM", "1"),
           ("GIT_CONFIG_COUNT", "3"),
           ("GIT_CONFIG_KEY_0", "user.useConfigOnly"),
           ("GIT_CONFIG_VALUE_0", "true"),
           ("GIT_CONFIG_KEY_1", "maintenance.auto"),
           ("GIT_CONFIG_VALUE_1", "false"),
           ("GIT_CONFIG_KEY_2", "gc.auto"),
           ("GIT_CONFIG_VALUE_2", "0"))

# THE CALLER'S OWN PAIRS IN THAT PROTOCOL ARE DROPPED before the runner's are laid
# on, so the runner's set is the whole of it. Overwriting alone would win every
# index the runner writes and leave the caller's higher ones in the child, where a
# suite that appends a pair by raising the count would read them as its own.
_GIT_CONFIG_PAIR_RE = re.compile(r"^GIT_CONFIG_(?:COUNT|KEY_\d+|VALUE_\d+)$")

# THE ONE GIT THAT SET NEVER REACHES: receive-pack, on a push to a local path.
# git's local transport clears `GIT_CONFIG_COUNT` and `GIT_CONFIG_PARAMETERS`
# before it starts the remote side, so the receiving repository ends the push
# with a detached `git maintenance run --auto` the pairs above were meant to stop
# - traced on git 2.53, the push's own `-c` switches lost the same way. A file
# named by `GIT_CONFIG_GLOBAL` does reach it, so the runner writes one per child
# holding `receive.autogc=false`, the key receive-pack itself reads before it
# starts any housekeeping (the same trace: that key alone took the spawn to zero).
#
# THAT KEY ALONE, not the pairs' keys copied in. Every other git is already
# switched off by the pairs, and a suite that measures its own fixture prefix
# takes the pairs out to see the spawn its deny twin needs; a second copy of
# `maintenance.auto` here would switch that twin off behind its back.
#
# IN A DIRECTORY OF ITS OWN, OUTSIDE BOTH WATCHED CHANNELS, which is the half
# the comment above this table turned down when it chose the pairs over a file
# planted in the child's home. And the file is checked back afterwards the way a
# channel's planted file is: with it in place, a suite's `git config --global`
# writes here instead of into the watched home, and an unchecked file would be a
# leak the home channel used to catch going quiet.
#
# A SUITE THAT POINTS `GIT_CONFIG_GLOBAL` ELSEWHERE for its own git wins for that
# git, as it should - the pairs above still reach every git that is not a local
# push's receiving side, and the suite has chosen what its push side reads.
GIT_GLOBAL_CONFIG_NAME = "config"
GIT_GLOBAL_CONFIG = b"[receive]\n\tautogc = false\n"
GIT_GLOBAL_CHANNEL = "git global config"


def is_session_var(name):
    """True when `name` is the Claude session's, and a child must not see it."""
    return name.startswith(SESSION_PREFIX) or name in SESSION_NAMES


def is_ambient_identity(name):
    """True when `name` hands git an identity a bare runner would not have."""
    return name in GIT_IDENTITY_NAMES


def is_ambient_git_config(name):
    """True when `name` carries a config pair the caller set through git's
    environment protocol, which the runner's own set replaces whole."""
    return bool(_GIT_CONFIG_PAIR_RE.match(name))


def ambient_env(environ):
    """The caller's environment minus the session, any exported git identity and
    any git config pairs of its own, with git's host answers refused and its
    background housekeeping off.

    A NEW MAPPING, never the caller's: `run_one` layers the directory pins on top of
    this, and the process's own environment is shared with every other thread of
    the sweep.
    """
    out = dict((k, v) for k, v in environ.items()
               if not is_session_var(k) and not is_ambient_identity(k)
               and not is_ambient_git_config(k))
    out.update(GIT_ENV)
    return out


def git_global_env(root):
    """`GIT_CONFIG_GLOBAL` pointed at the runner's own config, written into `root`.

    `root` is a directory this runner allocated for the file alone, so what
    `git_global_debris` reads back afterwards is this file and nothing else.
    """
    path = os.path.join(root, GIT_GLOBAL_CONFIG_NAME)
    with io.open(path, "wb") as fh:
        fh.write(GIT_GLOBAL_CONFIG)
    out = {}
    out["GIT_CONFIG_GLOBAL"] = path
    return out


def git_global_debris(root):
    """What a run did to the runner's global git config, each finding naming it.

    `scratch_debris` with the config file as the planted one, so a suite that ran
    `git config --global`, or deleted the file, is named in the same three words a
    watched channel's findings use.
    """
    return ["%s: %s" % (GIT_GLOBAL_CHANNEL, finding) for finding in
            scratch_debris(root, GIT_GLOBAL_CONFIG_NAME, GIT_GLOBAL_CONFIG)]


# --- the CLIs a child must not reach through PATH -------------------------------
# A REDIRECTED HOME DOES NOT STOP A CHILD STARTING THE OPERATOR'S CLAUDE. PATH still
# names the real one, and a test helper that ran a printed session command with no
# stub of its own installed started a real, billed session that ran for minutes.
# So every child's PATH opens with a directory of this runner's holding a refusing
# script under each name below: it records the call beside itself, says on stderr
# that the sweep refused it, and exits non-zero. The record, not the exit, is what
# makes the suite red - a suite that swallowed the refusal and printed its contract
# is still named.
#
# A SUITE THAT NEEDS ONE PUTS A STUB OF ITS OWN AHEAD OF THIS, by prepending its
# directory to PATH the way the session suites do; that stub wins the lookup and the
# shadow records nothing, because it records a call and never a lookup.
#
# `gh` AND `az` ARE SHADOWED FOR THE SAME REASON, not because a suite reaches them
# today: every suite that touches either injects its runner or replaces the lookup,
# and so did every suite near `claude` until a helper did not. `gh` dispatches CI
# runs on the operator's account and `az` writes into whatever home it resolves.
#
# THE PLATFORM'S FORM ONLY: a POSIX sh script, and a `.cmd` on windows, where
# `shutil.which` finds it through PATHEXT. Neither runs anything it would look up on
# PATH, so the refusal does not depend on what else the child's PATH holds. A suite
# that builds a PATH of its own WITHOUT this directory reaches whatever that PATH
# names; the shadow covers what a child inherits, not what it replaces. The `.cmd` form
# records the arguments through cmd's own `%*`, which reads a bare redirection
# character in an argument as cmd syntax; an argument holding a space is quoted by
# the caller and passes intact. A windows lookup that is not PATHEXT-aware - a bare
# `CreateProcess` of the name - skips a `.cmd` and is not covered by this.
SHADOWED_CLIS = ("claude", "gh", "az")
SHADOW_CHANNEL = "shadowed CLI"
SHADOW_RECORD = "calls"
SHADOW_EXIT = 97
SHADOW_MARK = "refused by tools/sweep-selftests.py"
_SHADOW_FINDING_RE = re.compile(r"^(?:block [^,]*, )?%s: " % (re.escape(SHADOW_CHANNEL),))


def shadow_refusal(name):
    """The line a shadowed CLI prints: who refused it, and what to do instead."""
    return ("%s: %s, which puts this first on every child's PATH so no suite "
            "reaches the operator's real %s - a suite that needs one installs a "
            "stub of its own ahead of it" % (name, SHADOW_MARK, name))


def shadow_scripts(os_name=None):
    """`{file name: bytes}` of the refusing script for every shadowed CLI, in the
    form `os_name` (default: this host's) resolves through PATH."""
    nt = (os.name if os_name is None else os_name) == "nt"
    out = {}
    for name in SHADOWED_CLIS:
        if nt:
            out[name + ".cmd"] = (
                "@echo off\r\n"
                '>>"%~dp0' + SHADOW_RECORD + '" echo ' + name + " %*\r\n"
                "echo " + shadow_refusal(name) + " 1>&2\r\n"
                "exit /b %d\r\n" % (SHADOW_EXIT,)).encode("utf-8")
        else:
            out[name] = (
                "#!/bin/sh\n"
                "printf '%s\\n' \"" + name + ' $*" >> "${0%/*}/'
                + SHADOW_RECORD + '"\n'
                'echo "' + shadow_refusal(name) + '" >&2\n'
                "exit %d\n" % (SHADOW_EXIT,)).encode("utf-8")
    return out


def shadow_env(root, path, os_name=None):
    """`PATH` opening with `root`, after writing every shadow script into it.

    `root` is a directory this runner allocated for one child alone, so the record
    `shadow_debris` reads back is that child's calls and nobody else's. `path` is
    the PATH the child would otherwise have inherited; with none, the platform's
    default search path follows the shadow, as it would have followed nothing.
    """
    for name, body in sorted(shadow_scripts(os_name).items()):
        target = os.path.join(root, name)
        write_file(target, body)
        os.chmod(target, 0o755)
    rest = os.defpath if path is None else path
    return {"PATH": root + os.pathsep + rest if rest else root}


def shadow_debris(root):
    """Every distinct call a child made to a shadowed CLI, each finding naming
    the channel and the command line, with a count when it repeated."""
    try:
        with io.open(os.path.join(root, SHADOW_RECORD), "rb") as fh:
            body = fh.read()
    except FileNotFoundError:
        return []
    except OSError as exc:
        return ["%s: its record is unreadable afterwards: %s" % (SHADOW_CHANNEL, exc)]
    calls = [line.strip() for line in
             body.decode("utf-8", "replace").splitlines() if line.strip()]
    seen = []
    for call in calls:
        if call not in seen:
            seen.append(call)
    return ["%s: ran `%s` from PATH%s" % (
        SHADOW_CHANNEL, call,
        "" if calls.count(call) == 1 else " (%d times)" % (calls.count(call),))
        for call in seen]


def is_shadow_finding(finding):
    """True when `finding` reports a call to a shadowed CLI, a block's included."""
    return bool(_SHADOW_FINDING_RE.match(finding))


def scratch_debris(root, sentinel=SENTINEL, expected=SENTINEL_BYTES):
    """What a run left in, took from, or rewrote about its scratch directory.

    An observation, not a verdict - `grade()` decides what it means, for the same
    reason `run_one` and `grade` were split in the first place.

    Every one of the three findings is spelled differently on purpose. "left a
    fixture behind", "deleted a file that was already here" and "rewrote a file that
    was already here" are three different bugs with three different repairs, and a
    checker that collapsed them into "dirty" would send every reader to look for a
    leak.
    """
    try:
        left = sorted(os.listdir(root))
    except OSError as exc:
        return ["its scratch directory is unreadable afterwards: %s" % (exc,)]
    found = []
    if sentinel not in left:
        found.append("DELETED %s, which was there before it ran" % (sentinel,))
    else:
        body, why = None, None
        try:
            with io.open(os.path.join(root, sentinel), "rb") as fh:
                body = fh.read()
        except OSError as exc:
            why = "made %s unreadable: %s" % (sentinel, exc)
        if why is not None:
            found.append(why)
        elif body != expected:
            found.append("REWROTE %s, which was there before it ran" % (sentinel,))
    # THE NARROWING, and the one thing an over-firing version of this check gets
    # wrong: the runner's own file is not debris. Stop excluding it and every clean
    # suite in the tree is reported as having dirtied its directory - which is what
    # the ALLOW row in `tools/prove-gates.py` weakens this line to prove.
    strays = [name for name in left if name != sentinel]
    if strays:
        found.append("left behind: %s" % (", ".join(strays),))
    return found


# --- removing that directory ---------------------------------------------------
# The fact is that git writes its loose objects READ-ONLY, so on windows the
# ordinary removal call cannot unlink them - and every caller here spells it
# `ignore_errors=True`, which means the removal had never worked there and nothing
# said so. `_output.remove_tree()` in the scripts anchor is where that fact lives,
# with the measurement that chose it; `_harness` binds its own name to that function
# rather than holding a body, and so does this runner.
#
# THIS RUNNER USED TO KEEP A COPY. It was written while the home was
# `tests/_harness.py`, a file this sweep RUNS and so may not import to start: a
# harness with a syntax error would have arrived as a traceback out of this module
# instead of as one failing row. The home is the anchor now, which this runner
# imports above to start at all, so the reason for a copy is gone and so is the copy
# - a body kept beside its home with nothing comparing the two is a fork waiting.
remove_tree = _output.remove_tree


# The two watched directories, and the word a finding about each opens with. They
# are kept apart for the reason `scratch_debris` spells its three findings three
# ways: "it wrote where it was launched" and "it wrote into the home directory it
# was given" are two different bugs with two different repairs, and a reader who
# cannot tell them apart goes looking for the wrong one first.
CHANNELS = ("working directory", "home directory")


def child_debris(work, home):
    """What a run left in EITHER watched directory, each finding naming its channel.

    One walk per channel and one list out, because `grade` judges the run and not
    the directory: a suite is red if it wrote outside the fixtures it makes for
    itself, wherever it did it.
    """
    out = []
    for label, root in zip(CHANNELS, (work, home)):
        out.extend("%s: %s" % (label, finding) for finding in scratch_debris(root))
    return out


# --- the checkout's own .claude/, the third watched directory --------------------
# THE TWO WATCHED DIRECTORIES ARE ONES THE RUNNER HANDS THE CHILD, and a suite that
# is handed neither and finds its project by its OWN location writes into neither.
# That is how a restore point and an ignore line appeared in the clone's `.claude/`
# during a whole-tree sweep with no layout command in sight: a suite resolved its
# project from where it sits, and the layout migration's backup went into the real
# checkout. The cwd and the home looked spotless because the write was never there.
#
# THE CHECKOUT'S `.claude/` IS THEREFORE WATCHED BY LOOKING, not by handing the
# child anything: one snapshot before the pool starts, one after it drains, and the
# difference is the finding. That is the only shape that works here - the directory
# is shared by every child at once, so a per-child planted file would be a lie about
# which child wrote.
#
# WHICH CHILD WROTE is read off the clock, and honestly. Every child records the
# wall-clock window it ran in, and a changed entry's own modification time says
# when it changed. Exactly one window holding that moment names the suite. Two or
# more windows - the normal case when twelve children run together - name NO suite:
# the finding is reported against `CLAUDE_ROW` with every candidate listed, and the
# fix is the re-run it prints (`--jobs 1`, where the windows cannot overlap). A
# change that falls in no window at all is reported the same way. Blaming whichever
# candidate sorted first would make a clean suite red on the day somebody else
# leaked, which is how a guard gets switched off.
#
# THE LIVE SESSION'S OWN SLOTS IN `state/` ARE LEFT OUT BY NAME, AND NOTHING ELSE IN
# IT IS. The sweep is usually typed from inside the session that writes them, and
# `state/` once was left out whole - which hid a suite that wrote its own file
# there, a blind spot a suite really wrote through. `CLAUDE_LIVE_WRITES` is the
# narrow table that replaced the row: a pattern per name the hooks and the drive
# give a slot, each with the writer and the observation that put it there. A name
# no row matches is a suite's, and a name a session starts to write that no row
# knows reddens the sweep until a row (with its evidence) is added - which is the
# direction a guard should fail in. Walking `state/` costs a listing of its names;
# the left-out ones are matched by name BEFORE any entry is stat'ed, so the
# hundreds a long-lived session accumulates (`ls .claude/state | wc -l` counts
# them) cost a match each and not a system call.
#
# THE REST OF THE LIVE SESSION'S RUNTIME DIRECTORIES ARE STILL NOT WATCHED:
# each row of `CLAUDE_UNWATCHED` says why it is left out, and a suite that writes
# under one of them is the blind spot of this guard. That table is where to narrow
# them, the way `state/` was.
#
# AND THE RUNNER REFUSES TO START WHEN ITS OWN SCRATCH IS INSIDE A CHECKOUT
# (`scratch_refusal`): every directory a child is handed is made under the temp
# directory, and one with a `.git` above it makes the children's world a part of a
# checkout - the cwd, the home and the fixtures all resolve into the tree this
# watch exists to protect. That is the prevention half; the snapshot is the
# detection half, for a suite that finds the checkout by its own location whatever
# the temp directory is.
CLAUDE_CHANNEL = "checkout .claude"
CLAUDE_ROW = ".claude/ (the checkout's own)"
# The reasons a job that never finished is graded with: killed by its timeout,
# refused by the deadline, or never started. Each is a fact about the run and
# names no failing check, and the gate reads them that way -
# `_runner_output.sweep_row_names_check` mirrors these three and `CLAUDE_ROW`,
# and `test_run_test_gate`'s `unm` cases format them from here.
TIMEOUT_WHY = "did not finish within %ds"
DEADLINE_WHY = "not started: the sweep's deadline of %ds had passed"
UNSTARTED_WHY = "could not be started: %s"
_SID = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_SLOT = "(?:[.-][0-9a-f]+)*"
# A session stream's stem, `<task>.<role>.<stamp>.<pid>`: what `_stream_path` formats
# before it puts `.jsonl` on it, and what the stderr twin shares.
_STREAM_STEM = "[A-Za-z0-9._-]+\\.\\d{8}T\\d{6}Z\\.\\d+"
# Rows are `(pattern over the path below .claude/, an example name, the sentence)`.
# The example is a name the table must skip, and two misspellings of it - a
# character put in after `state/`, and one put on the end (or, for a directory
# row, on the directory's name) - must not be: case `cw10` drives every row that
# way, which reaches a row loosened at its head or its tail and NOT one loosened
# in the middle (a hex run grown into `.*` with both anchors kept). The sentence
# names the writer by the constant that spells the name, and case `cw10b` formats
# each constant the way its writer does and asks this table to skip the result,
# so a writer's spelling and its row cannot part. A writer the live session runs
# is what earns a row; `find .claude/state -maxdepth 1 -mmin -240` while a
# session works shows the names, but a window can miss a writer that fires
# rarely, so absence from it is no evidence that a writer does not exist.
CLAUDE_LIVE_WRITES = (
    ("^state/call-start-" + _SID + "(?:-[0-9a-f]+)?\\.json$",
     "state/call-start-0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d.json",
     "the Pre pass's record of when a tool call started, one per call "
     "(CALL_START_FILE in hooks/_config.py)"),
    ("^state/journal-preimage-" + _SID + _SLOT + "\\.json$",
     "state/journal-preimage-0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d-a1b2c3d4e5f60718"
     ".0123456789ab.json",
     "the pre-image slot the journal hook writes before a write and consumes "
     "after it (hooks/journal-writes.py), by far the most numerous entry listed"),
    ("^state/plan-gate-" + _SID + _SLOT + "\\.json$",
     "state/plan-gate-0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d.a1b2c3d4e5f60718.json",
     "the plan gate's per-session slot (TRIVIAL_SLOT in hooks/_config.py)"),
    ("^state/bash-writes-" + _SID + "\\.json$",
     "state/bash-writes-0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d.json",
     "the session slot guard-bash-writes keeps (BASH_WRITES_STATE_FILE in "
     "hooks/_config.py)"),
    ("^state/bash-writes-plugin-(?:" + _SID + "|cli|panel)\\.json$",
     "state/bash-writes-plugin-0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d.json",
     "the sidecar naming the journal files the plugin itself appended to, keyed "
     "by the session for the journal hook (record_plugin_write in "
     "hooks/journal-writes.py), by `cli` for a plugin script run from Bash "
     "(CLI_JOURNAL_WRITER in scripts/governance/_journal_io.py) and by `panel` "
     "for the panel (PANEL_JOURNAL_WRITER in scripts/panel/_panel_write.py); "
     "the file name is PLUGIN_WRITE_SIDECAR in the same _journal_io.py"),
    ("^state/(?:standing-first-seen\\.json(?:\\.lock)?"
     "|\\.standing-first-seen\\.json\\.[0-9a-f]{16}\\.tmp)$",
     "state/standing-first-seen.json",
     "the reading tree's first sighting of each standing arming row, written "
     "by a drive, status or doctor reading the standing grants, with the "
     "temporary file its atomic write renames and the lock file its writers "
     "hold (STANDING_SIGHTINGS_FILE and STANDING_SIGHTINGS_LOCK in "
     "hooks/_config.py)"),
    ("^state/tdd-reminder-" + _SID + "\\.json$",
     "state/tdd-reminder-0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d.json",
     "the reminder's once-per-session note (hooks/remind-tdd.py)"),
    ("^state/running-plugin-" + _SID + "\\.json$",
     "state/running-plugin-0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d.json",
     "which plugin copy executes the hooks, rewritten on every prompt "
     "(RUNNING_STAMP in hooks/_config.py)"),
    ("^state/briefs(?:/|$)", "state/briefs/P1.1-abc/20260101T000000Z.executor.md",
     "the briefs the drive hands its agents (BRIEFS_DIRNAME in "
     "scripts/manifest/_filed_returns.py)"),
    ("^state/drive(?:/|$)", "state/drive/P1.explain",
     "the drive's working files - a signal's explanation, a redo's held "
     "patch, a base run's progress (DRIVE_DIRNAME in "
     "scripts/manifest/_filed_returns.py)"),
    ("^state/sessions/" + _STREAM_STEM + "\\.jsonl$",
     "state/sessions/P1.1.writer.20260101T000000Z.42.jsonl",
     "the stream of each agent session the drive starts, appended while that "
     "session runs - a writer's own gate sweep included (_stream_path in "
     "scripts/governance/run-agent-session.py)"),
    ("^state/sessions/" + _STREAM_STEM + "\\.stderr$",
     "state/sessions/P1.1.writer.20260101T000000Z.42.stderr",
     "the claude child's stderr, open beside its stream for the whole session "
     "(`stderr_path` in `_run` of scripts/governance/run-agent-session.py)"),
)
_LIVE_WRITES_RE = tuple(re.compile(row[0]) for row in CLAUDE_LIVE_WRITES)
# WHAT THE DRIVE WRITES BESIDE A GATE IT LAUNCHED, EXCUSED FOR THAT GATE ALONE.
# A reviewer dispatched beside the gate writes its hand-out, scratch and agents
# file, every `next` appends the step log, and a gate the drive launched writes
# its receipts - all inside the gate's window on the same checkout, where no
# suite can be named for them. Matched by name for any session, they hid a
# suite that reached the real checkout and ran the drive there, the phase's
# kept answer included. So these rows are NOT left out of the snapshot: a
# change under one is excused only when the run was launched by a drive, which
# names its subjects in `DRIVE_WRITES_ENV` (`run-test-gate.DRIVE_WRITES_ENV`
# is the source: the phase, the task and the launch's own receipt), and the
# path's `named` component is one of them or starts with one and a dot. A
# removal is never excused - the drive removes none of these while its gate
# runs - and with no drive subjects nothing is. The older `state/drive` and
# `state/briefs` rows above stay in the session table: a writer session's own
# sweep, which no drive launched and which names no subject, is what they
# serve. Rows are `(pattern with a `named` group, an example the pattern
# matches, the sentence naming the writer)`; `cw10e` drives each.
CLAUDE_DRIVE_WRITES = (
    ("^state/sessions/(?P<named>" + _STREAM_STEM + ")\\.agents\\.json$",
     "state/sessions/P1.1.reviewer.20260101T000000Z.42.agents.json",
     "a reviewer session's agent definition, written beside its stream "
     "(AGENTS_SUFFIX in scripts/governance/run-agent-session.py)"),
    ("^state/sessions/drive/(?P<named>[^/]+)",
     "state/sessions/drive/P1.1.20260101T000000Z.0.dispatch.json",
     "the drive's hand-outs - a session's dispatch, prompt and record, a "
     "gate's launch mark and its run sidecar (HANDOUTS_DIRNAME in "
     "scripts/governance/drive-phase.py)"),
    ("^state/sessions/scratch/(?P<named>[^/]+)",
     "state/sessions/scratch/P1.1/P1.1.writer.20260101T000000Z.42.skills.md",
     "each session's scratch - its skills file, its TMPDIR record, a "
     "reviewer's prompt (SCRATCH_DIRNAME in scripts/governance/drive-phase.py)"),
    ("^state/gate-receipts/(?P<named>[^/]+)$",
     "state/gate-receipts/2026-01-01T00_00_00Z-0a1b2c3d.started",
     "a background gate's receipts - the run's start and what it recorded "
     "(RECEIPTS_DIR in scripts/governance/drive-phase.py)"),
    ("^state/steps/(?P<named>[^/]+\\.steps\\.jsonl)$",
     "state/steps/P1.steps.jsonl",
     "the drive's step log, appended by every next call - a wait on a gate "
     "included (LOG_DIR and LOG_SUFFIX in scripts/governance/_step_clock.py)"),
)
_DRIVE_WRITES_RE = tuple(re.compile(row[0]) for row in CLAUDE_DRIVE_WRITES)


def drive_subjects(environ=None):
    """The subjects a drive that launched this run names (`DRIVE_WRITES_ENV`,
    space-separated), or `()` when none did."""
    environ = os.environ if environ is None else environ
    return tuple(word for word in environ.get(DRIVE_WRITES_ENV, "").split()
                 if word)


def drive_written(rel, subjects):
    """True when `rel` (a path below `.claude/`) is a name a row of
    `CLAUDE_DRIVE_WRITES` matches whose `named` component is one of
    `subjects` or starts with one and a dot - a file the launching drive
    writes for its own phase, task or launch."""
    for pattern in _DRIVE_WRITES_RE:
        found = pattern.match(rel)
        if found:
            named = found.group("named")
            return any(named == word or named.startswith(word + ".")
                       for word in subjects)
    return False


def drive_excused(changes, subjects):
    """`(kept, excused)` - `changes` (`claude_changes`) split by whether the
    launching drive's own write accounts for one (`drive_written`): an entry
    added or rewritten under its subjects. A removal is always kept."""
    kept, excused = [], []
    for change in changes:
        if not change.get("removed") and drive_written(change["path"], subjects):
            excused.append(change)
        else:
            kept.append(change)
    return kept, excused
CLAUDE_UNWATCHED = (
    ("logs", "hook logs the live session appends to"),
    ("usage", "the usage ledger the live session appends to"),
    ("worktrees", "linked worktrees the orchestrator creates and removes"),
    ("settings.local.json", "the user's own settings, edited by hand"),
    ("audit-panel.json", "the panel's pidfile, written by a running panel"),
    ("__pycache__", "bytecode the interpreter writes beside any module it imports"),
)

# The start of a child's window is widened by this much, because a filesystem
# stamps a modification time from a clock that can lag the one the window is read
# from. Only the START: a stamp is never later than the moment of the write. Small
# on purpose - every nanosecond of it makes a neighbouring child a candidate - and
# a filesystem coarser than this (FAT's two seconds) leaves a change with no
# window, which is reported loudly as unattributed and not missed.
CLAUDE_START_SLACK_NS = 20 * 1000 * 1000

# AT --jobs 1 the sweep waits this long after each child before the next one starts.
# The slack above widens a window's start, so two windows closer than it make the
# end of one and the start of the next candidates for the same stamp, and the
# re-run the unattributed row advises (`--jobs 1`) would then fail to name the
# writer in the one place it is supposed to. With the wait the windows cannot
# touch; the margin over the slack covers a clock read on either side of the wait.
CLAUDE_SERIAL_GAP_S = CLAUDE_START_SLACK_NS / 1e9 + 0.005


def claude_live_written(rel):
    """True when `rel` (a path below `.claude/`, with forward slashes) is a name
    the live session's hooks or the drive give a slot - a row of
    `CLAUDE_LIVE_WRITES` matches it."""
    return any(pattern.match(rel) for pattern in _LIVE_WRITES_RE)


def scratch_refusal(tmp, locate=None):
    """The sentence refusing a run whose temp directory lies inside a git checkout,
    or None when it does not.

    Every directory a child is handed is made under `tmp`, so a `.git` above it
    puts the child's cwd, home and fixtures inside a checkout - where a suite that
    finds its project by walking up from where it sits finds THAT checkout. The path
    is resolved first, so a symlinked temp root is judged by where it lies, and
    nothing else is tried: a temp directory the caller did not choose is not one
    to fall back to. `locate` is `_manifest_io.checkout_of` unless a case hands
    one in."""
    if locate is None:
        import _manifest_io
        locate = _manifest_io.checkout_of
    inside = locate(os.path.join(os.path.realpath(tmp), "x"))
    if inside is None:
        return None
    return ("the temp directory %s lies inside the git checkout %s (a .git is "
            "above it), so every scratch directory the children are handed would "
            "be inside a checkout and a suite that walks up for .git would find "
            "it; point TMPDIR at a directory with no .git above it"
            % (tmp, inside))


def claude_snapshot(repo):
    """{relative path: (kind, size, modification time in ns)} of the watched part of
    `repo`'s `.claude/`; `{}` when it holds none.

    An entry that vanishes between being listed and being stat'ed is skipped: that
    is a session removing it mid-walk, and the snapshot taken after reads it as
    absent, which is where the difference reports it.
    """
    top = os.path.join(repo, ".claude")
    skipped = set(name for name, _ in CLAUDE_UNWATCHED)
    seen = {}
    if not os.path.isdir(top):
        return seen
    for here, dirs, files in os.walk(top):
        # `__pycache__` is skipped wherever it sits; every other row names an
        # entry directly under `.claude/`, and a skills directory that happens to
        # hold a `state` of its own is still a suite's to leave alone.
        left = skipped if here == top else set(["__pycache__"])
        base = os.path.relpath(here, top).replace(os.sep, "/")

        def _rel(name):
            return name if base == "." else base + "/" + name
        # The live session's slots are matched by NAME here, before any entry is
        # stat'ed, and a directory of them is pruned whole.
        dirs[:] = sorted(d for d in dirs
                         if d not in left and not claude_live_written(_rel(d)))
        files = sorted(f for f in files
                       if f not in left and not claude_live_written(_rel(f)))
        entries = [(d, "dir") for d in dirs]
        entries.extend((f, "file") for f in files)
        for name, kind in entries:
            try:
                st = os.lstat(os.path.join(here, name))
            except OSError:
                continue
            seen[_rel(name)] = (kind, st.st_size if kind == "file" else 0,
                                st.st_mtime_ns)
    try:
        seen["."] = ("dir", 0, os.lstat(top).st_mtime_ns)
    except OSError:
        pass
    return seen


def claude_changes(before, after):
    """What differs between two snapshots: a list of
    `{"path", "text", "at"}`, sorted by path. `at` is the nanosecond the change
    happened, or None when the snapshots hold no time for it.

    A change is TIMED only by a stamp that is its own, and a change that has none
    says so (`"untimed"`, a sentence) rather than borrowing a neighbour's:

      * a file added or rewritten carries its own modification time;
      * a directory added with nothing in it carries its creation, and one added
        WITH something in it is not listed at all - what is in it is, and its own
        stamp moves with every entry put in later, so it would be timed by the
        last of them;
      * a DELETED entry leaves nothing behind to carry a time. The directory it
        left has a stamp, but that is the latest change there, whoever made it,
        so naming a suite from it was a guess presented as a reading.

    A directory's own stamp moving is no change - it follows from the entries
    below it, which are reported themselves.
    """
    found = []
    # Every directory above something that is new: those are not listed.
    holds_new = set()
    for rel in after:
        parent = rel
        while rel not in before and "/" in parent:
            parent = parent.rsplit("/", 1)[0]
            holds_new.add(parent)
    for rel in sorted(set(before) | set(after)):
        if rel == ".":
            continue
        was, now = before.get(rel), after.get(rel)
        shown = rel + ("/" if (now or was)[0] == "dir" else "")
        if now is None:
            found.append({"path": rel, "at": None, "removed": True,
                          "untimed": "a removal leaves no time of its own to read",
                          "text": "DELETED %s, which was there before it ran"
                                  % (shown,)})
        elif was is None or now[0] != was[0]:
            if now[0] == "dir" and rel in holds_new:
                continue
            word = "ADDED %s" % (shown,) if was is None else (
                "REWROTE %s, which was there before it ran" % (shown,))
            found.append({"path": rel, "text": word, "at": now[2]})
        elif now[0] == "file" and now[1:] != was[1:]:
            found.append({"path": rel, "text": "REWROTE %s, which was there before "
                                               "it ran" % (shown,), "at": now[2]})
    return found


def claude_verdicts(changes, windows):
    """`(by_suite, loose)`: each change given to the one suite whose window holds
    its moment, and every other change as a line naming who could have made it.

    `windows` is {suite path: (start ns, end ns)}, or {suite path: [(start ns,
    end ns), ...]} for a suite the sweep ran as several processes - one per
    block and the replay - so the gaps between them, when other suites ran,
    are not the suite's. `by_suite` is {path: [text]}.
    A pure function of its two arguments, so every branch is driven without a
    child.
    """
    by_suite, loose = {}, []
    for change in changes:
        at = change["at"]
        if change.get("untimed"):
            # NO SUITE IS NAMED for a change with no time of its own, however
            # many windows are open: a clock reading that is not there cannot
            # pick one, and a pick would blame whoever ran at the moment.
            loose.append("%s - unattributed: %s, so the clock cannot name a suite"
                         % (change["text"], change["untimed"]))
            continue
        who = [] if at is None else [
            p for p, spans in sorted(windows.items())
            if any(start - CLAUDE_START_SLACK_NS <= at <= end
                   for start, end in _spans(spans))]
        if len(who) == 1:
            by_suite.setdefault(who[0], []).append(change["text"])
        elif who:
            loose.append("%s - unattributed: %d suites were running at that moment "
                         "and any of them could have made it (%s)"
                         % (change["text"], len(who), ", ".join(who)))
        else:
            loose.append("%s - unattributed: no suite's run holds the moment it "
                         "changed, so a person or another process made it, or this "
                         "filesystem stamps times too coarsely to tell"
                         % (change["text"],))
    return by_suite, loose


def _spans(window):
    """A window as a list of `(start, end)` spans: one span is a list of one."""
    if window and isinstance(window[0], (tuple, list)):
        return list(window)
    return [window]


def claude_debris(findings):
    """A suite's share of the change, each line opening with the channel's name."""
    return ["%s: %s" % (CLAUDE_CHANNEL, f) for f in findings]


def claude_row(loose):
    """The row a change no single suite can be blamed for is reported against, or
    None when there is none. Red, and carrying the advice that turns it into a name
    where one can be had: the suites it lists, one at a time. A line that lists no
    suite - a removal - cannot be named that way, and the advice says so."""
    if not loose:
        return None
    return {"path": CLAUDE_ROW, "ok": False, "cases": 0, "output": "",
            "why": "changed while the sweep ran: %s. Re-run the suites a line "
                   "lists with --jobs 1 to name the one that wrote; a line that "
                   "lists none (a removal, a time nobody holds) is named by "
                   "whoever works on that path, not by the clock"
                   % ("; ".join(loose),)}


# --- running (impure) and grading (pure) --------------------------------------
def spaced_layout(holder):
    """`(scratch, interpreter)` built inside `holder` for the spaced leg.

    `scratch` holds a space and is reached THROUGH a symlink (`holder/via` ->
    `holder/real`), so its resolved spelling is `holder/real/...`: the link's name
    is not a suffix of the target's, the opposite of `/tmp` -> `/private/tmp`.
    `interpreter` is a symlink to `sys.executable` under a directory that holds a
    space, which keeps a virtualenv's behaviour (the environment is found from the
    path the interpreter was started by, not from where the link points).
    Raises OSError where symlinks cannot be made.
    """
    real = os.path.join(holder, "real")
    os.makedirs(real)
    os.symlink(real, os.path.join(holder, "via"))
    scratch = os.path.join(holder, "via", "s p")
    os.makedirs(scratch)
    pydir = os.path.join(holder, "py dir")
    os.makedirs(pydir)
    interpreter = os.path.join(pydir, "python3")
    os.symlink(sys.executable, interpreter)
    return scratch, interpreter


# What `open()` and `subprocess(text=True)` consult when no encoding is named is the
# locale's preferred encoding, not PYTHONIOENCODING. C locale plus the UTF-8 mode
# switched off makes it ASCII on POSIX - and on linux it makes the FILESYSTEM
# encoding ASCII too, while macOS keeps UTF-8 file names under it, as windows
# does. Windows legs already run under a legacy code page and are left as they are.
LEGACY_LOCALE_VARS = {"LC_ALL": "C", "LANG": "C", "PYTHONUTF8": "0"}
LOCALE_PROBE = ("import locale, sys; "
                "print(locale.getpreferredencoding(False)); "
                "print(sys.getfilesystemencoding())")


def host_os():
    """The one place the machine running the sweep names itself; everything
    below takes an `os_name` and `main` hands this in."""
    return os.name


def locale_pins(os_name, encoding, locale_vars=None):
    """The environment additions a `--encoding` pass makes: the child's stdio
    codec everywhere, plus the locale pins `locale_vars` names - which, when
    it is None, are `LEGACY_LOCALE_VARS` on POSIX and none on windows, and
    when it is empty are none, which is what `locale_decision` hands a
    platform the pins would misrepresent.

    A function of the `os_name` it is asked about and never of the machine
    running it; the host's own value is passed in once, from `main`."""
    if not encoding:
        return {}
    pins = {"PYTHONIOENCODING": encoding}
    if locale_vars is not None:
        pins.update(locale_vars)
    elif os_name != "nt":
        pins.update(LEGACY_LOCALE_VARS)
    return pins


def _is_utf8(name):
    return name.lower().replace("-", "").replace("_", "") in ("utf8", "utf8sig")


def _spelled(locale_vars):
    return " ".join("%s=%s" % kv for kv in sorted(locale_vars.items()))


def locale_decision(os_name, reported, encoding, locale_vars=None):
    """`{"locale", "problem", "line"}` - what a `--encoding` pass pins, given
    what a child under the pins `reported` as `(preferred, filesystem)`.

    PURE, so every platform's answer is a case on any one of them. `locale` is
    the pins to hand `locale_pins` (empty: none); `problem` refuses the pass,
    else None; `line` is the sentence the run prints saying which half ran and
    why. Kept only where the pin is FAITHFUL to the platform it stands for - a
    non-UTF-8 preferred encoding with UTF-8 file names. A pin that also makes
    file names non-UTF-8 is stricter than any runner and wrong: the stdio half
    runs alone there, and the line says so. A preferred encoding still UTF-8
    under the pins is a pass that would claim a legacy encoding it never had,
    and is refused.
    """
    pinned = LEGACY_LOCALE_VARS if locale_vars is None else locale_vars
    if os_name == "nt":
        return {"locale": {}, "problem": None,
                "line": "encoding pass: only the stdio half was set (codec %s) - "
                        "windows is given no locale pins and is not asked; its "
                        "children run under the code page the system gives "
                        "them" % (encoding,)}
    preferred, filesystem = reported
    if _is_utf8(preferred):
        return {"locale": {}, "line": "",
                "problem": "could-not-run: a legacy-encoding pass needs children "
                           "whose preferred encoding is not UTF-8, and the probe "
                           "saw %s under %s" % (preferred, _spelled(pinned))}
    if not _is_utf8(filesystem):
        return {"locale": {}, "problem": None,
                "line": "encoding pass: only the stdio half ran (codec %s) - "
                        "under %s a child reported filesystem encoding %s as "
                        "well as preferred encoding %s, and a pin that makes "
                        "file names non-UTF-8 stands for no platform this pass "
                        "simulates, so the locale is not pinned"
                        % (encoding, _spelled(pinned), filesystem, preferred)}
    return {"locale": dict(pinned), "problem": None,
            "line": "encoding pass: both halves ran - stdio codec %s, and the "
                    "locale pinned (%s), under which a child reported "
                    "preferred encoding %s and filesystem encoding %s"
                    % (encoding, _spelled(pinned), preferred, filesystem)}


def legacy_locale_verdict(environ=None, locale_vars=None, interpreter=None,
                          encoding="cp1252", os_name=None):
    """`locale_decision`'s answer for a child of this machine, plus `reported`:
    the `(preferred, filesystem)` pair it gave, or None where none was asked.

    ASKED, not assumed: a pass that claims a legacy encoding while its children run
    UTF-8 is the silent pass this exists to end, and one that pins a platform no
    runner has is the loud wrong one. The probe sees the same filtered
    environment a suite does. Windows is not probed - it is not given the pins.
    A probe that cannot answer refuses the pass as could-not-run.
    """
    os_name = host_os() if os_name is None else os_name
    if os_name == "nt":
        return dict(locale_decision("nt", None, encoding, locale_vars),
                    reported=None)
    env = ambient_env(os.environ if environ is None else environ)
    env.update(locale_pins(os_name, encoding, locale_vars))
    try:
        done = subprocess.run([interpreter or sys.executable, "-c",
                               LOCALE_PROBE], env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"locale": {}, "line": "", "reported": None,
                "problem": "could-not-run: the locale probe failed to run: %s"
                           % (exc,)}
    said = child_text(done.stdout).split()
    if done.returncode != 0 or len(said) != 2:
        return {"locale": {}, "line": "", "reported": None,
                "problem": "could-not-run: the locale probe exited %d and said "
                           "%r, not a preferred and a filesystem encoding"
                           % (done.returncode, " ".join(said))}
    reported = (said[0], said[1])
    return dict(locale_decision(os_name, reported, encoding, locale_vars),
                reported=reported)


# --- the suites an encoding pass is about -------------------------------------
# `--encoding-subjects` narrows an `--encoding` pass to the suites it is ABOUT, and
# the narrowing is derived rather than listed, so a suite added later is classified
# by the same reading and none falls out of a list nobody updated. What the pass
# changes is what `locale_pins` sets in a child's environment - the stdio codec
# everywhere, the locale on POSIX - so a suite is in when its own text, or the text
# of a module it is the suite for, names one of those variables or the code page
# itself as a whole word. A suite naming none still meets a legacy code page on
# every run without the flag: a windows sweep's children write to pipes in the
# machine's code page, and a sweep under `--encoding` alone sweeps them all. What it
# loses is the run with the pin set, which only a sweep without the flag keeps.
ENCODING_SUBJECTS_FLAG = "--encoding-subjects"


def pass_knobs(encoding):
    """The words naming what a `--encoding <encoding>` pass turns, sorted: every
    variable `locale_pins` sets for either platform family, and the code page."""
    names = set(locale_pins("posix", encoding)) | set(locale_pins("nt", encoding))
    return sorted(names | set([encoding]))


def suite_subjects(repo):
    """`{suite: [module, ...]}` in repo-relative POSIX paths: the modules each
    `tests/` suite is the suite for, named the way the coverage classifier names
    them (`_output_lints._test_name_for`) over the roots it walks.

    `repo` is REQUIRED for the reason `retired_suite_files` gives: this is a walk
    of the tree that reports nothing, and one taking no argument is read by
    `prove-gates.py` as a load-bearing gate."""
    roots = ([_output.SCRIPTS_DIR, _output.HOOKS_DIR]
             + [d for _k, d in _output_lints.DEV_DIRS])
    found = []
    for root in roots:
        rel_root = os.path.relpath(root, _output.REPO_ROOT).replace(os.sep, "/")
        directory = os.path.join(repo, rel_root)
        if os.path.isdir(directory):
            found.extend((rel, "%s/%s" % (rel_root, rel))
                         for rel, _path in _output.py_files(directory))
    for _k, path in _output_lints.DEV_FILES:
        rel = os.path.relpath(path, _output.REPO_ROOT).replace(os.sep, "/")
        if os.path.isfile(os.path.join(repo, rel)):
            found.append((rel, rel))
    out = {}
    for rel, module in found:
        suite = "tests/" + _output_lints._test_name_for(rel)
        out.setdefault(suite, []).append(module)
    return dict((suite, sorted(mods)) for suite, mods in out.items())


def encoding_subjects(paths, encoding, repo=None, subjects=None):
    """`(selected, knobs)`: the files of `paths` a `--encoding <encoding>` pass is
    about, in `paths`' order, and the words that decided it (`pass_knobs`). A file
    is in when its own text or a subject module's (`subjects`, else
    `suite_subjects`) names a knob as a whole word. A file or subject module that
    cannot be read counts as naming one, so a read that failed can never be what
    dropped a suite from the pass."""
    repo = repo or REPO
    subjects = suite_subjects(repo) if subjects is None else subjects
    knobs = pass_knobs(encoding)
    pattern = re.compile(r"\b(?:%s)\b" % "|".join(re.escape(k) for k in knobs))

    def names_a_knob(rel):
        try:
            with io.open(os.path.join(repo, rel), encoding="utf-8",
                         errors="replace") as fh:
                return pattern.search(fh.read()) is not None
        except (IOError, OSError):
            return None

    def about(path):
        return any(names_a_knob(rel) is not False
                   for rel in [path] + subjects.get(path, []))
    return [p for p in paths if about(p)], knobs


def subjects_refusal(argv, encoding, named):
    """Why `argv`'s `--encoding-subjects` cannot run, or None: it narrows an
    `--encoding` pass, so without one it has nothing to be about, and a named
    list is already the part to run."""
    if ENCODING_SUBJECTS_FLAG not in argv:
        return None
    if not encoding:
        return ("sweep-selftests: %s narrows an --encoding pass, and none was "
                "asked for; nothing was run" % (ENCODING_SUBJECTS_FLAG,))
    if named:
        return ("sweep-selftests: %s chooses the suites itself and a named list "
                "is already the part to run - pass one or the other; nothing "
                "was run" % (ENCODING_SUBJECTS_FLAG,))
    return None


def subjects_line(selected, whole, knobs):
    """The line `--encoding-subjects` prints with its selection: how many of the
    swept files it kept, and the words that decided it."""
    return ("encoding subjects: %d of the %d swept files name what this pass "
            "turns (%s) in their own text or a subject module's; the other %d "
            "run under it only in a sweep without %s\n"
            % (selected, whole, ", ".join(knobs), whole - selected,
               ENCODING_SUBJECTS_FLAG))


def run_one(rel_path, repo=None, encoding=None, timeout=DEFAULT_TIMEOUT,
            pycache=None, environ=None, spaced=False, grant=1,
            locale_vars=None, os_name=None, extra=()):
    """Run one file's `--selftest` in a scratch directory and report what happened.

    Split from `grade` on purpose: everything below this line is a decision about
    text and an exit code, and a decision that needs no subprocess is a decision a
    selftest can drive through every branch. That split is why this file can prove
    its own strictness instead of only being seen passing.

    THE CHILD'S CWD IS AN EMPTY DIRECTORY, NOT THE REPOSITORY. A suite has no
    business reading or writing the directory it was launched from, and running them
    all from the repository root is what let that go unnoticed - a fixture written
    relative to the cwd landed among the tracked tree and read as an ordinary
    working copy. It also means the sweep cannot damage the checkout it is testing.
    The path handed to the interpreter becomes absolute for the same move.

    AND `TMPDIR` IS PINNED TO THAT SAME DIRECTORY, which is the half that does the
    work. An empty cwd on its own catches nothing: fixtures here are allocated with
    `tempfile.mkdtemp()`, so a leaked one goes to the system temp and the cwd comes
    back spotless. All three spellings are set because CI runs this on windows,
    where `tempfile` reads `TMP` and `TEMP` rather than `TMPDIR`.

    THE HOME DIRECTORY IS A SECOND SUCH DIRECTORY, watched the same way and reported
    under its own channel. It is allocated BESIDE the working one rather than
    inside it: nesting would add two characters to the root of every fixture path a
    child builds, and windows still refuses a path past its own limit - the deepest
    fixture in this tree is a git object under a linked worktree.

    AND `PYTHONPYCACHEPREFIX` POINTS AT NEITHER. An interpreter writes bytecode
    where its own configuration says, and macOS's system python says "under the
    HOME I was given" - so without this a child that merely started a grandchild
    named `python3` would be convicted of leaking. `pycache` is threaded from the
    caller so one run shares one cache; a call that passes none gets its own and
    pays a cold compile, which is right for the handful of direct calls in the
    cases below and wrong for a sweep of the whole tree.

    AND WHAT IS NOT A DIRECTORY IS FILTERED TOO. `ambient_env` drops the Claude
    session's variables and any git identity the caller exports, and refuses git's
    system config and its guessed identity,
    so a suite sees what a bare runner shows it. `GIT_CONFIG_GLOBAL` names a
    file of this runner's in a directory of its own, the one switch a local
    push's receiving side still reads, and the file is checked back afterwards.
    PATH opens with a directory of refusing `claude`, `gh` and `az` scripts of this
    runner's (`shadow_env`), and what they recorded is read back as a finding. `environ` is the caller's
    environment, threaded rather than read so a case can plant a session variable
    without writing to the process's own.

    stderr is folded into stdout (`2>&1`, as both old copies did) so a traceback
    lands in the same stream as the contract line, in order. Bytes are decoded with
    `replace`: under `--encoding cp1252` the child deliberately writes a legacy code
    page, and a runner that died decoding its output would be a runner that cannot
    run the pass it exists to run.

    AND THE CHILD IS TOLD WHAT IT HOLDS: `grant` slots of the sweep's budget in
    `STAGE_GRANT_VAR` and its `timeout` in `FILE_TIMEOUT_VAR`, set over whatever
    the caller's environment carried, so a staged suite sizes its block pool and
    its block timeouts from this run rather than from a sweep around this one.

    `extra` follows `--selftest` on the child's command line: one block of a
    staged suite, or its replay (`sweep`, for a suite run block by block).
    """
    repo = repo or REPO
    env = ambient_env(os.environ if environ is None else environ)
    env.update(locale_pins(host_os() if os_name is None else os_name,
                           encoding, locale_vars))
    env[STAGE_GRANT_VAR] = str(grant)
    env[FILE_TIMEOUT_VAR] = str(timeout)
    # A SWEEP THIS CHILD STARTS TAKES NO MACHINE SLOT: the child already runs
    # on one of this sweep's, and would wait on the others this sweep holds.
    env[SLOTS_DIR_VAR] = SLOTS_OFF
    # A SHORT PREFIX, deliberately. This directory becomes the root of every fixture
    # path the child builds, and windows still refuses a path past its own limit -
    # the deepest fixture in this tree is a git object under a linked worktree.
    scratch = tempfile.mkdtemp(prefix="sw-")
    home = tempfile.mkdtemp(prefix="sh-")
    owned = [scratch, home]
    interpreter = sys.executable
    if spaced:
        # `scratch` becomes the HOLDER and the child's directory moves inside it, so
        # the one removal below takes the whole layout.
        try:
            holder = scratch
            scratch, interpreter = spaced_layout(holder)
        except OSError as exc:
            for root in owned:
                remove_tree(root)
            return {"path": rel_path, "code": None, "debris": [],
                    "output": "could not build the spaced layout: %s" % (exc,)}
    for name in TEMP_VARS:
        env[name] = scratch
    env.update(home_env(home))
    if pycache is None:
        pycache = tempfile.mkdtemp(prefix="sp-")
        owned.append(pycache)
    env["PYTHONPYCACHEPREFIX"] = pycache
    # PER CHILD, not shared like the cache prefix: a suite's `git config --global`
    # lands in this file, and a shared one would hand that write to every sibling.
    gitconf = tempfile.mkdtemp(prefix="sg-")
    owned.append(gitconf)
    env.update(git_global_env(gitconf))
    # PER CHILD as well, so a recorded call is this child's and no sibling's.
    shadow = tempfile.mkdtemp(prefix="sc-")
    owned.append(shadow)
    env.update(shadow_env(shadow, env.get("PATH")))
    for root in (scratch, home):
        write_file(os.path.join(root, SENTINEL), SENTINEL_BYTES)
    argv = [interpreter, os.path.join(repo, rel_path), "--selftest"] + list(extra)
    began = time.monotonic()
    # THE WALL-CLOCK WINDOW this child ran in, for `claude_verdicts`: the monotonic
    # reading above measures a duration and cannot be compared with a file's stamp.
    began_ns = time.time_ns()
    # WHAT A KILLED CHILD HAD PRINTED is kept apart from `output`, which is the
    # sentence `grade` reads as a never-finished run's reason; `block_entry`
    # hands it to the replay, so a block that hung still shows where it was.
    partial = ""
    try:
        done = subprocess.run(argv, cwd=scratch, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout)
        code = done.returncode
        output = child_text(done.stdout)
    except subprocess.TimeoutExpired as exc:
        code, output = None, TIMEOUT_WHY % (timeout,)
        partial = child_text(exc.stdout or b"")
    except OSError as exc:
        code, output = None, UNSTARTED_WHY % (exc,)
    ended_ns = time.time_ns()
    seconds = time.monotonic() - began
    # MEASURED BEFORE THE REMOVAL, so what the child left is read rather than
    # inferred from a cleanup that may itself have failed.
    debris = (child_debris(scratch, home) + git_global_debris(gitconf)
              + shadow_debris(shadow))
    # THE COPY OF THE REMOVAL HELPER, not a plain `rmtree`. A child that built a
    # git fixture in here left loose objects that windows will not unlink, and the
    # plain call - which every caller spells `ignore_errors=True` - would leave the
    # tree behind and say nothing. This run is usually one already reported red, so
    # the leftover would land in the system temp rather than in anybody's working
    # directory; that is a reason to be quiet about it, not a reason to leave it.
    # EVERY directory this run allocated, not just the scratch: the home and the
    # bytecode prefix are watched too, and leaving them is the leak the guard
    # beside this line reports. `remove_tree` rather than a plain call, because a
    # child that built a git fixture left loose objects windows will not unlink.
    for root in owned:
        remove_tree(root)
    return {"path": rel_path, "code": code, "output": output, "debris": debris,
            "partial": partial, "seconds": seconds, "grant": grant,
            "timeout": timeout, "began_ns": began_ns, "ended_ns": ended_ns}


def cases_in(output):
    """How many cases the contract claims, or None if it makes no claim.

    The LAST match, not the first: CI read `tail -1` and then grepped it, so a file
    printing a per-section line before its total would have had the total counted.
    Reading the last match keeps that answer and stops depending on the total being
    physically last.
    """
    found = CONTRACT.findall(output or "")
    if not found:
        return None
    return int(found[-1][0])


def skipped_in(output):
    """How many cases the suite says it skipped; 0 when it prints no such line.

    The LAST match, for the reason `cases_in` reads the last contract line: a
    staged suite's replay prints the whole suite's line after any a block printed."""
    found = SKIPPED.findall(output or "")
    return int(found[-1]) if found else 0


def _reasons(head, wrote, reached):
    """One red row's why: `head` first, then what the run wrote outside its
    fixtures, then which shadowed CLIs it ran, joined in that order."""
    parts = list(head)
    if wrote:
        parts.append("wrote outside the fixtures it makes for itself: %s"
                     % ("; ".join(wrote),))
    if reached:
        parts.append("ran a CLI the sweep shadows instead of a stub of its own: %s"
                     % ("; ".join(reached),))
    return "; and ".join(parts)


def grade(rel_path, code, output, debris=()):
    """The verdict for one run, as a pure function of what the run produced.

    ONE GRADE FOR EVERY LEG. A forced codec or a spaced path changes what a child
    runs under, never the rules its run is read by, so this takes no word about
    the leg. The codec leg used to drop the contract, on the reasoning that it asked
    only whether a file could print; but a suite that catches its own
    `UnicodeEncodeError` and exits 0 without its contract IS that failure, and a
    grade without the contract called it green. Every file is run on every leg, so
    the stricter grade narrows nothing the codec leg reached.

    The rules, and the strictest reading of each of the two old copies:

      * a run that WROTE OUTSIDE ITS OWN FIXTURES - into the directory it was
        launched from, or into the home directory it was handed - is red whatever
        else it did. A suite that leaks a fixture leaks it on every leg, and there
        is no mode in which writing there is fine. A suite that ALSO exited
        non-zero is told for both in the one line - the code first, since the
        traceback printed below it is what a developer reads first, then what it
        left. The finding used to wait behind the exit code, so the first run
        taught nothing about it and a leak surfaced one fix later. The line names
        WHICH directory it landed in. A run that never finished (`code is None`)
        is not accused of the cwd and home fixtures its kill left - those are the
        kill's, not the suite's - but a write into the checkout's `.claude/` is
        still named, because no kill produces one.
      * a run that RAN A SHADOWED CLI (`shadow_env`) is red the same way, under
        its own words, killed or not: the call is the suite's, never the kill's.
      * every file must exit 0 AND print the contract. This is the rule
        `verify.sh` did not have, and the reason a suite could be deleted from a
        file without anything going red locally.
    """
    def row(ok, why, cases=0):
        """One shape, built in one place, and it CARRIES the output it graded.

        Written as six dict literals first, and `render` then read an `output` key
        that only `sweep` bolted on afterwards - so a red row rendered through any
        other caller printed "(no output)" and hid the traceback. A row that leaves
        its evidence behind cannot develop that gap.
        """
        return {"path": rel_path, "ok": ok, "why": why, "cases": cases,
                "output": output}

    # A CALL TO A SHADOWED CLI IS NOT A WRITE, so it is worded apart: "wrote
    # outside its fixtures" would send the reader looking for a leaked file.
    reached = [f for f in debris if is_shadow_finding(f)]
    wrote = [f for f in debris if not is_shadow_finding(f)]
    if code is None:
        # The kill litters the cwd and the home it was handed, and only those: no
        # kill writes into the checkout's `.claude/` or calls a shadowed CLI, so
        # those findings are still the suite's and are named beside why it never
        # finished.
        checkout = [f for f in wrote if f.startswith(CLAUDE_CHANNEL + ": ")]
        return row(False, _reasons([output], checkout, reached))
    if code != 0 or wrote or reached:
        return row(False, _reasons(["exited %d" % (code,)] if code != 0 else [],
                                   wrote, reached))
    claimed = cases_in(output)
    if claimed is None:
        return row(False, "no --selftest (every test and tool the sweep runs must "
                          "carry one)")
    verdict = row(True, None, cases=claimed)
    verdict["skipped"] = skipped_in(output)
    return verdict


# --- the sweep ----------------------------------------------------------------
def default_jobs(cpus=None, environ=None):
    """All cores but two on a workstation, every core on a CI runner or an
    unattended gate run, never below one.

    Two are left for the machine that is also running an editor and a browser gate;
    below one is not a number of workers. A CI runner (`CI=true`, which GitHub
    Actions sets on every job) has nobody typing on it, and keeping two of its four
    cores idle is what made the windows leg print `2 workers` and take twice as long.

    A gate run the plugin marked (`UNATTENDED_ENV`) has nobody
    typing at it either. The mark moves this count alone: `on_ci` does not read it,
    so the deadline and whatever else asks for a CI runner stay as they were.

    Off a CI runner the count is a share of the machine, not this process's
    own: `main` draws each slot from a pool every sweep on the machine draws
    from (`machine_pool`), unless `--jobs` was given.
    """
    cpus = cpus if cpus is not None else (os.cpu_count() or 1)
    environ = os.environ if environ is None else environ
    marked = environ.get(UNATTENDED_ENV, "") == UNATTENDED_VALUE
    if marked or on_ci(environ):
        return max(1, cpus)
    return max(1, cpus - 2)


def on_ci(environ=None):
    """True on a CI runner - `CI=true`, which GitHub Actions sets on every job."""
    environ = os.environ if environ is None else environ
    return environ.get("CI", "").strip().lower() == "true"


def sweep_deadline(environ=None):
    """`SWEEP_DEADLINE` on a CI runner, else None: the deadline exists to beat
    a job limit, and a workstation run has no runner to be killed by."""
    return SWEEP_DEADLINE if on_ci(environ) else None


def stage_grant(jobs):
    """The slots a staged suite holds out of a sweep's `jobs`: all but one, so
    the cheap files keep one lane while it runs, at least two and never more
    than `STAGE_GRANT_MAX` - and never more than the budget, so a one-worker
    bisect still runs it, its blocks one at a time."""
    return max(1, min(jobs, STAGE_GRANT_MAX, max(2, jobs - 1)))


def is_staged(source):
    """True when `source` hands its run to `staged_main` - a call to it, by
    name or as an attribute, read off the AST, so a docstring or a fixture
    string naming it does not count and a file that cannot parse is not one."""
    if "staged_main" not in source:
        return False
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if name == "staged_main":
            return True
    return False


def staged_paths(paths, repo=None):
    """The subset of `paths` (repo-relative) that `is_staged`; a file that
    cannot be read is not one, and the sweep then runs it on one slot."""
    return set(staged_blocks(paths, repo))


def stage_labels(source):
    """The block labels of the `STAGES` table `source` assigns at module level,
    in order - read off the AST as a literal of `(label, function name)` string
    pairs - or None when there is no such table, it is not a literal of that
    shape, it is empty, or two rows share a label. None is not a refusal: the
    sweep then runs the suite whole, holding a grant (`stage_grant`)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "STAGES"):
            continue
        try:
            rows = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError):
            return None
        shaped = isinstance(rows, (tuple, list)) and all(
            isinstance(row, (tuple, list)) and len(row) == 2
            and all(isinstance(part, str) for part in row) for row in rows)
        labels = [row[0] for row in rows] if shaped else []
        if not labels or len(set(labels)) != len(labels):
            return None
        return labels
    return None


def staged_blocks(paths, repo=None):
    """`{path: labels or None}` for each of `paths` that `is_staged`: the
    labels its blocks run under when the sweep can read its table
    (`stage_labels`), else None. A file that cannot be read is not staged."""
    repo = repo or REPO
    found = {}
    for path in paths:
        try:
            with io.open(os.path.join(repo, path), encoding="utf-8",
                         errors="replace") as fh:
                source = fh.read()
        except (IOError, OSError):
            continue
        if is_staged(source):
            found[path] = stage_labels(source)
    return found


def file_timeout(path, costs, floor=DEFAULT_TIMEOUT, slots=1, staged=False,
                 cap=None):
    """Seconds `path` may run when it holds `slots`: `TIMEOUT_PER_COST` times its
    recorded slot-seconds spread over those slots, never under `floor`, and
    never over `cap` when one is given.

    A file the table does not time is the stale-table case, and it must never
    be given LESS than a recorded file would: a staged suite (`staged`) with no
    entry gets the largest timeout any entry - a ghost's included, which is
    what a rename leaves behind - would get at the same slots, and an ordinary
    file the floor, which is what every untimed light file needs."""
    costs = costs or {}

    def calibrated(cost):
        return int(-(-TIMEOUT_PER_COST * cost // max(1, slots)))
    if path in costs:
        seconds = calibrated(costs[path])
    elif staged and costs:
        seconds = max(calibrated(c) for c in costs.values())
    else:
        seconds = floor
    seconds = max(floor, seconds)
    return seconds if cap is None else min(cap, seconds)


def slot_gate(slots, pool=None, patience=None, out=None):
    """`(wait, done)` over a budget of `slots`. `wait(ticket, weight)` returns
    once every lower ticket has been admitted and at least one slot is free,
    takes up to `weight` of the free slots and returns how many it took;
    `done(taken)` gives them back.

    IN TICKET ORDER, never out of it. A cheap file allowed past a staged suite
    waiting for its slots would take the slot that suite was waiting on, and
    with enough cheap files behind it the suite would start last - the exact
    shape a costliest-first order exists to prevent.

    AND A FULL GRANT IS NEVER WAITED FOR WHILE A SLOT SITS FREE. The head used
    to wait until all `weight` of its slots were free, and every ticket behind
    it waited with it, so the slots already free stayed idle until the files
    holding the rest had finished: a staged suite admitted while another held
    most of the budget stalled the whole run behind it, and each suite split
    into blocks added one more such stall. Taking what is free, and telling the
    child the number (`STAGE_GRANT_VAR`), keeps the order and wastes no slot:
    the suite sizes its block pool from what it holds, and its timeout is
    calibrated to the same number (`file_timeout`). A weight above `slots`
    is read as `slots`, and a weight under one as one.

    WITH A MACHINE `pool` (`machine_pool`) every slot this process takes is
    also one of the machine's: the head, still holding its turn, takes up to
    what it was given locally from the pool - waiting there for at least one -
    and hands back the local slots the machine could not match, so the order
    stays this sweep's and the count never passes what other sweeps leave.

    THAT WAIT HAS AN END, `patience` seconds (`SLOT_PATIENCE_SECONDS` when not
    given, `0` or less meaning no end). A kernel frees the slots of a holder
    that died, but not those of one that is alive and stuck - a paused or hung
    sweep on another drive - and off CI nothing else bounds the wait. Once the
    pool has given nothing in that time the sweep says so on `out` and takes
    its own budget for the rest of the run, as it does when the pool cannot be
    shared: the sweep then runs wider than the machine's budget, which is the
    cost of not stalling behind a holder nobody is going to release. The
    machine slots it does hold stay held until `done` has been told of as many
    jobs as the unmatched local slots, so a fallback never frees a slot whose
    job is still running - at worst it keeps one longer."""
    patience = SLOT_PATIENCE_SECONDS if patience is None else patience
    patience = patience if patience > 0 else None
    out = sys.stdout if out is None else out
    cond = threading.Condition()
    state = {"free": slots, "turn": 0, "loose": 0, "alone": False}

    def wait(ticket, weight):
        weight = max(1, min(weight, slots))
        with cond:
            while state["turn"] != ticket or state["free"] < 1:
                cond.wait()
            taken = min(weight, state["free"])
            state["free"] -= taken
            if pool is None or state["alone"]:
                if pool is not None:
                    state["loose"] += taken
                state["turn"] += 1
                cond.notify_all()
                return taken
        # THE TURN PASSES EVEN WHEN THE POOL RAISES, so the failure reaches
        # the caller instead of every later ticket waiting on this one.
        got = None
        keep = 0
        try:
            got = pool["take"](taken, patience)
        finally:
            with cond:
                # 0 is the pool's answer to its patience running out; an
                # exception leaves `got` unset and every local slot back.
                keep = taken if got == 0 else (got or 0)
                if got == 0:
                    state["alone"] = True
                    state["loose"] += taken
                state["free"] += taken - keep
                state["turn"] += 1
                cond.notify_all()
        if got == 0:
            out.write("machine budget: no slot in %s seconds - another sweep "
                      "on this machine holds them and has not let go, and "
                      "that holder is alive, so nothing frees them; this "
                      "sweep takes its own %d workers from here\n"
                      % (patience, slots))
            out.flush()
        return keep

    def done(taken):
        with cond:
            unmatched = min(state["loose"], taken)
            state["loose"] -= unmatched
        if pool is not None:
            pool["give"](taken - unmatched)
        with cond:
            state["free"] += max(1, min(taken, slots))
            cond.notify_all()
    return wait, done


# --- one budget for the machine ------------------------------------------------
# THE BUDGET ABOVE WAS ONE PROCESS'S. Every gate the drive launches is marked
# unattended and so takes every core (`default_jobs`), which is right for one
# gate on a machine and wrong for several: two or three phases driven at once,
# from separate checkouts, each took every core, and suites timed out or missed
# their timing bounds on a machine oversubscribed several times over - reds
# that were green when rerun alone, and each one stalled a phase. So a sweep
# whose width came from `default_jobs` takes each of its slots out of a pool the
# whole machine shares (`machine_pool`): numbered slot files in one per-user
# directory outside every checkout (`slots_dir`), each held by an exclusive
# `flock` for as long as one job - a block or a file - runs. The kernel drops a
# lock when its holder dies, however it died, so a killed sweep frees its slots
# with nothing to clean up. A sweep may use the slot files numbered below its
# own `default_jobs`, so concurrent sweeps together never run more jobs than
# the widest of them would alone.
#
# A FAIR SHARE, not first come: a sweep holding every slot would otherwise
# retake each one it gave back before a waiter polled. Every sweep with jobs
# still to admit holds a member file's lock too, and takes a new slot only
# while it holds fewer than its budget over the live members, rounded up; once
# its last job is admitted it leaves (`leave`), so the tail of one sweep does
# not keep a share from the others.
#
# NOT ON A CI RUNNER, where each job has the runner to itself, and not under
# `--jobs N`, which a person typed and which keeps its meaning. Not inside a
# sweep's child either: `run_one` hands every child `SLOTS_DIR_VAR=off`, since
# a suite already runs on one of its parent's slots and a sweep it starts
# would wait on slots the parent holds. Where `fcntl` does not exist (Windows)
# or the directory cannot be used, the sweep takes its own budget as before
# and the line `main` prints above its budget line says why.
#
# A HOLDER THAT IS ALIVE AND STUCK IS THE ONE CASE THE KERNEL CANNOT FREE: its
# lock stays for as long as it exists, and a sweep off CI has no deadline of its
# own to end the wait. So the head's wait has an end (`SLOT_PATIENCE_SECONDS`);
# after it the sweep says so and takes its own budget, as it does where no pool
# can be had.
SLOTS_DIR_VAR = "SWEEP_SLOTS_DIR"
SLOTS_OFF = "off"
SLOT_POLL_SECONDS = 0.1
# HOW LONG A SWEEP WAITS FOR THE MACHINE'S SLOTS before it takes its own
# (`slot_gate`). Chosen to be far longer than one sweep takes, so a queue of
# live sweeps never reaches it; it is a bound on a stuck holder, not a
# measurement of anything.
SLOT_PATIENCE_SECONDS = 1800


def slots_dir(environ=None):
    """The directory a machine pool lives in: `SLOTS_DIR_VAR` when the caller
    set it to a path, else one per user under `/tmp` - a fixed root, not
    `tempfile.gettempdir()`, because two sweeps started from shells with
    different `TMPDIR`s must still find one another."""
    environ = os.environ if environ is None else environ
    given = environ.get(SLOTS_DIR_VAR, "")
    if given and given != SLOTS_OFF:
        return given
    # No `getuid` on Windows, where `machine_pool` refuses before this path
    # is ever made.
    owner = os.getuid() if hasattr(os, "getuid") else 0
    return os.path.join("/tmp", "quality-gates-sweep-slots-%d" % (owner,))


def machine_budget(jobs_given, environ=None):
    """The directory this sweep's machine pool lives in, or None when it takes
    its own budget: `--jobs` given by hand (`jobs_given`), a CI runner, or a
    sweep started as a sweep's child (`SLOTS_DIR_VAR` set to `SLOTS_OFF`)."""
    environ = os.environ if environ is None else environ
    if jobs_given or on_ci(environ) or environ.get(SLOTS_DIR_VAR) == SLOTS_OFF:
        return None
    return slots_dir(environ)


def _flocked(path):
    """An open descriptor holding `path`'s exclusive lock, or None when another
    open file holds it - this process's own included, since `flock` locks an
    open file and not a process."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def _slot_path(directory, index):
    return os.path.join(directory, "slot-%03d.lock" % (index,))


def live_members(directory):
    """How many sweeps hold a member file in `directory` now. A member file
    whose lock can be taken belongs to a sweep that left or died, and is
    removed; one that vanishes between the listing and the open was another
    reader's removal."""
    live = 0
    for name in sorted(os.listdir(directory)):
        if not name.startswith("member-"):
            continue
        path = os.path.join(directory, name)
        try:
            fd = _flocked(path)
        except OSError:
            continue
        if fd is None:
            live += 1
            continue
        try:
            os.unlink(path)
        except OSError:
            pass
        os.close(fd)
    return live


def slot_census(directory, size, mine=()):
    """How many of the slot files numbered below `size` another open file
    holds now, the indexes in `mine` left out. Each free one is locked and let
    go at once, so a sweep polling it in that instant only polls again."""
    others = 0
    for index in range(size):
        if index in mine:
            continue
        fd = _flocked(_slot_path(directory, index))
        if fd is None:
            others += 1
        else:
            os.close(fd)
    return others


def machine_pool(directory, size, out=None, poll=SLOT_POLL_SECONDS):
    """`(pool, problem)`: a pool of `size` slots shared through `directory`
    with every other sweep on the machine, or None and the reason it cannot
    be had - no `fcntl`, or a directory that cannot be made, is not a
    directory, or belongs to another user.

    The pool is `{"take", "give", "leave", "held"}`. `take(want)` returns once
    it holds at least one more slot, having taken up to `want` within its fair
    share (the `one budget for the machine` comment) - or 0 once `patience`
    seconds have passed, when it is given any - and says ONCE on `out`
    the first time it waits, with how many it holds and how many others hold;
    `give(count)` lets that many go; `leave()` gives up its member file, so its
    share goes to the sweeps still admitting jobs; `held()` is how many it
    holds."""
    if fcntl is None:
        return None, "this platform has no fcntl"
    try:
        os.makedirs(directory, 0o700)
    except OSError:
        pass
    try:
        info = os.lstat(directory)
    except OSError as exc:
        return None, "%s cannot be made: %s" % (directory, exc)
    if not stat.S_ISDIR(info.st_mode):
        return None, "%s is not a directory" % (directory,)
    if info.st_uid != os.getuid():
        return None, "%s belongs to another user" % (directory,)
    # LOCKED UNDER ANOTHER NAME AND THEN RENAMED, so `live_members` never
    # sees a member file between its creation and its lock and removes it as
    # one a dead sweep left.
    member = os.path.join(directory, "member-%d-%d.lock"
                          % (os.getpid(), time.time_ns()))
    try:
        member_fd = _flocked(member + ".new")
        if member_fd is not None:
            os.rename(member + ".new", member)
    except OSError as exc:
        return None, "%s cannot be written: %s" % (directory, exc)
    if member_fd is None:
        return None, "%s holds a member file this sweep could not lock" % (
            directory,)
    out = sys.stdout if out is None else out
    lock = threading.Lock()
    state = {"held": [], "said": False, "member": member_fd}

    def take(want, patience=None):
        give_up = None if patience is None else time.time() + patience
        while give_up is None or time.time() < give_up:
            with lock:
                mine = set(index for index, _fd in state["held"])
                share = -(-size // max(1, live_members(directory)))
                room = min(want, share - len(mine))
                got = []
                for index in range(size):
                    if len(got) >= room:
                        break
                    if index in mine:
                        continue
                    fd = _flocked(_slot_path(directory, index))
                    if fd is not None:
                        got.append((index, fd))
                if got:
                    state["held"].extend(got)
                    return len(got)
                if not state["said"]:
                    state["said"] = True
                    out.write("machine budget: waiting for a slot - this sweep "
                              "holds %d, other sweeps hold %d of the %d; %d "
                              "sweeps share them, so this one may hold %d "
                              "(%s)\n"
                              % (len(mine), slot_census(directory, size, mine),
                                 size, live_members(directory), share,
                                 directory))
                    out.flush()
            time.sleep(poll)
        return 0

    def give(count):
        with lock:
            for _ in range(min(count, len(state["held"]))):
                os.close(state["held"].pop()[1])

    def leave():
        with lock:
            if state["member"] is None:
                return
            try:
                os.unlink(member)
            except OSError:
                pass
            os.close(state["member"])
            state["member"] = None

    def held():
        with lock:
            return len(state["held"])
    return {"take": take, "give": give, "leave": leave, "held": held}, None


def join_machine(jobs_given, jobs, environ=None):
    """`(pool, line)`: the machine pool a sweep of `jobs` workers draws from,
    or None when it takes its own budget (`machine_budget`), and the line
    `main` prints above its budget line - empty when the pool was never
    asked for. The one path every top-level sweep takes, `main`'s and the
    two a gate runs at once when its red-first stage runs beside its step."""
    shared = machine_budget(jobs_given, environ)
    if shared is None:
        return None, ""
    pool, problem = machine_pool(shared, jobs)
    # SAID EITHER WAY, so a slow run can be put down to the machine's other
    # sweeps, and a run that could not share says it did not.
    if pool is not None:
        return pool, ("machine budget: %d slots shared with every other sweep "
                      "on this machine through %s\n" % (jobs, shared))
    return None, ("machine budget: not shared (%s) - this sweep takes its own "
                  "%d workers, as before\n" % (problem, jobs))


# --- shards: one leg split across several CI jobs -----------------------------
# A leg run as ONE job is as slow as the whole tree on one runner. `--shard I/N`
# runs the I-th of N parts, and the parts are built so that running all N runs
# every file - and every BLOCK of a staged suite - exactly once (`sh0`, `sd2`),
# whatever the cost table says, because the table only decides WHERE a unit
# goes, never WHETHER. It also sets each unit's timeout (`file_timeout`,
# `block_timeout`, above), so a stale table can cost balance and a timeout too
# tight for a unit that grew past `TIMEOUT_PER_COST` times its entry, and never
# coverage. Staleness by omission costs neither a timeout nor a red sweep: an
# entry naming a file no longer swept is ignored by the split, a swept file with
# no entry is estimated for it and given a timeout no tighter than a recorded
# unit of its kind (tt0, bk1) - a block missing from a suite the table times
# block by block, no tighter than that suite's largest block (bk5) - and
# `table_notes()` reports either as a note.
#
# THE UNIT IS A BLOCK, NOT A SUITE. A staged suite whose `STAGES` table the sweep
# reads is dealt out block by block (`shard_units`): dealt as one file, the
# heaviest suite held a part alone and set the whole run's critical path, while
# the other parts finished in half the time. Each part runs the blocks it was
# dealt and replays the suite over THEM (`part` in `sweep`); the replay list
# names the blocks dealt elsewhere as such (`_harness.replayed`), so a part's
# row is green over its own blocks and no block is read as missing. A case id
# claimed by blocks in two different parts is in no call site one part
# collects, so every replay reads it off the suite's source
# (`_harness.cross_block_ids`) whichever blocks it was dealt - every CI part
# checks it, not only an unsharded run; an id built when its case runs is in
# no source, and only a sweep running both blocks reads that one.
#
# BALANCED BY RECORDED COST, not by count. The staged suites take minutes while
# most files take a second, so an even count can put two of them in one part and
# leave that job the critical path of the whole run. The split is greedy
# least-loaded over the units heaviest first, which keeps the heaviest in
# different parts while there are parts to spare (`sh2`) and bounds any two
# parts' loads within the single costliest unit (`sh3`, `sd1`).
#
# THE COSTS ARE RECORDED, NOT TYPED: `--record-costs .github/sweep-costs.json` writes
# what a run measured as SLOT-SECONDS - what a unit took out of the budget - per
# file under `costs`, and per block of a staged suite under `blocks`
# (`costs_from_rows` and `block_costs_from_rows` say how each is counted), so a
# staged suite weighs what it took out of a cell and not only how long it ran. A
# suite with block figures has the sum of them as its file figure, which is
# what lets the logs of parts that split its blocks record it whole. They are
# one platform's seconds, the table's `platform` field says which, and it is
# recorded from windows because that platform binds: the split reads only how
# units compare to each other, which holds across machines far better than any
# one figure does, but a timeout reads the figure itself, and a darwin figure
# under-states a windows one.
# KEPT UNDER `.github/`, not beside this file: it is CI's input, and a table of
# repo paths under `tools/` would be read as basename references by `_refs`'
# tool-name lint, which resolves names against the plugin's trees alone.
COSTS_PATH = os.path.join(REPO, ".github", "sweep-costs.json")


def load_costs(path):
    """`({repo-relative path: seconds}, problem)` - problem is None when read.

    A missing or unreadable table is a problem the caller PRINTS, not a reason to
    refuse: every file then costs the same estimate and the split degrades to an
    even count, which still covers every file once."""
    try:
        with io.open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (IOError, OSError, ValueError) as exc:
        return {}, "no cost table read from %s (%s)" % (path, exc)
    costs = data.get("costs") if isinstance(data, dict) else None
    if not isinstance(costs, dict) or not all(
            isinstance(v, (int, float)) for v in costs.values()):
        return {}, "%s carries no `costs` object of numbers" % (path,)
    return dict((k, float(v)) for k, v in costs.items()), None


def load_block_costs(path):
    """`({repo-relative path: {block label: seconds}}, problem)` - the table's
    per-block figures. A table with no `blocks` object has none to give, which
    is not a problem: every block then takes its suite's figure over its
    blocks (`block_figure`). One whose `blocks` is not that shape is a problem
    the caller prints, and gives nothing."""
    try:
        with io.open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (IOError, OSError, ValueError) as exc:
        return {}, "no cost table read from %s (%s)" % (path, exc)
    blocks = data.get("blocks", {}) if isinstance(data, dict) else None
    shaped = isinstance(blocks, dict) and all(
        isinstance(figs, dict)
        and all(isinstance(v, (int, float)) for v in figs.values())
        for figs in blocks.values())
    if not shaped:
        return {}, ("%s carries a `blocks` object that is not {path: {label: "
                    "seconds}}" % (path,))
    return dict((p, dict((lab, float(v)) for lab, v in figs.items()))
                for p, figs in blocks.items()), None


def _median(costs):
    values = sorted(costs.values())
    return values[(len(values) - 1) // 2] if values else 1.0


def table_notes(costs, paths):
    """Advisory lines about a cost table against the swept `paths` - [] when it fits.

    What is wrong with a table here is a note to print, never a failure:
    entries naming a file no longer swept (ignored by the split), and a table
    timing too few of the swept files to balance by. Neither tightens a
    timeout - `file_timeout` gives an untimed file no less than a recorded one
    of its kind - so neither is a reason to turn a sweep red."""
    swept = set(paths)
    ghosts = sorted(set(costs) - swept)
    notes = []
    if ghosts:
        notes.append("%d cost entries name files no longer swept and are "
                     "ignored: %s" % (len(ghosts), ", ".join(ghosts[:5])
                                      + (" ..." if len(ghosts) > 5 else "")))
    timed = len(swept & set(costs))
    if swept and timed * 2 <= len(swept):
        notes.append("the cost table times only %d of %d swept files; the "
                     "rest are estimated at its median - re-record it with "
                     "--record-costs" % (timed, len(swept)))
    return notes


def _live(costs, paths):
    """`costs` restricted to `paths`: a ghost entry must not move the median."""
    swept = set(paths)
    return dict((k, v) for k, v in costs.items() if k in swept)


def cost_of(costs, path, estimate=None):
    """The recorded cost of `path`, or the table's median for a file never timed.

    The median and not zero: zero would make every new file free, and a split
    that thinks a file is free piles all of them into whichever part is lightest."""
    if path in costs:
        return costs[path]
    return _median(costs) if estimate is None else estimate


def block_figure(path, label, labels, costs, block_costs):
    """`(slot-seconds, basis)` for block `label` of the staged suite `path`
    whose blocks are `labels`: its own recorded figure (`"block"`); else the
    larger of its suite's figure over its blocks (`"suite"`) and its suite's
    largest recorded block (`"largest"`); else `(None, "untimed")`.

    THE EVEN SHARE IS A FALLBACK, NOT AN ESTIMATE OF ANY ONE BLOCK: a suite's
    blocks differ by two orders of magnitude, so the share stands in only
    until a run has recorded the block, and the basis travels with the figure
    so every reader can say which it used.

    A BLOCK MISSING FROM A SUITE THE TABLE TIMES BLOCK BY BLOCK takes no less
    than that suite's largest recorded block, a label no longer staged
    included. A rename leaves the heavy block's figure under its old label,
    and a suite's figure spread evenly over its blocks sits far under its
    heaviest one, so the share alone timed a renamed heavy block at the floor
    - a staleness by omission tightening a timeout, which `block_timeout`'s
    untimed rule exists to rule out."""
    own = (block_costs or {}).get(path) or {}
    if label in own:
        return own[label], "block"
    share = (costs[path] / max(1, len(labels))
             if path in (costs or {}) else None)
    largest = max(own.values()) if own else None
    if largest is not None and (share is None or largest > share):
        return largest, "largest"
    if share is not None:
        return share, "suite"
    return None, "untimed"


def _calibrated(cost, slots=1):
    """`TIMEOUT_PER_COST` times `cost` spread over `slots`, rounded up."""
    return int(-(-TIMEOUT_PER_COST * cost // max(1, slots)))


def block_timeout(path, label, labels, costs, block_costs,
                  floor=DEFAULT_TIMEOUT, cap=None):
    """`(seconds, basis)` that block `label` of `path` may run, on the one slot
    a block holds: `TIMEOUT_PER_COST` times its figure (`block_figure`, whose
    basis this returns), never under `floor` and never over `cap`.

    A SUITE THE TABLE DOES NOT TIME AT ALL is the stale-table case, and a block
    of it must never be given less than a recorded one would: it gets the
    largest timeout any entry gives at one slot - every block figure, and the
    figure of every file the table holds no blocks for, a ghost's included,
    which is what a rename leaves behind (`"untimed"`). A block missing from a
    suite the table does time gets the same guarantee within its suite: no
    less than its largest recorded block (`"largest"`, `block_figure`)."""
    cost, basis = block_figure(path, label, labels, costs, block_costs)
    if cost is not None:
        seconds = _calibrated(cost)
    else:
        figures = [v for figs in (block_costs or {}).values()
                   for v in figs.values()]
        figures += [v for p, v in (costs or {}).items()
                    if p not in (block_costs or {})]
        seconds = max([_calibrated(v) for v in figures] or [floor])
    seconds = max(floor, seconds)
    return (seconds if cap is None else min(cap, seconds)), basis


def unit_costs(paths, costs, blocks=None, block_costs=None):
    """`{(path, label or None): slot-seconds}` for every unit the sweep runs
    over `paths`: each block of a suite `blocks` gives labels for, at
    `block_figure`, and every other file whole. A unit the table has no
    figure for is ESTIMATED from the median of the live files' figures - the
    median and not zero, since a split that thinks a unit is free piles every
    such unit into whichever part is lightest."""
    live = _live(costs or {}, paths)
    estimate = _median(live)
    units = {}
    for path in set(paths):
        labels = (blocks or {}).get(path)
        if not labels:
            units[(path, None)] = cost_of(live, path, estimate)
            continue
        for label in labels:
            cost, _basis = block_figure(path, label, labels, live, block_costs)
            units[(path, label)] = (estimate / len(labels) if cost is None
                                    else cost)
    return units


def shard_units(paths, costs, count, blocks=None, block_costs=None):
    """`count` parts, each a sorted list of `(path, label or None)` units, that
    partition every file of `paths` and every block of each suite `blocks`
    gives labels for - part I-1 is shard I/N.

    Greedy least-loaded over the units costliest first (`unit_costs`), ties by
    path and label, each tie in load going to the part holding fewer units and
    then to the lower index, so the split is a function of the paths, the
    labels and the table alone. The unit-count tie-break is what keeps a part
    from staying empty when costs round to zero."""
    units = unit_costs(paths, costs, blocks, block_costs)
    loads = [0.0] * count
    parts = [[] for _ in range(count)]
    for unit in sorted(units, key=lambda u: (-units[u], u[0], u[1] or "")):
        at = min(range(count), key=lambda k: (loads[k], len(parts[k]), k))
        parts[at].append(unit)
        loads[at] += units[unit]
    return [sorted(part, key=lambda u: (u[0], u[1] or "")) for part in parts]


def shard_plan(part, blocks):
    """`(paths, only)` that `sweep` runs for one part of `shard_units`: the
    files it touches, sorted, and `{path: labels}` for each staged suite of
    which it holds only some blocks, in `STAGES` order. A suite the part holds
    whole is not in `only`, so it is run and replayed as in an unsharded
    sweep."""
    paths = sorted(set(p for p, _label in part))
    here = {}
    for path, label in part:
        if label is not None:
            here.setdefault(path, set()).add(label)
    only = dict((p, [lab for lab in blocks[p] if lab in held])
                for p, held in here.items()
                if set(blocks.get(p) or []) != held)
    return paths, only


def shard_line(index, count, parts, swept, costs, block_costs, blocks, table):
    """The line `--shard` prints with its part: what it holds, its load beside
    every part's, and the basis of those loads - which table, how many files
    it timed rather than estimated, and how many blocks were weighed by each
    basis `block_figure` names."""
    flat = [u for part in parts for u in part]
    figures = unit_costs(sorted(set(p for p, _l in flat)), costs, blocks,
                         block_costs)
    mine = parts[index - 1]
    loads = ["%.0f" % sum(figures[u] for u in part) for part in parts]
    files = sorted(set(p for p, _l in mine))
    held = [u for u in mine if u[1] is not None]
    bases = [block_figure(p, lab, (blocks or {}).get(p) or [], costs,
                          block_costs)[1] for p, lab in held]
    timed = len([p for p in files if p in costs])
    return ("shard %d/%d: %d files of the %d swept, %d blocks of their staged "
            "suites; %s slot-seconds of the parts' %s, split by %s (%d files "
            "timed there, %d estimated at its median; %d blocks weighed by "
            "their own figure, %d by their suite's over its blocks, %d by "
            "their suite's largest, %d estimated from the median)\n"
            % (index, count, len(files), swept, len(held), loads[index - 1],
               " / ".join(loads), table, timed, len(files) - timed,
               bases.count("block"), bases.count("suite"),
               bases.count("largest"), bases.count("untimed")))


def parse_shard(text):
    """`(index, count)` for `I/N` with 1 <= I <= N, else None."""
    match = re.match(r"^([0-9]+)/([0-9]+)$", text or "")
    if not match:
        return None
    index, count = int(match.group(1)), int(match.group(2))
    if count < 1 or not 1 <= index <= count:
        return None
    return index, count


def costs_from_rows(rows):
    """{path: slot-seconds, rounded} for every row a run timed: its `seconds`
    times the slots it held (`grant`), an exempt row none. A suite run block
    by block holds one slot per process and its `seconds` are already the sum
    over its blocks and its replay (`suite_ran`), so it is counted as that sum;
    a file run whole is its wall seconds times the slots it held. Either way a
    staged suite's cost is what it took out of the budget, not how long it
    ran."""
    return dict((r["path"], round(r["seconds"] * (r.get("grant") or 1), 1))
                for r in rows if r.get("seconds") is not None)


def block_costs_from_rows(rows):
    """{path: {label: seconds, rounded}} for every block a run timed - each on
    the one slot a block holds, so its seconds are its slot-seconds. A killed
    block's are how long it was allowed, which is a floor for its cost."""
    return dict((r["path"], dict((lab, round(s, 1))
                                 for lab, s in r["block_seconds"].items()))
                for r in rows if r.get("block_seconds"))


def merge_costs(old, old_blocks, files, blocks, swept, labels=None):
    """`(costs, blocks)` of a table: `files` and `blocks` measured now, over
    the `old` ones, keeping only files in `swept` and - when `labels`
    (`{path: labels}`) is given - only the blocks each suite still stages.

    A BLOCK IS MERGED ONE BY ONE, never a suite at a time: a part of a sharded
    sweep ran only some of a suite's blocks, and the rest stay as the part
    that ran them recorded them - so does a block a deadline refused, which
    a suite's own row would have summed as nothing. A suite with block
    figures then has their sum as its file figure, whatever share of it one
    run or one log carried."""
    merged = dict((k, v) for k, v in old.items() if k in swept)
    merged.update(files)
    by_block = {}
    for source in (old_blocks, blocks):
        for p, figs in source.items():
            if p in swept:
                by_block.setdefault(p, {}).update(figs)
    if labels is not None:
        by_block = dict((p, dict((lab, v) for lab, v in figs.items()
                                 if lab in (labels.get(p) or [])))
                        for p, figs in by_block.items())
    by_block = dict((p, figs) for p, figs in by_block.items() if figs)
    for p, figs in by_block.items():
        merged[p] = round(sum(figs.values()), 1)
    return merged, by_block


def record_costs(path, rows, swept, jobs, platform=None, labels=None):
    """Write the cost table: this run's timings over the table already at
    `path` (`merge_costs`), keeping only files the sweep still reaches and,
    given `labels`, only blocks their suites still stage - so one shard's run
    refreshes its own files and blocks, and a deleted file or block leaves the
    table. `platform` is where the timings were taken - this machine's unless
    they were read off another's log."""
    old, _problem = load_costs(path)
    old_blocks, _problem = load_block_costs(path)
    merged, by_block = merge_costs(old, old_blocks, costs_from_rows(rows),
                                   block_costs_from_rows(rows), swept, labels)
    data = {"about": "Slot-seconds of each `--selftest` - what it took out of "
                     "the sweep's budget, its seconds times the slots it "
                     "held. `blocks` holds each block of a suite run block "
                     "by block, each its own process on one slot, and that "
                     "suite's figure under `costs` is its blocks' summed; "
                     "every other file's is its seconds times the slots it "
                     "held - written by `python3 tools/sweep-selftests.py "
                     "--record-costs .github/sweep-costs.json`, or from the "
                     "saved windows CI logs of every part with "
                     "`--costs-from-log`. `--shard` reads how files and "
                     "blocks compare, to balance the parts, and each one's "
                     "timeout is a multiple of its own figure; re-record "
                     "when the split it prints looks lopsided or a suite has "
                     "grown.",
            "platform": platform or sys.platform, "workers": jobs,
            "costs": merged, "blocks": by_block}
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(data, indent=1, sort_keys=True) + "\n")


# --- blocks, not suites, as the unit the budget schedules ------------------------
# A STAGED SUITE THAT HELD SLOTS HELD THEM UNTIL ITS LAST BLOCK ENDED. Admitted with
# a grant, the heaviest suite ran its own pool on a fixed share of the budget
# from its first block to its last, while the cheap files queued for the rest
# and the share sat partly idle through its tail. So the sweep reads each staged
# suite's `STAGES` table (`stage_labels`) and runs every block as a job of its
# own, one slot each, out of the same budget and in the same ticket order as any
# file: a block is a child run by `run_one` like a file - its own scratch
# directory, home and git config, watched the same way - started as
# `--selftest --stage LABEL --cases-to PATH`. When the last block of a suite has
# ended, the thread that ran it starts the suite once more, on the slot it
# already holds, as `--selftest --replay LIST`; `_harness.replay_selftest` reads
# what every block wrote and prints the full run's cases, tally and exit code,
# so the file's row is graded by `grade` like any other. A label the replay
# list carries twice is a failing case by name, never the first run read
# silently (`_harness.replayed`).
#
# THIS COMMENT IS THE ONE STATEMENT OF THE MODEL; the documents that describe the
# sweep point here rather than restating it.
#
# THE FALLBACK: a staged suite whose table cannot be read as a literal runs
# whole, holding up to `stage_grant(jobs)` slots as `slot_gate` admits it, and
# is told the number in `STAGE_GRANT_VAR` to size its own block pool. That is
# the only path left that holds more than one slot.
#
# ORDER: every job by its estimated cost, costliest first (`work_items`), and
# submitted in that order (case sh6 reads it off a real run). A block's
# estimate is its own recorded figure, or - where the table has none for it -
# its file's figure spread evenly over its blocks, or its suite's largest
# recorded block when that is more (`block_figure`); that is
# longest-first list scheduling over the budget, and it puts the heavy plain
# files - and a suite's heaviest blocks - ahead of the many small ones instead
# of behind them.
#
# A BLOCK'S TIMEOUT is the per-cost factor times its own figure at the one
# slot it holds (`block_timeout`), or times the figure `block_figure` stands
# in with when it has none, still cut by the deadline; the basis each block's timeout
# used is counted on the suite's row (`timeout_basis`) and on the budget line,
# and cases bk1, bk2 and bt1-bt3 read it off each block's environment. The
# replay is allowed the floor, cut by the deadline no lower than
# `REPLAY_RESERVE`; past the deadline no other job starts, and each is named
# as not started (`not_started`).
#
# COSTS: a suite run this way holds one slot per process, so its row's
# `seconds` - every block's and the replay's, summed (`suite_ran`) - are the
# slot-seconds it took, and each block's own are on the row too
# (`block_seconds`), printed one line a block by the loud form, which is what
# `--record-costs` and `--costs-from-log` write per block.
def work_items(paths, costs, blocks, block_costs=None, only=None):
    """`[(path, label or None)]`, the sweep's jobs in the order it submits
    them: one per block of each suite `blocks` gives labels for - only the
    labels `only` names for a suite it names - and one per any other file.
    Costliest estimate first (`unit_costs`), ties by path and then by the
    block's place in its table, so the order is a function of its arguments
    alone."""
    units = unit_costs(paths, costs, blocks, block_costs)
    jobs = []
    for (path, label), cost in units.items():
        labels = (blocks or {}).get(path) or [None]
        if label is not None and path in (only or {}) \
                and label not in only[path]:
            continue
        jobs.append((-cost, path, labels.index(label), label))
    return [(path, label) for _cost, path, _at, label in sorted(jobs)]


# What a replay list says of a block dealt to another part of a sharded sweep
# (`_harness.replayed` reads any non-empty value as that).
ELSEWHERE = "dealt to another part of this sharded sweep"


def block_entry(label, cases_path, ran):
    """What `_harness.replay_selftest` is told about one block the sweep ran:
    its label, the file it was told to write its cases to, its exit code and
    output, and - when it never finished or never started - why, with what a
    block killed by its timeout had printed by then as its output."""
    never = ran["code"] is None
    return {"label": label, "cases": cases_path, "code": ran["code"],
            "out": (ran.get("partial") or "") if never else ran["output"],
            "why": ran["output"] if never else ""}


def not_started(path, deadline):
    """`run_one`'s shape for a job the sweep refused to start because its
    `deadline` had passed: never finished, nothing left behind, no window, and
    an output `grade` reads as the reason - so the file, or the block in its
    suite's replay, is named rather than run for a second it cannot use."""
    return {"path": path, "code": None, "debris": [], "refused": True,
            "output": DEADLINE_WHY % (deadline,)}


def suite_ran(path, blocks_ran, replay):
    """The one result a suite run as blocks stands for, shaped as `run_one`'s
    is for a file: the replay's exit code and output, the debris of every
    block - each line naming its block - and of the replay, the seconds of
    them all (slot-seconds, since each held one slot), and the window of each
    process, for `claude_verdicts`.

    A BLOCK THAT NEVER FINISHED LEAVES NO DEBRIS ON THE FILE: what a kill
    leaves in its scratch is the kill's, the rule `grade` applies to a file,
    and the block is already a failing case in the replay.

    EACH BLOCK'S OWN SECONDS travel as `block_seconds` - a killed block's are
    how long it was allowed, a floor for its cost, and a block never started
    has none - and how many blocks took each basis for their timeout
    (`block_timeout`) as `timeout_basis`."""
    block_seconds = dict((label, ran["seconds"]) for label, ran in blocks_ran
                         if ran.get("seconds") is not None)
    basis = {}
    for _label, ran in blocks_ran:
        if ran.get("basis"):
            basis[ran["basis"]] = basis.get(ran["basis"], 0) + 1
    debris = []
    for label, ran in blocks_ran:
        if ran["code"] is not None:
            debris.extend("block %s, %s" % (label, d) for d in ran["debris"])
    debris.extend(replay["debris"])
    spans = [(r["began_ns"], r["ended_ns"])
             for r in [ran for _label, ran in blocks_ran] + [replay]
             if "began_ns" in r]
    timed = [ran.get("seconds") for _label, ran in blocks_ran] + [
        replay.get("seconds")]
    return {"path": path, "code": replay["code"], "output": replay["output"],
            "debris": debris, "grant": 1, "blocks": len(blocks_ran),
            "seconds": sum(t for t in timed if t is not None),
            "timeout": max([ran.get("timeout") or 0
                            for _label, ran in blocks_ran] or [0]) or None,
            "windows": spans, "block_seconds": block_seconds,
            "timeout_basis": basis}


def exempt_row(rel_path, reason):
    """The row for a file the spaced leg does not run: ok, no cases, the reason."""
    return {"path": rel_path, "ok": True, "why": None, "cases": 0,
            "output": "", "exempt": reason}


def sweep(paths, jobs=None, repo=None, encoding=None,
          timeout=DEFAULT_TIMEOUT, spaced=False, exempt=None, costs=None,
          deadline=None, locale_vars=None, os_name=None, block_costs=None,
          part=None, pool=None, away=ELSEWHERE):
    """Run every path and return one graded row per file, sorted by path.

    `pool`, from `machine_pool`, makes each slot this run takes one of the
    machine's as well (`slot_gate`), and the run leaves the pool once its last
    job is admitted - the `one budget for the machine` comment says why.

    `locale_vars` is the encoding pass's locale pins as `locale_decision`
    settled them, handed to every child (`locale_pins`).

    The jobs are blocks as well as files: a staged suite whose `STAGES` table
    can be read runs one job per block and then a replay, the model the
    `blocks, not suites` comment above `work_items` states. `costs` and
    `block_costs` order the submissions (`work_items`, costliest estimate
    first) and set each job's timeout (`file_timeout` for a file,
    `block_timeout` for a block); each row carries the `seconds` its processes
    took and, for a suite run as blocks, each block's, which `--record-costs`
    writes down, and the slots it held (`grant`). `part`, `{path: labels}`
    from `shard_plan` or `chosen_blocks`, runs only those blocks of each suite
    it names, and that suite's replay is told the rest are `away` - run in
    other parts (`ELSEWHERE`), or not chosen (`NOT_CHOSEN`). `deadline`, seconds from
    this call, cuts each job's timeout to what is left of it when the job is
    admitted, so a file that hangs is named by then however late it started
    (`sweep_deadline`), and a job admitted after it is not started but named
    as such (`not_started`) - a replay excepted, given `REPLAY_RESERVE`.

    `exempt` is the spaced leg's table, `SPACED_EXEMPT` unless a caller hands
    one in; it is read on the spaced leg only.

    Sorted on the way out rather than printed on the way in: completion order is
    whatever the scheduler decided this run, and a log that reorders itself between
    two green runs cannot be diffed.

    ONE BYTECODE CACHE FOR THE WHOLE RUN, allocated here and removed here.
    `run_one` sends every child's cache outside both watched directories, and a
    per-child one would mean every file in the tree compiling the same import graph
    from source. Shared, the compile lands on whichever child reaches a module
    first. CPython writes a `.pyc` through a temporary file and a rename, so the
    workers can share it without a lock.
    """
    jobs = jobs or default_jobs()
    rows = []
    if not spaced:
        exempt = {}
    elif exempt is None:
        exempt = SPACED_EXEMPT
    rows.extend(exempt_row(p, exempt[p]) for p in paths if p in exempt)
    paths = [p for p in paths if p not in exempt]
    blocks = staged_blocks(paths, repo)
    part = dict((p, labels) for p, labels in (part or {}).items()
                if blocks.get(p))
    items = work_items(paths, costs, blocks, block_costs, part)
    grant = stage_grant(jobs)
    wait, done = slot_gate(jobs, pool)
    started = time.time()
    # Per staged suite run as blocks: the blocks still to end, and what each
    # one that has ended left, under one lock.
    lock = threading.Lock()
    pending_blocks = dict((p, {"left": len(part.get(p, labels)), "ran": []})
                          for p, labels in blocks.items() if labels)

    def child(path, held, cap_timeout, extra=(), reserve=0):
        # PAST THE DEADLINE A JOB IS NOT STARTED: a queue of jobs each given a
        # one-second timeout still costs a slot-second apiece, and enough of
        # them run the render past the job limit the deadline exists to beat.
        # A replay (`reserve`, the least it is given) is never refused, so a
        # suite whose blocks ran is not read as a hang for the second left.
        # What is left is ROUNDED UP: a job cut by the deadline then runs to
        # it rather than ending up to a second short, which would admit the
        # next job before the deadline only to cut that one to a second too.
        remaining = (None if deadline is None
                     else deadline - (time.time() - started))
        if remaining is not None and remaining <= 0 and not reserve:
            return not_started(path, deadline)
        left = (None if remaining is None
                else max(1, reserve, int(-(-remaining // 1))))
        return run_one(path, repo, encoding,
                       cap_timeout if left is None else min(cap_timeout, left),
                       pycache, None, spaced, held,
                       locale_vars=locale_vars, os_name=os_name, extra=extra)

    def one_block(ticket, path, label):
        cases_path = os.path.join(box, "%d.json" % (ticket,))
        seconds, basis = block_timeout(path, label, blocks[path], costs,
                                       block_costs, timeout)
        ran = child(path, 1, seconds,
                    ("--stage", label, "--cases-to", cases_path))
        if not ran.get("refused"):
            ran = dict(ran, basis=basis)
        with lock:
            state = pending_blocks[path]
            state["ran"].append((label, cases_path, ran))
            state["left"] -= 1
            last = state["left"] == 0
        if not last:
            return None
        # A SUITE NONE OF WHOSE BLOCKS STARTED is one row saying so, with no
        # replay: only a suite with a block running at the deadline is
        # replayed past it, so those replays number no more than the slots.
        if all(r.get("refused") for _lab, _cp, r in state["ran"]):
            return not_started(path, deadline)
        # THE LAST BLOCK OF THE SUITE TO END starts its replay, on the slot it
        # holds: the order the blocks ended in is the scheduler's, and the
        # replay puts them back in `STAGES` order. A block this part was not
        # dealt is listed as run elsewhere, so the replay neither runs nor
        # misses it.
        listed = os.path.join(box, "%d.replay.json" % (ticket,))
        left = [{"label": lab, "elsewhere": away} for lab in blocks[path]
                if path in part and lab not in part[path]]
        with io.open(listed, "w", encoding="utf-8") as fh:
            json.dump([block_entry(lab, cp, r) for lab, cp, r in state["ran"]]
                      + left, fh)
        replay = child(path, 1, timeout, ("--replay", listed),
                       reserve=REPLAY_RESERVE)
        return suite_ran(path, [(lab, r) for lab, _cp, r in state["ran"]],
                         replay)

    def admitted(ticket, item):
        path, label = item
        # WHAT THE GATE GAVE, not what was asked: a staged suite run whole,
        # admitted while fewer than `grant` slots were free, holds those, is
        # told so, and has its timeout calibrated to them.
        whole_staged = path in blocks and label is None
        held = wait(ticket, grant if whole_staged else 1)
        if pool is not None and ticket == len(items) - 1:
            pool["leave"]()
        try:
            if label is not None:
                return one_block(ticket, path, label)
            return child(path, held, file_timeout(path, costs, timeout, held,
                                                  staged=whole_staged))
        finally:
            # HELD THROUGH THE WAIT, so the next child cannot start inside it:
            # `CLAUDE_SERIAL_GAP_S` says why a serial run leaves a gap.
            if jobs == 1:
                time.sleep(CLAUDE_SERIAL_GAP_S)
            done(held)
    pycache = tempfile.mkdtemp(prefix="sp-run-")
    # WHERE EACH BLOCK WRITES ITS CASES and each replay reads the list of them:
    # the sweep's own directory, outside every watched one.
    box = tempfile.mkdtemp(prefix="sb-")
    # THE CHECKOUT'S OWN `.claude/`, read before the first child starts and after
    # the last one is done (`claude_verdicts` says why that is the only shape).
    watched = repo or REPO
    claude_before = claude_snapshot(watched)
    ran_all = []
    try:
        with futures.ThreadPoolExecutor(max_workers=jobs) as workers:
            # COSTLIEST FIRST, so the slowest job is never the last one
            # started, and admitted through ONE budget in that order.
            pending = [workers.submit(admitted, i, item)
                       for i, item in enumerate(items)]
            for fut in futures.as_completed(pending):
                ran = fut.result()
                if ran is not None:
                    ran_all.append(ran)
    finally:
        if pool is not None:
            pool["leave"]()
        shutil.rmtree(pycache, ignore_errors=True)
        shutil.rmtree(box, ignore_errors=True)
    claude_kept, _excused = drive_excused(
        claude_changes(claude_before, claude_snapshot(watched)),
        drive_subjects())
    by_suite, loose = claude_verdicts(
        claude_kept,
        # A child that never started (the spaced layout could not be built) ran
        # in no window and can be named for nothing.
        dict((r["path"], r["windows"] if "windows" in r
              else (r["began_ns"], r["ended_ns"])) for r in ran_all
             if r.get("windows") or "began_ns" in r))
    for ran in ran_all:
        graded = grade(ran["path"], ran["code"], ran["output"],
                       debris=ran["debris"]
                       + claude_debris(by_suite.get(ran["path"], [])))
        spans = ran.get("windows") or [(ran.get("began_ns"), ran.get("ended_ns"))]
        starts = [a for a, _b in spans if a is not None]
        ends = [b for _a, b in spans if b is not None]
        rows.append(dict(graded, seconds=ran.get("seconds"),
                         grant=ran.get("grant"), timeout=ran.get("timeout"),
                         blocks=ran.get("blocks"), windows=spans,
                         window=(min(starts) if starts else None,
                                 max(ends) if ends else None),
                         block_seconds=ran.get("block_seconds"),
                         timeout_basis=ran.get("timeout_basis")))
    unnamed = claude_row(loose)
    if unnamed is not None:
        rows.append(unnamed)
    return sorted(rows, key=lambda r: r["path"])


def _render_tail(rows, bad, total_cases, out):
    """Every failure IN FULL, the fail list, then the one-line summary.

    Shared by `render` and `render_quiet`: both grade the same rows, and this
    is the tail either form reads off them once the inventory line above it -
    loud or none - has been decided. That order is not cosmetic: `verify.sh`
    shows `tail -12` of a failed step, so the last lines have to be the ones
    that say what broke. Full output goes above the summary because a step
    that hides its output in exactly the case you need it is worse than one
    that prints everything - CI's old comment says so, and this keeps that
    promise.
    """
    for row in bad:
        out.write("\n--- %s: %s ---\n" % (row["path"], row["why"]))
        out.write(row.get("output") or "(no output)")
        if not (row.get("output") or "").endswith("\n"):
            out.write("\n")
    out.write("\n")
    if bad:
        for row in bad:
            out.write("FAIL  %s: %s\n" % (row["path"], row["why"]))
    for row in rows:
        if row.get("exempt"):
            out.write("EXEMPT %s: %s\n" % (row["path"], row["exempt"]))
    # The skip count goes on its own line above the summary, which keeps its
    # spelling for the readers that parse it; no skip, no line.
    skipping = [r for r in rows if r.get("skipped")]
    if skipping:
        out.write("skipped: %d cases in %d files, each counted as passed in the "
                  "total below\n"
                  % (sum(r["skipped"] for r in skipping), len(skipping)))
    out.write("%d/%d files ok, %d cases\n"
              % (len(rows) - len(bad), len(rows), total_cases))
    return 1 if bad else 0


def _leg_label(encoding, spaced):
    """The heading a leg prints under, so two legs' logs are told apart.

    A leg run under BOTH conditions names both: the codec's heading alone would
    file a spaced, cp1252 run under the codec leg, and a red row there would be
    read as a codec fault when the path may be what broke it. Each single
    condition keeps the heading it always had."""
    parts = []
    if encoding:
        parts.append("encoding pass (%s)" % (encoding,))
    if spaced:
        parts.append("spaced sweep")
    return ", ".join(parts) or "sweep"


def render(rows, jobs, encoding=None, stream=None, spaced=False):
    """Print the table, then every failure IN FULL, then the summary. Returns exit.

    THE LOUD FORM, UNCHANGED: one line per file whatever it did, because a
    human bisecting a red run wants the inventory of every file the sweep
    touched and not only the ones that failed.
    """
    out = stream if stream is not None else sys.stdout
    bad = [r for r in rows if not r["ok"]]
    total_cases = sum(r["cases"] for r in rows)

    label = _leg_label(encoding, spaced)
    out.write("%s: %d files, %d workers\n" % (label, len(rows), jobs))
    for row in rows:
        if row.get("exempt"):
            out.write("  exempt  %-58s not run on this leg\n" % (row["path"],))
        elif row["ok"]:
            out.write("  ok      %-58s %d cases%s\n"
                      % (row["path"], row["cases"], timing(row)))
        else:
            out.write("  FAILED  %-58s %s%s\n"
                      % (row["path"], row["why"], timing(row)))
        out.write("".join(block_lines(row)))
    return _render_tail(rows, bad, total_cases, out)


def block_lines(row):
    """`  block   <path> <label>  [12.3s]` for each block a suite run block
    by block timed, in label order - its own seconds, so a CI log records
    each block (`block_costs_from_render`) without a second run. A block a
    deadline refused ran no process and has no line."""
    figs = row.get("block_seconds") or {}
    return ["  block   %-58s %s  [%.1fs]\n" % (row["path"], label, figs[label])
            for label in sorted(figs)]


# The suffix `timing()` writes, as a pattern `costs_from_render()` reads back.
TIMING = re.compile(r"^  (?:ok|FAILED)  +(\S+) .*  \[([0-9.]+)s"
                    r"(?:, (\d+) (slots|blocks))?\]$")


def timing(row):
    """`  [12.3s]` for a row a child ran - `  [12.3s, 3 slots]` when it held
    more than one, `  [912.3s, 40 blocks]` for a suite the sweep ran block by
    block, whose seconds are then the sum over its processes, each on one
    slot - and nothing for a row with no measurement. Printed on the loud form
    so a CI log carries every file's seconds and can be recorded
    (`--costs-from-log`) without a second run."""
    if row.get("seconds") is None:
        return ""
    if row.get("blocks"):
        return "  [%.1fs, %d blocks]" % (row["seconds"], row["blocks"])
    grant = row.get("grant") or 1
    return "  [%.1fs%s]" % (row["seconds"],
                            ", %d slots" % (grant,) if grant > 1 else "")


def costs_from_render(text):
    """{path: slot-seconds} read off the loud form's lines - the seconds times
    the slots printed beside them, or the seconds alone beside a count of
    blocks - for a log saved from a run elsewhere, a CI
    cell's. A FAILED line counts too: a timeout's seconds say how long the file
    was allowed, which is a floor for its cost. A file printed more than once -
    logs of two legs or two runs, read as one text - keeps its LONGEST timing,
    since the table sets timeouts and the slower run is the one they must fit."""
    found = {}
    for line in text.splitlines():
        # A CI log prefixes every line with a timestamp; the row starts after it.
        at = line.find("  ok  ")
        if at < 0:
            at = line.find("  FAILED  ")
        if at < 0:
            continue
        match = TIMING.match(line[at:].rstrip())
        if match:
            path = match.group(1).replace("\\", "/")
            # A block-by-block suite's seconds are already slot-seconds.
            slots = int(match.group(3) or 1) if match.group(4) == "slots" else 1
            seconds = round(float(match.group(2)) * slots, 1)
            found[path] = max(seconds, found.get(path, seconds))
    return found


# The line `block_lines()` writes, as a pattern `block_costs_from_render()`
# reads back.
BLOCK_TIMING = re.compile(r"^  block   +(\S+) +(\S(?:.*?\S)?)  \[([0-9.]+)s\]$")


def block_costs_from_render(text):
    """{path: {label: seconds}} read off the loud form's block lines, from a
    CI log's timestamped, back-slashed lines too. A block printed more than
    once - the logs of two legs - keeps its LONGEST timing, for the reason
    `costs_from_render` gives; a block printed by one part and not another is
    simply that part's, since every part ran different blocks."""
    found = {}
    for line in text.splitlines():
        at = line.find("  block   ")
        if at < 0:
            continue
        match = BLOCK_TIMING.match(line[at:].rstrip())
        if match:
            path = match.group(1).replace("\\", "/")
            seconds = round(float(match.group(3)), 1)
            figs = found.setdefault(path, {})
            figs[match.group(2)] = max(seconds,
                                       figs.get(match.group(2), seconds))
    return found


def render_quiet(rows, jobs, encoding=None, stream=None, spaced=False):
    """Print every failure, the totals, and nothing per passing file.

    Measured across this release's agent transcripts, shell output is the
    largest single source of material entering an agent's context, larger
    than every file read put together - and the loud form's one line per
    file, printed whether or not it has anything to say, is most of it. This
    is a second spelling of the same run and not a second run: `render` and
    this both grade the identical rows `sweep()` returned, so nothing here
    can change which files failed - only the inventory line above the tail
    either form shares through `_render_tail`.
    """
    out = stream if stream is not None else sys.stdout
    bad = [r for r in rows if not r["ok"]]
    total_cases = sum(r["cases"] for r in rows)

    label = _leg_label(encoding, spaced)
    out.write("%s: %d files, %d workers\n" % (label, len(rows), jobs))
    return _render_tail(rows, bad, total_cases, out)


def report_coverage(findings, accounted, named=None, out=None):
    """Print the coverage verdict and return its exit code: 1 when a module has no
    suite and no named exemption, else 0.

    ONE LINE WHEN CLEAN - what it looked at, so a pass names its subject - and one per
    finding otherwise, in the `FAIL  <what>: <why>` spelling the gate runner reads a red
    file by. A run NAMED to a handful of files asks nothing of the rest of the tree, so
    a path argument skips this verdict instead of failing a one-file run over a gap
    elsewhere; the full sweep, which is what CI and `verify.sh` run, always asks.
    """
    out = out if out is not None else sys.stdout
    if named:
        return 0
    if not findings:
        out.write("coverage: %d shipped and development modules, each with a suite "
                  "in tests/ or a named exemption\n" % (accounted,))
        return 0
    for line in findings:
        out.write("FAIL  coverage: %s\n" % (line,))
    out.write("coverage: %d finding(s) over %d modules - a module needs "
              "tests/test_<name>.py or a row in `COVERAGE_EXEMPT` saying why not\n"
              % (len(findings), accounted))
    return 1


# --- entry point --------------------------------------------------------------
def _flag_value(argv, name, fallback):
    """`--name X` or `--name=X`, or the fallback. Two spellings, one reader."""
    for i, arg in enumerate(argv):
        if arg == name and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith(name + "="):
            return arg.split("=", 1)[1]
    return fallback


# The flags that take a value, so the word after one is that value and never a
# suite path. A flag missing here would have its value read as a path and be
# refused by name, which is the loud direction to fail in.
VALUE_FLAGS = ("--encoding", "--timeout", "--jobs", "--shard", "--record-costs",
               "--costs-from-log", "--platform", "--workers", "--blocks")
# `--blocks PATH=LABEL,LABEL` runs only those blocks of the named staged suite
# PATH, and its replay names the rest as not chosen (`NOT_CHOSEN`) - the cut a
# task gate runs a changed module's own suite under (`_gate_blocks`). Given
# once per suite it cuts; a suite it does not name runs whole.
BLOCKS_FLAG = "--blocks"
# What a replay list says of a block `--blocks` left out. `tests/_harness.py`
# holds the same words, since this file runs that one and may not import it to
# start; case `bl4` reads both.
NOT_CHOSEN = "not chosen by this sweep's --blocks"


def chosen_blocks(argv, named, blocks):
    """`({path: labels}, refusal)` - every `--blocks PATH=LABEL,LABEL` of
    `argv`, each suite's labels in its `STAGES` order, or `(None, why)`.

    REFUSED, NEVER NARROWED IN SILENCE: a value not of that shape, a path the
    run does not name (a cut over a suite nobody asked to run), a suite the
    sweep cannot read as staged (`blocks`, `staged_blocks`' answer), a label
    its table does not hold, a suite given twice, and the flag beside
    `--shard`, which deals blocks by cost and would overrule the choice."""
    values = [argv[i + 1] for i, arg in enumerate(argv)
              if arg == BLOCKS_FLAG and i + 1 < len(argv)]
    values += [arg.split("=", 1)[1] for arg in argv
               if arg.startswith(BLOCKS_FLAG + "=")]
    if not values:
        return {}, None
    if _flag_value(argv, "--shard", None) is not None:
        return None, ("sweep-selftests: --blocks chooses blocks and --shard "
                      "deals them by cost - pass one or the other; nothing "
                      "was run")
    out = {}
    for value in values:
        path, sep, labels = value.partition("=")
        wanted = [lab for lab in labels.split(",") if lab]
        if not sep or not path or not wanted:
            return None, ("sweep-selftests: --blocks takes PATH=LABEL[,LABEL...], "
                          "got %r; nothing was run" % (value,))
        if path not in (named or []):
            return None, ("sweep-selftests: --blocks names %s, which this run "
                          "does not name as a suite to run; nothing was run"
                          % (path,))
        if path in out:
            return None, ("sweep-selftests: --blocks names %s twice - give its "
                          "labels once; nothing was run" % (path,))
        table = (blocks or {}).get(path)
        if not table:
            return None, ("sweep-selftests: --blocks names %s, whose STAGES "
                          "table this sweep cannot read, so no block of it can "
                          "be chosen; nothing was run" % (path,))
        unknown = [lab for lab in wanted if lab not in table]
        if unknown:
            return None, ("sweep-selftests: --blocks names %s in %s, which its "
                          "STAGES table does not hold; nothing was run"
                          % (", ".join(unknown), path))
        out[path] = [lab for lab in table if lab in wanted]
    return out, None


def chosen_line(chosen, blocks):
    """The line a run cut by `--blocks` prints per suite before it starts."""
    return "".join("blocks: %s runs %d of its %d blocks, chosen by --blocks: "
                   "%s\n" % (path, len(labels), len(blocks[path]),
                              ", ".join(labels))
                   for path, labels in sorted(chosen.items()))


def named_suites(argv, swept):
    """`(paths, refusal)` - the suites `argv` names, sorted and once each, `[]`
    when it names none (the whole tree runs), or `(None, why)`.

    ONE SPELLING: a repo-relative POSIX path, as `sweep_files()` prints it and as
    a listing's `{paths}` is filled. A path the sweep does not cover is REFUSED,
    every such path named - a name dropped and the rest run would report green
    over a suite that never ran, and the whole tree run in its place would be
    the silence this replaced, where every word after the flags was ignored.
    `--shard` splits the whole tree by cost, so with a list it has no meaning.
    """
    named, skip = [], False
    for arg in argv:
        if skip:
            skip = False
        elif arg in VALUE_FLAGS:
            skip = True
        elif not arg.startswith("-"):
            named.append(arg)
    known = set(swept)
    unknown = [p for p in named if p not in known]
    if unknown:
        return None, ("sweep-selftests: %s %s not a suite this sweep covers - "
                      "name a repo-relative path under %s, as `sweep_files()` "
                      "lists it; nothing was run"
                      % (", ".join(unknown), "is" if len(unknown) == 1 else "are",
                         ", ".join(d.replace(os.sep, "/") for d in SWEEP_DIRS)))
    if named and _flag_value(argv, "--shard", None) is not None:
        return None, ("sweep-selftests: --shard splits the whole tree and a "
                      "named list is already the part to run - pass one or the "
                      "other; nothing was run")
    return sorted(set(named)), None


def marker_gate(git_dir, out, err):
    """Exit code 2 when a mutating gate sweep holds the tree, else None.

    A live (or unreadable) marker refuses, because the tree is mid-mutation and every
    red this run printed would be about the mutation; a stale one is ignored on the
    record so a killed run does not wedge every sweep after it."""
    from _suite import marker_state
    seen = marker_state(git_dir)
    if seen["state"] == "live":
        err.write("sweep-selftests: refusing to start - %s says a mutating sweep "
                  "(pid %d, since %s) is rewriting the tree; a run now reads "
                  "mid-mutation files and reports false reds. Wait for it, or stop "
                  "it.\n" % (seen["path"], seen["pid"], seen["started"]))
        return 2
    if seen["state"] == "unreadable":
        err.write("sweep-selftests: refusing to start - %s exists but cannot be "
                  "read, so whether a mutating sweep is live is unknown; remove it "
                  "if none is.\n" % (seen["path"],))
        return 2
    if seen["state"] == "stale":
        out.write("sweep-selftests: ignoring stale marker %s (pid %d is gone, "
                  "started %s)\n" % (seen["path"], seen["pid"], seen["started"]))
    return None


def _positive(text):
    """`text` as a count of at least one, or None."""
    try:
        value = int(text)
    except (TypeError, ValueError):
        return None
    return value if value >= 1 else None


def unit_timeouts(paths, jobs, costs, floor, repo=None, cap=None,
                  block_costs=None, part=None):
    """`[(path, label or None, seconds, basis)]` - the timeout every job of a
    sweep over `paths` is given before any deadline cuts it: a block's from
    `block_timeout` (basis `block`, `suite`, `largest` or `untimed`), and a
    staged suite
    run whole at the grant it asks for and any other file at one slot from
    `file_timeout` (basis `file`). `part` narrows a suite's blocks to the ones
    a shard runs, as `sweep` does. The one computation behind the budget
    line's figures and case tt5's bound."""
    found = staged_blocks(paths, repo)
    grant = stage_grant(jobs)
    out = []
    for path in sorted(paths):
        labels = found.get(path)
        if not labels:
            out.append((path, None, file_timeout(
                path, costs, floor, grant if path in found else 1,
                staged=path in found, cap=cap), "file"))
            continue
        here = (part or {}).get(path, labels)
        out.extend((path, label) + block_timeout(path, label, labels, costs,
                                                 block_costs, floor, cap)
                   for label in here)
    return out


def budget_line(paths, jobs, costs, floor, repo=None, deadline=None,
                block_costs=None, part=None):
    """The one line saying how this run shares its budget, with the basis of
    each number: which staged suites run whole holding several slots, the
    longest timeout the cost table gave any file or block over the floor, the
    deadline when one applies, how many blocks took their timeout from their
    own figure, how many from their suite's figure over its blocks, how many
    from their suite's largest recorded block and how many had no figure for
    their suite - naming those suites - and which
    staged suites run block by block and how many blocks that is."""
    found = staged_blocks(paths, repo)
    whole = sorted(p for p, labels in found.items() if not labels)
    split = sorted(p for p, labels in found.items() if labels)
    units = unit_timeouts(paths, jobs, costs, floor, repo, deadline,
                          block_costs, part)
    longest = max([u[2] for u in units] or [floor])

    def took(basis):
        hit = sorted(set(os.path.basename(u[0]) for u in units
                         if u[3] == basis))
        return (len([u for u in units if u[3] == basis]),
                ", ".join(hit) or "none")
    own, suite, untimed = took("block"), took("suite"), took("untimed")
    largest = took("largest")
    return ("budget: %d slots; %d staged suites hold up to %d each (%s); per-file "
            "timeout %ds, up to %ds for a file or block the cost table times as "
            "heavy%s; block timeouts: %d from the block's own figure, %d from "
            "its suite's figure over its blocks (%s), %d from its suite's "
            "largest recorded block (%s), %d with no figure for "
            "their suite (%s); %d staged suites run block by block, a slot a "
            "block, %d blocks (%s)\n"
            % (jobs, len(whole), stage_grant(jobs),
               ", ".join(os.path.basename(p) for p in whole) or "none",
               floor, longest,
               "" if deadline is None else
               "; every file named by %ds, the CI deadline" % (deadline,),
               own[0], suite[0], suite[1], largest[0], largest[1],
               untimed[0], untimed[1],
               len(split), len([u for u in units if u[1] is not None]),
               ", ".join(os.path.basename(p) for p in split) or "none"))


def record_from_log(log, record, platform, workers):
    """Exit code of `--costs-from-log LOG`: the per-file seconds a saved loud
    log printed, merged into the table at `--record-costs` - which, with
    `--platform`, both being named, is required: a table whose timings came off
    another machine's log must say which one."""
    if not record or not platform:
        sys.stderr.write("sweep-selftests: --costs-from-log needs --record-costs "
                         "PATH and --platform NAME (the machine the log came "
                         "from)\n")
        return 2
    try:
        with io.open(log, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except (IOError, OSError) as exc:
        sys.stderr.write("sweep-selftests: cannot read %s: %s\n" % (log, exc))
        return 2
    found, per_block = costs_from_render(text), block_costs_from_render(text)
    if not found:
        sys.stderr.write("sweep-selftests: %s carries no timed row - nothing "
                         "recorded\n" % (log,))
        return 2
    rows = [{"path": p, "seconds": v, "block_seconds": per_block.get(p)}
            for p, v in sorted(found.items())]
    swept = sweep_files()
    record_costs(record, rows, set(swept), workers, platform=platform,
                 labels=staged_blocks(swept))
    sys.stdout.write("recorded %d files' seconds and %d blocks' from %s into "
                     "%s (%s)\n"
                     % (len(rows), sum(len(f) for f in per_block.values()),
                        log, record, platform))
    return 0


def main(argv):
    if "-h" in argv or "--help" in argv:
        sys.stdout.write(__doc__.strip() + "\n")
        return 0
    from _suite import git_dir_of
    git_dir = git_dir_of(REPO)
    refused = marker_gate(git_dir, sys.stdout, sys.stderr) if git_dir else None
    if refused is not None:
        return refused
    encoding = _flag_value(argv, "--encoding", None)
    timeout = int(_flag_value(argv, "--timeout", DEFAULT_TIMEOUT))
    jobs_given = _flag_value(argv, "--jobs", None) is not None
    jobs = int(_flag_value(argv, "--jobs", default_jobs()))
    shard_text = _flag_value(argv, "--shard", None)
    shard = parse_shard(shard_text) if shard_text is not None else None
    if shard_text is not None and shard is None:
        sys.stderr.write("sweep-selftests: --shard takes I/N with 1 <= I <= N, "
                         "got %r\n" % (shard_text,))
        return 2
    record = _flag_value(argv, "--record-costs", None)
    from_log = _flag_value(argv, "--costs-from-log", None)
    if from_log is not None:
        return record_from_log(from_log, record,
                               _flag_value(argv, "--platform", None),
                               _positive(_flag_value(argv, "--workers", None)))
    # THE INVENTORY, MADE OPTIONAL. One line per file whether or not it has
    # anything to say is most of what this run puts into an agent's context;
    # `--quiet` keeps the failures and the totals and drops the rest. A human
    # bisecting a red run still has the loud form, unchanged, as the default.
    quiet = "--quiet" in argv
    spaced = "--spaced" in argv
    if spaced and os.name == "nt":
        sys.stderr.write("sweep-selftests: --spaced needs symlinks the Windows "
                         "runner does not grant; refusing rather than reporting "
                         "a leg that did not run\n")
        return 2

    refusal = retired_suite_refusal(retired_suite_files(REPO))
    if refusal:
        sys.stderr.write(refusal + "\n")
        return 2
    refusal = scratch_refusal(tempfile.gettempdir())
    if refusal:
        sys.stderr.write("sweep-selftests: refusing to start - %s\n" % (refusal,))
        return 2
    paths = sweep_files()
    findings, accounted = coverage_findings()
    if not paths:
        sys.stderr.write("sweep-selftests: found no .py under %s - refusing to "
                         "report a green sweep over nothing\n"
                         % (", ".join(SWEEP_DIRS),))
        return 2
    if not accounted:
        sys.stderr.write("sweep-selftests: the coverage classifier looked at NO "
                         "module, so a clean answer from it would assert nothing. "
                         "Ask `_output_lints.selftest_coverage()` why.\n")
        return 2
    named, refusal = named_suites(argv, paths)
    if refusal:
        sys.stderr.write(refusal + "\n")
        return 2
    refusal = subjects_refusal(argv, encoding, named)
    if refusal:
        sys.stderr.write(refusal + "\n")
        return 2
    costs, cost_problem = load_costs(COSTS_PATH)
    swept = set(paths)
    if named:
        paths = named
    if ENCODING_SUBJECTS_FLAG in argv:
        whole = len(paths)
        paths, knobs = encoding_subjects(paths, encoding)
        if not paths:
            sys.stderr.write("sweep-selftests: %s kept none of the %d swept "
                             "files - refusing to report a green pass over "
                             "nothing\n" % (ENCODING_SUBJECTS_FLAG, whole))
            return 2
        sys.stdout.write(subjects_line(len(paths), whole, knobs))
    block_costs, block_problem = load_block_costs(COSTS_PATH)
    for note in table_notes(costs, paths) + (
            [block_problem] if block_problem and not cost_problem else []):
        sys.stdout.write("note: %s\n" % (note,))
    part, away = None, ELSEWHERE
    chosen, refusal = chosen_blocks(argv, named, staged_blocks(named or []))
    if refusal:
        sys.stderr.write(refusal + "\n")
        return 2
    if chosen:
        part, away = chosen, NOT_CHOSEN
        sys.stdout.write(chosen_line(chosen, staged_blocks(sorted(chosen))))
    if shard is not None:
        index, count = shard
        whole = len(paths)
        blocks = staged_blocks(paths)
        units = shard_units(paths, costs, count, blocks, block_costs)
        paths, part = shard_plan(units[index - 1], blocks)
        # THE BASIS OF THE SPLIT, printed with it: which table, how much of
        # this part it timed rather than estimated, and every part's load.
        sys.stdout.write(shard_line(
            index, count, units, whole, costs, block_costs, blocks,
            cost_problem or os.path.relpath(COSTS_PATH, REPO)))
        if not paths:
            sys.stderr.write("sweep-selftests: shard %d/%d holds no file - "
                             "refusing to report a green part over nothing\n"
                             % (index, count))
            return 2
    locale_vars = None
    os_name = host_os()
    if encoding:
        verdict = legacy_locale_verdict(encoding=encoding, os_name=os_name)
        if verdict["problem"]:
            sys.stderr.write("sweep-selftests: %s\n" % (verdict["problem"],))
            return 2
        # Which half of the pass runs here, and why, printed with it: a pass
        # narrowed to its stdio half is never a silent narrowing.
        sys.stdout.write("%s\n" % (verdict["line"],))
        locale_vars = verdict["locale"]
    deadline = sweep_deadline()
    pool, said = join_machine(jobs_given, jobs)
    sys.stdout.write(said)
    sys.stdout.write(budget_line(paths, jobs, costs, timeout, deadline=deadline,
                                 block_costs=block_costs, part=part))
    rows = sweep(paths, jobs=jobs, encoding=encoding, timeout=timeout,
                 spaced=spaced, costs=costs, deadline=deadline,
                 locale_vars=locale_vars, os_name=os_name,
                 block_costs=block_costs, part=part, pool=pool, away=away)
    if record:
        record_costs(record, rows, swept, jobs, labels=staged_blocks(swept))
    code = (render_quiet if quiet else render)(rows, jobs, encoding=encoding,
                                               spaced=spaced)
    return max(code, report_coverage(findings, accounted, named))


# --- selftest -----------------------------------------------------------------
def _suite_root_cases(check):
    """Where the sweep looks for suites, and the directory it must never be asked to
    forget: the suites sit at the repository root, and a `.py` that shows up again
    under the retired plugin directory is refused by name."""
    swept = sweep_files()
    retired_prefix = "/".join(("plugins", "audit", "tests")) + "/"
    check("sr1 the sweep walks the suites at the repository root: `tests` is a "
          "swept directory, a real suite and the harness are in what it "
          "lists, and nothing it lists sits under the old plugin directory - "
          "a root that was renamed in SWEEP_DIRS but not on disk would list "
          "none of them: %r" % (SWEEP_DIRS,),
          "tests" in SWEEP_DIRS and retired_prefix.rstrip("/") not in
          [d.replace(os.sep, "/") for d in SWEEP_DIRS]
          and "tests/test__output.py" in swept and "tests/_harness.py" in swept
          and not [p for p in swept if p.startswith(retired_prefix)])

    # BUILT, NOT SPELLED: `tool_basename_drift` reads a `.py` basename literal under
    # `tools/` as a reference to a file that must exist, and this one exists only
    # for the width of the `try`.
    back_name = "test_back" + ".py"
    scratch = tempfile.mkdtemp(prefix="sweep-retired-")
    try:
        retired_dir = os.path.join(scratch, *retired_prefix.rstrip("/").split("/"))
        os.makedirs(os.path.join(retired_dir, "__pycache__"))
        with open(os.path.join(retired_dir, "__pycache__", "x.pyc"), "wb") as fh:
            fh.write(b"")
        quiet = retired_suite_files(scratch)
        with open(os.path.join(retired_dir, back_name), "w") as fh:
            fh.write("print('1/1 cases passed')\n")
        back = retired_suite_files(scratch)
        refusal = retired_suite_refusal(back)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    # THE ALLOW TWIN comes first in the label's logic: a directory that holds only
    # bytecode is an old checkout's leftover and must not be refused, or the rule
    # would be one a maintainer deletes the first time it fires on a stale cache.
    check("sr2 a retired suite directory that holds no `.py` is quiet, and one "
          "that holds a suite is REFUSED BY NAME - the file and the directories "
          "the suite belongs under are both in the message, and the sweep exits "
          "2 on it rather than running green over a file it never walks: "
          "%r / %r / %r" % (quiet, back, refusal),
          quiet == [] and retired_suite_refusal(quiet) is None
          and back == [retired_prefix + back_name]
          and refusal is not None and retired_prefix + back_name in refusal
          and "tests" in refusal and "never run" in refusal)

    real = retired_suite_files(REPO)
    check("sr3 THE LIVE CLAIM: this checkout holds no `.py` under the retired "
          "suite directory, so the refusal above is not already firing on the "
          "tree it protects: %r" % (real,), real == [])


def _claude_watch_cases(check):
    """The checkout's own `.claude/` as a watched directory, driven through
    `sweep()` over fixture checkouts built here.

    Every fixture suite finds its checkout from its OWN location, which is the
    mistake being modelled: a suite that resolves its project from where it sits
    instead of from its scratch. The checkout is a temp directory, so the real
    one is never written to, and it is removed in a `finally`.
    """
    contract = "sys.stdout.write('fixture: 1/1 cases passed\\n')\n"
    # The fixture's way of naming its checkout, written once. NOT `REPO`: the
    # point is a child that locates its project the way the faulty suites did.
    root = ("import os, sys, time\n"
            "ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n"
            "CL = os.path.join(ROOT, '.claude')\n"
            "def wait_for(path):\n"
            "    end = time.time() + 20\n"
            "    while not os.path.exists(path) and time.time() < end:\n"
            "        time.sleep(0.02)\n"
            "    return os.path.exists(path)\n")
    box = tempfile.mkdtemp(prefix="sweep-watch-")

    def _fresh(name):
        """A checkout of its own with `.claude/` holding two files and a suite dir."""
        repo = os.path.join(box, name)
        os.makedirs(os.path.join(repo, "tests"))
        os.makedirs(os.path.join(repo, ".claude"))
        write_file(os.path.join(repo, ".claude", "keep"), "original\n")
        write_file(os.path.join(repo, ".claude", "keep2"), "original\n")
        return repo

    def _suite(repo, name, body):
        write_file(os.path.join(repo, "tests", name),
            root + body + contract)
        return "tests/" + name

    try:
        # -- one suite alone writes a restore point, as the faulty suite did ----
        repo = _fresh("solo")
        a = _suite(repo, "quiet_a", "")
        w = _suite(repo, "writer",
                   "d = os.path.join(CL, 'audit-backups')\n"
                   "os.makedirs(d)\n"
                   "open(os.path.join(d, 'plan.bak-20260101T000000Z'), 'w')"
                   ".write('{}')\n"
                   "time.sleep(0.4)\n")
        b = _suite(repo, "quiet_b", "")
        rows = dict((r["path"], r) for r in sweep([a, w, b], jobs=1, repo=repo,
                                                  timeout=30))
        check("cw0 a suite that writes under the checkout's own .claude/ is RED "
              "and the finding NAMES it and the path it wrote - while the two "
              "suites run either side of it stay green, so the guard blames the "
              "writer and not whoever happened to run beside it: %r"
              % (dict((k, (v["ok"], v["why"])) for k, v in sorted(rows.items())),),
              len(rows) == 3 and not rows[w]["ok"]
              and "checkout .claude" in rows[w]["why"]
              and "audit-backups" in rows[w]["why"]
              and rows[a]["ok"] and rows[b]["ok"])

        # -- cw1 IS THE SECOND DIRECTION of cw0 ---------------------------------
        # cw0 passes against a guard that always fires. Suites that touch nothing,
        # over a checkout whose .claude/ holds files already, must come back green.
        repo = _fresh("clean")
        a = _suite(repo, "quiet_a", "")
        b = _suite(repo, "quiet_b", "open(os.path.join(CL, 'keep')).read()\n")
        rows = sweep([a, b], jobs=2, repo=repo, timeout=30)
        check("cw1 suites that only READ the checkout's .claude/ are green, and "
              "no extra row appears for it - the guard does not fire over a "
              "directory nobody wrote in: %r"
              % ([(r["path"], r["ok"], r["why"]) for r in rows],),
              len(rows) == 2 and all(r["ok"] for r in rows))

        # -- cw1d: the launching drive's own write, and only under a drive -----
        # The same suite writes the step log the drive appends; the sweep is
        # run once with the drive's subjects in its environment and once with
        # none, so a table excusing the name for anyone reddens the second.
        drive_runs = []
        held_words = os.environ.pop(DRIVE_WRITES_ENV, None)
        try:
            for words in ("P1 P1.1", None):
                repo = _fresh("drive-%s" % ("named" if words else "none"),)
                dw = _suite(repo, "drive_log",
                            "d = os.path.join(CL, 'state', 'steps')\n"
                            "os.makedirs(d)\n"
                            "open(os.path.join(d, 'P1.steps.jsonl'), 'w')"
                            ".write('{}')\n"
                            "time.sleep(0.4)\n")
                if words:
                    os.environ[DRIVE_WRITES_ENV] = words
                try:
                    drive_runs.append(sweep([dw], jobs=1, repo=repo, timeout=30))
                finally:
                    os.environ.pop(DRIVE_WRITES_ENV, None)
        finally:
            if held_words is not None:
                os.environ[DRIVE_WRITES_ENV] = held_words
        check("cw1d a write under the drive's step log is excused when the drive "
              "that launched the sweep names its phase, and RED, naming the "
              "path, when no drive did: %r"
              % ([[(r["path"], r["ok"], r["why"]) for r in run]
                  for run in drive_runs],),
              len(drive_runs) == 2 and len(drive_runs[0]) == 1
              and drive_runs[0][0]["ok"]
              and not all(r["ok"] for r in drive_runs[1])
              and "P1.steps.jsonl" in " ".join(r["why"] for r in drive_runs[1]))

        # -- deletions and rewrites are findings too ----------------------------
        repo = _fresh("destroy")
        d = _suite(repo, "destroyer",
                   "os.remove(os.path.join(CL, 'keep'))\n"
                   "open(os.path.join(CL, 'keep2'), 'w').write('clobbered, longer\\n')\n"
                   "time.sleep(0.4)\n")
        rows = sweep([d], jobs=1, repo=repo, timeout=30)
        by_path = dict((r["path"], r) for r in rows)
        gone = by_path.get(CLAUDE_ROW)
        check("cw2 a suite that DELETES a file the checkout's .claude/ held and "
              "one that REWRITES another are both reported, in the two words the "
              "scratch directories use for them - but only the rewrite is pinned "
              "on the suite, because a removal leaves nothing that carries a time "
              "of its own (the directory above it keeps a stamp that any later "
              "change moves), so the deletion is a red row of its own that says "
              "so and names no suite: %r"
              % (dict((k, (v["ok"], v["why"])) for k, v in sorted(by_path.items())),),
              len(rows) == 2 and not by_path[d]["ok"]
              and "REWROTE keep2" in by_path[d]["why"]
              and "DELETED keep, " not in by_path[d]["why"]
              and by_path[d]["why"].count("checkout .claude: ") == 1
              and gone is not None and not gone["ok"]
              and "DELETED keep, " in gone["why"]
              and "no time of its own" in gone["why"]
              and d not in gone["why"])

        # -- two suites running together: the write is NOT pinned on either -----
        repo = _fresh("parallel")
        sig = os.path.join(box, "parallel-signals")
        os.makedirs(sig)
        p = _suite(repo, "writes_while_other_runs",
                   "open(%r, 'w').close()\n" % (os.path.join(sig, "p-up"),)
                   + "wait_for(%r)\n" % (os.path.join(sig, "q-up"),)
                   + "os.makedirs(os.path.join(CL, 'audit-backups'))\n"
                   "open(os.path.join(CL, 'audit-backups', 'z.bak'), 'w').write('x')\n"
                   "open(%r, 'w').close()\n" % (os.path.join(sig, "p-done"),))
        q = _suite(repo, "innocent_bystander",
                   "open(%r, 'w').close()\n" % (os.path.join(sig, "q-up"),)
                   + "wait_for(%r)\n" % (os.path.join(sig, "p-done"),))
        rows = dict((r["path"], r) for r in sweep([p, q], jobs=2, repo=repo,
                                                  timeout=30))
        extra = [r for r in rows.values() if r["path"] not in (p, q)]
        check("cw3 when two suites ran at the same moment a write cannot be "
              "pinned on either: BOTH suite rows stay green, and one extra row "
              "reports the write unattributed, naming the path and every suite "
              "that could have made it - never one picked at random: %r"
              % (dict((k, (v["ok"], v["why"])) for k, v in sorted(rows.items())),),
              len(rows) == 3 and rows[p]["ok"] and rows[q]["ok"]
              and len(extra) == 1 and not extra[0]["ok"]
              and "z.bak" in extra[0]["why"] and p in extra[0]["why"]
              and q in extra[0]["why"] and "unattributed" in extra[0]["why"])

        # -- what the live session writes there is not a suite's ----------------
        repo = _fresh("runtime")
        # `state/` is there before the sweep starts, as it is in any checkout a
        # session has already worked in: the directory itself is watched.
        os.makedirs(os.path.join(repo, ".claude", "state"))
        r_ = _suite(repo, "writes_runtime_state",
                    "os.makedirs(os.path.join(CL, 'logs'))\n"
                    "open(os.path.join(CL, 'logs', 'h.log'), 'w').write('x')\n"
                    # A NAME SPELLED OUT here, as `ls .claude/state` prints one,
                    # and not read off the table: a case that asks the table
                    # which names it skips passes whatever the table says.
                    "open(os.path.join(CL, 'state', "
                    "'call-start-0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d.json'), "
                    "'w').write('{}')\n"
                    "time.sleep(0.4)\n")
        rows = sweep([r_], jobs=1, repo=repo, timeout=30)
        check("cw4 what the live session itself writes while a sweep runs - a "
              "hook's slot in state/ under a name the hooks give it, and the "
              "hook log directory - is left out of the watched set, so a sweep "
              "typed from inside a session is not reddened by it: %r"
              % ([(r["path"], r["why"]) for r in rows],),
              len(rows) == 1 and rows[0]["ok"])

        # -- cw9: state/ IS WATCHED, which is what cw4 used to hide ---------------
        # The whole directory was once left out, so a suite that wrote a file of
        # its own there was invisible. A name no hook gives a slot is a suite's.
        repo = _fresh("state-write")
        s_ = _suite(repo, "writes_state_file",
                    "os.makedirs(os.path.join(CL, 'state'))\n"
                    "open(os.path.join(CL, 'state', 'suite-made.json'), 'w')"
                    ".write('{}')\n"
                    "time.sleep(0.4)\n")
        rows = sweep([s_], jobs=1, repo=repo, timeout=30)
        check("cw9 a suite that writes a file of its own under the checkout's "
              ".claude/state/ is RED and the finding names the path - the "
              "directory is no longer left out wholesale, only the names the "
              "live session's hooks and the drive give their own slots: %r"
              % ([(r["path"], r["ok"], r["why"]) for r in rows],),
              len(rows) == 1 and not rows[0]["ok"]
              and "state/suite-made.json" in rows[0]["why"]
              and "checkout .claude" in rows[0]["why"])

        # -- cw11: THE FINDING IS NOT HIDDEN BY A NON-ZERO EXIT ------------------
        repo = _fresh("fails-and-writes")
        write_file(os.path.join(repo, "tests", "fails_and_writes"),
                   root + "open(os.path.join(CL, 'stray.txt'), 'w').write('x')\n"
                   "time.sleep(0.4)\nsys.exit(3)\n")
        rows = sweep(["tests/fails_and_writes"], jobs=1, repo=repo, timeout=30)
        check("cw11 a suite that exits non-zero AND wrote into the checkout's "
              ".claude/ is red for both, in one line: the exit code is named and "
              "so is the path - a developer fixing the exit code first used to "
              "learn of the write on the next run only: %r"
              % ([(r["path"], r["ok"], r["why"]) for r in rows],),
              len(rows) == 1 and not rows[0]["ok"]
              and "exited 3" in rows[0]["why"]
              and "stray.txt" in rows[0]["why"])

        # -- cw12: back-to-back suites at --jobs 1 are told apart by the clock ----
        repo = _fresh("serial")
        trio = [_suite(repo, "serial_%s" % n, "") for n in ("a", "b", "c")]
        rows = sweep(trio, jobs=1, repo=repo, timeout=30)
        spans = sorted(r["window"] for r in rows if "window" in r)
        gaps = [later[0] - earlier[1] for earlier, later in zip(spans, spans[1:])]
        check("cw12 at --jobs 1 the windows suites ran in are separated by more "
              "than the slack a stamp's lag is allowed: the slack widens a "
              "window's START, so adjacent windows that touch would make a write "
              "at the end of one a candidate for the next, and the re-run the "
              "unattributed row advises would not name the writer: gaps %r ns "
              "against slack %d ns" % (gaps, CLAUDE_START_SLACK_NS),
              len(spans) == 3 and len(gaps) == 2
              and all(g > CLAUDE_START_SLACK_NS for g in gaps))
    finally:
        remove_tree(box)

    # -- the snapshot reads the watched part and nothing else ------------------
    snap_box = tempfile.mkdtemp(prefix="sweep-snap-")
    try:
        none_at_all = claude_snapshot(snap_box)
        # THE LIVE SESSION'S NAMES ARE SPELLED OUT, as `ls .claude/state` prints
        # them: asking the table which names it skips would pass whatever it said.
        sid = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
        live = ["state/call-start-%s.json" % sid,
                "state/call-start-%s-a1b2c3d4e5f60718.json" % sid,
                "state/journal-preimage-%s-a1b2c3d4e5f60718.0123456789ab.json" % sid,
                "state/plan-gate-%s.a1b2c3d4e5f60718.json" % sid,
                "state/bash-writes-%s.json" % sid,
                "state/tdd-reminder-%s.json" % sid,
                "state/running-plugin-%s.json" % sid,
                "state/briefs/P1.1-abc/b.md",
                "state/drive/P1.explain", "state/bash-writes-plugin-%s.json" % sid,
                "state/bash-writes-plugin-cli.json",
                "state/bash-writes-plugin-panel.json"]
        theirs = ["state/s.json", "state/writer-token.json", "state/release-run.json",
                  "state/attempts/P1.1-abc.json",
                  "state/call-start-notauuid.json", "state/briefs-extra/x",
                  "state/bash-writes-plugin-suite.json"]
        for rel in live + theirs + [
                "logs/l.log", "usage/u.jsonl", "worktrees/w/x",
                "hooks/__pycache__/cached", "skills/mine/state/kept",
                "audit-backups/p.bak", "hooks/h", ".gitignore"]:
            target = os.path.join(snap_box, ".claude", *rel.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            write_file(target, "x")
        for rel in ("settings.local.json", "audit-panel.json", "settings.json"):
            write_file(os.path.join(snap_box, ".claude", rel), "{}")
        snap = claude_snapshot(snap_box)
        check("cw5 the snapshot of a checkout with no .claude/ is EMPTY, and of "
              "one with a live session's directories in it holds exactly the "
              "rest - what that session leaves out (logs, usage, worktrees and "
              "settings.local.json, the hook and drive slots in state/ under the "
              "names they give them), the panel pidfile and bytecode wherever it "
              "sits are absent, while a directory merely NAMED like one of them "
              "below the top, the restore-point directory this guard was written "
              "for and every OTHER file in state/ - a name no hook gives a slot, "
              "a near-miss of one - are present: %r" % (sorted(snap),),
              none_at_all == {}
              and sorted(k for k, v in snap.items() if v[0] == "file")
              == sorted([".gitignore", "audit-backups/p.bak", "hooks/h",
                         "settings.json", "skills/mine/state/kept",
                         "state/attempts/P1.1-abc.json",
                         "state/call-start-notauuid.json",
                         "state/bash-writes-plugin-suite.json",
                         "state/release-run.json", "state/s.json",
                         "state/writer-token.json", "state/briefs-extra/x"])
              and not [k for k in snap if k.split("/")[0] in
                       ("logs", "usage", "worktrees")
                       or "__pycache__" in k or k.endswith("local.json")
                       or k.endswith("panel.json")]
              and not [k for k in snap if k in live
                       or k.split("/")[:2] == ["state", "drive"]])

        # -- cw10: the table's own rows, driven one by one -------------------------
        # Each row carries an example name; it must be skipped, and so must it not
        # be once a character is put in at its head or on its tail - a row whose
        # anchor or ending was loosened would otherwise stay green. A directory
        # row takes everything below the directory, so its tail is the
        # directory's own name: `state/briefs-extra/x` is a suite's, not the
        # drive's. A loosening in the middle with both ends kept is not reached.
        def tail_wrong(row):
            if row[0].endswith("(?:/|$)"):
                head, name, rest = row[1].split("/", 2)
                return "%s/%sx/%s" % (head, name, rest)
            return row[1] + "x"
        examples = [row[1] for row in CLAUDE_LIVE_WRITES]
        misses = [x for x in examples if not claude_live_written(x)]
        swallowed = [x for x in examples
                     if claude_live_written(x.replace("state/", "state/x", 1))]
        tails = [tail_wrong(row) for row in CLAUDE_LIVE_WRITES]
        tail_swallowed = [x for x in tails if claude_live_written(x)]
        check("cw10 every row of the live-session table skips the example it "
              "carries and does NOT skip the same name with a character put in "
              "after `state/` or on its end (a directory row's on the "
              "directory's name) - so no row is dead and none loosened at its "
              "head or its tail swallows a suite's own file: missed %r, "
              "swallowed %r, swallowed at the tail %r"
              % (misses, swallowed, tail_swallowed),
              len(examples) > 0 and misses == [] and swallowed == []
              and len(tails) == len(examples) and tail_swallowed == [])

        # -- cw10c: a session stream is one name shape, not the whole directory ----
        stream = "state/sessions/P1.1.writer.20260101T000000Z.42.jsonl"
        strangers = ["state/sessions/notes.txt", "state/sessions/P1.1.writer.jsonl",
                     "state/sessions/P1.1.writer.20260101T000000Z.42.jsonl.bak",
                     "state/sessions/sub/" + stream.rsplit("/", 1)[1],
                     "state/sessions/planted.jsonl"]
        let_through = [x for x in strangers if claude_live_written(x)]
        check("cw10c a file under state/sessions is skipped only when it has the "
              "stream name shape `<task>.<role>.<stamp>.<pid>.jsonl`; any other "
              "name there is a suite's and stays a finding: stream skipped %r, "
              "let through %r" % (claude_live_written(stream), let_through),
              claude_live_written(stream) is True and let_through == [])
        # The stream's stderr twin shares its stem and takes the one other suffix.
        twin = stream[:-len(".jsonl")] + ".stderr"
        twin_strangers = [
            "state/sessions/notes.stderr",
            "state/sessions/P1.1.writer.stderr",
            "state/sessions/P1.1.writer.20260101T000000Z.stderr",
            "state/sessions/P1.1.writer.20260101T000000Z.42.stderr.bak",
            "state/sessions/P1.1.writer.20260101T000000Z.42.err",
            "state/sessions/sub/" + twin.rsplit("/", 1)[1],
            "state/sessions/other/" + twin.rsplit("/", 1)[1]]
        twin_let_through = [x for x in twin_strangers if claude_live_written(x)]
        check("cw10d a `.stderr` beside a session stream is skipped when its stem "
              "is a stream's `<task>.<role>.<stamp>.<pid>`, and a `.stderr` with no "
              "such stem, a longer suffix or another directory stays a finding: "
              "twin skipped %r, let through %r"
              % (claude_live_written(twin), twin_let_through),
              claude_live_written(twin) is True and twin_let_through == [])

        # -- cw10e: the drive's writes are excused for its own gate alone -------
        mine = ("P1", "2026-01-01T00_00_00Z-0a1b2c3d")
        examples = [row[1] for row in CLAUDE_DRIVE_WRITES]
        excused = [x for x in examples if drive_written(x, mine)]
        unlaunched = [x for x in examples if drive_written(x, ())]
        fixture = [x for x in examples if drive_written(x, ("P9", "P1.2"))]
        skipped_whole = [x for x in examples if claude_live_written(x)]
        kept, let = drive_excused(
            [{"path": examples[1], "text": "ADDED", "at": 1},
             {"path": examples[1], "text": "DELETED", "at": None,
              "removed": True},
             {"path": "state/sessions/drive/P9.phase.answer.json",
              "text": "REWROTE", "at": 2}], mine)
        check("cw10e every row of the drive's table excuses its example under "
              "the subjects the drive names for its gate - and none under no "
              "subjects (a sweep no drive launched), none under another "
              "phase's or task's subjects (a suite's fixture reaching the real "
              "checkout), none left out of the snapshot by name, and a REMOVAL "
              "under the drive's own subjects, or a rewrite under another's, "
              "is still a change: excused %r, unlaunched %r, fixture %r, "
              "skipped whole %r, kept %r"
              % (excused, unlaunched, fixture, skipped_whole,
                 [c["text"] for c in kept]),
              len(examples) > 0 and excused == examples and unlaunched == []
              and fixture == [] and skipped_whole == []
              and [c["text"] for c in kept] == ["DELETED", "REWROTE"]
              and [c["text"] for c in let] == ["ADDED"])

        # -- cw10b: the rows against the writers' own spellings -------------------
        # Each name is FORMATTED from the constant its writer formats, read off
        # the writer's source, never typed here: a writer that renames its slot
        # reddens this case before a live sweep goes red on a session's file. A
        # row no constant derives is listed by its example, and the list is
        # pinned by row prefix to the writers that format the name inline (the
        # journal pre-image, the TDD reminder), so a row added
        # with no constant behind it is reported rather than taken on trust.
        def constant(rel, name):
            with io.open(os.path.join(REPO, *rel.split("/")),
                         encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in tree.body:
                if (isinstance(node, ast.Assign) and len(node.targets) == 1
                        and isinstance(node.targets[0], ast.Name)
                        and node.targets[0].id == name
                        and isinstance(node.value, ast.Constant)):
                    return node.value.value
            return None
        hooks_cfg = "plugins/audit/hooks/_config.py"
        jio = "plugins/audit/scripts/governance/_journal_io.py"
        sidecar = constant(jio, "PLUGIN_WRITE_SIDECAR")
        wanted = [(hooks_cfg, "CALL_START_FILE"), (hooks_cfg, "TRIVIAL_SLOT"),
                  (hooks_cfg, "BASH_WRITES_STATE_FILE"),
                  (hooks_cfg, "RUNNING_STAMP"),
                  ("plugins/audit/hooks/guard-bash-writes.py", "PLUGIN_SIDECAR")]
        keys = [(jio, "CLI_JOURNAL_WRITER"),
                ("plugins/audit/scripts/panel/_panel_write.py",
                 "PANEL_JOURNAL_WRITER")]
        dirs = [("plugins/audit/scripts/manifest/_filed_returns.py",
                 "BRIEFS_DIRNAME"),
                ("plugins/audit/scripts/manifest/_filed_returns.py",
                 "DRIVE_DIRNAME")]
        fixed = [(hooks_cfg, "STANDING_SIGHTINGS_FILE"),
                 (hooks_cfg, "STANDING_SIGHTINGS_LOCK")]
        drive = "plugins/audit/scripts/governance/drive-phase.py"
        # Directories the drive joins under `sessions/`, and the one it joins
        # under the state directory itself.
        session_dirs = [(drive, "HANDOUTS_DIRNAME"), (drive, "SCRATCH_DIRNAME")]
        state_dirs = [(drive, "RECEIPTS_DIR")]
        clock = "plugins/audit/scripts/governance/_step_clock.py"
        step_log = [(clock, "LOG_DIR"), (clock, "LOG_SUFFIX")]
        agents = ("plugins/audit/scripts/governance/run-agent-session.py",
                  "AGENTS_SUFFIX")
        unread = [(rel, name) for rel, name in
                  wanted + keys + dirs + fixed + session_dirs + state_dirs
                  + step_log + [agents]
                  if not isinstance(constant(rel, name), str)]
        derived = []
        if sidecar is not None and not unread:
            derived = (["state/" + constant(rel, name) % (sid,)
                        for rel, name in wanted]
                       + ["state/" + sidecar % (sid,)]
                       + ["state/" + sidecar % (constant(rel, name),)
                          for rel, name in keys]
                       + ["state/%s/x.json" % (constant(rel, name),)
                          for rel, name in dirs]
                       + ["state/" + constant(rel, name)
                          for rel, name in fixed]
                       + ["state/sessions/%s/x.json" % (constant(rel, name),)
                          for rel, name in session_dirs]
                       + ["state/%s/x.started" % (constant(rel, name),)
                          for rel, name in state_dirs]
                       + ["state/%s/P1%s" % tuple(constant(rel, name)
                                                  for rel, name in step_log)])
        # The session stream's name is formatted inline by `_stream_path`, so
        # the function itself is asked for one rather than a constant read.
        try:
            ras = _loader.load_script("run-agent-session.py",
                                      modname="run_agent_session_for_cw10b")
            box = os.path.abspath(snap_box)
            derived.append("state/" + os.path.relpath(
                ras._stream_path(box, "P1.1", "writer"), box).replace("\\", "/"))
            stem = derived[-1][:-len(".jsonl")]
            derived.append(stem + ".stderr")
            if not unread:
                derived.append(stem + constant(*agents))
        except Exception as exc:  # noqa: BLE001 - an unread writer is a red, named
            unread.append(("run-agent-session.py", "_stream_path: %s" % (exc,)))
        # The drive's names are formatted with subjects `x` and `P1`, the
        # ones a drive launching this gate would name for them.
        not_skipped = [x for x in derived if not claude_live_written(x)
                       and not drive_written(x, ("x", "P1"))]
        underived = [row[1] for row, rx in zip(CLAUDE_LIVE_WRITES, _LIVE_WRITES_RE)
                     if not any(rx.match(x) for x in derived)]
        drive_underived = [row[1] for row, rx in zip(CLAUDE_DRIVE_WRITES,
                                                     _DRIVE_WRITES_RE)
                           if not any(rx.match(x) for x in derived)]
        check("cw10b every slot name a writer's own constant spells, formatted the "
              "way the writer formats it, is skipped by the live-session table "
              "or excused by the drive's table under the drive's subjects, "
              "every drive row is reached by one, and the rows no constant "
              "derives are exactly the journal pre-image and the TDD reminder, "
              "whose writers format the name inline: unread %r, not skipped "
              "%r, underived %r, drive rows underived %r"
              % (unread, not_skipped, underived, drive_underived),
              sidecar is not None and unread == [] and len(derived) > 0
              and not_skipped == [] and drive_underived == []
              and sorted(underived)
              == sorted(row[1] for row in CLAUDE_LIVE_WRITES
                        if row[0].startswith(("^state/journal-preimage-",
                                              "^state/tdd-reminder-"))))
    finally:
        remove_tree(snap_box)

    # -- the difference between two snapshots ----------------------------------
    before = {".": ("dir", 0, 50), "keep": ("file", 5, 10), "same": ("file", 5, 10),
              "touched": ("file", 5, 10), "sub": ("dir", 0, 10),
              "sub/gone": ("file", 5, 10), "doomed": ("dir", 0, 10),
              "doomed/inner": ("file", 5, 10), "swap": ("dir", 0, 10)}
    after = {".": ("dir", 0, 99), "same": ("file", 5, 10),
             "touched": ("file", 5, 77), "sub": ("dir", 0, 66),
             "new": ("file", 3, 88), "newdir": ("dir", 0, 89),
             "swap": ("file", 0, 90),
             "full": ("dir", 0, 91), "full/inner": ("dir", 0, 92),
             "full/inner/leaf": ("file", 1, 93)}
    got = dict((c["path"], c) for c in claude_changes(before, after))
    check("cw6 the difference names every kind of change once and times only what "
          "carries a time of its own - a file added, an EMPTY directory added "
          "(its stamp is its creation), a file rewritten with the SAME size (only "
          "its stamp moved), a directory replaced by a file; a directory added "
          "WITH something in it is not listed at all, since what is in it is and "
          "carries the time (its own stamp moves with every entry put in later); "
          "and two deletions, a file under a directory that survived and a whole "
          "subtree, which are listed UNTIMED with the reason - a removal leaves "
          "nothing to carry a time, and the stamp of the directory it left is "
          "just the latest change there; a directory whose own stamp merely "
          "moved, a file untouched and the root itself are NOT changes: %r"
          % (sorted((p, c["text"].split(" ")[0], c["at"]) for p, c in got.items()),),
          sorted(got) == ["doomed", "doomed/inner", "full/inner/leaf", "keep",
                          "new", "newdir", "sub/gone", "swap", "touched"]
          and got["new"]["text"] == "ADDED new" and got["new"]["at"] == 88
          and got["newdir"]["text"] == "ADDED newdir/" and got["newdir"]["at"] == 89
          and got["full/inner/leaf"]["at"] == 93
          and got["touched"]["text"].startswith("REWROTE touched") and got["touched"]["at"] == 77
          and got["swap"]["text"].startswith("REWROTE swap") and got["swap"]["at"] == 90
          and got["keep"]["text"].startswith("DELETED keep, ")
          and all(got[k]["at"] is None and "no time of its own" in got[k]["untimed"]
                  for k in ("keep", "sub/gone", "doomed", "doomed/inner")))

    # -- who made it: one window, several windows, none -------------------------
    sec = 10 ** 9
    windows = {"a": (1 * sec, 2 * sec), "b": (3 * sec, 4 * sec),
               "c": (int(1.5 * sec), int(2.5 * sec))}

    def _at(path, moment):
        return {"path": path, "text": "ADDED " + path, "at": moment}
    by_suite, loose = claude_verdicts(
        [_at("one", int(1.2 * sec)), _at("two", int(1.7 * sec)),
         _at("none", 9 * sec), _at("unstamped", None),
         _at("edge", 3 * sec - 1000 * 1000), _at("early", 3 * sec - 100 * 1000 * 1000)],
        windows)
    check("cw7 a change is given to a suite only when EXACTLY ONE window holds its "
          "moment: one inside a single window is that suite's (and the start of "
          "a window is widened by a stamp's lag, a millisecond before it counts "
          "but a tenth of a second does not); one inside two windows is reported "
          "unattributed naming BOTH, one inside none says so, and one with no "
          "stamp is not guessed at - the suite rows get nothing they did not "
          "earn: %r / %r" % (by_suite, loose),
          sorted(by_suite) == ["a", "b"] and by_suite["a"] == ["ADDED one"]
          and by_suite["b"] == ["ADDED edge"] and len(loose) == 4
          and "ADDED two - unattributed" in loose[0] and "a, c" in loose[0]
          and "ADDED none" in loose[1] and "no suite's run holds" in loose[1]
          and "ADDED unstamped" in loose[2] and "no suite's run holds" in loose[2]
          and "ADDED early" in loose[3] and "no suite's run holds" in loose[3])
    row = claude_row(loose)
    check("cw8 an unnamed change becomes ONE red row carrying every line and the "
          "re-run that names the writer, and no change at all becomes no row: %r"
          % (row,),
          claude_row([]) is None and row is not None and not row["ok"]
          and row["path"] == CLAUDE_ROW and "--jobs 1" in row["why"]
          and all(line in row["why"] for line in loose))

    # -- cw13: a change with no time of its own names no suite ------------------
    # The second direction of cw7: windows exist and one of them would hold any
    # moment a guess picked, so only the refusal keeps the suite rows clean.
    by_suite, loose = claude_verdicts(
        [{"path": "gone", "text": "DELETED gone, which was there before it ran",
          "at": None, "untimed": "a removal has no time of its own"}],
        {"a": (1 * sec, 2 * sec)})
    check("cw13 a removal is reported unattributed WITH its own reason and no "
          "suite is blamed, though a window is open that a guessed time would "
          "have fallen in: %r / %r" % (by_suite, loose),
          by_suite == {} and len(loose) == 1
          and "DELETED gone" in loose[0] and "no time of its own" in loose[0]
          and "no suite's run holds" not in loose[0])

    # -- cw14: a non-zero exit does not hide what the suite also wrote -----------
    g_both = grade("tests/x", 3, "Traceback\n",
                   debris=["checkout .claude: ADDED stray.txt"])
    g_code = grade("tests/x", 3, "Traceback\n")
    g_leak = grade("tests/x", 0, "1/1 cases passed\n",
                   debris=["checkout .claude: ADDED stray.txt"])
    g_late = grade("tests/x", None, "did not finish within 9s",
                   debris=["working directory: left behind: fixture"])
    check("cw14 a run that exited non-zero AND left a finding is red for both, "
          "code first and the finding after it, once each; the exit code alone "
          "and the finding alone read as they always did, and a run that never "
          "finished is not accused of the fixtures its kill left behind: "
          "%r / %r / %r / %r" % (g_both, g_code, g_leak, g_late),
          not g_both["ok"] and g_both["why"].startswith("exited 3")
          and g_both["why"].count("ADDED stray.txt") == 1
          and g_code["why"] == "exited 3"
          and g_leak["why"].startswith("wrote outside the fixtures")
          and g_late["why"] == "did not finish within 9s")

    # The kill exemption belongs to the two channels a kill litters (the cwd and
    # the home it was handed); no kill writes into the checkout's `.claude/`, so a
    # suite that wrote there and THEN hung is still named, and only that finding.
    g_hung = grade("tests/x", None, "did not finish within 9s",
                   debris=["checkout .claude: ADDED stray.txt"])
    g_hung_mixed = grade("tests/x", None, "did not finish within 9s",
                         debris=["working directory: left behind: fixture",
                                 "checkout .claude: ADDED stray.txt",
                                 "home directory: left behind: dot-probe"])
    check("cw14b a run that never finished but wrote into the checkout's .claude/ "
          "is red and NAMES the write, once, beside why it never finished; with "
          "the kill's own cwd and home leftovers alongside, only the .claude/ "
          "write is named: %r / %r" % (g_hung, g_hung_mixed),
          not g_hung["ok"] and g_hung["why"].count("ADDED stray.txt") == 1
          and "did not finish within 9s" in g_hung["why"]
          and not g_hung_mixed["ok"]
          and g_hung_mixed["why"].count("ADDED stray.txt") == 1
          and "left behind" not in g_hung_mixed["why"]
          and "dot-probe" not in g_hung_mixed["why"])

    # -- cw15: the sweep will not start where its scratch is inside a checkout ---
    ref_box = tempfile.mkdtemp(prefix="sweep-ref-")
    try:
        os.makedirs(os.path.join(ref_box, "co", ".git"))
        os.makedirs(os.path.join(ref_box, "co", "tmp"))
        os.makedirs(os.path.join(ref_box, "plain", "tmp"))
        inside = scratch_refusal(os.path.join(ref_box, "co", "tmp"))
        outside = scratch_refusal(os.path.join(ref_box, "plain", "tmp"))
    finally:
        remove_tree(ref_box)
    live_tmp = scratch_refusal(tempfile.gettempdir())
    check("cw15 a temp directory with a .git above it is REFUSED, naming both the "
          "directory and the checkout, because every scratch directory a child "
          "is handed is made there and a suite that finds its project by walking "
          "up for .git would find that checkout; one with none above it is "
          "not; and this machine's own temp directory passes, so the refusal "
          "is not already firing on every run: %r / %r / %r"
          % (inside, outside, live_tmp),
          inside is not None and "co" in inside and "tmp" in inside
          and ".git" in inside and outside is None and live_tmp is None)

    # The refusal is only worth anything if `main` ASKS it. `scratch_refusal` is
    # pinned above on its own; this drives `main` with the temp directory swapped
    # (what `tempfile.gettempdir()` answers), so a `main` that stopped calling it
    # turns red here. The clean directory is shown to get PAST the refusal by a
    # cheaper refusal further down (an unknown suite name), not by running a sweep.
    ref_main_box = tempfile.mkdtemp(prefix="sweep-refmain-")
    ref_main_was = tempfile.tempdir
    ref_main_err = sys.stderr
    ref_main = {}
    try:
        os.makedirs(os.path.join(ref_main_box, "co", ".git"))
        os.makedirs(os.path.join(ref_main_box, "co", "tmp"))
        os.makedirs(os.path.join(ref_main_box, "plain", "tmp"))
        for ref_name in ("co", "plain"):
            tempfile.tempdir = os.path.join(ref_main_box, ref_name, "tmp")
            sys.stderr = io.StringIO()
            ref_main[ref_name] = (main(["no-such-suite-for-the-refusal-case"]),
                                  sys.stderr.getvalue())
    finally:
        sys.stderr = ref_main_err
        tempfile.tempdir = ref_main_was
        remove_tree(ref_main_box)
    check("cw15b main() exits 2 with 'refusing to start - the temp directory' when "
          "its temp directory has a .git above it, and a temp directory with none "
          "does not take that exit - it reaches the next refusal (an unknown suite "
          "name) instead: %r" % (ref_main,),
          ref_main["co"][0] == 2
          and "refusing to start - the temp directory" in ref_main["co"][1]
          and "is not a suite this sweep covers" not in ref_main["co"][1]
          and "refusing to start - the temp directory" not in ref_main["plain"][1]
          and "is not a suite this sweep covers" in ref_main["plain"][1])

    # -- cw16: the three documents that describe the watched set say it ----------
    docs_text = {}
    for rel in ("CONTRIBUTING.md", os.path.join("tests", "_harness.py")):
        with io.open(os.path.join(REPO, rel), encoding="utf-8") as fh:
            docs_text[rel] = " ".join(fh.read().lower().split())
    said = dict((rel, "third watched" in text and "checkout's own `.claude/`" in text
                 and "refuses to start" in text)
                for rel, text in docs_text.items())
    check("cw16 CONTRIBUTING.md and the docstring of tests/_harness.py "
          "fixture_root both describe the checkout's own .claude/ as a third "
          "watched directory and say the sweep refuses to start when its temp "
          "directory is inside a checkout - they listed two watched directories "
          "for as long as that was true: %r" % (said,),
          all(said.values()) and len(said) == 2)


def _child_text_cases(check):
    """What a row's output reads like whatever line end the child wrote: the bytes
    a child writes are decoded and then read as plain `\\n`-ended text, so a count
    or an `endswith` over a row's output means the same on every platform."""
    said = ["stage pool: 5 blocks run by the sweep, replayed here",
            "PASS x1 a case",
            "ALL PASS: 1/1 cases " + "passed"]
    # The child writes BYTES, not text: a text-mode stdout translates `\n` on
    # windows only, and the case has to go red on a posix runner as well.
    bodies = {}
    for name, end in (("lf", "\n"), ("crlf", "\r\n")):
        raw = (end.join(said) + end).encode("utf-8")
        bodies[name] = "import sys\nsys.stdout.buffer.write(%r)\n" % (raw,)
    box = tempfile.mkdtemp(prefix="sweep-lineend-")
    try:
        for name, body in bodies.items():
            with io.open(os.path.join(box, name), "w", encoding="utf-8") as fh:
                fh.write(body)
        rows = dict((name, run_one(name, repo=box, timeout=30))
                    for name in bodies)
    finally:
        remove_tree(box)
    crlf, lf = rows["crlf"]["output"], rows["lf"]["output"]
    pool_line = said[0] + "\n"
    check("ce1 a child that writes CRLF line ends as raw bytes yields the same "
          "row output as one that writes LF: no carriage return survives, and a "
          "count of a newline-terminated line finds it once in each (crlf %r, "
          "lf %r)" % (crlf, lf),
          crlf == lf and "\r" not in crlf
          and crlf.count(pool_line) == 1 and lf.count(pool_line) == 1)
    got = child_text(b"a\r\nb\rc\nd\xff\r\n")
    check("ce2 every place the sweep turns a child's bytes into text reads them "
          "through one function: CRLF and a lone CR both read as LF, a byte "
          "that is not UTF-8 is replaced rather than raised over, and bytes "
          "already LF are untouched (%r)" % (got,),
          got == "a\nb\nc\nd�\n" and child_text(b"a\nb\n") == "a\nb\n"
          and child_text(b"") == "")


_BK_SUITE = ("import os, sys\n"
             "sys.path.insert(0, %r)\n"
             "import _harness\n\n\n"
             "def _seen(check, tag):\n"
             "    check('%%s1 timeout=%%s' %% (tag, os.environ.get(%r)), True)\n"
             "%s\n\n"
             "STAGES = (%s)\n"
             "if __name__ == '__main__':\n"
             "    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, "
             "globals(), 'sweep-bk-'))\n")


def _bk_suite(labels):
    """A staged suite of one block per label, each block printing one case that
    carries the timeout the sweep handed it."""
    blocks = "".join("\n\ndef _%s_cases(check):\n    _seen(check, %r)\n"
                     % (lab.replace("-", "_"), "b" + lab.split("-")[0])
                     for lab in labels)
    rows = "".join("(%r, '_%s_cases'), " % (lab, lab.replace("-", "_"))
                   for lab in labels)
    return _BK_SUITE % (os.path.join(REPO, "tests"), FILE_TIMEOUT_VAR, blocks,
                        rows)


def _block_cost_cases(check):
    """A staged suite's blocks are costed, timed and sharded one by one: a
    block's timeout comes from its own figure when the table has one and from
    its suite's figure over its blocks when not; `--shard` deals blocks, not
    suites; a part replays the blocks it ran and leaves the rest to the parts
    that ran them; and the recorder writes a figure per block, from a run or
    from the logs of every part."""
    import _harness

    # --- a block's timeout, from its own figure ---------------------------
    bk_labels = ["x-block", "y-block", "z-block"]
    bk_costs = {"split": 900.0, "plain": 50.0}
    bk_blocks = {"split": {"x-block": 400.0, "y-block": 20.0}}
    bk_got = [block_timeout("split", lab, bk_labels, bk_costs, bk_blocks)
              for lab in bk_labels]
    bk_untimed = block_timeout("new", "a", ["a", "b"], bk_costs, bk_blocks)
    bk_capped = block_timeout("split", "x-block", bk_labels, bk_costs,
                              bk_blocks, cap=500)
    # 3 x 400 for x: not the suite's figure at any slots (2700, 900, 675),
    # not the even share (900); y's own 60 lifts to the floor; z has no
    # figure of its own, and the suite's largest block (400) is more than
    # its 900 over three blocks.
    check("bk1 a block's timeout is the per-cost factor times ITS OWN figure "
          "at the one slot it holds, never under the floor; a block the table "
          "has no figure for takes the larger of its suite's figure over its "
          "blocks and its suite's largest block; a "
          "suite the table does not time takes the largest any entry gives at "
          "one slot; a cap bounds each - and each answer names its basis: %r"
          % ([bk_got, bk_untimed, bk_capped],),
          bk_got == [(TIMEOUT_PER_COST * 400, "block"),
                     (DEFAULT_TIMEOUT, "block"),
                     (TIMEOUT_PER_COST * 400, "largest")]
          and bk_untimed == (TIMEOUT_PER_COST * 400, "untimed")
          and bk_capped == (500, "block"))

    bk_box = tempfile.mkdtemp(prefix="sweep-block-own-")
    try:
        with io.open(os.path.join(bk_box, "split-suite"), "w",
                     encoding="utf-8") as fh:
            fh.write(_bk_suite(["x-block", "y-block"]))
        bk_row = sweep(["split-suite"], jobs=5, repo=bk_box,
                       costs={"split-suite": 1000.0},
                       block_costs={"split-suite": {"x-block": 400.0}})[0]
        bk_budget = budget_line(["split-suite"], 5, {"split-suite": 1000.0},
                                DEFAULT_TIMEOUT, repo=bk_box,
                                block_costs={"split-suite": {"x-block": 400.0}})
        bk_budget_rn = budget_line(
            ["split-suite"], 5, {"split-suite": 1000.0}, DEFAULT_TIMEOUT,
            repo=bk_box, block_costs={"split-suite": {"x-block": 400.0,
                                                      "gone-block": 900.0}})
    finally:
        remove_tree(bk_box)
    bk_told = sorted(re.findall(r"(?m)^PASS b(x|y)1 timeout=(\d+)$",
                                bk_row.get("output") or ""))
    # x: 3 x 400 = 1200; y: 1000 over two blocks, 3 x 500 = 1500. The old
    # calibration told both 3 x 1000 over the four slots a grant of five
    # workers holds, 750.
    check("bk2 a sweep tells each block the timeout its own figure gives, and "
          "the suite's figure over its blocks to a block with none; the row "
          "counts each basis and the budget line says how many blocks took "
          "each: told %r, bases %r, %r"
          % (bk_told, bk_row.get("timeout_basis"), bk_budget),
          bk_told == [("x", str(TIMEOUT_PER_COST * 400)),
                      ("y", str(TIMEOUT_PER_COST * 500))]
          and bk_row.get("ok") is True
          and bk_row.get("timeout_basis") == {"block": 1, "suite": 1}
          and "1 from the block's own figure" in bk_budget
          and "1 from its suite's figure over its blocks (split-suite)"
          in bk_budget)

    # --- a block missing from a suite the table times block by block -------
    # A rename leaves the heavy block's figure under its old label, and the
    # suite's figure is the sum the other blocks were recorded at; the even
    # share of that sum (1000 over three, 1000 at the factor) would kill a
    # block that took 600 the run before. bk2's `y` is the other direction:
    # an even share above the suite's largest block is kept.
    bk_rn_labels = ["heavy-renamed", "a-block", "b-block"]
    bk_rn = block_timeout("rn", "heavy-renamed", bk_rn_labels, {"rn": 1000.0},
                          {"rn": {"heavy": 600.0, "a-block": 200.0,
                                  "b-block": 200.0}})
    bk_live_path = "tests/test_drive_phase.py"
    bk_live_costs, _bk_problem = load_costs(COSTS_PATH)
    bk_live_bc, _bk_bproblem = load_block_costs(COSTS_PATH)
    bk_live_figs = bk_live_bc.get(bk_live_path) or {}
    bk_live_top = max(bk_live_figs, key=bk_live_figs.get) if bk_live_figs \
        else None
    bk_live_labels = list(staged_blocks([bk_live_path]).get(bk_live_path)
                          or [])
    bk_live_renamed = [lab + "-renamed" if lab == bk_live_top else lab
                       for lab in bk_live_labels]
    bk_live_was = block_timeout(bk_live_path, bk_live_top, bk_live_labels,
                                bk_live_costs, bk_live_bc)
    bk_live_now = block_timeout(bk_live_path, "%s-renamed" % (bk_live_top,),
                                bk_live_renamed, bk_live_costs, bk_live_bc)
    check("bk5 a block the table has no figure for, in a suite it times block "
          "by block - a rename, or a block added - is never timed tighter than "
          "the suite's largest recorded block, ghost labels included, and says "
          "so in its basis; on the live table, renaming %s's heaviest block "
          "(%r) keeps its timeout; the budget line counts the blocks timed "
          "that way: fixture %r, live before %r, after %r; %r"
          % (bk_live_path, bk_live_top, bk_rn, bk_live_was, bk_live_now,
             bk_budget_rn),
          bk_rn == (TIMEOUT_PER_COST * 600, "largest")
          and "1 from its suite's largest recorded block (split-suite)" \
          in bk_budget_rn
          and "0 from its suite's figure over its blocks" in bk_budget_rn
          and bk_live_top in bk_live_labels and len(bk_live_labels) > 2
          and bk_live_was[1] == "block"
          and bk_live_now == (bk_live_was[0], "largest"))

    # --- the recorder: a figure per block ---------------------------------
    bk_rows = [{"path": "s", "seconds": 61.0, "grant": 1, "blocks": 2,
                "block_seconds": {"x": 40.04, "y": 20.0}},
               {"path": "p", "seconds": 3.0}]
    bk_tdir = tempfile.mkdtemp(prefix="sweep-block-record-")
    try:
        bk_table = os.path.join(bk_tdir, "costs.json")
        with io.open(bk_table, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"costs": {"s": 100.0, "t": 7.0, "p": 1.0},
                                 "blocks": {"s": {"x": 5.0, "z": 30.0,
                                                  "gone": 9.0}}}))
        record_costs(bk_table, bk_rows, {"s", "t", "p"}, 4, platform="test",
                     labels={"s": ["x", "y", "z"]})
        with io.open(bk_table, encoding="utf-8") as fh:
            bk_written = json.load(fh)
        bk_loaded = load_block_costs(bk_table)
    finally:
        remove_tree(bk_tdir)
    # s's figure is its blocks summed, 40 + 20 + 30: not the row's own 61
    # (that run's replay included, and only the blocks one part ran), not
    # the old 100.
    check("bk3 the recorder writes each block's figure, keeps a block another "
          "part recorded, drops a block the suite no longer stages, and makes "
          "a block-recorded suite's figure the sum of its blocks: %r / %r"
          % (bk_written, bk_loaded),
          block_costs_from_rows(bk_rows) == {"s": {"x": 40.0, "y": 20.0}}
          and bk_written.get("blocks") == {"s": {"x": 40.0, "y": 20.0,
                                                 "z": 30.0}}
          and bk_written.get("costs") == {"s": 90.0, "t": 7.0, "p": 3.0}
          and bk_loaded == ({"s": {"x": 40.0, "y": 20.0, "z": 30.0}}, None))

    # --- a log of every part reads back block by block ----------------------
    bk_live = "tests/test__output.py"
    bk_lab = list(staged_blocks([bk_live]).get(bk_live) or [])
    bk_parts = []
    for bk_lo, bk_hi, bk_secs in ((0, 2, 10.0), (2, len(bk_lab), 30.0)):
        buf = io.StringIO()
        render([dict(grade(bk_live, 0, "1/1 cases passed\n", set()),
                     seconds=bk_secs + 1.0, grant=1, blocks=bk_hi - bk_lo,
                     block_seconds=dict((lab, bk_secs)
                                        for lab in bk_lab[bk_lo:bk_hi]))],
               4, stream=buf)
        bk_parts.append(buf.getvalue())
    bk_quiet = io.StringIO()
    render_quiet([dict(grade(bk_live, 0, "1/1 cases passed\n", set()),
                       seconds=3.0, grant=1, blocks=1,
                       block_seconds={"a": 3.0})], 4, stream=bk_quiet)
    bk_log_text = "\n".join("2026-10-28T15:47:16.3Z " + line.replace("/", "\\")
                            for line in "".join(bk_parts).splitlines())
    bk_ldir = tempfile.mkdtemp(prefix="sweep-block-log-")
    try:
        bk_log = os.path.join(bk_ldir, "parts.log")
        with io.open(bk_log, "w", encoding="utf-8") as fh:
            fh.write(bk_log_text + "\n")
        bk_out = os.path.join(bk_ldir, "table.json")
        bk_held = sys.stdout
        sys.stdout = io.StringIO()
        try:
            bk_code = record_from_log(bk_log, bk_out, "windows-test", 4)
        finally:
            sys.stdout = bk_held
        with io.open(bk_out, encoding="utf-8") as fh:
            bk_fromlog = json.load(fh)
    finally:
        remove_tree(bk_ldir)
    bk_want = round(2 * 10.0 + (len(bk_lab) - 2) * 30.0, 1)
    # Read as files, the two parts' rows are one file printed twice, and the
    # longer row (31s) would stand for the whole suite.
    check("bk4 the loud form prints a line per block with its seconds, the "
          "quiet form none, and the logs of two parts that split one suite's "
          "blocks record every block and the suite as their sum (%r), not as "
          "the longer part's row: exit %r, %r"
          % (bk_want, bk_code, (bk_fromlog.get("costs") or {}).get(bk_live)),
          len(bk_lab) > 2 and bk_code == 0
          and "".join(bk_parts).count("\n  block   ") == len(bk_lab)
          and "  block   " not in bk_quiet.getvalue()
          and (bk_fromlog.get("blocks") or {}).get(bk_live)
          == dict((lab, 10.0 if i < 2 else 30.0)
                  for i, lab in enumerate(bk_lab))
          and (bk_fromlog.get("costs") or {}).get(bk_live) == bk_want)

    # --- --shard deals blocks, and every part replays what it ran -----------
    sd_paths = ["big", "f0", "f1", "f2", "f3"]
    sd_labels = ["a", "b", "c", "d", "e", "f", "g", "h"]
    sd_figs = [100.0, 90.0, 80.0, 70.0, 60.0, 50.0, 40.0, 30.0]
    sd_costs = dict(("f%d" % i, 20.0) for i in range(4))
    sd_costs["big"] = sum(sd_figs)
    sd_bc = {"big": dict(zip(sd_labels, sd_figs))}
    sd_parts = shard_units(sd_paths, sd_costs, 3, {"big": sd_labels}, sd_bc)
    sd_loads = [sum(sd_bc["big"][lab] if lab else sd_costs[p]
                    for p, lab in part) for part in sd_parts]
    sd_seen = sorted([u for part in sd_parts for u in part],
                     key=lambda u: (u[0], u[1] or ""))
    sd_plan = [shard_plan(part, {"big": sd_labels}) for part in sd_parts]
    # Dealt as one file, `big` (520) would hold a part alone against 40 and
    # 40 for the other two.
    check("sd1 `--shard` deals a staged suite's BLOCKS by their own figures: "
          "every block and every file lands in exactly one part, the suite in "
          "each, the parts' loads within the costliest unit of each other, "
          "and a part's plan names the suite's blocks it runs: %r, loads %r, "
          "plans %r" % (sd_parts, sd_loads, sd_plan),
          sd_seen == sorted([("big", lab) for lab in sd_labels]
                            + [("f%d" % i, None) for i in range(4)],
                            key=lambda u: (u[0], u[1] or ""))
          and all(any(p == "big" for p, _l in part) for part in sd_parts)
          and max(sd_loads) - min(sd_loads) <= 100.0
          and all(sorted(plan[1].get("big") or []) == sorted(
              lab for p, lab in part if p == "big")
              for plan, part in zip(sd_plan, sd_parts))
          and all(plan[0] == sorted(set(p for p, _l in part))
                  for plan, part in zip(sd_plan, sd_parts)))

    sd_full = sweep_files()
    sd_live_blocks = staged_blocks(sd_full)
    sd_costs_live, _sd_problem = load_costs(COSTS_PATH)
    sd_bc_live, _sd_bproblem = load_block_costs(COSTS_PATH)
    sd_want = sorted([(p, lab) for p in sd_full
                      for lab in (sd_live_blocks.get(p) or [None])],
                     key=lambda u: (u[0], u[1] or ""))
    sd_bad = []
    for sd_n in range(1, 7):
        parts = shard_units(sd_full, sd_costs_live, sd_n, sd_live_blocks,
                            sd_bc_live)
        seen = sorted([u for part in parts for u in part],
                      key=lambda u: (u[0], u[1] or ""))
        if not (len(parts) == sd_n and all(parts) and seen == sd_want):
            sd_bad.append(sd_n)
    check("sd2 on the LIVE tree and the committed table, for N in 1..6 the "
          "parts are N non-empty lists whose union is the whole tree BLOCK BY "
          "BLOCK - every ordinary file once, every block of every staged suite "
          "once: bad N = %r" % (sd_bad,),
          sd_bad == [] and any(sd_live_blocks.values()))

    sd_box = tempfile.mkdtemp(prefix="sweep-block-parts-")
    try:
        with io.open(os.path.join(sd_box, "c-split"), "w",
                     encoding="utf-8") as fh:
            fh.write(_bk_suite(["p-block", "q-block", "r-block"]))
        sd_whole = sweep(["c-split"], jobs=3, repo=sd_box, costs={})[0]
        sd_rows = [sweep(["c-split"], jobs=3, repo=sd_box, costs={},
                         part={"c-split": only})[0]
                   for only in (["p-block"], ["q-block", "r-block"])]
    finally:
        remove_tree(sd_box)

    def sd_cases(row):
        return sorted(line.split()[1] for line in
                      (row.get("output") or "").splitlines()
                      if line.startswith(("PASS ", "FAIL ")))
    check("sd3 a suite whose blocks two parts split is replayed in each part "
          "over the blocks it ran, green, each naming the blocks left to the "
          "other part, and the two parts' cases together are the unsplit "
          "run's: whole %r, parts %r, ok %r"
          % (sd_cases(sd_whole), [sd_cases(r) for r in sd_rows],
             [r.get("ok") for r in sd_rows]),
          sd_whole.get("ok") is True
          and sd_cases(sd_whole) == ["bp1", "bq1", "br1"]
          and [r.get("ok") for r in sd_rows] == [True, True]
          and sd_cases(sd_rows[0]) == ["bp1"]
          and sd_cases(sd_rows[1]) == ["bq1", "br1"]
          and (_harness.REPLAY_PART_LINE % (1, 3, 2))
          in (sd_rows[0].get("output") or "")
          and (_harness.REPLAY_PART_LINE % (2, 3, 1))
          in (sd_rows[1].get("output") or ""))

    sd_stages = (("a", "_a_cases"), ("b", "_b_cases"))
    sd_results, sd_strays, sd_twice = _harness.replayed(
        sd_stages, [{"label": "a", "cases": "a.json", "code": 0, "out": "",
                     "why": ""},
                    {"label": "a", "elsewhere": "another part"},
                    {"label": "b", "elsewhere": "another part"}])
    # The second direction of sd3: a block a part ran AND was told another
    # part ran is the doubled block sr18 names, never read as one.
    check("sd4 a replay list naming a block both as run here and as run "
          "elsewhere counts it twice, and a block only run elsewhere yields no "
          "result here: %r"
          % ([[r["label"] for r in sd_results], sd_strays, sd_twice],),
          [r["label"] for r in sd_results] == ["a"] and sd_strays == []
          and sd_twice == {"a": 2})

    # --- --blocks: a named staged suite cut to the blocks a caller chose -----
    # The suite paths are only talked about, never opened, so they are
    # assembled rather than spelled whole (`_refs.tool_basename_drift`).
    bl_s, bl_t, bl_u = ("tests/test_%s" % (x,) + ".py" for x in "stu")
    bl_table = {bl_s: ["x-block", "y-block", "z-block"]}
    bl_named = [bl_s, bl_t]
    bl_got = chosen_blocks([bl_s, "--blocks",
                            bl_s + "=z-block,x-block"],
                           bl_named, bl_table)
    check("bl1 `--blocks PATH=LABEL,LABEL` chooses those blocks of the named "
          "staged suite, in its STAGES order whatever order they were given "
          "in, and no flag chooses nothing: %r" % (bl_got,),
          bl_got == ({bl_s: ["x-block", "z-block"]}, None)
          and chosen_blocks([bl_s], bl_named, bl_table) == ({}, None)
          and chosen_blocks(["--blocks=" + bl_s + "=y-block"], bl_named,
                            bl_table)[0] == {bl_s: ["y-block"]})
    bl_refused = [chosen_blocks(argv, bl_named, bl_table)
                  for argv in (["--blocks", bl_s],
                               ["--blocks", bl_u + "=x-block"],
                               ["--blocks", bl_t + "=x-block"],
                               ["--blocks", bl_s + "=w-block"],
                               ["--blocks", bl_s + "=x-block",
                                "--blocks", bl_s + "=y-block"],
                               ["--blocks", bl_s + "=x-block",
                                "--shard", "1/2"])]
    check("bl2 a `--blocks` that cannot be honoured is refused, each case by "
          "its own words, and never narrows in silence - no labels, a suite "
          "the run does not name, a suite that is not staged, a label its "
          "table lacks, a suite given twice, beside --shard: %r" % (bl_refused,),
          all(got[0] is None and "nothing was run" in got[1]
              for got in bl_refused)
          and [w in got[1] for w, got in zip(
              ("PATH=LABEL", "does not name", "cannot read", "w-block",
               "twice", "--shard"), bl_refused)] == [True] * 6)
    check("bl3 a run cut by `--blocks` is named before it starts: the suite, "
          "how many of its blocks run, and which",
          chosen_line({bl_s: ["x-block"]}, bl_table)
          == "blocks: " + bl_s + " runs 1 of its 3 blocks, chosen by "
             "--blocks: x-block\n")
    check("bl4 the words a replay list carries for a block `--blocks` left out "
          "are the harness's own, so its pool line says the block did not run",
          NOT_CHOSEN == _harness.NOT_CHOSEN
          and BLOCKS_FLAG in VALUE_FLAGS)
    bl_box = tempfile.mkdtemp(prefix="sweep-blocks-")
    try:
        with io.open(os.path.join(bl_box, "c-cut"), "w", encoding="utf-8") as fh:
            fh.write(_bk_suite(["p-block", "q-block", "r-block"]))
        bl_row = sweep(["c-cut"], jobs=2, repo=bl_box, costs={},
                       part={"c-cut": ["q-block"]}, away=NOT_CHOSEN)[0]
    finally:
        remove_tree(bl_box)
    check("bl5 a suite cut to one block runs that block alone and its replay "
          "is green over it, saying the other two were not chosen: ok %r, "
          "cases %r" % (bl_row.get("ok"), sd_cases(bl_row)),
          bl_row.get("ok") is True and sd_cases(bl_row) == ["bq1"]
          and (_harness.REPLAY_CHOSEN_LINE % (1, 3, 2))
          in (bl_row.get("output") or ""))
    bl_live = "tests/test__output.py"
    # The sweep's tally line for one green file, its case count captured.
    BL_TALLY = r"(?m)^1/1 files ok, (\d+) cases$"
    bl_labels = staged_blocks([bl_live]).get(bl_live) or []
    bl_run = subprocess.run(
        [sys.executable, os.path.abspath(__file__), bl_live, "--blocks",
         "%s=%s" % (bl_live, bl_labels[0] if bl_labels else "none"),
         "--jobs", "2", "--quiet"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        universal_newlines=True, cwd=REPO, timeout=600)
    check("bl6 the sweep run as a command with `--blocks` over a live staged "
          "suite runs the chosen block alone - the line names it, and the "
          "file's case count is that block's, below the suite's: exit %r, %r"
          % (bl_run.returncode, bl_run.stdout[-600:]),
          len(bl_labels) > 1 and bl_run.returncode == 0
          and ("blocks: %s runs 1 of its %d blocks, chosen by --blocks: %s\n"
               % (bl_live, len(bl_labels), bl_labels[0])) in bl_run.stdout
          and re.search(BL_TALLY, bl_run.stdout) is not None
          and int(re.search(BL_TALLY, bl_run.stdout).group(1)) < len(
              re.findall(r"check\(", io.open(os.path.join(REPO, bl_live),
                                              encoding="utf-8").read())))


# The fixture never starts a `claude` it did not recognise: it reads the head of
# whatever PATH resolves and runs it only when that head carries the shadow's
# refusal and the file is a few lines long. On a tree where the runner shadows
# nothing, PATH names the operator's real CLI, which is the red these cases are
# for - and running it to prove so would start a real session.
_SHADOW_CHILD = (
    "import os, shutil, subprocess, sys\n"
    "found = shutil.which('claude')\n"
    "head = b''\n"
    "if found and os.path.getsize(found) < 4096:\n"
    "    with open(found, 'rb') as fh:\n"
    "        head = fh.read()\n"
    "if b'refused by tools/sweep-selftests.py' not in head:\n"
    "    sys.stdout.write('REACHED=%s\\n' % (found,))\n"
    "    sys.exit(3)\n"
    "ran = subprocess.run([found, '--version'], stdout=subprocess.PIPE,\n"
    "                     stderr=subprocess.STDOUT)\n"
    "sys.stdout.write('CODE=%d\\n' % ran.returncode)\n"
    "sys.stdout.write('SAID=%s\\n' % ran.stdout.decode('utf-8', 'replace')\n"
    "                 .replace('\\r', ' ').replace('\\n', ' '))\n"
    "sys.stdout.write('fixture: 1/1 cases passed\\n')\n")

# ...and the child that installs a stub of its own ahead of the shadow, the way
# the suites that need a `claude` do: the platform's form only, on a directory it
# puts first. It reports what its INHERITED PATH resolved before the prepend, so
# the case can tell "the stub won over the shadow" from "there was no shadow".
_OWN_STUB_CHILD = (
    "import os, shutil, subprocess, sys, tempfile\n"
    "first = shutil.which('claude')\n"
    "head = b''\n"
    "if first and os.path.getsize(first) < 4096:\n"
    "    with open(first, 'rb') as fh:\n"
    "        head = fh.read()\n"
    "sys.stdout.write('SHADOW_FIRST=%d\\n'\n"
    "                 % (b'refused by tools/sweep-selftests.py' in head))\n"
    "root = tempfile.mkdtemp(prefix='own-stub-')\n"
    "try:\n"
    "    bindir = os.path.join(root, 'bin')\n"
    "    os.makedirs(bindir)\n"
    "    if os.name == 'nt':\n"
    "        with open(os.path.join(bindir, 'claude.cmd'), 'w') as fh:\n"
    "            fh.write('@echo OWN-STUB %*\\r\\n')\n"
    "    else:\n"
    "        stub = os.path.join(bindir, 'claude')\n"
    "        with open(stub, 'w') as fh:\n"
    "            fh.write('#!/bin/sh\\necho OWN-STUB \"$@\"\\n')\n"
    "        os.chmod(stub, 0o755)\n"
    "    path = bindir + os.pathsep + os.environ.get('PATH', '')\n"
    "    found = shutil.which('claude', path=path)\n"
    "    ran = subprocess.run([found, '--version'], stdout=subprocess.PIPE,\n"
    "                         stderr=subprocess.STDOUT,\n"
    "                         env=dict(os.environ, PATH=path))\n"
    "    sys.stdout.write('OWN=%d\\n' % (os.path.dirname(found) == bindir))\n"
    "    sys.stdout.write('CODE=%d\\n' % ran.returncode)\n"
    "    sys.stdout.write('SAID=%s\\n' % ran.stdout.decode('utf-8', 'replace')\n"
    "                     .strip())\n"
    "finally:\n"
    "    shutil.rmtree(root, ignore_errors=True)\n"
    "sys.stdout.write('fixture: 1/1 cases passed\\n')\n")


def _said(output):
    """The `KEY=value` lines a shadow fixture printed, as a dict."""
    return dict(line.split("=", 1) for line in (output or "").splitlines()
                if "=" in line and line.split("=", 1)[0].isupper())


def _claude_shadow_cases(check):
    """No child reaches the operator's `claude` through PATH: the runner puts a
    refusing one first, records that it was run, and names the suite; a suite
    whose own stub sits ahead of it runs that stub and stays green."""
    box = tempfile.mkdtemp(prefix="sweep-shadow-")
    try:
        bare, own = "no_stub_child", "own_stub_child"
        write_file(os.path.join(box, bare), _SHADOW_CHILD)
        write_file(os.path.join(box, own), _OWN_STUB_CHILD)

        ran = run_one(bare, repo=box, timeout=60)
        got = _said(ran["output"])
        check("cs1 a child with no stub of its own that runs `claude --version` "
              "resolves the runner's refusing shadow, not whatever PATH named "
              "before - it exits non-zero and says it was refused by the sweep: "
              "%r" % (ran["output"][-400:],),
              ran["code"] == 0 and got.get("CODE") not in (None, "0")
              and "sweep-selftests.py" in got.get("SAID", ""))
        # The child exits 0 and prints its contract, so only the record of the
        # call can make it red: a shadow that refuses but leaves no trace would
        # let a suite that swallows the refusal pass.
        g = grade(bare, ran["code"], ran["output"], ran["debris"])
        check("cs2 ...and the run is RED for having called it even though the "
              "child exited 0 with its contract, the finding naming the CLI and "
              "the arguments it was given: %r / %r" % (ran["debris"], g),
              ran["code"] == 0 and not g["ok"] and "claude" in (g["why"] or "")
              and any("claude" in d and "--version" in d for d in ran["debris"]))

        rows = sweep([bare, own], jobs=1, repo=box, timeout=60)
        by = dict((r["path"], r) for r in rows)
        check("cs3 sweep() reports that suite BY NAME as red for reaching the "
              "shadowed CLI, while the suite beside it stays green: %r"
              % ([(r["path"], r["ok"], r["why"]) for r in rows],),
              len(rows) == 2 and bare in by and not by[bare]["ok"]
              and "claude" in (by[bare]["why"] or "")
              and own in by and by[own]["ok"])

        ran_own = run_one(own, repo=box, timeout=60)
        got_own = _said(ran_own["output"])
        check("cs4 a child that puts a stub of its own ahead of the shadow runs "
              "ITS stub (exit 0, the stub's own words) - and the PATH it "
              "inherited resolved the shadow first, so the stub won over the "
              "shadow rather than over nothing: %r" % (ran_own["output"][-400:],),
              ran_own["code"] == 0 and got_own.get("SHADOW_FIRST") == "1"
              and got_own.get("OWN") == "1" and got_own.get("CODE") == "0"
              and "OWN-STUB" in got_own.get("SAID", ""))
        # THE SECOND DIRECTION: a shadow that recorded every lookup, or a grade
        # that fired on the shadow's presence, would turn every suite red. A
        # child that resolved the shadow and ran only its own stub leaves no
        # finding.
        g_own = grade(own, ran_own["code"], ran_own["output"], ran_own["debris"])
        check("cs5 ...and that run leaves NO finding and grades green, so the "
              "shadow's record is of a call, not of a lookup: %r / %r"
              % (ran_own["debris"], g_own),
              ran_own["debris"] == [] and g_own["ok"])
    finally:
        remove_tree(box)

    # A block's finding carries the block's prefix, and a killed block's run has
    # no exit code: the call is named in both, under its own words, while a
    # leaked file beside it keeps the words it always had.
    _call = "block b1, %s: ran `claude -p x` from PATH" % (SHADOW_CHANNEL,)
    _leak = "block b1, working directory: left behind: f"
    g_kill = grade("tests/x", None, "did not finish within 9s", [_call, _leak])
    g_both = grade("tests/x", 2, "", [_leak, _call])
    check("cs6 a call recorded in a BLOCK is still a call: a killed run names it "
          "beside why it never finished (and not the kill's leftover file), and "
          "a run that exited non-zero names the code, the leak and the call, "
          "each in its own words: %r / %r" % (g_kill["why"], g_both["why"]),
          g_kill["why"] == "did not finish within 9s; and ran a CLI the sweep "
                           "shadows instead of a stub of its own: " + _call
          and g_both["why"] == "exited 2; and wrote outside the fixtures it "
                               "makes for itself: " + _leak + "; and ran a CLI "
                               "the sweep shadows instead of a stub of its own: "
                               + _call)
    # The windows form is asserted from any host: it is a function of the
    # platform asked about, and the posix host is where most runs happen.
    nt_forms, px_forms = shadow_scripts("nt"), shadow_scripts("posix")
    check("cs7 every shadowed CLI has the platform's form - a `.cmd` that windows "
          "finds through PATHEXT, a bare sh script elsewhere - and each records "
          "the call beside itself, carries the refusal a fixture reads, and "
          "exits with the shadow's own code: %r / %r"
          % (sorted(nt_forms), sorted(px_forms)),
          sorted(nt_forms) == sorted(n + ".cmd" for n in SHADOWED_CLIS)
          and sorted(px_forms) == sorted(SHADOWED_CLIS)
          and all(SHADOW_MARK.encode() in b and SHADOW_RECORD.encode() in b
                  and (b"%d" % SHADOW_EXIT) in b
                  for b in list(nt_forms.values()) + list(px_forms.values()))
          and all(b"%~dp0" in b and b"\r\n" in b for b in nt_forms.values())
          and all(b.startswith(b"#!/bin/sh\n") for b in px_forms.values()))


def _encoding_subject_cases(check):
    """`--encoding-subjects`: which suites it keeps, read off what the pass sets,
    and the wiring that makes the run take the narrowing."""
    knobs = pass_knobs("cp1252")
    other = pass_knobs("cp437")
    check("es1 the words a pass is about are what `locale_pins` sets for either "
          "platform family plus the code page asked for, and the code page "
          "follows the pass: %r / %r" % (knobs, other),
          knobs == ["LANG", "LC_ALL", "PYTHONIOENCODING", "PYTHONUTF8", "cp1252"]
          and "cp437" in other and "cp1252" not in other
          and set(knobs) - set(["cp1252"]) == set(other) - set(["cp437"]))

    # Each fixture separates one wrong reading from the right one: `b` is kept
    # only through its subject module (a reading of the suite alone drops it),
    # `c` and `d` are dropped (a selection that keeps everything keeps them, and
    # `d` holds the words only inside longer ones, which a substring match
    # keeps), and `e` and `f` stand for a read that failed - of the suite, and
    # of its subject - which must keep the suite rather than drop it. Names carry
    # no extension, as in the named-list cases.
    es_box = tempfile.mkdtemp(prefix="sweep-subjects-")
    try:
        es_bodies = {
            "tests/test_a": "env['PYTHONIOENCODING'] = 'x'\n",
            "tests/test_b": "print('nothing about codecs')\n",
            "mods/b": "os.environ.pop('LC_ALL', None)\n",
            "tests/test_c": "print('hello')\n",
            "mods/c": "print('plain')\n",
            "tests/test_d": "LANGUAGE = 'xcp1252' + 'cp12520'\n",
            "tests/test_f": "print('subject unreadable')\n",
        }
        for es_rel, es_body in es_bodies.items():
            os.makedirs(os.path.join(es_box, os.path.dirname(es_rel)),
                        exist_ok=True)
            write_file(os.path.join(es_box, es_rel), es_body)
        es_paths = ["tests/test_a", "tests/test_b", "tests/test_c",
                    "tests/test_d", "tests/test_e", "tests/test_f"]
        es_subjects = {"tests/test_b": ["mods/b"], "tests/test_c": ["mods/c"],
                       "tests/test_f": ["mods/gone"]}
        es_kept, es_knobs = encoding_subjects(es_paths, "cp1252", repo=es_box,
                                              subjects=es_subjects)
    finally:
        remove_tree(es_box)
    check("es2 a suite naming a knob is kept, and so is one whose subject module "
          "names one; a suite naming none, or holding the words only inside "
          "longer ones, is dropped; and a suite or subject that cannot be read "
          "is kept: %r" % (es_kept,),
          es_kept == ["tests/test_a", "tests/test_b", "tests/test_e",
                      "tests/test_f"] and es_knobs == knobs)

    # THE LIVE SELECTION, over this checkout: a proper, non-empty part of the
    # tree, holding this runner (which names every knob) and the stdio anchor's
    # suite, which names none itself and is kept through its subject module -
    # so the mapping to subject modules is the real classifier's, not a fixture.
    es_swept = sweep_files()
    es_live, _knobs = encoding_subjects(es_swept, "cp1252")
    es_anchor = "tests/test__output.py"
    es_own, _k = encoding_subjects([es_anchor], "cp1252", subjects={})
    check("es3 over this checkout the selection keeps %d of the %d swept files, "
          "this runner among them, and keeps %s only through its subject "
          "module (alone it is %r)" % (len(es_live), len(es_swept), es_anchor,
                                       es_own),
          0 < len(es_live) < len(es_swept)
          and "tools/sweep-selftests.py" in es_live
          and es_anchor in es_live and es_own == []
          and "scripts/_output.py" in " ".join(
              suite_subjects(REPO).get(es_anchor, [])))

    # THE WIRING. Without an --encoding pass the flag is refused, and so is a
    # named list beside it; with one, a run narrowed then sharded past its
    # units prints the selection, splits the SELECTION rather than the tree,
    # and refuses its empty part before running anything.
    es_refusals = (subjects_refusal([ENCODING_SUBJECTS_FLAG], None, []),
                   subjects_refusal(["--encoding", "cp1252",
                                     ENCODING_SUBJECTS_FLAG], "cp1252",
                                    ["tools/b"]),
                   subjects_refusal(["--encoding", "cp1252"], "cp1252", []),
                   subjects_refusal(["--encoding", "cp1252",
                                     ENCODING_SUBJECTS_FLAG], "cp1252", []))
    es_bare = subprocess.run(
        [sys.executable, os.path.abspath(__file__), ENCODING_SUBJECTS_FLAG],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    es_far = len(es_swept) * 50
    es_split = subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--encoding", "cp1252",
         ENCODING_SUBJECTS_FLAG, "--shard", "%d/%d" % (es_far, es_far)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    es_out = child_text(es_split.stdout)
    check("es4 the flag without an --encoding pass, or beside a named list, is "
          "refused, and through `main` a narrowed run splits the selection: "
          "refusals %r; bare exit %r %r; split exit %r out %r err %r"
          % (es_refusals, es_bare.returncode, child_text(es_bare.stderr)[-160:],
             es_split.returncode, es_out[-400:],
             child_text(es_split.stderr)[-160:]),
          es_refusals[0] is not None and "--encoding" in es_refusals[0]
          and es_refusals[1] is not None and "named list" in es_refusals[1]
          and es_refusals[2] is None and es_refusals[3] is None
          and es_bare.returncode == 2
          and ENCODING_SUBJECTS_FLAG in child_text(es_bare.stderr)
          and es_split.returncode == 2
          and ("encoding subjects: %d of the %d swept files"
               % (len(es_live), len(es_swept))) in es_out
          and ("of the %d swept," % (len(es_live),)) in es_out
          and "holds no file" in child_text(es_split.stderr)
          and "budget:" not in es_out)


def _machine_pool_cases(check):
    """The machine-wide budget (`machine_pool`): two sweeps started together
    share it and never run more than it between them, a holder killed outright
    frees its slots, a waiting sweep says so once, and the sweeps the pool must
    not touch - `--jobs` by hand, CI, a sweep's own child - are left as they
    were."""
    env_dir = {SLOTS_DIR_VAR: "/elsewhere/slots"}
    check("pm0 the pool is skipped for `--jobs` given by hand, on a CI runner "
          "and inside a sweep's child, and otherwise lives where the caller "
          "said or in one per-user directory under /tmp: %r"
          % ([machine_budget(True, {}), machine_budget(False, {"CI": "true"}),
              machine_budget(False, {SLOTS_DIR_VAR: SLOTS_OFF}),
              machine_budget(False, env_dir), machine_budget(False, {})],),
          machine_budget(True, {}) is None
          and machine_budget(False, {"CI": "true"}) is None
          and machine_budget(False, {SLOTS_DIR_VAR: SLOTS_OFF}) is None
          and machine_budget(False, env_dir) == "/elsewhere/slots"
          and machine_budget(False, {}) == os.path.join(
              "/tmp", "quality-gates-sweep-slots-%d" % (os.getuid(),))
          if hasattr(os, "getuid") else machine_budget(True, {}) is None)
    # A POOL THAT RAISES does not keep the turn: the ticket that hit it
    # raises, and the next ticket is still admitted.
    pr_calls = []

    def pr_take(want, patience=None):
        pr_calls.append(want)
        if len(pr_calls) == 1:
            raise OSError("slot directory gone")
        return 1
    pr_wait, _pr_done = slot_gate(2, {"take": pr_take, "give": lambda n: None})
    try:
        pr_wait(0, 1)
        pr_first = "admitted"
    except OSError as exc:
        pr_first = str(exc)
    pr_next = {}
    pr_thread = threading.Thread(
        target=lambda: pr_next.update(got=pr_wait(1, 2)), daemon=True)
    pr_thread.start()
    pr_thread.join(5)
    check("pm1 a machine pool that raises reaches the ticket that asked, and "
          "the turn passes on - the next ticket is admitted with every local "
          "slot back, not left waiting forever: %r"
          % ((pr_first, pr_next, pr_calls),),
          pr_first == "slot directory gone" and pr_next.get("got") == 1
          and pr_calls == [1, 2])
    # A POOL THAT GIVES NOTHING WITHIN ITS PATIENCE is a live holder nobody will
    # release: the ticket is admitted on its local slots, the line is said
    # once, later tickets do not ask the pool again, and a machine slot a
    # running job still stands on is not given back by another job's `done`.
    pa_calls, pa_gives, pa_said = [], [], io.StringIO()

    def pa_take(want, patience=None):
        pa_calls.append((want, patience))
        return 1 if len(pa_calls) == 1 else 0
    pa_wait, pa_done = slot_gate(
        3, {"take": pa_take, "give": pa_gives.append}, patience=7, out=pa_said)
    pa_first = pa_wait(0, 1)
    pa_second = pa_wait(1, 2)
    pa_third_started = threading.Event()
    pa_third = {}

    def pa_late():
        pa_third_started.set()
        pa_third.update(got=pa_wait(2, 1))
    pa_thread = threading.Thread(target=pa_late, daemon=True)
    pa_thread.start()
    pa_third_started.wait(5)
    pa_done(pa_second)
    pa_thread.join(5)
    pa_done(pa_first)
    pa_done(pa_third.get("got", 0))
    check("pm1a a pool that gives nothing within its patience admits the "
          "ticket on its local slots, says so once, is not asked again, and "
          "the machine slot a running job holds is given back only when "
          "that job is done: %r"
          % ((pa_first, pa_second, pa_third, pa_calls, pa_gives,
              pa_said.getvalue()),),
          (pa_first, pa_second, pa_third.get("got")) == (1, 2, 1)
          and pa_calls == [(1, 7), (2, 7)]
          and pa_gives == [0, 0, 1]
          and pa_said.getvalue().count("machine budget: no slot in 7") == 1)
    box = tempfile.mkdtemp(prefix="pm-")
    tool = os.path.abspath(__file__)
    try:
        if fcntl is None:
            # Removed in the `finally`: the sweep runs this suite with TMPDIR
            # at its watched working directory, so a directory left here is
            # reported as the suite's own stray.
            pool, problem = machine_pool(box, 4)
            check("pm7 without fcntl there is no machine pool, and the reason "
                  "says so rather than the sweep sharing nothing silently: %r"
                  % (problem,), pool is None and "fcntl" in (problem or ""))
            return
        # -- a child is told not to join the pool --------------------------
        os.makedirs(os.path.join(box, "env", "tests"))
        write_file(os.path.join(box, "env", "tests", "says"),
                   "import os\nprint('slots=%%s' %% os.environ.get(%r))\n"
                   "print('1/1 cases passed')\n" % (SLOTS_DIR_VAR,))
        said = run_one("tests/says", os.path.join(box, "env"), timeout=60,
                       environ=dict(os.environ, **env_dir))
        check("pm2 a sweep's child is handed `%s=%s` over whatever the caller "
              "exported, so a sweep it starts never waits on its parent's "
              "slots: %r" % (SLOTS_DIR_VAR, SLOTS_OFF, said["output"]),
              said["code"] == 0
              and said["output"].count("slots=%s" % (SLOTS_OFF,)) == 1)

        # -- two sweeps started together ---------------------------------
        def together(name, shared):
            """Two sweeps of six one-second files each, four jobs apiece,
            started back to back - over one pool in `slots` when `shared`,
            else each on its own budget. Returns every live set a file saw
            as it started, and each driver's exit code and output."""
            root = os.path.join(box, name)
            live, seen = os.path.join(root, "live"), os.path.join(root, "seen")
            os.makedirs(os.path.join(root, "tests"))
            os.makedirs(live)
            os.makedirs(seen)
            procs = []
            for tag in ("A", "B"):
                paths = []
                for n in range(6):
                    rel = "tests/%s%d" % (tag.lower(), n)
                    write_file(os.path.join(root, rel),
                               "import os, time\n"
                               "me = '%s-%%d' %% os.getpid()\n"
                               "open(os.path.join(%r, me), 'w').close()\n"
                               "here = ' '.join(sorted(os.listdir(%r)))\n"
                               "open(os.path.join(%r, me), 'w').write(here)\n"
                               "time.sleep(1.0)\n"
                               "os.remove(os.path.join(%r, me))\n"
                               "print('1/1 cases passed')\n"
                               % (tag, live, live, seen, live))
                    paths.append(rel)
                driver = os.path.join(root, "drive" + tag)
                write_file(driver,
                           "import importlib.util, json, sys\n"
                           "spec = importlib.util.spec_from_file_location("
                           "'sweep_under_test', %r)\n"
                           "m = importlib.util.module_from_spec(spec)\n"
                           "spec.loader.exec_module(m)\n"
                           "pool = m.machine_pool(%r, 4)[0] if %r else None\n"
                           "rows = m.sweep(%r, jobs=4, repo=%r, timeout=60, "
                           "pool=pool)\n"
                           "print(json.dumps([r['ok'] for r in rows]))\n"
                           % (tool, os.path.join(root, "slots"), shared,
                              paths, root))
                procs.append(subprocess.Popen(
                    [sys.executable, driver], stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT))
            ran = []
            for proc_ in procs:
                # A POOL THAT NEVER FREES A SLOT HANGS ITS SWEEPS; they are
                # killed, and the kill's exit code turns the case red
                # rather than holding the suite until its own timeout.
                try:
                    said_ = proc_.communicate(timeout=45)[0]
                except subprocess.TimeoutExpired:
                    proc_.kill()
                    said_ = proc_.communicate()[0]
                ran.append((proc_.returncode, child_text(said_)))
            views = []
            for name_ in sorted(os.listdir(seen)):
                with io.open(os.path.join(seen, name_), encoding="utf-8") as fh:
                    views.append(fh.read().split())
            return views, ran

        def peak(views):
            return max([len(v) for v in views] or [0])

        def mixed(views):
            return len([v for v in views
                        if set(x[0] for x in v) == set("AB")])
        # THE SECOND DIRECTION FIRST: with no pool the same fixture must go
        # past the budget, or pm3 below could pass on a fixture too slow or
        # too small ever to oversubscribe it.
        alone, alone_ran = together("alone", False)
        check("pm3 two sweeps on their own budgets of four run more than four "
              "files at once between them - the oversubscription the machine "
              "pool exists to stop, and the fixture can see it: peak %d over "
              "%d starts, exits %r" % (peak(alone), len(alone),
                                       [c for c, _o in alone_ran]),
              peak(alone) > 4 and len(alone) == 12
              and all(c == 0 for c, _o in alone_ran))
        both, both_ran = together("shared", True)
        check("pm4 two sweeps started together over one machine pool of four "
              "each get part of it - some file of each ran beside a file of "
              "the other - and never run more than four files at once between "
              "them: peak %d, %d starts beside the other sweep's, of %d; "
              "exits %r" % (peak(both), mixed(both), len(both),
                            [(c, o[-300:]) for c, o in both_ran]),
              peak(both) <= 4 and mixed(both) >= 1 and len(both) == 12
              and all(c == 0 and o.strip().endswith(
                  json.dumps([True] * 6)) for c, o in both_ran))

        # -- a holder killed mid-run --------------------------------------
        slots = os.path.join(box, "killed")
        holder = os.path.join(box, "holder")
        write_file(holder,
                   "import importlib.util, sys, time\n"
                   "spec = importlib.util.spec_from_file_location("
                   "'sweep_under_test', %r)\n"
                   "m = importlib.util.module_from_spec(spec)\n"
                   "spec.loader.exec_module(m)\n"
                   "pool = m.machine_pool(%r, 4)[0]\n"
                   "print('held %%d' %% pool['take'](3))\n"
                   "sys.stdout.flush()\n"
                   "time.sleep(120)\n" % (tool, slots))
        proc = subprocess.Popen([sys.executable, holder],
                                stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        try:
            first = child_text(proc.stdout.readline())
            heard = io.StringIO()
            pool, problem = machine_pool(slots, 4, out=heard, poll=0.05)
            before = slot_census(slots, 4)
            got = pool["take"](4, 5)
            late = {}
            waiter = threading.Thread(
                target=lambda: late.update(got=pool["take"](1, 20)))
            waiter.start()
            time.sleep(0.6)
            stuck = waiter.is_alive()
        finally:
            proc.kill()
            proc.wait()
        waiter.join(30)
        rest = pool["take"](4, 5)
        held = pool["held"]()
        pool["leave"]()
        pool["give"](held)
        check("pm5 a holder killed outright frees its slots and its share: "
              "while it held three a sweep got the one left and waited for "
              "another, and once it was killed the waiter was admitted and "
              "every slot could be taken - no lock file outlives its holder: "
              "%r" % ((first, problem, before, got, stuck, late, rest, held),),
              first.strip() == "held 3" and problem is None and before == 3
              and got == 1 and stuck and late.get("got") == 1
              and rest == 2 and held == 4 and slot_census(slots, 4) == 0)
        check("pm6 a sweep that waits for a slot says so ONCE, with how many "
              "it holds and how many others hold: %r" % (heard.getvalue(),),
              heard.getvalue().count("machine budget: waiting") == 1
              and "this sweep holds 1, other sweeps hold 3 of the 4; 2 sweeps "
              "share them, so this one may hold 2" in heard.getvalue())
        # -- a holder that is alive and does not let go -------------------
        stuck_dir = os.path.join(box, "stuck")
        stuck_pool = machine_pool(stuck_dir, 2)[0]
        stuck_held = stuck_pool["take"](2, 5)
        mine_pool = machine_pool(stuck_dir, 2, out=io.StringIO(), poll=0.02)[0]
        mine_said = io.StringIO()
        mine_wait, mine_done = slot_gate(2, mine_pool, patience=0.3,
                                         out=mine_said)
        mine_began = time.time()
        mine_got = mine_wait(0, 1)
        mine_took = time.time() - mine_began
        mine_done(mine_got)
        stuck_pool["give"](stuck_held)
        stuck_pool["leave"]()
        mine_pool["leave"]()
        check("pm8 a sweep whose pool is held by a holder that stays alive is "
              "admitted on its own slots once its patience is over - not "
              "before it, and not never: %r"
              % ((stuck_held, mine_got, round(mine_took, 1),
                  mine_said.getvalue()),),
              stuck_held == 2 and mine_got == 1 and 0.25 <= mine_took < 20
              and mine_said.getvalue().count("no slot in 0.3 seconds") == 1)
    finally:
        remove_tree(box)


def _cases(check):
    """Every branch of `grade` plus the two refusals, driven without a subprocess."""
    _suite_root_cases(check)
    _claude_watch_cases(check)
    _child_text_cases(check)
    _encoding_subject_cases(check)
    _claude_shadow_cases(check)
    _machine_pool_cases(check)
    import _harness
    _harness.stage(check, "bk-block", _block_cost_cases)
    live = "tests/test__output.py"

    g = grade(live, 0, "ALL PASS: 7/7 cases passed\n")
    check("g0 a live suite that exits 0 and prints the contract is ok, and its "
          "case count is READ rather than assumed: %r" % (g,),
          g["ok"] and g["cases"] == 7)

    g = grade(live, 0, "ran some things\n")
    check("g1 THE RULE verify.sh DID NOT HAVE: exit 0 with no contract is a "
          "FAILURE, not a pass - this is the case that let a suite be "
          "deleted with nothing going red locally: %r" % (g,),
          (not g["ok"]) and "no --selftest" in g["why"])

    # NO FILE IS CLASSIFIED MIGRATED. A development module whose cases live in
    # `tests/` used to be graded "ok, skipped" when it printed a pointer and no
    # contract; the sweep no longer runs such a file at all (`sweep_files` leaves it
    # out and `coverage_findings` accounts for it), so one that reaches `grade` with
    # a pointer and no contract is a file the sweep was never meant to run and is
    # red like any other. Named locals, because the prose scan reads this file.
    _moved = "cases moved to tests/\n"
    g = grade("tools/lints/_deps.py", 0, _moved)
    check("g2 a file with a pointer and no contract is RED and carries no `skipped` "
          "word - the `migrated` grade is gone, so a file that is not in the "
          "development-module set cannot hide behind it: %r" % (g,),
          (not g["ok"]) and "no --selftest" in g["why"] and "skipped" not in g)

    # THE SWEEP'S HALF OF THE SHIPPED PLUGIN, driven over trees of its own. A tree is
    # built per case and the classifier is asked about IT through its keyword
    # arguments, so the real checkout's answer cannot make a case green.
    # The fixture's module names are BUILT: `tool_basename_drift` reads a `.py` basename
    # written under `tools/` as a reference to a file that must exist.
    _ext = "." + "py"
    _na, _nl, _nh = "_a" + _ext, "lonely" + _ext, "h" + _ext
    _cov_root = tempfile.mkdtemp(prefix="sweep-coverage-")
    try:
        def _tree(shipped, hooks, tests):
            for sub_dir, names in (("scripts", shipped), ("hooks", hooks),
                                   ("tests", tests)):
                os.makedirs(os.path.join(_cov_root, sub_dir), exist_ok=True)
                for name in names:
                    with open(os.path.join(_cov_root, sub_dir, name), "w") as fh:
                        fh.write("\n")
            return dict(script_dir=os.path.join(_cov_root, "scripts"),
                        hooks_dir=os.path.join(_cov_root, "hooks"),
                        tests_dir=os.path.join(_cov_root, "tests"))
        _kw = _tree([_na, _nl], [_nh], ["test_" + _na, "test_" + _nh])
        _found, _total = coverage_findings(_output_lints.selftest_coverage(**_kw))
        _buf = io.StringIO()
        _code = report_coverage(_found, _total, out=_buf)
        _kw_ok = dict(_kw, exempt={"scripts/" + _nl: "no logic of its own"})
        _found_ok, _total_ok = coverage_findings(
            _output_lints.selftest_coverage(**_kw_ok))
        _buf_ok = io.StringIO()
        _code_ok = report_coverage(_found_ok, _total_ok, out=_buf_ok)
        _code_named = report_coverage(_found, _total, named=["tests/x" + _ext],
                                      out=io.StringIO())
    finally:
        shutil.rmtree(_cov_root, ignore_errors=True)
    check("g3 A SHIPPED MODULE WITH NEITHER tests/test_<name>.py NOR A NAMED "
          "EXEMPTION IS RED: the finding names the file in the `FAIL  <what>: <why>` "
          "spelling the gate runner reads, the exit is 1, and the tally rides along "
          "so a clean answer is not an empty one: %r" % (_buf.getvalue(),),
          _found == ["uncovered scripts/" + _nl] and _total == 3
          and _code == 1
          and "FAIL  coverage: uncovered scripts/" + _nl in _buf.getvalue())
    check("g3b ...the allow direction, which is the half that fails if the check "
          "were made to fire on everything: the same module with a NAMED exemption "
          "is clean, exits 0 and says how many modules it looked at - and a run "
          "NAMED to a few files asks nothing of the rest of the tree: %r"
          % (_buf_ok.getvalue(),),
          _found_ok == [] and _total_ok == 3 and _code_ok == 0
          and "FAIL" not in _buf_ok.getvalue()
          and ("%d shipped" % 3) in _buf_ok.getvalue()
          and _code_named == 0)
    _real_found, _real_total = coverage_findings()
    check("g3c the real checkout: every shipped and development module has a suite "
          "or a named exemption, and the classifier looked at more than a handful "
          "- %r" % (_real_found,), _real_found == [] and _real_total > 100)

    g = grade(live, 1, "Traceback\n")
    check("g4 a non-zero exit is red and the code is NAMED, so the summary line "
          "says what happened: %r" % (g,),
          (not g["ok"]) and g["why"] == "exited 1")

    # The cases that pin one grade for every leg are further down, with real
    # children: the codec is forced in `run_one`, so they have to go through
    # `sweep`.

    g = grade(live, None, "did not finish within 300s")
    check("g6 a timeout is a NAMED failure, not a wait - neither old copy had "
          "one, so a hung suite and a slow machine printed the same nothing: "
          "%r" % (g,),
          (not g["ok"]) and "did not finish" in g["why"])

    n = cases_in("part one: 2/2 cases passed\nALL PASS: 41/41 cases passed\n")
    check("c0 the count comes from the LAST contract line, matching CI's "
          "`tail -1 | grep`: a per-section line before the total must not be "
          "what gets counted (got %r, and 2 would mean the first)" % (n,),
          n == 41)

    check("c1 no contract reads as NO CLAIM (None), which is what g1 turns into "
          "a failure - if this returned 0 the two would be the same answer",
          cases_in("nothing here") is None)

    found = sweep_files()
    # RECURSION IS PROVEN ON A TREE OF ITS OWN: the real swept directories are flat
    # now that the plugin's nested domains are not among them, so a real tree could
    # no longer tell a recursive walk from a flat glob.
    _d_root = tempfile.mkdtemp(prefix="sweep-discovery-")
    try:
        for _rel in ("tests/test_flat" + _ext, "tests/deep/er/test_nested" + _ext,
                     "tools/lints/_not_swept" + _ext):
            os.makedirs(os.path.dirname(os.path.join(_d_root, _rel)), exist_ok=True)
            with open(os.path.join(_d_root, _rel), "w") as _fh:
                _fh.write("\n")
        _nested = sweep_files(_d_root)
        # The exclusion list asked about the FIXTURE: its paths are relative to the
        # fixture, never to the repository this suite runs in.
        _d_else = _output_lints.suite_elsewhere_paths(_d_root)
    finally:
        shutil.rmtree(_d_root, ignore_errors=True)
    check("d0 discovery is RECURSIVE and reaches files in subdirectories - a "
          "flat glob is how CI's old loop silently stopped running a whole "
          "directory: %r, over a real walk that found %d files"
          % (_nested, len(found)),
          "tests/deep/er/test_nested" + _ext in _nested
          and "tests/test_flat" + _ext in _nested and len(found) > 100)

    check("d0b the exclusion list is rooted at the repository it is asked about: "
          "a development module that exists only in a fixture repo is left out "
          "of that fixture's sweep, and the fixture's list holds no path "
          "climbing out of it (rooting the walk at THIS repo relpaths across "
          "drives on Windows and yields `../` paths on posix): %r, list %r"
          % ("tools/lints/_not_swept" + _ext in _nested, _d_else),
          "tools/lints/_not_swept" + _ext not in _nested
          and "tools/lints/_not_swept" + _ext in _d_else
          and not [p for p in _d_else if p.startswith("..")])

    check("d1 the list is sorted and carries no duplicate, so two green runs "
          "produce byte-identical logs and a path is swept once",
          found == sorted(found) and len(found) == len(set(found)))

    _elsewhere = set(_output_lints.suite_elsewhere_paths())
    check("d2 the sweep runs no shipped module and none of the development modules "
          "whose cases live in tests/: nothing under the plugin, `tools/lints/`, "
          "`tools/demo/` or either benchmark is listed, and the suites and tools "
          "that DO carry a suite still are - a path left in would be graded for a "
          "contract it never prints",
          not [p for p in found if p.startswith("plugins/")]
          and not [p for p in found if p in _elsewhere]
          and "tools/sweep-selftests.py" in found
          and "tests/test__output.py" in found)

    check("d3 ...and what it leaves out is real and spelled the way discovery spells "
          "paths, which is the assertion that the two agree rather than merely look "
          "alike: every omitted path exists, and none of them is in the walk (%d "
          "omitted)" % (len(_elsewhere),),
          _elsewhere and all(os.path.isfile(os.path.join(REPO, p)) for p in _elsewhere)
          and "tools/lints/_deps.py" in _elsewhere and not (_elsewhere & set(found)))

    check("j0 worker count leaves two cores and never drops below one, so a "
          "single-core runner still runs",
          default_jobs(14, {}) == 12 and default_jobs(1, {}) == 1
          and default_jobs(2, {}) == 1)
    # A LITERAL, for the reason se0w's is.
    _um = {"AUDIT_GATE_UNATTENDED": "true"}
    check("jm1 the unattended mark of a drive's gate run takes every core with "
          "CI unset, and moves nothing else CI=true does: no runner, no "
          "deadline: %r" % ((default_jobs(14, _um), on_ci(_um),
                             sweep_deadline(_um)),),
          default_jobs(14, _um) == 14 and not on_ci(_um)
          and sweep_deadline(_um) is None)
    # THE SECOND DIRECTION: jm1 passes against a read of the name's presence.
    check("jm2 ...and a mark that does not say true leaves two cores",
          default_jobs(14, {"AUDIT_GATE_UNATTENDED": ""}) == 12
          and default_jobs(14, {"AUDIT_GATE_UNATTENDED": "false"}) == 12)
    _um_amb = ambient_env({"AUDIT_GATE_UNATTENDED": "true", "PATH": "/bin"})
    check("se0u the unattended mark is dropped from what a child is handed, so "
          "no suite's own sweep or gate run reads this run's: %r"
          % (sorted(_um_amb),),
          "AUDIT_GATE_UNATTENDED" not in _um_amb
          and _um_amb.get("PATH") == "/bin")

    v = _flag_value(["--jobs", "4"], "--jobs", 99)
    w = _flag_value(["--jobs=4"], "--jobs", 99)
    check("f0 both flag spellings read the same value and the fallback survives "
          "an empty argv",
          v == "4" and w == "4" and
          _flag_value([], "--jobs", 99) == 99)

    buf = io.StringIO()
    code = render([grade(live, 0, "1/1 cases passed\n"),
                   grade("tools/lints/_deps.py", 1, "boom\n")], 4,
                  stream=buf)
    text = buf.getvalue()
    check("r0 a red render exits 1, names the file twice (table and summary), "
          "reproduces the child's output IN FULL, and ends with the counts "
          "so `tail -12` of a failed step is the useful part",
          code == 1 and text.count("FAIL") == 2
          and "boom" in text and text.rstrip().endswith("%d cases" % 1))

    buf = io.StringIO()
    code = render([grade(live, 0, "5/5 cases passed\n")], 4, stream=buf)
    check("r1 a green render exits 0, says FAIL nowhere, and still prints the "
          "count - so 'all ok' and 'nothing ran' cannot read the same",
          code == 0 and "FAIL" not in buf.getvalue()
          and ("%d cases" % 5) in buf.getvalue())
    buf = io.StringIO()
    render([grade(live, 0, "5/5 cases passed\n")], 4, stream=buf)
    check("r2 the summary line says how many files were ok and how many cases ran, "
          "and carries no `migrated` clause - there is no such class to count, and "
          "the gate runner reads the line with that clause optional: %r"
          % (buf.getvalue().splitlines()[-1],),
          buf.getvalue().splitlines()[-1] == "%d/%d files ok, %d cases" % (1, 1, 5)
          and "migrated" not in buf.getvalue())

    # -- render_quiet prints failures and totals, never a passing file --------
    _rows_mix = [grade(live, 0, "1/1 cases passed\n"),
                 grade("tools/lints/_deps.py", 1, "boom\n")]
    buf_rq = io.StringIO()
    code_rq = render_quiet(_rows_mix, 4, stream=buf_rq)
    text_rq = buf_rq.getvalue()
    check("rq0 THE QUIET FORM matches the LOUD FORM (r0) on the VERDICT - the "
          "same exit code, the failing file's own header, its output IN "
          "FULL, and the final counts - because a quiet run is a second "
          "spelling of the same run and not a second run: %r" % (text_rq,),
          code_rq == 1 and "FAIL" in text_rq and "boom" in text_rq
          and text_rq.rstrip().endswith("%d cases" % 1))
    check("rq1 ...and drops the PASSING file's own inventory line, which is "
          "the whole of what this form is for: %r" % (text_rq,),
          live not in text_rq)

    buf_rq_green = io.StringIO()
    render_quiet([grade(live, 0, "5/5 cases passed\n")], 4,
                 stream=buf_rq_green)
    check("rq2 a wholly green quiet render names no file at all - not even the "
          "one that passed - and still prints the count, so a caller reading "
          "only this output can still tell 'nothing failed' from 'nothing "
          "ran': %r" % (buf_rq_green.getvalue(),),
          live not in buf_rq_green.getvalue()
          and "FAIL" not in buf_rq_green.getvalue()
          and ("%d cases" % 5) in buf_rq_green.getvalue())

    buf_rq_two = io.StringIO()
    render_quiet(_rows_mix, 4, stream=buf_rq_two)
    check("rq3 the quiet form's summary line is the loud form's: the gate runner "
          "reads one spelling of it: %r" % (buf_rq_two.getvalue().splitlines()[-1],),
          buf_rq_two.getvalue().splitlines()[-1]
          == "%d/%d files ok, %d cases" % (1, 2, 1))

    # -- the scratch-directory rule, without a subprocess ----------------------
    g = grade(live, 0, "ALL PASS: 9/9 cases passed\n",
              debris=["working directory: left behind: probe-fixture-a1b2"])
    check("h0 a suite that exits 0, prints the contract AND changed the "
          "directory it ran in is RED, and the row NAMES what it left - the "
          "row this runner could not produce while every child ran in the "
          "repository root: %r" % (g,),
          (not g["ok"]) and "probe-fixture-a1b2" in g["why"]
          and "wrote outside the fixtures" in g["why"])

    g = grade("tools/lints/_deps.py", 0, "ALL PASS: 1/1 cases passed\n",
              debris=["working directory: DELETED left-by-the-runner, which was "
                      "there before it ran"])
    check("h1 ...and every file is graded by the same rule, a pointer-only one "
          "included - a file does not stop leaking because its cases live "
          "elsewhere: %r" % (g,),
          (not g["ok"]) and "DELETED" in g["why"])

    # -- the home directory, which is the second watched one ------------
    _where = os.path.join("SOMEWHERE", "else")
    _pinned = home_env(_where)
    _needed = set(["HOME", "USERPROFILE", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                   "XDG_CACHE_HOME", "XDG_STATE_HOME", "HOMEDRIVE", "HOMEPATH"])
    # NAMED HERE rather than read off HOME_VARS: a case that asserts the table
    # against itself passes whatever the table says, including a table that lost
    # every XDG entry. These are the lookups that must be closed, written out.
    check("hv0 every name a home lookup reads is pinned and not just HOME - the "
          "XDG roots are set independently on linux, USERPROFILE is what windows "
          "reads, and git for windows joins HOMEDRIVE with HOMEPATH by hand, so "
          "any one left alone walks straight past the watched directory: %r"
          % (sorted(_pinned),),
          _needed.issubset(set(_pinned))
          and all(_pinned[n] == _where for n in HOME_VARS)
          and os.path.join(_pinned["HOMEDRIVE"], _pinned["HOMEPATH"]) == _where)

    # -- the rest of the caller's environment -------------------------------
    _caller = {"CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_PLUGIN_ROOT": "/p",
               "CLAUDECODE": "1", "AUDIT_LOCK_TOKENS": "t",
               "PATH": "/bin", "MY_CLAUDE_NOTE": "kept", "CLAUDEX_NOTE": "kept",
               "GIT_CONFIG_NOSYSTEM": "0"}
    _before = dict(_caller)
    _amb = ambient_env(_caller)
    check("se0 the session family is dropped by PREFIX and the names outside "
          "it by name, so a member the harness adds later is dropped without a "
          "list growing: %r" % (sorted(_amb),),
          not any(k in _amb for k in ("CLAUDE_CODE_SESSION_ID",
                                      "CLAUDE_PLUGIN_ROOT", "CLAUDECODE",
                                      "AUDIT_LOCK_TOKENS")))
    # se1 IS THE SECOND DIRECTION: se0 passes against a filter that drops
    # everything, or one that matches the prefix anywhere in a name.
    check("se1 ...and nothing else is: a name that merely CONTAINS the prefix, "
          "or starts with the prefix minus its separator, passes through with "
          "PATH: %r" % (_amb,),
          _amb.get("PATH") == "/bin" and _amb.get("MY_CLAUDE_NOTE") == "kept"
          and _amb.get("CLAUDEX_NOTE") == "kept")
    # NAMED HERE as a literal, not read back off SESSION_NAMES: a case asserting
    # the table against itself passes a table that lost the name.
    _ws_amb = ambient_env({"AUDIT_WRITER_SESSION": "writer", "PATH": "/bin"})
    check("se0w the runner's writer-session marker is dropped too, so a sweep typed "
          "from inside a writer session hands no suite a writer's verdict: %r"
          % (sorted(_ws_amb),),
          "AUDIT_WRITER_SESSION" not in _ws_amb and _ws_amb.get("PATH") == "/bin")
    # A LITERAL here too, for the reason se0w's is.
    _do_amb = ambient_env({"AUDIT_DRIVE_ORIGIN": "owner-prompt", "PATH": "/bin"})
    check("se0d the drive's origin mark is dropped too, so a sweep started by a "
          "drive the owner typed hands no suite that origin: %r"
          % (sorted(_do_amb),),
          "AUDIT_DRIVE_ORIGIN" not in _do_amb and _do_amb.get("PATH") == "/bin")
    _ss_amb = ambient_env({"AUDIT_SESSION_SUBJECT": "P9.1", "PATH": "/bin"})
    check("se0s the session subject is dropped too, so a sweep typed inside a "
          "task's session attributes no suite's calls to that task: %r"
          % (sorted(_ss_amb),),
          "AUDIT_SESSION_SUBJECT" not in _ss_amb and _ss_amb.get("PATH") == "/bin")
    check("se2 git's system config is switched off and identity guessing refused "
          "OVER whatever the caller carried, and no branch or identity is "
          "supplied in their place: %r"
          % (dict((k, v) for k, v in _amb.items() if k.startswith("GIT_")),),
          _amb.get("GIT_CONFIG_NOSYSTEM") == "1"
          and _amb.get("GIT_CONFIG_KEY_0") == "user.useConfigOnly"
          and _amb.get("GIT_CONFIG_VALUE_0") == "true"
          and not any(k in _amb for k in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
                                          "GIT_COMMITTER_NAME",
                                          "GIT_COMMITTER_EMAIL"))
          and "init.defaultBranch" not in _amb.values())
    check("se3 ...and the caller's mapping is left as it was, because it is the "
          "process environment every thread of the sweep shares",
          _caller == _before)

    _ident = dict((n, "x") for n in GIT_IDENTITY_NAMES)
    _ident.update({"GIT_DIR": "/r/.git", "GIT_TERMINAL_PROMPT": "0"})
    _amb = ambient_env(_ident)
    # NAMED HERE rather than read off GIT_IDENTITY_NAMES, as hv0 does for the home
    # table: a case asserting the tuple against itself passes a tuple that lost
    # half its members.
    check("se4 every identity name in git's own list is dropped when the caller "
          "exports it: %r" % (sorted(_amb),),
          not any(k in _amb for k in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
                                      "GIT_AUTHOR_DATE", "GIT_COMMITTER_NAME",
                                      "GIT_COMMITTER_EMAIL", "GIT_COMMITTER_DATE",
                                      "EMAIL")))
    # se5 IS THE SECOND DIRECTION of se4: a filter over the whole `GIT_` prefix
    # passes se4 and takes the repository a caller pointed at with it.
    check("se5 ...and a GIT_ name that is not identity is left alone: %r"
          % (dict((k, v) for k, v in _amb.items()
                  if k in ("GIT_DIR", "GIT_TERMINAL_PROMPT")),),
          _amb.get("GIT_DIR") == "/r/.git"
          and _amb.get("GIT_TERMINAL_PROMPT") == "0")

    # THE CALLER CARRIES A CONFIG SET OF ITS OWN, through the same protocol: a
    # higher count, an index the runner also writes holding the opposite value, and
    # an index past the runner's count. A runner that only overwrites leaves that
    # last pair in the child, where any suite that appends to the count reads it.
    _cfg = {"PATH": "/bin", "GIT_CONFIG_COUNT": "6",
            "GIT_CONFIG_KEY_1": "maintenance.auto", "GIT_CONFIG_VALUE_1": "true",
            "GIT_CONFIG_KEY_5": "core.hooksPath", "GIT_CONFIG_VALUE_5": "/caller"}
    _amb = ambient_env(_cfg)
    _gitcfg = dict((k, v) for k, v in _amb.items()
                   if k.startswith("GIT_CONFIG_") and k != "GIT_CONFIG_NOSYSTEM")
    try:
        _count = int(_amb.get("GIT_CONFIG_COUNT", ""))
    except ValueError:
        _count = -1
    _settings = [(_amb.get("GIT_CONFIG_KEY_%d" % (i,)),
                  _amb.get("GIT_CONFIG_VALUE_%d" % (i,)))
                 for i in range(max(_count, 0))]
    _encoded = set(["GIT_CONFIG_COUNT"]) | set(
        "GIT_CONFIG_%s_%d" % (part, i) for part in ("KEY", "VALUE")
        for i in range(max(_count, 0)))
    _keys = [k for k, _ in _settings]
    # NAMED HERE rather than read off GIT_ENV, as hv0 and se4 do: a case asserting
    # the table against itself passes a table that lost the two keys. COUNTED, not
    # found - a set where `maintenance.auto` appears twice is one git resolves by
    # whichever index comes last.
    check("every sweep child's environment carries maintenance.auto=false and "
          "gc.auto=0 through GIT_CONFIG_COUNT, so no git process in any suite "
          "spawns detached maintenance, and the isolation documents name the "
          "family (gm0 the runner's set is the whole of the protocol a child "
          "sees - both keys once each beside the identity refusal, the count "
          "covering exactly them, and none of the caller's pairs left over): %r"
          % (_gitcfg,),
          _keys.count("maintenance.auto") == 1 and _keys.count("gc.auto") == 1
          and ("maintenance.auto", "false") in _settings
          and ("gc.auto", "0") in _settings
          and ("user.useConfigOnly", "true") in _settings
          and set(_gitcfg) == _encoded)

    # A fixture, NOT this file: `run_one` appends `--selftest`, so pointing it at
    # this module would have it run its own suite, which runs this case, which
    # spawns it again. Written that way first; a hermetic child is both safe and a
    # sharper test, because the expected output is chosen rather than incidental.
    # NO `.py` SUFFIX on the fixture, deliberately. `_refs.tool_basename_drift()`
    # holds that every `.py` basename literal under `tools/` must name a file that
    # exists, and it scans prose and code alike with no exception list - a rule
    # worth keeping, because stale prose misleads a reader as far as a stale argv
    # misleads a process. A fixture this file CREATES is not a reference to a repo
    # script, and `sys.executable <path>` does not care about the extension, so the
    # honest fix is a name that makes no claim rather than an exemption.
    #
    # AND THE WORK DIRECTORY IS REMOVED IN A `finally`. This block used to
    # end with a bare `mkdtemp()` and no cleanup, so the runner that now refuses a
    # leaking suite was itself one of the leaking files.
    work = tempfile.mkdtemp(prefix="sweep-selftest-")

    def _fixture(name, body):
        """One child script, written and handed back by absolute path."""
        path = os.path.join(work, name)
        write_file(path, body)
        return path

    _CONTRACT_LINE = "sys.stdout.write('fixture: 1/1 cases passed\\n')\n"
    try:
        child = _fixture("fixture_child",
                         "import sys\n"
                         "sys.stdout.write('fixture: 4/4 cases passed\\n')\n")
        ran = run_one(child, timeout=30)
        check("x0 run_one really starts a child and captures its stream, and the "
              "grader reads the child's OWN number back out - so the impure half "
              "is exercised and 4 could not have come from anywhere else "
              "(exit %r, read %r)" % (ran["code"], cases_in(ran["output"])),
              ran["code"] == 0 and cases_in(ran["output"]) == 4)

        write_file(child, "import sys; sys.exit(3)\n")
        ran = run_one(child, timeout=30)
        check("x0b ...and the child's exit code is carried through unchanged "
              "rather than collapsed to 0/1, which is what makes g4's message "
              "name a real number (got %r)" % (ran["code"],),
              ran["code"] == 3)

        missing = os.path.join(work, "sweep-no-such-file-xyz")
        ran = run_one(missing, timeout=5)
        check("x1 a file that cannot run reports a failure rather than an empty "
              "green row (code %r)" % (ran["code"],),
              ran["code"] != 0)

        # THE EXACT LEAK SHAPE: a `mkdtemp` with no cleanup, in a child that
        # otherwise passes. It leaks into `TMPDIR`, not into the cwd, which is why
        # an empty working directory on its own would report this as clean.
        leaks = _fixture("fixture_leaks",
                         "import sys, tempfile\n"
                         "tempfile.mkdtemp(prefix='probe-fixture-')\n"
                         + _CONTRACT_LINE)
        ran = run_one(leaks, timeout=30)
        check("x2 a child that exits 0 and prints the contract but leaves a "
              "fixture in TMPDIR is reported, the finding names what was left "
              "AND which of the two watched directories it landed in - ONE "
              "finding, so a checker that also invented one about the planted "
              "file, or one about the untouched home directory, would not read "
              "as this: %r" % (ran["debris"],),
              ran["code"] == 0 and len(ran["debris"]) == 1
              and ran["debris"][0].startswith("working directory: ")
              and "probe-fixture-" in ran["debris"][0])

        # The DESTRUCTIVE half, which is the sharper one: a directory judged only
        # by what appeared in it calls this run spotless.
        kills = _fixture("fixture_destroys",
                         "import os, sys\n"
                         "os.remove(os.path.join(os.getcwd(), %r))\n" % (SENTINEL,)
                         + _CONTRACT_LINE)
        ran = run_one(kills, timeout=30)
        check("x2b a child that DELETES the file that was already in the "
              "directory is reported, and says so in words that cannot be "
              "confused with a leak - a deletion and a leak are not one repair: %r"
              % (ran["debris"],),
              ran["code"] == 0 and len(ran["debris"]) == 1
              and "DELETED" in ran["debris"][0]
              and "left behind" not in ran["debris"][0])

        edits = _fixture("fixture_rewrites",
                         "import io, os, sys\n"
                         "io.open(os.path.join(os.getcwd(), %r), 'wb')" % (SENTINEL,)
                         + ".write(b'clobbered')\n"
                         + _CONTRACT_LINE)
        ran = run_one(edits, timeout=30)
        check("x2c ...and one that REWRITES it in place is reported too, which "
              "a check comparing only the list of names cannot see: %r"
              % (ran["debris"],),
              ran["code"] == 0 and len(ran["debris"]) == 1
              and "REWROTE" in ran["debris"][0])

        # x2d LOOKS VACUOUS AND IS THE SECOND-DIRECTION CASE. Every case above
        # passes against a `scratch_debris` that reports EVERYTHING - including the
        # file this runner plants itself - and that version turns the whole tree
        # red for nothing. This is the only case that fails when the guard becomes
        # unconditional, and it is what the ALLOW row in `tools/prove-gates.py`
        # weakens `strays` to prove.
        quiet = _fixture("fixture_quiet", "import sys\n" + _CONTRACT_LINE)
        ran = run_one(quiet, timeout=30)
        check("x2d a child that touches nothing produces NO finding, in EITHER "
              "watched directory, so neither planted file is read as the "
              "child's debris: %r" % (ran["debris"],),
              ran["code"] == 0 and ran["debris"] == [])

        # -- the channel TMPDIR pinning alone cannot see ------------------
        # THE CHILD WRITES ONLY IF THE HOME IT WAS HANDED CARRIES THE PLANTED
        # FILE, and that guard is not caution - it is what makes this case safe to
        # run. A fixture that wrote to `~` unconditionally would litter a real home
        # directory on exactly the run where the pin FAILED, which is the run this
        # case exists to catch. Written this way it goes red instead, because a
        # child that found somebody's real home writes nothing and leaves no
        # debris to report.
        homer = _fixture("fixture_home_leak",
                         "import os, sys\n"
                         "h = os.path.expanduser('~')\n"
                         "if os.path.isfile(os.path.join(h, %r)):\n" % (SENTINEL,)
                         + "    os.mkdir(os.path.join(h, 'dot-claude-probe'))\n"
                         + _CONTRACT_LINE)
        ran = run_one(homer, timeout=30)
        check("x5 a child that writes an absolute path under `~` is reported, "
              "and the finding names the HOME channel rather than the working "
              "one - the leak an empty cwd and a pinned TMPDIR both miss, and "
              "the one this product invites because its state lives there: %r"
              % (ran["debris"],),
              ran["code"] == 0 and len(ran["debris"]) == 1
              and ran["debris"][0].startswith("home directory: ")
              and "dot-claude-probe" in ran["debris"][0])

        # The same rule through a DIFFERENT variable, because HOME is not the only
        # name a config lookup reads and a version that pinned only HOME would pass
        # x5 for ever while leaving this wide open on linux.
        xdg = _fixture("fixture_xdg_leak",
                       "import os, sys\n"
                       "d = os.environ.get('XDG_CONFIG_HOME') or ''\n"
                       "if d and os.path.isfile(os.path.join(d, %r)):\n"
                       % (SENTINEL,)
                       + "    os.mkdir(os.path.join(d, 'audit-probe'))\n"
                       + _CONTRACT_LINE)
        ran = run_one(xdg, timeout=30)
        check("x6 ...and a child that resolves its config directory through "
              "XDG_CONFIG_HOME instead lands in the same watched directory: a "
              "lookup pinned by one variable and not the others is a lookup that "
              "finds the real home on the platform that reads the other one: %r"
              % (ran["debris"],),
              ran["code"] == 0 and len(ran["debris"]) == 1
              and ran["debris"][0].startswith("home directory: ")
              and "audit-probe" in ran["debris"][0])

        # The interpreter's own writes, which are NOT the suite's. macOS's system
        # python puts a shadow bytecode cache under the HOME it is handed for every
        # script it runs, so without this pin a suite that started a grandchild
        # named `python3` was convicted of a leak it did not commit - and the
        # alternative, an exemption for one platform's spelling of a cache
        # directory, has a premise that would need re-checking on every other.
        pyc = _fixture("fixture_pycache",
                       "import os, sys\n"
                       "for k, v in (('prefix', sys.pycache_prefix),\n"
                       "             ('home', os.path.expanduser('~')),\n"
                       "             ('cwd', os.getcwd())):\n"
                       "    sys.stdout.write('%s=%s\\n' % (k, v))\n"
                       + _CONTRACT_LINE)
        ran = run_one(pyc, timeout=30)
        _seen = dict(line.split("=", 1) for line in ran["output"].splitlines()
                     if "=" in line)
        check("x7 the child's bytecode cache is pinned OUTSIDE both watched "
              "directories, so an interpreter that writes one under the home it "
              "is given cannot be read as the suite having leaked there: %r"
              % (_seen,),
              ran["code"] == 0 and _seen.get("prefix") not in (None, "", "None")
              and not _seen["prefix"].startswith(_seen["home"])
              and not _seen["prefix"].startswith(_seen["cwd"]))

        # -- what a child inherits that is not a directory -----------------
        # THE SESSION IS PLANTED, not read off this process: CI's runners carry
        # none of it, so a case that relied on the caller's own environment would
        # pass there against a runner that filters nothing. `GIT_CONFIG_NOSYSTEM`
        # is planted as "0" so a runner that merely passes the caller's value
        # through reads differently from one that pins it. The pass-through name is
        # chosen to CONTAIN the prefix without starting with it, which is what a
        # filter matching anywhere in the name would wrongly drop.
        envprobe = _fixture("fixture_env",
                            "import json, os, subprocess, sys\n"
                            "r = subprocess.run(['git', 'var', "
                            "'GIT_COMMITTER_IDENT'], stdout=subprocess.PIPE, "
                            "stderr=subprocess.PIPE)\n"
                            "e = os.environ\n"
                            "sys.stdout.write('ENV=' + json.dumps({\n"
                            "    'session': sorted(k for k in e if "
                            "k.startswith('CLAUDE') or k == 'AUDIT_LOCK_TOKENS'),\n"
                            "    'identity': sorted(k for k in e if k in %r),\n"
                            % (list(GIT_IDENTITY_NAMES),)
                            + "    'prompt': e.get('GIT_TERMINAL_PROMPT'),\n"
                            "    'writer': e.get('AUDIT_WRITER_SESSION'),\n"
                            "    'origin': e.get('AUDIT_DRIVE_ORIGIN'),\n"
                            "    'subject': e.get('AUDIT_SESSION_SUBJECT'),\n"
                            "    'own': subprocess.run(['git', 'var', "
                            "'GIT_AUTHOR_IDENT'], stdout=subprocess.PIPE, "
                            "stderr=subprocess.PIPE, env=dict(e, "
                            "GIT_AUTHOR_NAME='Own Fixture', "
                            "GIT_AUTHOR_EMAIL='own@fixture.invalid'))"
                            ".stdout.decode('utf-8', 'replace'),\n"
                            "    'nosystem': e.get('GIT_CONFIG_NOSYSTEM'),\n"
                            "    'ident': r.returncode,\n"
                            "    'kept': e.get('SWEEP_CLAUDE_PROBE'),\n"
                            "    'path': e.get('PATH'),\n"
                            "    'home': os.path.expanduser('~'),\n"
                            "    'tmp': os.path.realpath(e.get('TMPDIR') or ''),\n"
                            "    'cwd': os.path.realpath(os.getcwd())}) + '\\n')\n"
                            + _CONTRACT_LINE)
        _planted = dict(os.environ)
        _planted.update({"CLAUDE_CODE_SESSION_ID": "sweep-probe-session",
                         "CLAUDE_PID": str(os.getpid()),
                         "CLAUDECODE": "1",
                         "AUDIT_LOCK_TOKENS": "sweep-probe-token",
                         "AUDIT_WRITER_SESSION": "writer",
                         "AUDIT_DRIVE_ORIGIN": "owner-prompt",
                         "AUDIT_SESSION_SUBJECT": "P9.1",
                         "GIT_CONFIG_NOSYSTEM": "0",
                         "SWEEP_CLAUDE_PROBE": "kept",
                         "GIT_TERMINAL_PROMPT": "0"})
        # EVERY IDENTITY NAME IS EXPORTED BY THE CALLER, which is the developer
        # this case is about. x10 therefore reads a refused GUESS only when the
        # exported identity was dropped first - a runner that passes it through
        # turns x10 red beside x12, and that is the class, not a confusion of it.
        _planted.update(dict((n, "sweep-probe-%s@ambient.invalid" % (n.lower(),))
                             for n in GIT_IDENTITY_NAMES
                             if not n.endswith("_DATE")))
        _planted.update({"GIT_AUTHOR_DATE": "@1700000000 +0000",
                         "GIT_COMMITTER_DATE": "@1700000000 +0000"})
        ran = run_one(envprobe, timeout=30, environ=_planted)
        _env = {}
        for line in ran["output"].splitlines():
            if line.startswith("ENV="):
                _env = json.loads(line[len("ENV="):])
        # What the messages print: the report without PATH, which is long and is
        # compared rather than read - or, when the child reported nothing, what it
        # printed instead, so a dead child is not a row of empty dicts.
        _shown = (dict((k, v) for k, v in _env.items() if k != "path")
                  if _env else ran["output"][-400:])
        check("x8 a child sees NONE of the Claude session it was typed from - the "
              "prefix family, the harness marker and a lock holder's tokens - "
              "which the lock and journal code otherwise read as a live holder "
              "and an actor that a bare runner never has: %r" % (_shown,),
              ran["code"] == 0 and bool(_env) and _env.get("session") == [])
        # A SWEEP TYPED FROM INSIDE A WRITER SESSION the runner started carries
        # that session's mark, and every hook a suite starts reads it and answers
        # as it does for a writer - so an owner-prompt or orchestrator case would
        # go red on the caller's environment, never on the code.
        check("x8w ...nor the writer-session marker the caller exported, which a "
              "hook the suite starts would read as a runner-started writer "
              "session: %r" % (_env.get("writer", "<no report>"),),
              ran["code"] == 0 and bool(_env) and "writer" in _env
              and _env.get("writer") is None)
        check("x8d ...nor the drive's origin mark, which every journal row a suite "
              "writes would read as the actor of a drive: %r"
              % (_env.get("origin", "<no report>"),),
              ran["code"] == 0 and bool(_env) and "origin" in _env
              and _env.get("origin") is None)
        check("x8s ...nor the session subject, which a hook the suite starts would "
              "read as the task its calls belong to: %r"
              % (_env.get("subject", "<no report>"),),
              ran["code"] == 0 and bool(_env) and "subject" in _env
              and _env.get("subject") is None)
        check("x9 ...git's SYSTEM config is switched off in the child, overriding "
              "the value the caller carried, so a default branch the host's git "
              "pins cannot reach a suite: %r" % (_env.get("nosystem"),),
              bool(_env) and _env.get("nosystem") == "1")
        check("x10 ...and git refuses to GUESS an identity: with no configured "
              "user a child's `git var GIT_COMMITTER_IDENT` fails as it does on a "
              "runner, instead of answering with the host name: exit %r"
              % (_env.get("ident"),),
              bool(_env) and _env.get("ident") not in (None, 0))
        check("x12 ...and an identity the caller EXPORTS does not reach the child "
              "either - every name git's own documentation lists for a commit's "
              "identity is absent, so a suite that commits without configuring "
              "one cannot borrow the developer's: %r" % (_env.get("identity"),),
              bool(_env) and _env.get("identity") == [])
        # x13 AND x14 ARE THE SECOND DIRECTION of x12. A filter over every `GIT_*`
        # name passes x12 and takes `GIT_DIR` and its neighbours with it; a filter
        # applied to what a SUITE builds for its own child would break every
        # fixture that commits with an identity it set itself.
        check("x13 ...while a GIT_ name that is not identity still passes through "
              "from the caller: GIT_TERMINAL_PROMPT=%r" % (_env.get("prompt"),),
              bool(_env) and _env.get("prompt") == "0")
        check("x14 ...and an identity a child sets for ITS OWN child reaches it - "
              "only what the sweep inherits is filtered: %r" % (_env.get("own"),),
              bool(_env) and "Own Fixture <own@fixture.invalid>"
              in (_env.get("own") or ""))
        # x11 IS THE SECOND DIRECTION: every case above passes against a runner
        # that hands the child an EMPTY environment, which would kill every suite
        # that shells out by name. It is also the one that fails when the filter
        # matches the prefix anywhere in a name rather than at its start.
        # PATH is the caller's whole, behind the one directory of shadowed CLIs
        # the runner puts first (`shadow_env`): the caller's entries pass through
        # in their order, and nothing but that one directory is added.
        _path_parts = (_env.get("path") or "").split(os.pathsep, 1)
        _path_kept = (len(_path_parts) == 2
                      and _path_parts[1] == os.environ.get("PATH")
                      and os.path.basename(_path_parts[0]).startswith("sc-"))
        check("x11 ...while everything else still reaches the child: the caller's "
              "PATH behind the runner's shadow directory and a name that merely "
              "contains the prefix pass through, and the cwd, TMPDIR and home "
              "isolation are still in force (PATH kept: %r): %r"
              % (_path_kept, _shown),
              bool(_env) and _env.get("kept") == "kept" and _path_kept
              and _env.get("tmp") == _env.get("cwd")
              and _env.get("home") not in (None, os.path.expanduser("~"),
                                           _env.get("cwd")))

        # -- background maintenance, asked of the git the child really runs -----
        # A SUITE THAT CALLS BARE GIT, with no shared fixture prefix: the class the
        # runner's own setting exists for, since a prefix only reaches the suites
        # that use it. The commit is traced and the spawn counted off git's own
        # `run_command:` line, once per commit. The deny twin runs the same commit
        # with the runner's config set taken out again and
        # `maintenance.autoDetach=false`, so the one maintenance run it is expected
        # to start runs in the foreground and is finished before its repository is
        # removed - a detached one would outlive the fixture, which is the very
        # thing being switched off.
        maint = _fixture(
            "fixture_maint",
            "import json, os, shutil, subprocess, sys, tempfile\n"
            "def spawns(env, extra):\n"
            "    root = tempfile.mkdtemp(prefix='gm-')\n"
            "    wt = os.path.join(root, 'wt')\n"
            "    trace = os.path.join(root, 'trace')\n"
            "    git = ['git', '-c', 'user.name=Fixture', '-c',\n"
            "           'user.email=fixture@fixture.invalid', '-c',\n"
            "           'commit.gpgsign=false'] + extra\n"
            "    try:\n"
            "        subprocess.run(['git', 'init', '-q', wt], env=env, check=True)\n"
            "        with open(os.path.join(wt, 'a'), 'w') as fh:\n"
            "            fh.write('a')\n"
            "        subprocess.run(git + ['-C', wt, 'add', 'a'], env=env,\n"
            "                       check=True)\n"
            "        subprocess.run(git + ['-C', wt, 'commit', '-qm', 'a'],\n"
            "                       env=dict(env, GIT_TRACE=trace), check=True)\n"
            "        with open(trace, encoding='utf-8', errors='replace') as fh:\n"
            "            return sum(1 for line in fh if\n"
            "                       'run_command: git maintenance run' in line)\n"
            "    finally:\n"
            "        shutil.rmtree(root, ignore_errors=True)\n"
            "env = dict(os.environ)\n"
            "bare = dict((k, v) for k, v in env.items()\n"
            "            if k != 'GIT_CONFIG_COUNT'\n"
            "            and not k.startswith('GIT_CONFIG_KEY_')\n"
            "            and not k.startswith('GIT_CONFIG_VALUE_'))\n"
            "seen = subprocess.run(['git', 'config', '--get', 'maintenance.auto'],\n"
            "                      stdout=subprocess.PIPE, env=env)\n"
            "ver = subprocess.run(['git', '--version'], stdout=subprocess.PIPE)\n"
            "sys.stdout.write('MAINT=' + json.dumps({\n"
            "    'version': ver.stdout.decode('utf-8', 'replace').strip(),\n"
            "    'reads': seen.stdout.decode('utf-8', 'replace').strip(),\n"
            "    'with': spawns(env, []),\n"
            "    'without': spawns(bare, ['-c', 'maintenance.autoDetach=false'])})\n"
            "    + '\\n')\n"
            + _CONTRACT_LINE)
        ran = run_one(maint, timeout=60)
        _mt = {}
        for line in ran["output"].splitlines():
            if line.startswith("MAINT="):
                _mt = json.loads(line[len("MAINT="):])
        _mshown = _mt or ran["output"][-400:]
        check("gm1 ...a traced commit in a suite that calls bare git, with no "
              "shared prefix, spawns NO maintenance under the runner's "
              "environment, and that child's git reads the runner's value back "
              "through the protocol: %r" % (_mshown,),
              ran["code"] == 0 and bool(_mt) and _mt.get("with") == 0
              and _mt.get("reads") == "false")
        # gm2 IS THE SECOND DIRECTION of gm1: a trace that is never written, or a
        # match string git never prints, reads zero spawns under any environment.
        # The same commit without the runner's set must spawn exactly one.
        check("gm2 ...while the same commit with the runner's set taken out spawns "
              "exactly one, so gm1's zero is a count that could have been "
              "otherwise: %r" % (_mshown,),
              ran["code"] == 0 and bool(_mt) and _mt.get("without") == 1)

        # The WIRING, at the level that actually runs in CI. Everything above
        # proves `run_one` observes and `grade` judges; this is the only case that
        # fails if `sweep()` stops carrying the observation from one to the other.
        rows = sweep([leaks], jobs=1, repo=work, timeout=30)
        check("x3 sweep() carries the observation into the graded row - the case "
              "that fails if run_one and grade are both right and nothing hands "
              "the answer across: %r" % (rows,),
              len(rows) == 1 and not rows[0]["ok"]
              and "probe-fixture-" in rows[0]["why"])
    finally:
        # THE SAME HELPER `run_one` USES, so this file holds one answer to "remove
        # a directory" rather than two. Nothing here is read-only today; a second
        # spelling beside the first is how that stops being true unnoticed.
        remove_tree(work)

    # A REAL SUITE FROM THIS TREE, end to end. The cases above are all driven by
    # fixtures this file wrote, and a hand-written fixture encodes the same
    # assumption the checker does; this one asserts the property about a file
    # somebody else maintains. It is also the case `tools/prove-gates.py` reddens
    # by planting a leak in that suite, which is what makes this guard proven
    # rather than merely seen passing.
    _real = "tests/test__cli_fmt.py"
    ran = run_one(_real, timeout=60)
    check("x4 a suite this repo actually ships leaves its scratch directory "
          "exactly as it found it (%s: exit %r, %r)"
          % (_real, ran["code"], ran["debris"]),
          ran["code"] == 0 and ran["debris"] == [])

    # -- the spaced leg ---------------------------------------------------------
    sp_work = tempfile.mkdtemp(prefix="sweep-spaced-")
    try:
        sp_holder = os.path.join(sp_work, "h")
        os.makedirs(sp_holder)
        sp_scratch, sp_interp = spaced_layout(sp_holder)
        sp_real = os.path.realpath(sp_scratch)
        sp_rel_link = os.path.relpath(sp_scratch, sp_holder)
        sp_rel_real = os.path.relpath(sp_real, os.path.realpath(sp_holder))
        check("sp1 the spaced scratch holds a space and is reached THROUGH a "
              "symlink whose target is not a suffix-extension of the link: the "
              "link spells %r and the resolved path spells %r, so a fixture "
              "that compares or rebuilds one spelling from the other is caught "
              "where `/tmp` -> `/private/tmp` would hide it"
              % (sp_rel_link, sp_rel_real),
              " " in sp_scratch and os.path.islink(os.path.dirname(sp_scratch))
              and sp_rel_link != sp_rel_real
              and not sp_real.endswith(sp_scratch)
              and sp_rel_real.split(os.sep)[0] != sp_rel_link.split(os.sep)[0])
        sp_ran = subprocess.run([sp_interp, "-c", "print(6 * 7)"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        check("sp2 the interpreter the leg hands a child sits under a directory "
              "holding a space and still starts: %r %r"
              % (sp_interp, sp_ran.stdout),
              " " in sp_interp and sp_ran.returncode == 0
              and sp_ran.stdout.strip() == b"42")

        sp_child = os.path.join(sp_work, "spaced_child")
        write_file(sp_child,
            "import os, subprocess, sys\n"
            "tmp = os.environ['TMPDIR']\n"
            "bare = subprocess.run('test -d ' + tmp, shell=True).returncode\n"
            "word = subprocess.run('test -d ' + __import__('shlex').quote(tmp),"
            " shell=True).returncode\n"
            "sys.stdout.write('TMP=' + tmp + '\\nBARE=%d\\nQUOTED=%d\\n'"
            " % (bare, word))\n"
            "sys.stdout.write('fixture: 1/1 cases passed\\n')\n")
        sp_got = dict(line.split("=", 1) for line in run_one(
            sp_child, timeout=60, spaced=True)["output"].splitlines()
            if "=" in line)
        sp_tmp = sp_got.get("TMP", "")
        # The word-splitting half is a property of a POSIX shell: on Windows
        # `shell=True` is cmd.exe, which has no `test`, so both words exit
        # non-zero and say nothing about splitting. The TMPDIR half (a space,
        # reached through the link, spelt with the platform's separator) holds
        # on every platform and is still asserted there.
        sp_posix = os.name != "nt"
        if not sp_posix:
            print("sp3: skipping the unquoted-vs-quoted shell word check on "
                  "Windows - cmd.exe has no `test` and splits words by its own "
                  "rules; the TMPDIR space-and-link half is still asserted")
        check("sp3 a child run with `spaced` sees a TMPDIR holding a space and "
              "a link, an UNQUOTED path in a shell command is a different "
              "command there (exit %s) while the quoted word names the "
              "directory (exit %s) - the defect class the leg exists to keep "
              "measured (the shell half is POSIX-only): %r"
              % (sp_got.get("BARE"), sp_got.get("QUOTED"), sp_tmp),
              " " in sp_tmp and (os.sep + "via" + os.sep) in sp_tmp
              and (not sp_posix
                   or (sp_got.get("BARE") not in (None, "0")
                       and sp_got.get("QUOTED") == "0")))

        # A TABLE OF THE CASE'S OWN, because the shipped one may be empty and
        # a case that borrowed its first row would then assert nothing.
        sp_exempt = "/".join(("tests", "absent" + ".py"))
        sp_table = {sp_exempt: "a scratch row: the file does not exist in this "
                               "scratch repository, so running it is red"}
        sp_rows = sweep([sp_exempt], jobs=1, repo=sp_work, timeout=30,
                        spaced=True, exempt=sp_table)
        sp_plain = sweep([sp_exempt], jobs=1, repo=sp_work, timeout=30,
                         exempt=sp_table)
        check("sp4 a file the spaced leg exempts is reported as exempt with its "
              "reason and is not run there (it does not exist in this scratch "
              "repository, so running it would be red), while the same path on "
              "the ordinary leg IS run: %r" % (sp_rows,),
              len(sp_rows) == 1 and sp_rows[0]["ok"]
              and sp_rows[0].get("exempt") == sp_table[sp_exempt]
              and len(sp_plain) == 1 and not sp_plain[0]["ok"])
        sp_repaired = ("tests/test__machine_paths.py",
                       "tests/test__journal_io.py",
                       "tests/test__evidence_io.py",
                       "tests/test__manifest_io.py",
                       "tests/test_audit_task.py",
                       "tests/test_stamp_verification.py",
                       "tests/_harness.py")
        check("sp6 the spaced leg runs the scrub, stamp-verification and "
              "harness suites - the machine-path scrub, NODE_OPTIONS reading "
              "and the harness fixtures read a path holding a space as one "
              "path, so no row excuses them: %r"
              % (sorted(set(sp_repaired) & set(SPACED_EXEMPT)),),
              not set(sp_repaired) & set(SPACED_EXEMPT))
        sp_swept = set(sweep_files())
        check("sp5 every exemption names a file the sweep reaches and carries a "
              "reason, so a row cannot outlive its file or excuse it silently: "
              "%r" % (sorted(set(SPACED_EXEMPT) - sp_swept),),
              set(SPACED_EXEMPT) <= sp_swept
              and all(len(r) > 40 for r in SPACED_EXEMPT.values()))
    finally:
        remove_tree(sp_work)

    # -- one grade for every leg, read through real children -------------------
    # A fixture repository of its own: `sweep` joins `repo` with each path, and
    # these paths name files that exist only here. Every child reports the codec
    # its stdout really has and the TMPDIR it was handed, so a case can tell a
    # condition that reached the child from one that was only asked for.
    en_work = tempfile.mkdtemp(prefix="sweep-codec-")
    try:
        def _en(rel, body):
            """One child under the fixture repository, by repo-relative path."""
            path = os.path.join(en_work, *rel.split("/"))
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            write_file(path, body)
            return rel

        _says = ("import os, sys\n"
                 "sys.stdout.write('ENC=' + str(sys.stdout.encoding) + '\\n')\n"
                 "sys.stdout.write('TMP=' + os.environ.get('TMPDIR', '') + '\\n')\n")
        en_live = _en("tests/test_en_live",
                      _says + "sys.stdout.write('fixture: 3/3 cases passed\\n')\n")
        en_mute = _en("tests/test_en_mute",
                      _says + "sys.stdout.write('ran, and said nothing\\n')\n")
        # THE CODEC FAILURE A CONTRACT-FREE GRADE CANNOT SEE: the suite meets a
        # character the page lacks, swallows the error and exits 0.
        en_glyph = _en("tests/test_en_glyph",
                       _says + "try:\n"
                       "    sys.stdout.write('\\u2713\\n')\n"
                       "except UnicodeEncodeError:\n"
                       "    sys.exit(0)\n"
                       "sys.stdout.write('fixture: 1/1 cases passed\\n')\n")
        # A pointer-only file: there is no migrated grade to excuse it, so it is red
        # on this leg exactly as it is on the plain one.
        en_pointer = _en("tools/_en_pointer",
                         _says + "sys.stdout.write('cases moved to tests/\\n')\n")
        en_paths = [en_live, en_mute, en_glyph, en_pointer]

        def _en_rows(spaced):
            """{path: row} for the fixtures, swept under cp1252 (and `spaced`)."""
            return dict((r["path"], r) for r in sweep(
                en_paths, jobs=2, repo=en_work, timeout=60,
                encoding="cp1252", spaced=spaced))

        def _en_tmp(row):
            """The TMPDIR the child reported, or the empty string."""
            for line in (row.get("output") or "").splitlines():
                if line.startswith("TMP="):
                    return line[len("TMP="):]
            return ""

        en_rows = _en_rows(False)
        en_l, en_m, en_g, en_v = [en_rows.get(p) or {} for p in en_paths[:4]]
        check("a cp1252 leg reds a contract-free suite and a pointer-only file, and "
              "counts a live suite's cases, exactly as "
              "the plain leg does: the codec really reached the child (%r), the "
              "live suite's cases are COUNTED rather than zeroed (%r), a suite "
              "that exits 0 without its contract is red (%r), so is one that "
              "swallowed its own UnicodeEncodeError and exited 0 - the codec "
              "failure a grade without the contract called green (%r) - and a "
              "file that prints a pointer and no contract is red too, there being "
              "no migrated grade to excuse it (%r)"
              % ("ENC=cp1252" in (en_l.get("output") or ""), en_l.get("cases"),
                 en_m.get("why"), en_g.get("why"), en_v.get("why")),
              "ENC=cp1252" in (en_l.get("output") or "")
              and en_l.get("ok") is True and en_l.get("cases") == 3
              and en_m.get("ok") is False
              and "no --selftest" in (en_m.get("why") or "")
              and en_g.get("ok") is False
              and "no --selftest" in (en_g.get("why") or "")
              and en_v.get("ok") is False
              and "no --selftest" in (en_v.get("why") or ""))

        # THE SUMMARY SAYS WHAT WAS GRADED. The codec leg is rendered off the
        # rows it really produced, so the line it prints is the count it took:
        # the live suite's own cases and nothing else (three files are red and
        # count as none). The plain leg's line is rendered off rows whose answer
        # is known independently.
        en_sum = io.StringIO()
        render_quiet([en_rows[p] for p in sorted(en_rows)], 2,
                     encoding="cp1252", stream=en_sum)
        en_sum_line = [ln for ln in en_sum.getvalue().splitlines()
                       if "files ok" in ln]
        en_plain = io.StringIO()
        render_quiet([grade(live, 0, "ALL PASS: 7/7 cases passed\n")], 2,
                     stream=en_plain)
        en_plain_line = [ln for ln in en_plain.getvalue().splitlines()
                         if "files ok" in ln]
        check("the codec leg's summary line carries the file and case counts it "
              "took, and the plain leg's summary is unchanged: the "
              "codec leg's reads %r and the plain leg's %r"
              % (en_sum_line, en_plain_line),
              en_sum_line == ["1/4 files ok, %d cases" % (3,)]
              and en_plain_line == ["1/1 files ok, %d cases" % (7,)])

        en_both = _en_rows(True)
        en_bl, en_bm, en_bg = [en_both.get(p) or {} for p in en_paths[:3]]
        en_btmp = _en_tmp(en_bl)
        en_bhead = io.StringIO()
        render([en_both[p] for p in sorted(en_both)], 2, encoding="cp1252",
               stream=en_bhead, spaced=True)
        en_bhead = en_bhead.getvalue().splitlines()[0]
        check("a combined --encoding cp1252 --spaced child sees both conditions "
              "and the leg heading names both: the child reports the forced "
              "codec AND a TMPDIR holding a space reached through the link "
              "(%r), its cases are counted (%r), the two contract-free suites "
              "are red there too (%r, %r), each single condition keeps the "
              "heading it always had, and the combined run's own heading "
              "reads %r"
              % (en_btmp, en_bl.get("cases"), en_bm.get("why"),
                 en_bg.get("why"), en_bhead),
              "ENC=cp1252" in (en_bl.get("output") or "")
              and " " in en_btmp and (os.sep + "via" + os.sep) in en_btmp
              and en_bl.get("ok") is True and en_bl.get("cases") == 3
              and en_bm.get("ok") is False and en_bg.get("ok") is False
              and _leg_label(None, False) == "sweep"
              and _leg_label("cp1252", False) == "encoding pass (cp1252)"
              and _leg_label(None, True) == "spaced sweep"
              and en_bhead.startswith("encoding pass (cp1252), spaced sweep: "))
    finally:
        remove_tree(en_work)

    # --- --shard I/N: a deterministic, cost-balanced split of the file list ---
    sh_full = sweep_files()
    sh_costs, sh_problem = load_costs(COSTS_PATH)
    sh_bcosts, _sh_bproblem = load_block_costs(COSTS_PATH)
    sh_blocks = staged_blocks(sh_full)

    def sh_split(paths, costs, count):
        """`shard_units` as lists of paths, for a fixture with no blocks."""
        return [[p for p, _label in part]
                for part in shard_units(paths, costs, count)]
    sh_bad = []
    for sh_n in range(1, 5):
        sh_parts = shard_units(sh_full, sh_costs, sh_n, sh_blocks, sh_bcosts)
        sh_seen = [u for part in sh_parts for u in part]
        if not (len(sh_parts) == sh_n and all(sh_parts)
                and len(sh_seen) == len(set(sh_seen))
                and set(p for p, _l in sh_seen) == set(sh_full)):
            sh_bad.append(sh_n)
    check("sh0 for N in 1..4 the shards of the LIVE file list are N non-empty, "
          "disjoint parts whose union is exactly the full sweep - so running "
          "every shard runs every file once (sd2 holds it block by block): bad "
          "N = %r" % (sh_bad,),
          sh_bad == [] and len(sh_full) > 100)

    sh_rev = list(reversed(sh_full))
    check("sh1 the split is deterministic and independent of the order the "
          "list arrives in, so every CI job computes the same shards",
          all(shard_units(sh_full, sh_costs, n, sh_blocks, sh_bcosts)
              == shard_units(sh_rev, sh_costs, n, sh_blocks, sh_bcosts)
              for n in range(1, 7)))

    # A table of the case's own: the four heaviest are far above the rest, so a
    # split that put two of them together is visibly unbalanced.
    sh_paths = ["t/f%02d" % i for i in range(20)]
    sh_table = dict((p, 1.0) for p in sh_paths)
    sh_heavy = sh_paths[3:7]
    for p in sh_heavy:
        sh_table[p] = 100.0
    sh_spread = []
    for sh_n in range(2, 5):
        parts = sh_split(sh_paths, sh_table, sh_n)
        holding = [len([p for p in part if p in sh_heavy]) for part in parts]
        if max(holding) - min(holding) > 1:
            sh_spread.append((sh_n, holding))
    check("sh2 the costliest files are SPREAD across shards - with four files "
          "a hundred times heavier than the rest, no shard holds two of them "
          "while another holds none, for N in 2..4: %r" % (sh_spread,),
          sh_spread == [])

    # ONE file as heavy as nine others together: least-loaded keeps it ALONE in
    # its part, while dealing the files out in turn would hand it four
    # companions. A staged suite whose table the sweep reads is no such unit:
    # sd1 deals its blocks instead.
    sh_one = dict(("u/f%d" % i, 10.0) for i in range(9))
    sh_one["u/big"] = 100.0
    sh_alone = sh_split(sorted(sh_one), sh_one, 2)
    check("sh8 the heaviest unit gets its part to itself while the others "
          "together weigh less than it: %r" % (sh_alone,),
          ["u/big"] in sh_alone and len(sh_alone[1 - sh_alone.index(["u/big"])]) == 9)

    sh_loads = []
    sh_units = unit_costs(sh_full, sh_costs, sh_blocks, sh_bcosts)
    for sh_n in range(2, 7):
        parts = shard_units(sh_full, sh_costs, sh_n, sh_blocks, sh_bcosts)
        loads = [sum(sh_units[u] for u in part) for part in parts]
        top = max(sh_units.values())
        if max(loads) - min(loads) > top:
            sh_loads.append((sh_n, loads, top))
    check("sh3 on the live list and the committed cost table, no two shards' "
          "loads differ by more than the single costliest unit - a file, or a "
          "block of a staged suite - the bound a greedy least-loaded split "
          "guarantees: %r" % (sh_loads,),
          sh_loads == [])

    check("sh4 --shard reads I/N and refuses what names no shard: %r"
          % ([parse_shard(v) for v in ("1/3", "3/3")],),
          parse_shard("1/3") == (1, 3) and parse_shard("3/3") == (3, 3)
          and all(parse_shard(v) is None
                  for v in ("0/3", "4/3", "3", "x/3", "1/0", "", "-1/3")))

    sh_est = cost_of({"a": 2.0, "b": 4.0, "c": 9.0}, "new")
    check("sh5 a file the table has never timed is ESTIMATED at the table's "
          "median, not zero - a zero would pile every new file into one shard "
          "(got %r)" % (sh_est,),
          sh_est == 4.0 and cost_of({}, "new") == 1.0)

    # THE ORDER `sweep()` SUBMITS IN, read off a real run rather than off a
    # helper: one worker, so the jobs start in exactly the order they were
    # submitted, and every job appends its own name to a log outside the
    # watched directories. The costs make that order differ from path order
    # and from the files' own costliest-first order, where the
    # split suite, as one file, is the heaviest: a block weighs its file's
    # cost over its blocks, which puts all three after the heavy plain file.
    so_log_dir = tempfile.mkdtemp(prefix="sweep-order-log-")
    so_log = os.path.join(so_log_dir, "started")
    so_box = tempfile.mkdtemp(prefix="sweep-order-")
    so_note = ("import io\n"
               "def note(name):\n"
               "    with io.open(%r, 'a', encoding='utf-8') as fh:\n"
               "        fh.write(name + '\\n')\n" % (so_log,))
    so_plain = so_note + "note(%r)\nprint('1/1 cases passed')\n"
    so_split = ("import sys\n"
                "sys.path.insert(0, %r)\n"
                "import _harness\n" % (os.path.join(REPO, "tests"),)
                + so_note
                + "".join("\n\ndef _%s_cases(check):\n"
                          "    note('c-split:%s')\n"
                          "    check('so%s started', True)\n" % (b, b, b[1:])
                          for b in ("s1", "s2", "s3"))
                + "\n\nSTAGES = (('s1', '_s1_cases'), ('s2', '_s2_cases'), "
                "('s3', '_s3_cases'))\n"
                "if __name__ == '__main__':\n"
                "    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, "
                "globals(), 'sweep-so-'))\n")
    so_costs = {"a-light": 1.0, "b-heavy": 100.0, "c-split": 240.0}
    so_paths = ["a-light", "b-heavy", "c-split"]
    try:
        for so_name in ("a-light", "b-heavy"):
            with io.open(os.path.join(so_box, so_name), "w",
                         encoding="utf-8") as fh:
                fh.write(so_plain % (so_name,))
        with io.open(os.path.join(so_box, "c-split"), "w",
                     encoding="utf-8") as fh:
            fh.write(so_split)
        so_rows = sweep(so_paths, jobs=1, repo=so_box, costs=so_costs)
        so_items = work_items(so_paths, so_costs, staged_blocks(so_paths, so_box))
        with io.open(so_log, encoding="utf-8") as fh:
            so_started = fh.read().split()
    finally:
        remove_tree(so_box)
        remove_tree(so_log_dir)
    so_want = ["b-heavy", "c-split:s1", "c-split:s2", "c-split:s3", "a-light"]
    check("sh6 `sweep()` starts its jobs in `work_items` order, costliest "
          "estimate first with a block weighing its file's cost over its "
          "blocks - not in path order and not costliest FILE first: started "
          "%r, work_items %r, rows %r"
          % (so_started, so_items,
             [(r["path"], r["ok"], r.get("blocks")) for r in so_rows]),
          so_started == so_want
          and ["%s:%s" % (p, b) if b else p for p, b in so_items] == so_want
          and max(so_costs, key=so_costs.get) == "c-split"
          and [(r["path"], r["ok"], r.get("blocks")) for r in so_rows]
          == [("a-light", True, None), ("b-heavy", True, None),
              ("c-split", True, 3)])

    check("sh7 the committed cost table LOADS - a stale one is never a failure "
          "(sh9 and sh10 hold that), so only an unreadable table is red here "
          "(%s)" % (sh_problem or "read",),
          sh_problem is None)

    # The table says what its figures are in its own `about` text, and the
    # writer is the one place that text is written. A table recorded before the
    # writer's sentence changed carries the old model until it is re-recorded,
    # with nothing saying the two disagree - so the committed text is read
    # against what `record_costs` writes today, into a scratch file, figures
    # untouched.
    sh_about_dir = tempfile.mkdtemp(prefix="sweep-about-")
    try:
        sh_about_path = os.path.join(sh_about_dir, "costs.json")
        record_costs(sh_about_path, [], [], 1)
        with io.open(sh_about_path, encoding="utf-8") as fh:
            sh_about_now = json.load(fh).get("about")
    finally:
        remove_tree(sh_about_dir)
    try:
        with io.open(COSTS_PATH, encoding="utf-8") as fh:
            sh_about_kept = json.load(fh).get("about")
    except (OSError, ValueError) as exc:
        sh_about_kept = "unreadable: %s" % (exc,)
    check("sh7b the committed cost table's `about` text is the sentence "
          "`record_costs` writes now, so the table does not describe its "
          "figures by a model the writer has retired: %s"
          % ("same" if sh_about_kept == sh_about_now
             else "committed %r, writer %r" % (sh_about_kept, sh_about_now)),
          isinstance(sh_about_now, str) and sh_about_now
          and sh_about_kept == sh_about_now)

    # A table naming a file that is gone and missing one that is swept: the split
    # still covers every swept file once, ignores the ghost, and says so.
    sh_ghost = dict((p, 1.0) for p in sh_paths[:10])
    sh_ghost["t/renamed-away"] = 500.0
    sh_ghost_parts = sh_split(sh_paths, sh_ghost, 3)
    sh_ghost_seen = sorted(p for part in sh_ghost_parts for p in part)
    sh_ghost_plain = sh_split(
        sh_paths, dict((p, 1.0) for p in sh_paths[:10]), 3)
    check("sh9 a table naming a file no longer swept and omitting swept ones "
          "still partitions the swept list exactly once, and the ghost entry "
          "does not move any file: %r" % (sh_ghost_parts,),
          sh_ghost_seen == sorted(sh_paths) and "t/renamed-away" not in sh_ghost_seen
          and sh_ghost_parts == sh_ghost_plain)

    sh_notes = table_notes(sh_ghost, sh_paths)
    check("sh10 a stale or partial table is REPORTED as notes, never as a "
          "failure: ghost entries named, and thin coverage said: %r"
          % (sh_notes,),
          len(sh_notes) == 2 and "t/renamed-away" in sh_notes[0]
          and table_notes(dict((p, 1.0) for p in sh_paths), sh_paths) == []
          and table_notes({}, []) == [])
    # The live table's notes are advisory: printed, never a case.
    for sh_note in table_notes(sh_costs, sh_full):
        sys.stdout.write("note: %s\n" % (sh_note,))

    check("j1 a CI runner gets EVERY core and a workstation keeps two free: "
          "%r" % ([default_jobs(4, {"CI": "true"}), default_jobs(4, {})],),
          default_jobs(4, {"CI": "true"}) == 4 and default_jobs(4, {}) == 2
          and default_jobs(4, {"CI": "false"}) == 2
          and default_jobs(1, {"CI": "true"}) == 1)

    rc_rows = [{"path": "a", "seconds": 1.234}, {"path": "b", "seconds": 7.0},
               {"path": "c", "exempt": "x"},
               {"path": "d", "seconds": 10.0, "grant": 3}]
    rc_got = costs_from_rows(rc_rows)
    check("rc0 a recorded run's costs are the per-file slot-seconds it measured - "
          "seconds times the slots held - rounded, and a file the leg did not "
          "run is not given a cost: %r" % (rc_got,),
          rc_got == {"a": 1.2, "b": 7.0, "d": 30.0})

    # --- one concurrency budget: staged suites hold several slots ------------
    import importlib.util
    bg_spec = importlib.util.spec_from_file_location(
        "sweep_harness_bg", os.path.join(REPO, "tests", "_harness.py"))
    bg_h = importlib.util.module_from_spec(bg_spec)
    bg_spec.loader.exec_module(bg_h)
    check("bg0 the grant's variable names and cap are the ones `_harness.py` "
          "reads - two copies, held together here: %r"
          % ([bg_h.STAGE_GRANT_VAR, bg_h.FILE_TIMEOUT_VAR, bg_h.STAGE_WORKERS],),
          bg_h.STAGE_GRANT_VAR == STAGE_GRANT_VAR
          and bg_h.FILE_TIMEOUT_VAR == FILE_TIMEOUT_VAR
          and bg_h.STAGE_WORKERS == STAGE_GRANT_MAX)
    # TWO COPIES OF ONE SETTING, held together the way bg0 holds the grant: the
    # harness prefix serves a suite run outside the sweep, the runner's set serves
    # every suite inside it, and a key dropped from one would leave the two runs of
    # one suite housekeeping differently.
    _prefix = list(bg_h.NO_AUTO_MAINTENANCE)
    _prefixed = sorted(_prefix[i + 1] for i in range(0, len(_prefix), 2)
                       if _prefix[i] == "-c")
    _runner = dict(GIT_ENV)
    _set = sorted("%s=%s" % (_runner["GIT_CONFIG_KEY_%d" % (i,)],
                             _runner["GIT_CONFIG_VALUE_%d" % (i,)])
                  for i in range(int(_runner.get("GIT_CONFIG_COUNT", "0")))
                  if "GIT_CONFIG_KEY_%d" % (i,) in _runner)
    check("gm3 ...the harness prefix a suite outside the sweep uses switches off "
          "the same keys the runner's set does: prefix %r, runner %r"
          % (_prefixed, _set),
          _prefixed == ["gc.auto=0", "maintenance.auto=false"]
          and all(p in _set for p in _prefixed))
    bg_grants = dict((j, stage_grant(j)) for j in (1, 2, 3, 4, 5, 8, 12, 64))
    check("bg1 a staged suite holds all but one of the budget's slots, at least "
          "two, at most the cap, never more than the budget: %r" % (bg_grants,),
          bg_grants == {1: 1, 2: 2, 3: 2, 4: 3, 5: 4, 8: STAGE_GRANT_MAX,
                        12: STAGE_GRANT_MAX, 64: STAGE_GRANT_MAX})
    bg_src = {
        "attr": "import _harness\nraise SystemExit(_harness.staged_main([], (), {}, 'p'))\n",
        "name": "from _harness import staged_main\nstaged_main([], (), {}, 'p')\n",
        "string": "X = 'staged_main(argv)'\n",
        "define": "def staged_main(argv):\n    return 0\n",
        "broken": "staged_main(\n",
    }
    bg_seen = dict((k, is_staged(v)) for k, v in bg_src.items())
    check("bg2 a staged suite is one that CALLS `staged_main`, read off the AST - "
          "a string or a definition naming it is not, and neither is a file "
          "that does not parse: %r" % (bg_seen,),
          bg_seen == {"attr": True, "name": True, "string": False,
                      "define": False, "broken": False})
    bg_live = staged_paths(sweep_files())
    check("bg2b ...and over the live tree the staged suites are found and the "
          "harness that defines the runner is not: %r" % (sorted(bg_live),),
          "tests/test_drive_phase.py" in bg_live
          and "tests/_harness.py" not in bg_live)
    bg_costs = {"heavy": 450.0, "light": 10.0}
    bg_to = [file_timeout("heavy", bg_costs), file_timeout("light", bg_costs),
             file_timeout("never", bg_costs),
             file_timeout("heavy", bg_costs, 9000),
             file_timeout("heavy", {"heavy": 225.1}),
             file_timeout("heavy", bg_costs, slots=3)]
    check("bg3 a file's timeout is the floor, or `TIMEOUT_PER_COST` times its "
          "recorded slot-seconds over the slots it holds when that is longer - "
          "rounded up, never under the floor, the floor for a file never "
          "timed: %r" % (bg_to,),
          bg_to == [450 * TIMEOUT_PER_COST, DEFAULT_TIMEOUT, DEFAULT_TIMEOUT,
                    9000, int(-(-225.1 * TIMEOUT_PER_COST // 1)),
                    450 * TIMEOUT_PER_COST // 3]
          and min(bg_to[0], bg_to[4], bg_to[5]) > DEFAULT_TIMEOUT)

    bg_wait, bg_done = slot_gate(4)
    bg_lock = threading.Lock()
    bg_state = {"held": 0, "peak": 0, "order": []}
    bg_weights = [3, 1, 1, 3, 1, 1, 2]

    def bg_task(ticket):
        taken = bg_wait(ticket, bg_weights[ticket])
        with bg_lock:
            bg_state["held"] += taken
            bg_state["peak"] = max(bg_state["peak"], bg_state["held"])
            bg_state["order"].append(ticket)
        time.sleep(0.05)
        with bg_lock:
            bg_state["held"] -= taken
        bg_done(taken)
    with futures.ThreadPoolExecutor(max_workers=4) as bg_pool:
        list(bg_pool.map(bg_task, range(len(bg_weights))))
    check("bg4 the slot gate never lets more than the budget be held at once and "
          "admits in ticket order - a cheap file cannot slip past a staged suite "
          "waiting for its slots: %r" % (bg_state,),
          bg_state["peak"] <= 4 and bg_state["peak"] >= 3
          and bg_state["order"] == list(range(len(bg_weights))))

    # THE HEAD TAKES WHAT IS FREE. Three plain files hold three of four slots;
    # a staged suite asking for three is admitted AT ONCE with the one left,
    # rather than waiting for all three while that slot idles. And the other
    # direction, which a gate that stopped counting would fail: with nothing
    # free the next ticket waits, and a head never takes more than is free or
    # more than it asked for.
    mg_wait, mg_done = slot_gate(4)
    mg_plain = [mg_wait(t, 1) for t in range(3)]
    mg_got = {}

    def mg_ask(ticket, weight):
        mg_got[ticket] = mg_wait(ticket, weight)
    mg_head = threading.Thread(target=mg_ask, args=(3, 3))
    mg_head.daemon = True
    mg_head.start()
    mg_head.join(2.0)
    mg_at_once = dict(mg_got)
    mg_next = threading.Thread(target=mg_ask, args=(4, 1))
    mg_next.daemon = True
    mg_next.start()
    mg_next.join(0.3)
    mg_blocked = 4 not in mg_got
    for _held in mg_plain:
        mg_done(_held)
    mg_head.join(2.0)
    mg_next.join(2.0)
    # In a thread with a bound, so a gate that waits for the full ask hangs
    # nothing and reads as the empty list it produced.
    mg_small_wait, _mg_small_done = slot_gate(4)
    mg_small = []
    mg_two = threading.Thread(target=lambda: mg_small.extend(
        [mg_small_wait(0, 2), mg_small_wait(1, 9)]))
    mg_two.daemon = True
    mg_two.start()
    mg_two.join(2.0)
    check("bg4b a staged suite at the head of the queue is admitted with the "
          "slots that are free, at least one, instead of waiting for its full "
          "grant while they idle; with none free the next ticket waits; a head "
          "takes no more than it asked for and no more than is free: plain %r, "
          "head at once %r, next blocked %r then %r, two heads on a fresh "
          "budget %r" % (mg_plain, mg_at_once, mg_blocked, mg_got, mg_small),
          mg_plain == [1, 1, 1] and mg_at_once == {3: 1}
          and mg_blocked and mg_got == {3: 1, 4: 1}
          and mg_small == [2, 2])

    bg_box = tempfile.mkdtemp(prefix="sweep-budget-")
    try:
        bg_body = ("import os\n"
                   "print('grant=' + str(os.environ.get(%r)) + ' timeout=' + "
                   "str(os.environ.get(%r)))\n"
                   "print('1/1 cases passed')\n"
                   % (STAGE_GRANT_VAR, FILE_TIMEOUT_VAR))
        with io.open(os.path.join(bg_box, "plain-suite"), "w", encoding="utf-8") as fh:
            fh.write(bg_body)
        with io.open(os.path.join(bg_box, "staged-suite"), "w", encoding="utf-8") as fh:
            fh.write(bg_body + "if False:\n    staged_main()\n")
        bg_one = run_one("plain-suite", repo=bg_box, timeout=77, grant=3,
                         environ=dict(os.environ, **{STAGE_GRANT_VAR: "9"}))
        check("bg5 a child is told the slots it holds and its timeout, over any "
              "grant the caller's environment carried: %r" % (bg_one["output"],),
              "grant=3 timeout=77" in bg_one["output"])
        bg_rows = dict((r["path"], r) for r in sweep(
            ["plain-suite", "staged-suite"], jobs=4, repo=bg_box,
            costs={"staged-suite": 900.0}))
        check("bg6 the sweep holds `stage_grant(jobs)` slots for a staged suite "
              "admitted with that many free, and one for any other file, gives "
              "the timed-heavy one its "
              "calibrated timeout, and tells each child so: %r"
              % (dict((k, (v.get("grant"), v.get("timeout"), v.get("output")))
                      for k, v in bg_rows.items()),),
              bg_rows["staged-suite"]["grant"] == 3
              and "grant=3 timeout=%d" % (300 * TIMEOUT_PER_COST,)
              in bg_rows["staged-suite"]["output"]
              and bg_rows["plain-suite"]["grant"] == 1
              and "grant=1 timeout=%d" % (DEFAULT_TIMEOUT,)
              in bg_rows["plain-suite"]["output"]
              and all(r["ok"] for r in bg_rows.values()))
        bg_line = budget_line(["plain-suite", "staged-suite"], 4, {"staged-suite": 900.0},
                              DEFAULT_TIMEOUT, repo=bg_box)
        bg_cut = budget_line(["plain-suite", "staged-suite"], 4, {"staged-suite": 900.0},
                             DEFAULT_TIMEOUT, repo=bg_box, deadline=500)
    finally:
        remove_tree(bg_box)
    check("bg6b the budget line says what each number came from - the slots, "
          "which suites hold several and how many, the floor and the longest "
          "calibrated timeout: %r" % (bg_line,),
          bg_line.startswith("budget: 4 slots; 1 staged suites hold up to 3 each "
                             "(staged-suite); per-file timeout %ds"
                             % (DEFAULT_TIMEOUT,))
          and "up to %ds" % (300 * TIMEOUT_PER_COST,) in bg_line
          and "deadline" not in bg_line
          and "up to 500s" in bg_cut and "named by 500s" in bg_cut)

    # --- a suite split into blocks: every case kept, an empty block red -------
    # The same four cases written as ONE run and as TWO staged blocks, each run
    # through the sweep for real - the harness's own `staged_main`, its child
    # protocol and its replay - so a split that lost a block's cases, or counted
    # one twice, reads as a total that moved. The third file is the split with
    # one block emptied: a block that asserts nothing must turn its file red by
    # name, never pass as a block with nothing wrong in it.
    sb_head = ("import sys\n"
               "sys.path.insert(0, %r)\n"
               "import _harness\n\n\n"
               "def _a_cases(check):\n"
               "    check('ka1 the first block, first case', True)\n"
               "    check('ka2 the first block, second case', True)\n\n\n"
               % (os.path.join(REPO, "tests"),))
    sb_second = ("def _b_cases(check):\n"
                 "    check('kb1 the second block, first case', True)\n"
                 "    check('kb2 the second block, second case', True)\n\n\n")
    sb_staged = ("STAGES = (('a-block', '_a_cases'), ('b-block', '_b_cases'))\n"
                 "if __name__ == '__main__':\n"
                 "    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, "
                 "globals(), 'sweep-sb-'))\n")
    sb_sources = {
        "whole-suite": sb_head + sb_second
        + "def _all(check):\n    _a_cases(check)\n    _b_cases(check)\n\n\n"
        "raise SystemExit(_harness.run(_all))\n",
        "split-suite": sb_head + sb_second + sb_staged,
        "hollow-suite": sb_head + "def _b_cases(check):\n    return None\n\n\n"
        + sb_staged,
    }
    sb_box = tempfile.mkdtemp(prefix="sweep-split-")
    try:
        for sb_name, sb_text in sb_sources.items():
            with io.open(os.path.join(sb_box, sb_name), "w", encoding="utf-8") as fh:
                fh.write(sb_text)
        sb_rows = dict((r["path"], r) for r in sweep(sorted(sb_sources), jobs=4,
                                                     repo=sb_box))
    finally:
        remove_tree(sb_box)
    sb_ids = ("ka1", "ka2", "kb1", "kb2")
    sb_seen = dict((k, (v["ok"], v["cases"],
                        [len(re.findall(r"(?m)^PASS %s " % (i,), v["output"]))
                         for i in sb_ids]))
                   for k, v in sb_rows.items())
    check("sb1 a staged suite split into blocks reports the same total case "
          "count through the sweep as the same cases run whole, each case once "
          "and every one passing, and the split one really ran as blocks: %r"
          % (sb_seen,),
          sb_seen.get("whole-suite") == (True, 4, [1, 1, 1, 1])
          and sb_seen.get("split-suite") == (True, 4, [1, 1, 1, 1])
          and sb_rows["split-suite"].get("blocks") == 2
          and "stage pool: 2 blocks run by the sweep" in sb_rows[
              "split-suite"]["output"],
          sb_rows.get("split-suite", {}).get("output", "")[-600:])
    sb_hollow = sb_rows.get("hollow-suite") or {}
    sb_out = sb_hollow.get("output") or ""
    check("sb2 ...and a block that asserts nothing is red by name: the file "
          "fails, the empty block is ONE failing case saying it did not report, "
          "and the other block's cases still ran and passed: %r"
          % ((sb_hollow.get("ok"), sb_hollow.get("why"), sb_hollow.get("cases")),),
          sb_hollow.get("ok") is False and sb_hollow.get("why") == "exited 1"
          and len(re.findall(r"(?m)^FAIL b-block DID NOT REPORT", sb_out)) == 1
          and len(re.findall(r"(?m)^FAIL ", sb_out)) == 1
          and [len(re.findall(r"(?m)^PASS %s " % (i,), sb_out))
               for i in ("ka1", "ka2")] == [1, 1]
          and CONTRACT.findall(sb_out)[-1:] == [("2", "3")],
          sb_out[-600:])

    # --- a run narrowed to one block still reads the whole source for an id ----
    # The duplicate-id scan is static, so a writer's own-suite command, which
    # runs only the blocks it touched, hears of a new id that collides with one
    # in a block it did not run. `dup-suite` is the two blocks with the second
    # reusing the first's `ka1`; `clean-suite` is the same split with unique ids.
    # Each is launched as a process with `--stage b-block`, exactly as a writer's
    # command does, so the narrowed path itself is what is read.
    nb_tests = os.path.join(REPO, "tests")
    nb_dup = (sb_head + "def _b_cases(check):\n"
              "    check('ka1 the second block reuses the first block id', True)\n"
              "    check('kb2 the second block, second case', True)\n\n\n"
              + sb_staged)
    nb_sources = {"dup-suite": nb_dup, "clean-suite": sb_head + sb_second + sb_staged}
    nb_box = tempfile.mkdtemp(prefix="sweep-narrow-")
    nb_runs = {}
    try:
        for nb_name, nb_text in nb_sources.items():
            nb_path = os.path.join(nb_box, nb_name)
            with io.open(nb_path, "w", encoding="utf-8") as fh:
                fh.write(nb_text)
            nb_done = subprocess.run(
                [sys.executable, nb_path, "--selftest", "--stage", "b-block"],
                cwd=nb_box, stdin=subprocess.DEVNULL, capture_output=True,
                universal_newlines=True, errors="replace", timeout=120)
            nb_runs[nb_name] = (nb_done.returncode,
                                nb_done.stdout + nb_done.stderr)
    finally:
        remove_tree(nb_box)
    nb_dup_out = nb_runs["dup-suite"][1]
    check("sb3 a staged suite run with `--stage b-block` reports a case id the "
          "block shares with the block it did not run - one duplicate report "
          "naming `ka1`, the file red: %r"
          % ((nb_runs["dup-suite"][0], nb_dup_out[-300:]),),
          nb_runs["dup-suite"][0] == 1
          and len(re.findall(r"(?m)^FAIL DUPLICATE CASE ID `ka1` ACROSS BLOCKS",
                             nb_dup_out)) == 1)
    nb_clean_out = nb_runs["clean-suite"][1]
    check("sb4 ...and the allow case: the same narrowed run of a suite whose ids "
          "are unique prints no duplicate report and passes, its own two cases "
          "and no other block's: %r" % ((nb_runs["clean-suite"][0],
                                         nb_clean_out[-300:]),),
          nb_runs["clean-suite"][0] == 0 and "DUPLICATE" not in nb_clean_out
          and CONTRACT.findall(nb_clean_out)[-1:] == [("2", "2")]
          and "ka1" not in nb_clean_out)

    # --- a skipped case is counted apart from the cases that ran ---------------
    # A skip is a passing case, so the contract line cannot tell a suite that
    # skipped from one that ran. `skip-suite` skips one of its two cases: its N/M
    # line must stay `2/2`, a `skipped: 1` line must sit above it, and the
    # sweep's own summary must name the one skip while keeping its
    # `files ok` line - the one the runner parses - as the last line.
    sk_head = ("import sys\n"
               "sys.path.insert(0, %r)\n"
               "import _harness\n\n\n" % (nb_tests,))
    sk_sources = {
        "skip-suite": sk_head + "def _all(check):\n"
        "    check('sk0 a case that ran', True)\n"
        "    _harness.skip(check, 'sk1 a case this platform cannot run', "
        "'no such mechanism', True)\n\n\n"
        "raise SystemExit(_harness.run(_all))\n",
        "plain-suite": sk_head + "def _all(check):\n"
        "    check('sk2 a case that ran', True)\n\n\n"
        "raise SystemExit(_harness.run(_all))\n",
    }
    sk_box = tempfile.mkdtemp(prefix="sweep-skip-")
    try:
        for sk_name, sk_text in sk_sources.items():
            with io.open(os.path.join(sk_box, sk_name), "w", encoding="utf-8") as fh:
                fh.write(sk_text)
        sk_rows = dict((r["path"], r) for r in sweep(sorted(sk_sources), jobs=2,
                                                     repo=sk_box))
    finally:
        remove_tree(sk_box)
    sk_out = sk_rows["skip-suite"]["output"]
    sk_buf = io.StringIO()
    render_quiet(list(sk_rows.values()), 2, stream=sk_buf)
    sk_lines = sk_buf.getvalue().splitlines()
    check("sk1 a suite that skipped a case prints one `skipped: 1` line above an "
          "unchanged `2/2 cases passed` line, and the sweep's row carries the "
          "skip: %r" % ((sk_rows["skip-suite"]["cases"],
                         sk_rows["skip-suite"].get("skipped"), sk_out[-200:]),),
          sk_rows["skip-suite"]["ok"] and sk_rows["skip-suite"]["cases"] == 2
          and sk_rows["skip-suite"].get("skipped") == 1
          and sk_out.splitlines()[-2:] == ["skipped: 1",
                                           "ALL PASS: 2/2 cases passed"])
    check("sk2 the sweep's summary names the skip on a line of its own and keeps "
          "the `files ok` line, unchanged, last: %r" % (sk_lines[-3:],),
          sk_lines[-2:] == ["skipped: %d cases in %d files, each counted as "
                            "passed in the total below" % (1, 1),
                            "%d/%d files ok, %d cases" % (2, 2, 3)])
    sk_plain = sk_rows["plain-suite"]
    check("sk3 ...and the allow case: a suite that skipped nothing prints no "
          "`skipped` line and its row carries no skip: %r"
          % ((sk_plain.get("skipped"), sk_plain["output"][-120:]),),
          sk_plain["ok"] and not sk_plain.get("skipped")
          and "skipped" not in sk_plain["output"])

    # --- blocks, not suites, share the budget ----------------------------------
    # Two staged suites of three blocks each on a four-slot budget, read off the
    # window each block's PROCESS ran in (`run_one`'s, kept per process in the
    # row's `windows`, the replay's last) - not off a span a block measures
    # inside itself, which starts only after its interpreter has, so two blocks
    # whose processes overlapped could report spans that do not. The `b`
    # blocks sleep far longer than the `a` ones: with blocks as the unit, the
    # first `b` block starts beside the three `a` ones and the other two take
    # the slots those free, so at some moment two `b` blocks run at once; a
    # suite admitted on a fixed share - one slot, behind a suite holding three
    # - runs its blocks one by one.
    bb_body = ("import sys, time\n"
               "sys.path.insert(0, %(tests)r)\n"
               "import _harness\n\n\n"
               "def _span(check, tag, nap):\n"
               "    time.sleep(nap)\n"
               "    check('%%s1 first of %%s' %% (tag, tag), True)\n"
               "    check('%%s2 second of %%s' %% (tag, tag), True)\n\n\n"
               "def _1_cases(check):\n    _span(check, '%(p)sa', %(nap)r)\n\n\n"
               "def _2_cases(check):\n    _span(check, '%(p)sb', %(nap)r)\n\n\n"
               "def _3_cases(check):\n    _span(check, '%(p)sc', %(nap)r)\n\n\n"
               "STAGES = (('one-block', '_1_cases'), ('two-block', '_2_cases'),\n"
               "          ('three-block', '_3_cases'))\n"
               "if __name__ == '__main__':\n"
               "    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, "
               "globals(), 'sweep-bb-'))\n")
    bb_tests = os.path.join(REPO, "tests")
    bb_box = tempfile.mkdtemp(prefix="sweep-blocks-")
    try:
        for bb_name, bb_p, bb_nap in (("a-suite", "a", 0.3), ("b-suite", "b", 3.0)):
            with io.open(os.path.join(bb_box, bb_name), "w", encoding="utf-8") as fh:
                fh.write(bb_body % {"tests": bb_tests, "p": bb_p, "nap": bb_nap})
        bb_rows = dict((r["path"], r) for r in sweep(
            ["a-suite", "b-suite"], jobs=4, repo=bb_box, costs={}))
        bb_line = budget_line(["a-suite", "b-suite"], 4, {}, DEFAULT_TIMEOUT,
                              repo=bb_box)
    finally:
        remove_tree(bb_box)
    # Every process a suite ran as holds a slot: its blocks, and its replay,
    # which the last block's slot runs. Only the blocks are asked to overlap.
    bb_spans = [(bb_path, start, end, at < len(bb_row.get("windows") or []) - 1)
                for bb_path, bb_row in sorted(bb_rows.items())
                for at, (start, end) in enumerate(bb_row.get("windows") or [])]

    def bb_running(at, blocks_only):
        return [p for p, start, end, block in bb_spans
                if start <= at < end and (block or not blocks_only)]
    bb_moments = [bb_running(start, True) for _p, start, _e, _b in bb_spans]
    bb_held = [bb_running(start, False) for _p, start, _e, _b in bb_spans]
    bb_ids = dict((p, [len(re.findall(r"(?m)^PASS %s%s%d " % (p[0], b, n),
                                      r.get("output") or ""))
                       for b in "abc" for n in (1, 2)])
                  for p, r in bb_rows.items())
    check("bb1 blocks of two staged suites share the worker budget, read off "
          "each process's own window: at some moment blocks of both run, at "
          "some moment two blocks of the suite started second run at once, "
          "never more processes than slots, replays included - and no case is "
          "lost from either, each id printed once and every file green with "
          "its whole count: windows %r, ids %r, rows %r"
          % (bb_spans, bb_ids,
             dict((k, (v["ok"], v["cases"], v.get("blocks"), v.get("why")))
                  for k, v in bb_rows.items())),
          len(bb_spans) == 8
          and len([s for s in bb_spans if s[3]]) == 6
          and any("a-suite" in m and "b-suite" in m for m in bb_moments)
          and any(m.count("b-suite") >= 2 for m in bb_moments)
          and max(len(m) for m in bb_held) <= 4
          and bb_ids == {"a-suite": [1] * 6, "b-suite": [1] * 6}
          and all(r["ok"] and r["cases"] == 6 and r.get("blocks") == 3
                  for r in bb_rows.values()))
    check("bb1b ...and the budget line names the suites it runs block by block "
          "and how many blocks that is: %r" % (bb_line,),
          bb_line.startswith("budget: 4 slots; 0 staged suites hold up to 3 "
                             "each (none);")
          and bb_line.rstrip().endswith("2 staged suites run block by block, "
                                        "a slot a block, 6 blocks (a-suite, "
                                        "b-suite)"))

    bb_table = ("STAGES = (('x-block', '_x_cases'), ('y-block', '_y_cases'))\n"
                "staged_main()\n")
    bb_labels = [stage_labels(bb_table),
                 stage_labels("STAGES = tuple(ROWS)\nstaged_main()\n"),
                 stage_labels("STAGES = (('x', '_a'), ('x', '_b'))\n"),
                 stage_labels("STAGES = ()\n"),
                 stage_labels("STAGES = (('x', '_a', 3),)\n"),
                 stage_labels("def f():\n    STAGES = (('x', '_a'),)\n"),
                 stage_labels("STAGES = (\n")]
    check("bb2 a staged suite's blocks are the labels of its `STAGES` literal, "
          "in order; a computed table, a repeated label, an empty or misshapen "
          "table, one not at module level and a file that does not parse give "
          "none, and such a suite runs whole on a grant: %r" % (bb_labels,),
          bb_labels == [["x-block", "y-block"], None, None, None, None, None,
                        None])
    bb_costs = {"heavy": 100.0, "split": 240.0, "light": 1.0}
    bb_order = work_items(["light", "split", "heavy"], bb_costs,
                          {"split": ["s1", "s2", "s3"]})
    bb_wide = work_items(["light", "split", "heavy"], dict(bb_costs, split=600.0),
                         {"split": ["s1", "s2", "s3"]})
    check("bb3 the jobs are ordered by estimate, costliest first: a block is "
          "its file's cost over its blocks, so three blocks of a 240-second "
          "suite go after a 100-second file, and three of a 600-second one "
          "before it; blocks keep their table's order: %r / %r"
          % (bb_order, bb_wide),
          bb_order == [("heavy", None), ("split", "s1"), ("split", "s2"),
                       ("split", "s3"), ("light", None)]
          and bb_wide == [("split", "s1"), ("split", "s2"), ("split", "s3"),
                          ("heavy", None), ("light", None)])
    bb_ran = [("one", {"code": 0, "debris": ["working directory: x"],
                       "seconds": 2.0, "timeout": 900, "began_ns": 10,
                       "ended_ns": 20, "output": ""}),
              ("two", {"code": None, "debris": ["home directory: y"],
                       "seconds": 900.0, "timeout": 900, "began_ns": 30,
                       "ended_ns": 40, "output": "did not finish within 900s"})]
    bb_replay = {"code": 1, "output": "0/1 cases " + "passed\n",
                 "debris": ["home directory: z"], "seconds": 0.5,
                 "began_ns": 50, "ended_ns": 60}
    bb_suite = suite_ran("s", bb_ran, bb_replay)
    bb_entries = [block_entry(lab, "c-%s" % (lab,), r) for lab, r in bb_ran]
    check("bb4 a suite run as blocks stands for one result: the replay's exit "
          "and output, the debris of each finished block naming the block and "
          "none from a killed one, the seconds of every process summed, one "
          "window each; the replay is told a killed block's why as its why, "
          "never as its output: %r / %r" % (bb_suite, bb_entries),
          bb_suite["code"] == 1 and bb_suite["output"] == bb_replay["output"]
          and bb_suite["debris"] == ["block one, working directory: x",
                                     "home directory: z"]
          and bb_suite["seconds"] == 902.5 and bb_suite["blocks"] == 2
          and bb_suite["grant"] == 1 and bb_suite["timeout"] == 900
          and bb_suite["windows"] == [(10, 20), (30, 40), (50, 60)]
          and bb_entries == [
              {"label": "one", "cases": "c-one", "code": 0, "out": "",
               "why": ""},
              {"label": "two", "cases": "c-two", "code": None, "out": "",
               "why": "did not finish within 900s"}])
    bb_slack = CLAUDE_START_SLACK_NS
    bb_win = {"blocks": [(0, 100), (10 * bb_slack, 10 * bb_slack + 100)],
              "other": (2 * bb_slack, 3 * bb_slack)}
    bb_by, bb_loose = claude_verdicts(
        [{"text": "gap", "at": 2 * bb_slack + 5},
         {"text": "inside", "at": 10 * bb_slack + 50}], bb_win)
    check("bb5 a suite run as several processes is a candidate for a change "
          "only inside one of their windows, not in the gaps between them, "
          "where another suite ran: %r / %r" % (bb_by, bb_loose),
          bb_by == {"other": ["gap"], "blocks": ["inside"]} and bb_loose == [])

    # --- a block with no figure of its own: its FILE's entry over its blocks ---
    # A staged suite WITH a `STAGES` table, so the sweep runs it block by block;
    # the timeout fixtures further down carry none and reach the whole-suite
    # fallback instead. The table here has no block figures (bk2 has one), so
    # each block takes its suite's figure over its blocks. Each block prints the
    # timeout and the slots the sweep handed it, so what is read is what the
    # child was told. Five workers give a grant of four slots (bg1 pins
    # `stage_grant`), and the costs are chosen so the floor, the whole entry at
    # one slot, the entry at the grant, the raw entry and the entry over the
    # blocks at one slot are all different numbers: a calibration that went
    # back to the grant, dropped the factor or the ghost fallback, or stopped
    # dividing by the blocks, reads as a number that moved.
    bt_body = ("import os, sys\n"
               "sys.path.insert(0, %r)\n"
               "import _harness\n\n\n"
               "def _seen(check, tag):\n"
               "    check('%%s1 timeout=%%s slots=%%s' %% (tag, "
               "os.environ.get(%r), os.environ.get(%r)), True)\n\n\n"
               "def _x_cases(check):\n    _seen(check, 'tx')\n\n\n"
               "def _y_cases(check):\n    _seen(check, 'ty')\n\n\n"
               "STAGES = (('x-block', '_x_cases'), ('y-block', '_y_cases'))\n"
               "if __name__ == '__main__':\n"
               "    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, "
               "globals(), 'sweep-bt-'))\n"
               % (os.path.join(REPO, "tests"), FILE_TIMEOUT_VAR,
                  STAGE_GRANT_VAR))
    bt_box = tempfile.mkdtemp(prefix="sweep-block-timeout-")
    try:
        with io.open(os.path.join(bt_box, "split-suite"), "w",
                     encoding="utf-8") as fh:
            fh.write(bt_body)
        bt_runs = dict(
            (name, sweep(["split-suite"], jobs=5, repo=bt_box, costs=costs,
                         deadline=deadline)[0])
            for name, costs, deadline in (
                ("table", {"split-suite": 1000.0}, None),
                ("ghost", {"renamed-away": 1500.0}, None),
                ("late", {"split-suite": 1000.0}, 60)))
    finally:
        remove_tree(bt_box)
    bt_seen = dict((name, sorted(re.findall(
        r"(?m)^PASS t([xy])1 timeout=(\S+) slots=(\S+)", row.get("output") or "")))
        for name, row in bt_runs.items())
    bt_rows = dict((name, (row["ok"], row.get("blocks"), row.get("timeout")))
                   for name, row in bt_runs.items())

    def bt_told(name):
        """The timeouts the two blocks of run `name` were told, as ints, or
        None unless both blocks reported holding one slot."""
        got = bt_seen.get(name) or []
        if [(b, s) for b, _t, s in got] != [("x", "1"), ("y", "1")]:
            return None
        return [int(t) for _b, t, _s in got]
    # 3 x 1000 / 2 at one slot: neither the floor, nor 3000 (the whole entry
    # at one slot), nor 1000 (the raw entry), nor 750 (the whole entry at the
    # grant of four slots), nor 375 (the share at the grant).
    bt_want = int(-(-TIMEOUT_PER_COST * 1000.0 // 2))
    check("bt1 a staged suite run block by block, its file timed by the cost "
          "table and no block of it, has each block told its FILE's figure "
          "over its blocks, calibrated at the one slot each holds, and its row "
          "carries it: told %r, rows %r" % (bt_seen, bt_rows),
          stage_grant(5) == 4
          and bt_told("table") == [bt_want, bt_want]
          and bt_want not in (DEFAULT_TIMEOUT, 1000, 750, 375,
                              TIMEOUT_PER_COST * 1000)
          and bt_rows["table"] == (True, 2, bt_want))
    bt_ghost = int(-(-TIMEOUT_PER_COST * 1500.0 // 1))
    check("bt2 ...a table timing only a file that is gone (the ghost a rename "
          "leaves) gives each block the largest timeout that entry would get "
          "at the one slot a block holds, never the floor: told %r, rows %r"
          % (bt_seen.get("ghost"), bt_rows.get("ghost")),
          bt_told("ghost") == [bt_ghost, bt_ghost]
          and bt_ghost > DEFAULT_TIMEOUT
          and bt_rows["ghost"] == (True, 2, bt_ghost))
    bt_late = bt_told("late") or []
    check("bt3 ...and under a deadline each block is told only what is left of "
          "it, however large its calibrated figure: told %r, rows %r"
          % (bt_seen.get("late"), bt_rows.get("late")),
          len(bt_late) == 2 and all(0 < t <= 60 for t in bt_late)
          and bt_rows["late"][:2] == (True, 2))
    # bt3's two blocks start together, so a cut frozen at the deadline itself
    # passes it. Here one worker runs them in turn and the first naps, so the
    # second is admitted later and must be handed less than the first was.
    bt_nap = bt_body.replace("def _x_cases(check):\n",
                             "def _x_cases(check):\n    __import__('time')"
                             ".sleep(1.5)\n")
    bt_box = tempfile.mkdtemp(prefix="sweep-block-deadline-")
    try:
        with io.open(os.path.join(bt_box, "split-suite"), "w",
                     encoding="utf-8") as fh:
            fh.write(bt_nap)
        bt_turn = sweep(["split-suite"], jobs=1, repo=bt_box,
                        costs={"split-suite": 1000.0}, deadline=60)[0]
    finally:
        remove_tree(bt_box)
    bt_order = re.findall(r"(?m)^PASS t([xy])1 timeout=(\d+) slots=1$",
                          bt_turn.get("output") or "")
    check("bt4 ...and what is left is read when each block is admitted: one "
          "worker, the second block admitted after the first one's nap is "
          "handed less than the first was, both under the deadline: told %r, "
          "row %r" % (bt_order, (bt_turn.get("ok"), bt_turn.get("blocks"))),
          bt_nap.count("sleep(1.5)") == 1
          and [b for b, _t in bt_order] == ["x", "y"]
          and 0 < int(bt_order[1][1]) < int(bt_order[0][1]) <= 60
          and bt_turn.get("ok") is True and bt_turn.get("blocks") == 2,
          (bt_turn.get("output") or "")[-600:])


    bg_buf = io.StringIO()
    render([dict(grade("a/heavy-suite", 0, "2/2 cases passed\n", set()),
                 seconds=123.45, grant=3),
            dict(grade("a/light-suite", 0, "1/1 cases passed\n", set()),
                 seconds=0.5, grant=1),
            dict(grade("a/hung-suite", None, "did not finish within 300s", set()),
                 seconds=300.04, grant=1),
            grade("a/untimed-suite", 0, "1/1 cases passed\n", set())],
           4, stream=bg_buf)
    bg_text = bg_buf.getvalue()
    bg_ci = "\n".join("2026-10-13T08:43:25.2Z " + line.replace("a/", "a\\")
                      for line in bg_text.splitlines())
    bg_read = [costs_from_render(bg_text), costs_from_render(bg_ci)]
    check("bg7 the loud form prints each file's seconds - and the slots it held "
          "when more than one - and those lines read back as slot-seconds, from a CI "
          "log's timestamped, back-slashed lines too, a timeout's included and "
          "an untimed row left out: %r / %r" % (bg_text, bg_read),
          "[123.5s, 3 slots]" in bg_text and "[0.5s]" in bg_text
          and bg_read[0] == bg_read[1]
          == {"a/heavy-suite": 370.5, "a/light-suite": 0.5, "a/hung-suite": 300.0})
    bb_buf = io.StringIO()
    render([dict(grade("a/split-suite", 0, "9/9 cases passed\n", set()),
                 seconds=912.34, grant=1, blocks=40)], 4, stream=bb_buf)
    bb_text = bb_buf.getvalue()
    check("bb6 a suite run block by block prints its summed seconds beside its "
          "count of blocks, and reads back as those seconds - already "
          "slot-seconds, never multiplied by the blocks: %r / %r"
          % (bb_text, costs_from_render(bb_text)),
          "[912.3s, 40 blocks]" in bb_text
          and costs_from_render(bb_text) == {"a/split-suite": 912.3})
    bg_twice = costs_from_render(bg_text + "\n" + bg_text.replace(
        "[123.5s, 3 slots]", "[23.5s, 3 slots]").replace("[0.5s]", "[9.0s]"))
    check("bg7b a log carrying one file twice - two legs, two runs - records the "
          "LONGER of its timings, whichever came first, because the table is "
          "what sets a timeout and the slower run is the one it must fit: %r"
          % (bg_twice,),
          bg_twice.get("a/heavy-suite") == 370.5
          and bg_twice.get("a/light-suite") == 9.0)

    # --- a stale table never tightens a timeout; a deadline names a hang ------
    tt_box = tempfile.mkdtemp(prefix="sweep-deadline-")
    try:
        tt_ok = "print('1/1 cases passed')\n"
        # WHERE THE HANGING BLOCK SAYS IT GOT AS FAR AS ITS PRINT, written
        # after the print and before the hang - outside the child's watched
        # scratch and home, so it is no stray of the run.
        tt_witness = os.path.join(tt_box, "tt-printed")

        def tt_split(x_body):
            # Two blocks: the first runs `x_body`, the second is queued
            # behind it on the one worker.
            return ("import io, sys, time\n"
                    "sys.path.insert(0, %r)\n"
                    "import _harness\n\n\n"
                    "def _x_cases(check):\n"
                    "%s"
                    "    check('tx1 never reached', True)\n\n\n"
                    "def _y_cases(check):\n"
                    "    check('ty1 queued behind the hang', True)\n\n\n"
                    "STAGES = (('x-block', '_x_cases'), ('y-block', "
                    "'_y_cases'))\n"
                    "if __name__ == '__main__':\n"
                    "    raise SystemExit(_harness.staged_main(sys.argv[1:], "
                    "STAGES, globals(), 'sweep-tt-'))\n"
                    % (os.path.join(REPO, "tests"), x_body))

        def tt_hang(delay):
            # Sleeps `delay` - a slow runner's start-up, made on purpose -
            # prints a line, leaves the witness, and hangs past any deadline.
            return tt_split("    time.sleep(%r)\n"
                            "    print('tt-partial-before-the-hang', "
                            "flush=True)\n"
                            "    io.open(%r, 'w').close()\n"
                            "    time.sleep(60)\n" % (delay, tt_witness))
        tt_files = {
            "plain-suite": tt_ok,
            "staged-suite": tt_ok + "if False:\n    staged_main()\n",
            "a-slow": "import time\ntime.sleep(1.5)\n" + tt_ok,
            "b-quick": tt_ok,
            "hung": "import time\ntime.sleep(60)\n" + tt_ok,
            "split-hang": tt_hang(0),
            # The same suite with nothing to hang on: queued behind `hung`,
            # none of its blocks is admitted before the deadline.
            "split-quick": tt_split(
                "    print('tt-partial-before-the-hang', flush=True)\n"),
        }
        for tt_name, tt_body in tt_files.items():
            with io.open(os.path.join(tt_box, tt_name), "w",
                         encoding="utf-8") as fh:
                fh.write(tt_body)
        # The table times neither suite: its one entry names a file that is
        # gone (a ghost - the shape a rename leaves). 1000 slot-seconds over
        # the three slots the staged suite holds is well above the floor at
        # any factor of one or more, so the floor and the calibrated figure
        # cannot coincide.
        tt_rows = dict((r["path"], r) for r in sweep(
            ["plain-suite", "staged-suite"], jobs=4, repo=tt_box,
            costs={"renamed-away": 1000.0}))
        tt_want = int(-(-TIMEOUT_PER_COST * 1000.0 // 3))
        check("tt0 a STAGED suite the cost table does not time gets the largest "
              "timeout any entry in it would be given at the same slots - a "
              "ghost's included - never the floor, while an untimed ordinary "
              "file gets the floor: %r"
              % (dict((k, v.get("timeout")) for k, v in tt_rows.items()),),
              tt_rows["staged-suite"].get("timeout") == tt_want
              and tt_want > DEFAULT_TIMEOUT
              and tt_rows["plain-suite"].get("timeout") == DEFAULT_TIMEOUT
              and all(r["ok"] for r in tt_rows.values()))
        tt_heavy = {"heavy": 1500.0, "light": 10.0}
        tt_to = [file_timeout("new", tt_heavy, slots=3, staged=True),
                 file_timeout("new", tt_heavy, slots=3, staged=False),
                 file_timeout("heavy", tt_heavy, slots=3, staged=True),
                 file_timeout("new", {}, slots=3, staged=True),
                 file_timeout("new", tt_heavy, slots=3, staged=True, cap=400)]
        check("tt1 ...and directly: a staged file with no entry is never given "
              "less than the heaviest recorded staged file holding the same "
              "slots, an ordinary one gets the floor, an empty table gives the "
              "floor, and a cap bounds every answer: %r" % (tt_to,),
              tt_to == [int(-(-TIMEOUT_PER_COST * 1500.0 // 3)), DEFAULT_TIMEOUT,
                        int(-(-TIMEOUT_PER_COST * 1500.0 // 3)), DEFAULT_TIMEOUT,
                        400]
              and tt_to[0] > DEFAULT_TIMEOUT)

        tt_late = dict((r["path"], r) for r in sweep(
            ["a-slow", "b-quick"], jobs=1, repo=tt_box,
            costs={"a-slow": 100.0}, deadline=60))
        check("tt2 under a deadline a file started late is given only what is "
              "left of it - one worker, so `b-quick` starts after `a-slow`'s "
              "1.5s and gets under the 60s the first file got: %r"
              % (dict((k, v.get("timeout")) for k, v in tt_late.items()),),
              tt_late["a-slow"].get("timeout") <= 60
              and tt_late["b-quick"].get("timeout") < 60
              and all(r["ok"] for r in tt_late.values()))
        tt_t0 = time.time()
        tt_hung = sweep(["hung"], jobs=1, repo=tt_box, deadline=3)[0]
        tt_took = time.time() - tt_t0
        check("tt3 a file that hangs past the deadline is NAMED as a timeout "
              "when the deadline falls, not waited on until its own calibrated "
              "timeout - which is what lets the sweep say which file hung "
              "before the CI job's own limit kills it: %r after %.1fs"
              % (tt_hung.get("why"), tt_took),
              tt_hung["ok"] is False
              and "did not finish within" in (tt_hung.get("why") or "")
              and tt_took < 30)
        # Costliest first, so `hung` holds the one worker past the deadline
        # and `b-quick`, a file that passes in well under a second, is
        # admitted after it: run, it would read green.
        tt_t0 = time.time()
        tt_queue = dict((r["path"], r) for r in sweep(
            ["hung", "b-quick", "split-quick"], jobs=1, repo=tt_box,
            costs={"hung": 100.0, "b-quick": 1.0, "split-quick": 1.0},
            deadline=3))
        tt_took = time.time() - tt_t0
        tt_refused = "not started: the sweep's deadline of 3s had passed"
        check("tt3b ...and a job admitted after the deadline is NOT STARTED but "
              "named as such, where a one-second timeout would still have "
              "spent a slot on it - a staged suite none of whose blocks "
              "started is that one row, with no replay: %r after %.1fs"
              % (dict((k, (v["ok"], v.get("why"), v.get("output")))
                      for k, v in tt_queue.items()), tt_took),
              tt_queue["b-quick"]["ok"] is False
              and tt_queue["b-quick"].get("why") == tt_refused
              and tt_queue["b-quick"].get("seconds") is None
              and tt_queue["split-quick"]["ok"] is False
              and tt_queue["split-quick"].get("why") == tt_refused
              and tt_queue["split-quick"].get("output") == tt_refused
              and tt_files["split-quick"].count("time.sleep") == 0
              and "did not finish within" in (tt_queue["hung"].get("why") or "")
              and tt_took < 30)
        # WHETHER THE KILLED BLOCK PRINTED ANYTHING is the runner's speed, not
        # the sweep's: a deadline is a wall-clock kill, and a block still
        # starting up when it falls has printed nothing to carry. So the
        # witness, not a margin, says which runs owe the partial line, and
        # the deadline doubles until one does. The first run delays the
        # print past its deadline on purpose - the slow runner made on every
        # runner - so the runs that owe no partial line are judged too.
        tt_tries = []
        for tt_deadline, tt_delay in ((1, 2.0), (2, 0), (4, 0), (8, 0)):
            if os.path.exists(tt_witness):
                os.remove(tt_witness)
            with io.open(os.path.join(tt_box, "split-hang"), "w",
                         encoding="utf-8") as fh:
                fh.write(tt_hang(tt_delay))
            tt_t0 = time.time()
            tt_cut = sweep(["split-hang"], jobs=1, repo=tt_box,
                           deadline=tt_deadline)[0]
            tt_tries.append({"deadline": tt_deadline, "ok": tt_cut.get("ok"),
                             "printed": os.path.exists(tt_witness),
                             "took": round(time.time() - tt_t0, 1),
                             "out": tt_cut.get("output") or ""})
            if tt_tries[-1]["printed"]:
                break

        def tt_cut_holds(run):
            # Every run, printed or not: the timed-out block and the refused
            # one each a failing case naming why, the replay never a hang of
            # its own - and the partial line at most once, and exactly once
            # in a run whose block got as far as printing it.
            out = run["out"]
            partial = out.count("tt-partial-before-the-hang")
            return (run["ok"] is False
                    and (partial == 1 if run["printed"] else partial <= 1)
                    and re.search(r"(?m)^FAIL x-block DID NOT REPORT .*did "
                                  r"not finish within \d+s", out) is not None
                    and re.search(r"(?m)^FAIL y-block DID NOT REPORT .*not "
                                  r"started: the sweep's deadline of %ds had "
                                  r"passed" % (run["deadline"],), out)
                    is not None
                    and "PASS ty1" not in out
                    and out.rstrip().endswith(
                        "SELFTEST FAILED: 0/2 cases " + "passed")
                    and run["took"] < 30)
        check("tt3c ...a staged suite cut by the deadline is still REPLAYED, "
              "past it, with what its killed block had printed, its block "
              "killed by the timeout and its block refused each one failing "
              "case naming why - the replay never read as a hang of its own, "
              "and the verdict is the same however slow the runner starts a "
              "process: %r"
              % ([dict(r, out=r["out"][-900:]) for r in tt_tries],),
              tt_tries[-1]["printed"]
              and all(tt_cut_holds(r) for r in tt_tries))
    finally:
        remove_tree(tt_box)

    tt_entries = [
        block_entry("x", "x.json", {"code": None, "partial": "where it hung\n",
                                    "output": "did not finish within 7s"}),
        block_entry("y", "y.json", {"code": 0, "partial": "never read\n",
                                    "output": "1/1 done\n"}),
        block_entry("z", "z.json", not_started("z-suite", 9))]
    check("tt3d block_entry hands the replay a killed block's partial output as "
          "its output and the timeout as why, a finished block's own output "
          "and never a partial, and a refused block an empty output: %r"
          % (tt_entries,),
          [(e["out"], e["why"]) for e in tt_entries]
          == [("where it hung\n", "did not finish within 7s"),
              ("1/1 done\n", ""),
              ("", "not started: the sweep's deadline of 9s had passed")])
    tt_env = [sweep_deadline({"CI": "true"}), sweep_deadline({"CI": "false"}),
              sweep_deadline({})]
    check("tt4 the deadline applies on a CI runner, where a job limit exists to "
          "beat, and nowhere else - a workstation run has no runner to be "
          "killed by: %r" % (tt_env,),
          tt_env == [SWEEP_DEADLINE, None, None])
    tt_ci_path = os.path.join(REPO, ".github", "workflows", "ci.yml")
    with io.open(tt_ci_path, encoding="utf-8") as fh:
        tt_ci = fh.read()
    tt_job = re.search(r"^  selftests:\n(?:    .*\n)*?    timeout-minutes: (\d+)",
                       tt_ci, re.M)
    tt_minutes = int(tt_job.group(1)) if tt_job else None
    tt_costs, _tt_problem = load_costs(COSTS_PATH)
    tt_bcosts, _tt_bproblem = load_block_costs(COSTS_PATH)
    # Every job a sweep of the live tree starts, with the timeout it is given
    # on four slots: a block's from its own figure or its suite's share, a
    # file's at the slots it asks for.
    tt_units = unit_timeouts(sweep_files(), 4, tt_costs, DEFAULT_TIMEOUT,
                             block_costs=tt_bcosts)
    tt_top = max(tt_units, key=lambda u: u[2])
    tt_most = tt_top[2]
    check("tt5 the deadline plus the setup allowance fits inside the `selftests` "
          "job's own timeout-minutes in ci.yml, so a hung file is named before "
          "the runner cancels the job, and no file's or block's CALIBRATED "
          "timeout on the live table, at the slots it asks for, reaches past "
          "it - so the deadline cuts a hang, or a job admitted late, and never "
          "the margin a heavy one was given: deadline %ds + setup %ds vs %r "
          "minutes; longest timeout %ds (%s%s, basis %s)"
          % (SWEEP_DEADLINE, CI_SETUP_ALLOWANCE, tt_minutes, tt_most,
             tt_top[0], "" if tt_top[1] is None else " " + tt_top[1],
             tt_top[3]),
          tt_minutes is not None and len(tt_units) > 100
          and SWEEP_DEADLINE + CI_SETUP_ALLOWANCE < tt_minutes * 60
          and tt_most <= SWEEP_DEADLINE)

    # tt5 bounds a staged suite run WHOLE at the grant it asks for, but its
    # grant is what is free when its ticket comes up (`slot_gate`), and it keeps
    # that number to its last block: admitted with one slot, it runs every block
    # in turn, at a timeout calibrated to one slot. So each such suite is
    # bounded again at one slot, the least it can be admitted with - which
    # covers every admission order a rebalanced table can produce, and the
    # serial cost too, since a timeout is never under the cost it is a
    # multiple of. A suite whose blocks the sweep runs as its own jobs holds
    # one slot per block already and is tt5's. The live half reads every suite
    # the sweep would run whole, and says so when there is none; the planted
    # half is the case that goes red, a whole-run suite costly enough that
    # one slot puts its timeout past the deadline, beside a light one and a
    # split one that must stay quiet.
    def tt_late(found, costs):
        return [(p, file_timeout(p, costs, DEFAULT_TIMEOUT, 1, staged=True))
                for p, labels in sorted(found.items()) if not labels
                and file_timeout(p, costs, DEFAULT_TIMEOUT, 1,
                                 staged=True) > SWEEP_DEADLINE]
    tt_found = staged_blocks(sweep_files())
    tt_whole = sorted(p for p, labels in tt_found.items() if not labels)
    tt_live_late = tt_late(tt_found, tt_costs)
    tt_planted = tt_late({"t/heavy-whole": [], "t/light-whole": [],
                          "t/split-blocks": ["a-block", "b-block"]},
                         {"t/heavy-whole": SWEEP_DEADLINE,
                          "t/light-whole": 10.0,
                          "t/split-blocks": SWEEP_DEADLINE * 4})
    check("tt5b a staged suite the sweep runs whole, admitted with ONE slot, "
          "still has a timeout inside the deadline - so a table that puts a "
          "heavy one behind another cannot have the deadline cut a run that "
          "is slow and not hung: run whole %s; past the deadline at one slot "
          "%r; planted %r"
          % (tt_whole or "none - every staged suite runs block by block",
             tt_live_late, tt_planted),
          len(tt_found) > 0 and tt_live_late == []
          and [p for p, _s in tt_planted] == ["t/heavy-whole"])

    # --- a mutating gate sweep holds a marker; this sweep refuses to read the tree ---
    import _suite
    mk_box = tempfile.mkdtemp(prefix="sweep-marker-")
    try:
        mk_dead = subprocess.Popen([sys.executable, "-c", "pass"])
        mk_dead.wait()
        mk_out, mk_err = io.StringIO(), io.StringIO()
        check("mk0 no marker: the sweep proceeds and says nothing",
              marker_gate(mk_box, mk_out, mk_err) is None
              and mk_out.getvalue() == "" and mk_err.getvalue() == "")

        _suite.hold(mk_box, pid=os.getpid())
        mk_out, mk_err = io.StringIO(), io.StringIO()
        mk_code = marker_gate(mk_box, mk_out, mk_err)
        check("mk1 a LIVE marker refuses with exit 2 and names the marker file and "
              "the pid: %r" % (mk_err.getvalue(),),
              mk_code == 2 and _suite.MARKER_NAME in mk_err.getvalue()
              and str(os.getpid()) in mk_err.getvalue())

        _suite.hold(mk_box, pid=mk_dead.pid)
        mk_out, mk_err = io.StringIO(), io.StringIO()
        mk_code = marker_gate(mk_box, mk_out, mk_err)
        check("mk2 a marker whose pid is DEAD is ignored - the sweep proceeds - and "
              "says that it did: %r / %r" % (mk_out.getvalue(), mk_err.getvalue()),
              mk_code is None and "stale" in mk_out.getvalue()
              and str(mk_dead.pid) in mk_out.getvalue())
    finally:
        remove_tree(mk_box)

    # --- a named list of suites: exactly those, under the same grading -------
    # Three halves, because each fails alone. The reading of argv (a flag's
    # VALUE is not a path; an unknown path is refused by name, never dropped);
    # the run (the named files and no other, each graded by the rule a whole
    # sweep applies - the contract and the scratch-directory watch included);
    # and the wiring through `main`, which a correct reader and a correct
    # sweep would both pass with `main` still running the whole tree.
    nl_title = ("a sweep given suite paths runs exactly those (graded by the "
                "same rules, contract and debris included) and refuses a path "
                "that is not a suite in the tree, naming it")
    # Fixture names carry no extension: the interpreter runs a path whatever it
    # is called, and a name ending in the Python one would read as a reference.
    nl_swept = ["tests/test_a", "tools/b", "tools/c",
                "tools/d"]
    nl_read = named_suites(["--jobs", "3", "tools/c", "--quiet",
                            "tests/test_a", "--timeout=9",
                            "--encoding", "cp1252", "tools/c"], nl_swept)
    nl_whole = named_suites(["--jobs", "3", "--record-costs", "tools/b",
                             "--quiet"], nl_swept)
    nl_unknown = named_suites(["tools/b", "README.md", "tools/gone"],
                              nl_swept)
    nl_shard = named_suites(["--shard", "1/3", "tools/b"], nl_swept)
    nl_box = tempfile.mkdtemp(prefix="sweep-named-")
    try:
        nl_bodies = {
            "ok": "print('ALL PASS: 2/2 cases passed')\n",
            "silent": "print('ran some things')\n",
            "leaky": ("open('left-here.txt', 'w').write('x')\n"
                      "print('ALL PASS: 1/1 cases passed')\n"),
            "unnamed": "print('ALL PASS: 1/1 cases passed')\n",
        }
        for nl_name, nl_body in nl_bodies.items():
            with io.open(os.path.join(nl_box, nl_name), "w",
                         encoding="utf-8") as nl_fh:
                nl_fh.write(nl_body)
        nl_named, nl_why = named_suites(["leaky", "silent", "ok"],
                                        sorted(nl_bodies))
        nl_rows = dict((r["path"], r) for r in sweep(
            nl_named or [], jobs=2, repo=nl_box, timeout=30))
    finally:
        remove_tree(nl_box)
    nl_refused = subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--jobs", "2",
         "tools/not-a-suite"], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=120)
    nl_real = "tests/test__cli_fmt.py"
    nl_ran = subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--jobs", "2", nl_real],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    nl_text = child_text(nl_ran.stdout)
    nl_err = child_text(nl_refused.stderr)
    nl_rowlines = [ln.split()[1] for ln in nl_text.splitlines()
                   if ln.startswith("  ok ") or ln.startswith("  FAILED ")]
    check("%s: read %r, whole %r, unknown %r, shard %r; rows %r; refused exit "
          "%r %r / out %r; real exit %r rows %r tail %r"
          % (nl_title, nl_read, nl_whole, nl_unknown, nl_shard,
             dict((p, (r["ok"], r["why"])) for p, r in nl_rows.items()),
             nl_refused.returncode, nl_err[-200:],
             child_text(nl_refused.stdout)[-120:],
             nl_ran.returncode, nl_rowlines, nl_text[-160:]),
          nl_read == (["tests/test_a", "tools/c"], None)
          and nl_whole == ([], None)
          and nl_unknown[0] is None
          and "README.md" in (nl_unknown[1] or "")
          and "tools/gone" in (nl_unknown[1] or "")
          and "tools/b" not in (nl_unknown[1] or "")
          and nl_shard[0] is None and "--shard" in (nl_shard[1] or "")
          and nl_why is None
          and sorted(nl_rows) == ["leaky", "ok", "silent"]
          and nl_rows["ok"]["ok"] and nl_rows["ok"]["cases"] == 2
          and not nl_rows["silent"]["ok"]
          and "no --selftest" in (nl_rows["silent"]["why"] or "")
          and not nl_rows["leaky"]["ok"]
          and "left-here.txt" in (nl_rows["leaky"]["why"] or "")
          and nl_refused.returncode == 2
          and "tools/not-a-suite" in nl_err
          and b"sweep:" not in nl_refused.stdout
          and nl_ran.returncode == 0 and nl_rowlines == [nl_real]
          and "1/1 files ok" in nl_text)

    # --- the legacy pass also changes the locale, and checks that it took -----
    # The suite reads a file holding valid UTF-8 with no encoding named. Under a
    # UTF-8 locale that is fine, so a pass that only set the stdio codec never saw
    # the defect; under the legacy locale it must raise. The second suite names its
    # encoding and must pass under both. The pins are the ones this machine's
    # verdict settles, as `main` hands them on: where it keeps the stdio half
    # only (windows, linux's C locale) the bare suite's verdict is not asserted.
    ll_title_a = ("under --encoding cp1252 a child suite that reads a UTF-8 file "
                  "with no encoding fails where the locale is pinned, and the "
                  "same suite naming its encoding passes")
    ll_title_b = ("a legacy-encoding pass whose child still reports UTF-8 as its "
                  "preferred encoding is refused as could-not-run where the pins "
                  "are applied, naming the encoding it saw, and windows, given "
                  "none, is neither asked nor refused")
    ll_verdict = legacy_locale_verdict(environ=os.environ)
    ll_box = tempfile.mkdtemp(prefix="sweep-locale-")
    try:
        with io.open(os.path.join(ll_box, "data"), "wb") as ll_fh:
            ll_fh.write(u"café".encode("utf-8"))
        ll_head = ("import os\n"
                   "p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "
                   "'data')\n")
        ll_bodies = {
            "bare": ll_head + "t = open(p).read()\n"
                    "print('ALL PASS: 1/1 cases passed')\n",
            "named": ll_head + "t = open(p, encoding='utf-8').read()\n"
                     "print('ALL PASS: 1/1 cases passed')\n",
        }
        for ll_name, ll_body in ll_bodies.items():
            with io.open(os.path.join(ll_box, ll_name), "w",
                         encoding="utf-8") as ll_fh:
                ll_fh.write(ll_body)
        # The plain half is given a UTF-8 environment explicitly: this suite may
        # itself be running under the legacy pass, and inheriting its pins would
        # make the "reads fine under UTF-8" premise false.
        ll_utf8 = dict(os.environ, LC_ALL="C.UTF-8", PYTHONUTF8="1")
        ll_plain = dict((n, run_one(n, repo=ll_box, timeout=30, environ=ll_utf8))
                        for n in ("bare", "named"))
        ll_legacy = dict((r["path"], r) for r in sweep(
            ["bare", "named"], jobs=2, repo=ll_box, timeout=30,
            encoding="cp1252", locale_vars=ll_verdict["locale"]))
    finally:
        remove_tree(ll_box)
    check("%s (pins %r: plain %r, legacy %r)" % (
              ll_title_a, ll_verdict["locale"],
              dict((p, r["code"]) for p, r in ll_plain.items()),
              dict((p, (r["ok"], r["why"])) for p, r in ll_legacy.items())),
          ll_verdict["problem"] is None
          and ll_plain["bare"]["code"] == 0 and ll_plain["named"]["code"] == 0
          and ll_legacy["named"]["ok"]
          and (not ll_verdict["locale"] or (
              not ll_legacy["bare"]["ok"]
              and "exited" in ll_legacy["bare"]["why"])))

    ll_good = legacy_locale_verdict(environ=os.environ)
    ll_bad = legacy_locale_verdict(
        environ=os.environ, locale_vars={"PYTHONUTF8": "1", "LC_ALL": "C.UTF-8"})
    # Each platform's own contract, asserted rather than skipped: windows is
    # given no pins and asked nothing, so neither run refuses there.
    if os.name == "nt":
        ll_b_ok = (ll_good["problem"] is None and ll_bad["problem"] is None
                   and ll_good["reported"] is None and not ll_good["locale"])
    else:
        ll_b_ok = (ll_good["problem"] is None and ll_bad["problem"] is not None
                   and "could-not-run" in ll_bad["problem"]
                   and ("utf-8" in ll_bad["problem"].lower()
                        or "utf8" in ll_bad["problem"].lower()))
    check("%s (on %s: honest %r, UTF-8 child %r)"
          % (ll_title_b, os.name, ll_good, ll_bad), ll_b_ok)

    # --- the pin is kept only where it is faithful ----------------------------
    # Fed the pair each platform's child REPORTED under the pins (measured:
    # macOS a non-UTF-8 preferred encoding with UTF-8 file names, linux's C
    # locale ASCII for both, windows not asked). A pin that also makes file
    # NAMES ASCII simulates no platform, so linux runs the stdio half only and
    # says so. The macOS row is there for the other direction: a decision that
    # never pins would pass every other row.
    ll_title_c = ("the legacy-encoding pass pins a locale only where the child "
                  "then has a non-UTF-8 preferred encoding and a UTF-8 "
                  "filesystem encoding, and says which half ran where it cannot")
    ll_rows = {
        "macos": locale_decision("posix", ("US-ASCII", "utf-8"), "cp1252"),
        "linux": locale_decision("posix", ("ANSI_X3.4-1968", "ascii"), "cp1252"),
        "windows": locale_decision("nt", None, "cp1252"),
        "utf8": locale_decision("posix", ("UTF-8", "utf-8"), "cp1252"),
    }
    ll_os = {"macos": "posix", "linux": "posix", "windows": "nt", "utf8": "posix"}
    ll_pins = dict((k, locale_pins(ll_os[k], "cp1252", v["locale"]))
                   for k, v in ll_rows.items() if v["problem"] is None)
    ll_live = legacy_locale_verdict(environ=os.environ)
    check("%s (%r; pins %r; this machine %r)" % (ll_title_c, ll_rows, ll_pins,
                                                 ll_live),
          ll_rows["macos"]["problem"] is None
          and ll_rows["macos"]["locale"] == LEGACY_LOCALE_VARS
          and ll_pins["macos"].get("LC_ALL") == "C"
          and "both halves" in ll_rows["macos"]["line"]
          and ll_rows["linux"]["problem"] is None
          and ll_rows["linux"]["locale"] == {}
          and "LC_ALL" not in ll_pins["linux"]
          and ll_pins["linux"].get("PYTHONIOENCODING") == "cp1252"
          and "only the stdio half" in ll_rows["linux"]["line"]
          and "ascii" in ll_rows["linux"]["line"]
          and ll_rows["windows"]["problem"] is None
          and ll_rows["windows"]["locale"] == {}
          and "only the stdio half" in ll_rows["windows"]["line"]
          and "windows" in ll_rows["windows"]["line"]
          and ll_rows["utf8"]["problem"] is not None
          and "could-not-run" in ll_rows["utf8"]["problem"]
          and (os.name == "nt" or (ll_live["reported"] is not None
                                   and len(ll_live["reported"]) == 2)))


    # --- the pins are a function of the platform asked about ------------------
    # Each platform's pins computed for every os_name the table holds, so a
    # host that is one of them cannot stand in for another. The windows asking
    # for a macOS-shaped verdict is the row that goes red when the host's own
    # os.name leaks back in; the posix asking for windows's empty verdict is
    # the other direction, where pins must not appear from nowhere.
    ll_mac = locale_decision("posix", ("US-ASCII", "utf-8"), "cp1252")
    ll_posix_default = locale_pins("posix", "cp1252")
    ll_mac_on_nt = locale_pins("nt", "cp1252", ll_mac["locale"])
    ll_mac_on_posix = locale_pins("posix", "cp1252", ll_mac["locale"])
    ll_win_on_posix = locale_pins("posix", "cp1252",
                                  locale_decision("nt", None, "cp1252")["locale"])
    ll_win_default = locale_pins("nt", "cp1252")
    check("the pins for a platform are the same whichever host computes them "
          "(%r %r %r %r %r)" % (ll_posix_default, ll_mac_on_nt, ll_mac_on_posix,
                                ll_win_on_posix, ll_win_default),
          ll_mac_on_nt == ll_mac_on_posix
          and ll_mac_on_nt == dict(LEGACY_LOCALE_VARS, PYTHONIOENCODING="cp1252")
          and ll_posix_default == ll_mac_on_posix
          and ll_win_on_posix == {"PYTHONIOENCODING": "cp1252"}
          and ll_win_default == {"PYTHONIOENCODING": "cp1252"}
          and locale_pins("nt", None) == {})


def _selftest():
    from _suite import run         # the house runner; tools/_suite.py says why here
    return run(_cases)


if __name__ == "__main__":
    from _output import safe_stdio
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    sys.exit(main(sys.argv[1:]))
