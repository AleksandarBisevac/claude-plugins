#!/usr/bin/env python3
"""Cases for `governance/run-test-gate.py`.

WHAT THIS FILE IS ABOUT, in one line: a gate is a MEASUREMENT, and the two ways
this one stopped being a measurement were both exit 0.

Measured live before any of this existed. A docs task's gate was
`pre-commit run --all-files`; `isort` and `black` are fix-in-place, so they
rewrote five source files the task does not own and reported `Passed` BECAUSE
they had. Then, narrowed to the task's own two markdown files, every hook
SKIPPED -- that repo configures Python hooks only -- and the task went to `done`
on exit 0 with zero checks performed. One design, both failure modes, and the
exit code separated neither from a real verdict.

THE `runner` SEAM IS THE WHOLE REASON THESE CASES EXIST. `run_gate` takes the
command runner as an argument, so a fix-in-place hook can be simulated by a
runner that touches a file, and a skipping hook by one that prints `Skipped`.
Without that seam every case here would need a repository with `pre-commit`
installed, which is to say there would be no cases.

`git` IS REAL, though. The mutation half is a `git status --porcelain` diff, and
faking that would test the arithmetic rather than the question -- so the fixture
is an actual repository and the "mutation" is an actual file appearing in it.
"""
import ast
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (PLUGIN_ROOT, for the schema read)
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402  (script_path: resolve by basename)
import _proc_group as _pg                          # noqa: E402  (the teardown `_tear_down` is)
import _journal_io                                 # noqa: E402  (the rows a stamp anchors)
import _invariants                                 # noqa: E402  (record_rels: the one record set)
import _tree_stamp                                 # noqa: E402  (the digest a row records)
import _evidence_io as _ev_io                      # noqa: E402  (STEP_KEYS: what a row keeps)
import _manifest_vocab                             # noqa: E402  (FULL_STATUS_WHOLE, for --full)
import _fmt as _rtg_fmt                            # noqa: E402  (where human_duration lives now)
import _manifest_phases as _phases                 # noqa: E402  (the identity pin below: an
#                                  alias, not a second body)
import _verdict_binding                            # noqa: E402  (the commit binding a
#                                  green row with a pre-gate step must still meet)
import _runner_output as _ro                       # noqa: E402  (the runner readers the
#                                  gate imports: the identity pin beside fl0)
import io as _io
import contextlib as _ctx

M = _loader.load_script("run-test-gate.py", "rtg")
_AT = _loader.load_script("audit-task.py", "rtg_audit_task")  # its parser, for the remedy pins
# This suite's fixtures name an identity on the commit that needs one and leave
# the branch name to git, so the fixture helper is handed git with no flags
# beyond the shared switch that keeps background maintenance out of fixtures.
_PLAIN_GIT = ("git",) + _harness.NO_AUTO_MAINTENANCE

# --- which half of a platform split a case may assert -------------------------
# READ THE WAY THE PRODUCT READS IT, never off `sys.platform`. `_tear_down`
# branches on `os.killpg`, `shares_our_group` calls `os.getpgid`, and `_shell`
# hands an interrupt to whatever `os.kill` does here - so those names, and not a
# platform's name, are what decides which side of a split exists on this machine.
# A case that guessed by platform name could be right about the name and wrong
# about the mechanism, and the mechanism is the thing it needed.
#
# ONE CONSTANT, NOT THREE. `os.getpgid` gets no constant here on purpose: the
# skips are graded on a fresh `hasattr` rather than on whatever the `if` above
# them read, so a name kept for both jobs would have made the grade circular -
# `console_events()` carries that reasoning in full.
HAS_KILLPG = hasattr(os, "killpg")
# `os.kill(pid, SIGINT)` is an INTERRUPT only where signals are real. Where
# `signal.CTRL_C_EVENT` exists, python documents `os.kill` as generating a
# console-control event for that value and for CTRL_BREAK_EVENT, and as
# terminating the target through TerminateProcess for ANY OTHER value - SIGINT
# among them. A case that must interrupt a child rather than kill it needs this.
SENDS_REAL_SIGNALS = not hasattr(signal, "CTRL_C_EVENT")


def console_events():
    """The values `os.kill` delivers as console-control events here; () on posix.

    THE EVIDENCE BEHIND THE SKIP, COMPUTED A SECOND TIME ON PURPOSE. A skip is
    graded on whether the mechanism it names is really missing, and grading it on
    the very constant the `if` above it read would compare a value with itself:
    the branch could not be taken unless the evidence already said yes, so the
    grade could never be anything but a pass. Two reads is the floor for a check
    that has to be able to fail, and the second one is this - which also asks the
    question one step more sharply than the constant does, by naming SIGINT.
    """
    return tuple(v for v in (getattr(signal, "CTRL_C_EVENT", None),
                             getattr(signal, "CTRL_BREAK_EVENT", None))
                 if v is not None)

# The step a process-tree case runs, as a SCRIPT rather than as shell syntax.
# `sleep 30 & echo $! > f; sleep 30` is three things `cmd.exe` does not have, so
# on the windows leg the step exited immediately, no grandchild was ever started,
# and the case reported a teardown it had never exercised. One command with no
# operators in it is the same command on both platforms, and it builds the same
# shape either way: the shell starts this helper, this helper starts a
# grandchild, and the narrow kill `_tear_down` exists to replace reaches neither.
#
# THE GRANDCHILD IS MEASURED BY WHAT IT WRITES. The harm has always been stated
# as "a survivor keeps writing into the tree the gate is about to describe", so
# the file it is writing is the honest instrument - and a pid probe is not one
# here anyway: `os.kill(pid, 0)` on windows is a console-control event that takes
# a process GROUP id, and a grandchild leads no group.
CHILD_SOURCE = """\
import os
import subprocess
import sys
import time

MODE = sys.argv[1]
BEAT = sys.argv[2]

if MODE == "beat":
    while True:
        fh = open(BEAT, "a")
        fh.write("x")
        fh.close()
        time.sleep(0.05)
elif MODE == "stall":
    sys.stdout.write("marker\\n")
    sys.stdout.flush()
    time.sleep(30)
else:
    kid = subprocess.Popen([sys.executable, sys.argv[0], "beat", BEAT])
    fh = open(sys.argv[3], "w")
    fh.write("%d %d" % (os.getpid(), kid.pid))
    fh.close()
    time.sleep(30)
"""

# Long enough for two interpreters to start on the slowest leg, short enough that
# the case is not the reason the suite takes as long as it does.
TREE_TIMEOUT = 5

# --- what a runner leaves behind, per reporter --------------------------------
# These fixtures are TAKEN FROM THE REPORTERS rather than written to suit the
# reader. The discriminator below is keyed on shapes this file recognises, so a
# fixture invented alongside it would encode the same assumption twice and go
# green against a reader that cannot fire in the field. Every one below is what
# the named tool actually prints, trimmed; the
# tallies are all the SAME RUN - one pass and a hundred and thirty-nine failures
# - because that failure count is the exit status the fault turns on.
#
# THE SHARED SHAPE IS DELIBERATE: each of these runners exits with a number that
# is a COUNT and not a verdict, so exit 139 is ambiguous for all of them in
# exactly the way `128 + SIGSEGV` is.
MOCHA_JSON = """\
{
  "stats": {
    "suites": 12,
    "tests": 140,
    "passes": 1,
    "pending": 0,
    "failures": 139,
    "start": "2026-09-10T09:00:00.000Z",
    "end": "2026-09-10T09:00:12.000Z",
    "duration": 12000
  },
  "tests": [],
  "pending": [],
  "failures": [],
  "passes": []
}
"""
MOCHA_XUNIT = """\
<testsuite name="Mocha Tests" tests="140" failures="139" errors="139" \
skipped="0" timestamp="Thu, 10 Sep 2026 09:00:00 GMT" time="12.0000">
<testcase classname="order" name="totals a basket" time="0.001"/>
</testsuite>
"""
MOCHA_MIN = """\

  1 passing (12s)
  139 failing

  1) order
       rejects an empty basket:
     AssertionError: expected 0 to equal 1
"""
NUNIT_REPORT = """\
NUnit Console Runner 3.15.0
Test Count: 140, Passed: 1, Failed: 139, Warnings: 0, Inconclusive: 0, Skipped: 0
"""
CHECKSTYLE_REPORT = """\
Starting audit...
[ERROR] src/Main.java:12:1: Missing a Javadoc comment. [JavadocMethod]
Audit done.
Checkstyle ends with 139 errors.
"""
# THREE TAP FIXTURES WHERE THERE WAS ONE, AND THE SPLIT IS THE POINT.
# A single fixture carried BOTH the opening plan line and the closing tallies,
# so it matched whichever alternative was left and deleting either one kept
# `sk5e` green - a case that could not see the difference between "the runner
# closed" and "the runner started". A TAP plan is legal at either end of the
# stream and the classic form prints it FIRST, so each shape now has a fixture
# that exercises it alone.
#
# `tape`'s shape: the plan opens and the tallies close. Read for the TALLIES.
TAP_REPORT = """\
TAP version 13
1..140
ok 1 order totals a basket
not ok 2 order rejects an empty basket
# tests 140
# pass 1
# fail 139
"""
# `Test::More` under `done_testing()`: the plan is the LAST line and there are no
# tallies at all, which is the shape that would be lost by deleting the plan
# alternative rather than positioning it.
TAP_PLAN_LAST = """\
ok 1 - order totals a basket
not ok 2 - order rejects an empty basket
#   Failed test 'order rejects an empty basket'
#   at t/order.t line 12.
1..140
"""
# ...and the SAME classic stream killed after its second test: the plan is
# there, at the top, where it was written before any test ran.
TAP_KILLED = """\
TAP version 13
1..140
ok 1 order totals a basket
not ok 2 order rejects an empty basket
"""
VSTEST_REPORT = """\
Starting test execution, please wait...
Total tests: 140
     Passed: 1
     Failed: 139
Test Run Failed.
"""

# ...and the one shape that is NOT a report: `pre-commit` mid-run, with a hook
# already logged and the next one's line unfinished, which is what an
# out-of-memory reaper leaves. The arm meant to catch this configuration
# cannot fire here, because `ran_count` tallies LINES for `_STEP_WORDS` and so
# never answers None.
PRECOMMIT_KILLED = """\
check yaml...............................................................Passed
black...................................................................."""

# ...and the same wrapper with a hook that DOES publish a summary. `pre-commit`
# runs other runners, so pytest's own closing line is an end-of-run report for
# THAT HOOK and mid-flight for the step - `mypy` had not finished when the
# reaper arrived. Here `summary_count` answers a number, so the summary arm of
# `reached_a_verdict` said the step had spoken for its exit code and an
# OOM-killed composite was graded `failed`.
PRECOMMIT_HOOK_SUMMARY = """\
check yaml...............................................................Passed
pytest...................................................................Failed
- hook id: pytest
- exit code: 1

==================== 1 failed, 3 passed, 2 skipped in 0.42s ====================

mypy....................................................................."""


# --- what a runner prints when it reached no verdict ----------------------------
# CAPTURED, NOT COMPOSED. Each of these is what the named tool printed on this
# machine when it was driven into the state the name describes, trimmed only of
# a long relative prefix on a stack frame, and the one cmd.exe line, which is
# labelled as NOT captured where it sits. The shells were run as `sh -c`,
# `dash -c`, `zsh -c` and `bash -c` over a word that names no program (the
# word itself swapped for the entry the cases use); vitest 4.1.10 was
# run as `vitest run src/a.ts` over a tree whose only file is not a test; jest
# 30.0.5 was run with `--maxWorkers=2 --ci` over suites one of which calls
# `process.kill(process.pid, 'SIGSEGV')` inside a worker, and again over a
# suite with a syntax error. A fixture written to suit the reader would agree
# with it by construction.
SH_NOT_FOUND = "/bin/sh: lint,format,typecheck,test: command not found\n"
DASH_NOT_FOUND = "/bin/sh: 1: lint,format,typecheck,test: not found\n"
ZSH_NOT_FOUND = "zsh:1: command not found: lint,format,typecheck,test\n"
BASH_NOT_FOUND = "bash: line 1: lint,format,typecheck,test: command not found\n"
# cmd.exe's wording, which `_NO_VERDICT_SIGNATURES` deliberately does NOT read:
# no capture of it exists here, and an unanchored phrase at exit 1 would turn a
# windows harness's real failure into an infrastructure excuse. No plan command
# is handed to cmd.exe any more, but a command may still start it itself - a
# `cmd /c` step prints exactly this - so `nv7` still pins the refusal to read it.
CMD_NOT_RECOGNIZED = ("'lint' is not recognized as an internal or external "
                      "command,\r\noperable program or batch file.\r\n")
VITEST_NO_FILES = """\

 RUN  v4.1.10 /proj

No test files found, exiting with code 1

filter: src/a.ts
include: **/*.{test,spec}.?(c|m)[jt]s?(x)
exclude:  **/node_modules/**, **/.git/**
"""
JEST_KILLED_SUITE = "src/features/projects/create-project-duplicate-title.e2e.test.js"
JEST_WORKER_KILLED = """\
PASS src/features/projects/list.test.js
PASS src/features/projects/other.test.js
FAIL src/features/projects/create-project-duplicate-title.e2e.test.js
  ● Test suite failed to run

    A jest worker process (pid=4875) was terminated by another process: \
signal=SIGSEGV, exitCode=null. Operating system logs may contain more \
information on why this occurred.

      at ChildProcessWorker._onExit (../node_modules/jest-runner/node_modules/\
jest-worker/build/index.js:968:23)

Test Suites: 1 failed, 2 passed, 3 total
Tests:       2 passed, 2 total
Snapshots:   0 total
Time:        0.274 s
Ran all test suites.
"""
# ...the same run with a second suite that fails an ASSERTION. One real red
# beside the kill, so this is a verdict and it has to stay one.
JEST_KILLED_AND_RED = """\
PASS src/features/projects/other.test.js
PASS src/features/projects/list.test.js
FAIL src/features/projects/broken.test.js
  ● f

    expect(received).toBe(expected) // Object.is equality

    Expected: 2
    Received: 1

    > 1 | test('f', () => { expect(1).toBe(2); });
        |                             ^
      2 |

      at Object.toBe (src/features/projects/broken.test.js:1:29)

FAIL src/features/projects/create-project-duplicate-title.e2e.test.js
  ● Test suite failed to run

    A jest worker process (pid=4523) was terminated by another process: \
signal=SIGSEGV, exitCode=null. Operating system logs may contain more \
information on why this occurred.

      at ChildProcessWorker._onExit (../node_modules/jest-runner/node_modules/\
jest-worker/build/index.js:968:23)

Test Suites: 2 failed, 2 passed, 4 total
Tests:       1 failed, 2 passed, 3 total
Snapshots:   0 total
Time:        0.318 s
Ran all test suites.
"""
# ...and a suite that failed to run with NO signal: jest could not parse it.
# Same heading, a different first reason line, and no worker was killed.
JEST_UNPARSEABLE = """\
FAIL src/features/projects/syntax.test.js
  ● Test suite failed to run

    Jest encountered an unexpected token

    Jest failed to parse a file. This happens e.g. when your code or its \
dependencies use non-standard JavaScript syntax, or when Jest is not \
configured to support such syntax.

Test Suites: 1 failed, 1 total
Tests:       0 total
Snapshots:   0 total
Time:        0.149 s
Ran all test suites matching src/features/projects/syntax.
"""

# --- fixtures: an ordinary assertion failure, one runner at a time ------------
# `failing_lines`/`jest_failures` already answer "which CHECK failed" from these
# - the bullet title alone, per `_jest_failure_name`. What none of them answer is
# which FILE that check lives in, which is the suite path on the `FAIL` header
# above the bullet and is dropped on the floor today.
JEST_CART_FAIL = """\
FAIL src/cart.test.ts
  ● cart > rejects a negative quantity

    expected true to be false

Tests:       1 failed, 3 passed, 4 total
"""
# vitest prints the failing file TWICE - once beside a cross in the file tree,
# once again as `FAIL  <file> > <suite> > <name>` under `Failed Tests`. Only the
# second is read here: the first carries no `FAIL` word at all.
VITEST_CART_FAIL = """\
❯ src/cart.test.ts (5)
   × cart > rejects a negative quantity
FAIL  src/cart.test.ts > cart > rejects a negative quantity
 Tests  1 failed | 4 passed (5)
"""
PYTEST_CART_FAIL = """\
FAILED tests/test_cart.py::test_negative - AssertionError
=== 1 failed, 2 passed in 0.12s ===
"""
# mocha NUMBERS its failures and names only the check - no suite path is ever
# on the line, so this runner is recognised and still answers (None, ...).
MOCHA_CART_FAIL = """\
  4 passing (23ms)
  1 failing

  1) cart rejects a negative quantity:
     AssertionError: expected true to be false
"""
# A `FAIL` header naming only a vendored path - the one case where a real jest
# header exists and still names nothing this gate may attribute to the work.
JEST_VENDOR_ONLY_FAIL = """\
FAIL node_modules/some-pkg/dist/index.test.js
  ● x

Tests:       1 failed, 0 passed, 1 total
"""

# --- fixtures: what Playwright Test really prints ----------------------------
# CAPTURED, NOT WRITTEN. `@playwright/test` 1.56.0 (the version of the
# `playwright` library package.json pins), installed into a scratch directory
# and run as `npx playwright test --retries=1 --reporter=list` and again with
# `--reporter=line`, with `CI` unset and `FORCE_COLOR=0`. The spec holds one
# test that throws while `testInfo.retry === 0` and passes on its retry, one
# plain passing test and - for the RED captures - one test that always fails;
# the PROJECT capture adds a `playwright.config.js` declaring a single project
# named `alpha`. The one edit to the bytes: the absolute scratch directory on
# each `at ...` stack line is replaced by `<scratch>`, because the capture
# machine's home directory is not a thing this repository may carry. Everything
# else, the line reporter's cursor escapes included, is as it was printed.
PW_LIST_FLAKY = (
    '\n'
    'Running 2 tests using 1 worker\n'
    '\n'
    '  ✘  1 tests/flaky.spec.js:2:1 › settles on retry (1ms)\n'
    '  ✓  2 tests/flaky.spec.js:2:1 › settles on retry (retry #1) (3ms)\n'
    '  ✓  3 tests/flaky.spec.js:6:1 › always passes (0ms)\n'
    '\n'
    '\n'
    '  1) tests/flaky.spec.js:2:1 › settles on retry ────────────────────────────────────────────────────\n'
    '\n'
    '    Error: first attempt fails\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('settles on retry', async ({}, testInfo) => {\n"
    "    > 3 |   if (testInfo.retry === 0) throw new Error('first attempt fails');\n"
    '        |                                   ^\n'
    '      4 |   expect(1).toBe(1);\n'
    '      5 | });\n'
    "      6 | test('always passes', async () => {\n"
    '        at <scratch>/tests/flaky.spec.js:3:35\n'
    '\n'
    '  1 flaky\n'
    '    tests/flaky.spec.js:2:1 › settles on retry ─────────────────────────────────────────────────────\n'
    '  1 passed (599ms)\n'
)

PW_LINE_FLAKY = (
    '\n'
    'Running 2 tests using 1 worker\n'
    '\n'
    '\x1b[1A\x1b[2K[1/2] tests/flaky.spec.js:2:1 › settles on retry\n'
    '\x1b[1A\x1b[2K[2/2] tests/flaky.spec.js:2:1 › settles on retry (retry #1)\n'
    '\x1b[1A\x1b[2K  1) tests/flaky.spec.js:2:1 › settles on retry ────────────────────────────────────────────────────\n'
    '\n'
    '    Error: first attempt fails\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('settles on retry', async ({}, testInfo) => {\n"
    "    > 3 |   if (testInfo.retry === 0) throw new Error('first attempt fails');\n"
    '        |                                   ^\n'
    '      4 |   expect(1).toBe(1);\n'
    '      5 | });\n'
    "      6 | test('always passes', async () => {\n"
    '        at <scratch>/tests/flaky.spec.js:3:35\n'
    '\n'
    '\n'
    '\x1b[1A\x1b[2K[3/2] (retries) tests/flaky.spec.js:6:1 › always passes\n'
    '\x1b[1A\x1b[2K  1 flaky\n'
    '    tests/flaky.spec.js:2:1 › settles on retry ─────────────────────────────────────────────────────\n'
    '  1 passed (560ms)\n'
)

PW_LIST_RED = (
    '\n'
    'Running 3 tests using 2 workers\n'
    '\n'
    '  ✘  2 tests/flaky.spec.js:2:1 › settles on retry (1ms)\n'
    '  ✘  1 tests/hard.spec.js:2:1 › always fails (3ms)\n'
    '  ✓  4 tests/flaky.spec.js:2:1 › settles on retry (retry #1) (2ms)\n'
    '  ✘  3 tests/hard.spec.js:2:1 › always fails (retry #1) (3ms)\n'
    '  ✓  5 tests/flaky.spec.js:6:1 › always passes (1ms)\n'
    '\n'
    '\n'
    '  1) tests/hard.spec.js:2:1 › always fails ─────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '    Retry #1 ───────────────────────────────────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '  2) tests/flaky.spec.js:2:1 › settles on retry ────────────────────────────────────────────────────\n'
    '\n'
    '    Error: first attempt fails\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('settles on retry', async ({}, testInfo) => {\n"
    "    > 3 |   if (testInfo.retry === 0) throw new Error('first attempt fails');\n"
    '        |                                   ^\n'
    '      4 |   expect(1).toBe(1);\n'
    '      5 | });\n'
    "      6 | test('always passes', async () => {\n"
    '        at <scratch>/tests/flaky.spec.js:3:35\n'
    '\n'
    '  1 failed\n'
    '    tests/hard.spec.js:2:1 › always fails ──────────────────────────────────────────────────────────\n'
    '  1 flaky\n'
    '    tests/flaky.spec.js:2:1 › settles on retry ─────────────────────────────────────────────────────\n'
    '  1 passed (578ms)\n'
)

PW_LINE_RED = (
    '\n'
    'Running 3 tests using 2 workers\n'
    '\n'
    '\x1b[1A\x1b[2K[1/3] tests/hard.spec.js:2:1 › always fails\n'
    '\x1b[1A\x1b[2K[2/3] tests/flaky.spec.js:2:1 › settles on retry\n'
    '\x1b[1A\x1b[2K[3/3] tests/hard.spec.js:2:1 › always fails (retry #1)\n'
    '\x1b[1A\x1b[2K[4/3] (retries) tests/flaky.spec.js:2:1 › settles on retry (retry #1)\n'
    '\x1b[1A\x1b[2K  1) tests/flaky.spec.js:2:1 › settles on retry ────────────────────────────────────────────────────\n'
    '\n'
    '    Error: first attempt fails\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('settles on retry', async ({}, testInfo) => {\n"
    "    > 3 |   if (testInfo.retry === 0) throw new Error('first attempt fails');\n"
    '        |                                   ^\n'
    '      4 |   expect(1).toBe(1);\n'
    '      5 | });\n'
    "      6 | test('always passes', async () => {\n"
    '        at <scratch>/tests/flaky.spec.js:3:35\n'
    '\n'
    '\n'
    '\x1b[1A\x1b[2K[5/3] (retries) tests/flaky.spec.js:6:1 › always passes\n'
    '\x1b[1A\x1b[2K  2) tests/hard.spec.js:2:1 › always fails ─────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '    Retry #1 ───────────────────────────────────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '\n'
    '\x1b[1A\x1b[2K  1 failed\n'
    '    tests/hard.spec.js:2:1 › always fails ──────────────────────────────────────────────────────────\n'
    '  1 flaky\n'
    '    tests/flaky.spec.js:2:1 › settles on retry ─────────────────────────────────────────────────────\n'
    '  1 passed (590ms)\n'
)

PW_LIST_PROJECT_RED = (
    '\n'
    'Running 3 tests using 2 workers\n'
    '\n'
    '  ✘  2 [alpha] › tests/flaky.spec.js:2:1 › settles on retry (1ms)\n'
    '  ✘  1 [alpha] › tests/hard.spec.js:2:1 › always fails (3ms)\n'
    '  ✓  4 [alpha] › tests/flaky.spec.js:2:1 › settles on retry (retry #1) (2ms)\n'
    '  ✘  3 [alpha] › tests/hard.spec.js:2:1 › always fails (retry #1) (3ms)\n'
    '  ✓  5 [alpha] › tests/flaky.spec.js:6:1 › always passes (1ms)\n'
    '\n'
    '\n'
    '  1) [alpha] › tests/hard.spec.js:2:1 › always fails ───────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '    Retry #1 ───────────────────────────────────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '  2) [alpha] › tests/flaky.spec.js:2:1 › settles on retry ──────────────────────────────────────────\n'
    '\n'
    '    Error: first attempt fails\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('settles on retry', async ({}, testInfo) => {\n"
    "    > 3 |   if (testInfo.retry === 0) throw new Error('first attempt fails');\n"
    '        |                                   ^\n'
    '      4 |   expect(1).toBe(1);\n'
    '      5 | });\n'
    "      6 | test('always passes', async () => {\n"
    '        at <scratch>/tests/flaky.spec.js:3:35\n'
    '\n'
    '  1 failed\n'
    '    [alpha] › tests/hard.spec.js:2:1 › always fails ────────────────────────────────────────────────\n'
    '  1 flaky\n'
    '    [alpha] › tests/flaky.spec.js:2:1 › settles on retry ───────────────────────────────────────────\n'
    '  1 passed (612ms)\n'
)

# --- fixtures: a muted failure beside a failure nobody named -----------------
# CAPTURED, NOT WRITTEN, by the routine the Playwright block above states
# (`@playwright/test` 1.56.0 in a scratch directory, `CI` unset,
# `FORCE_COLOR=0`, `--reporter=list`, the scratch path on each stack line
# replaced by `<scratch>`). Each pairs `tests/hard.spec.js` - or, for the first,
# the failing step of a serial group - with something the named failure does
# not account for:
#   DID_NOT_RUN   `test.describe.serial` whose first step fails, so the rest
#                 never run; `npx playwright test --workers=1`, exit 1.
#   INTERRUPTED   a five-second test beside the failing one, the run sent
#                 SIGINT after about two and a half seconds;
#                 `node .../@playwright/test/cli.js test --workers=2`, exit 130.
#   STRAY_ERROR   a passing test that throws from a `setTimeout` after it
#                 returns; `npx playwright test --workers=1`, exit 1.
PW_LIST_DID_NOT_RUN = (
    '\n'
    'Running 4 tests using 1 worker\n'
    '\n'
    '  ✘  1 tests/serial.spec.js:3:3 › checkout flow › step one breaks (3ms)\n'
    '  -  2 tests/serial.spec.js:4:3 › checkout flow › step two\n'
    '  -  3 tests/serial.spec.js:5:3 › checkout flow › step three\n'
    '  -  4 tests/serial.spec.js:6:3 › checkout flow › step four\n'
    '\n'
    '\n'
    '  1) tests/serial.spec.js:3:3 › checkout flow › step one breaks ────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test.describe.serial('checkout flow', () => {\n"
    "    > 3 |   test('step one breaks', async () => { expect(1).toBe(2); });\n"
    '        |                                                   ^\n'
    "      4 |   test('step two', async () => { expect(1).toBe(1); });\n"
    "      5 |   test('step three', async () => { expect(1).toBe(1); });\n"
    "      6 |   test('step four', async () => { expect(1).toBe(1); });\n"
    '        at <scratch>/tests/serial.spec.js:3:51\n'
    '\n'
    '  1 failed\n'
    '    tests/serial.spec.js:3:3 › checkout flow › step one breaks ─────────────────────────────────────\n'
    '  3 did not run\n'
)

PW_LIST_INTERRUPTED = (
    '\n'
    'Running 2 tests using 2 workers\n'
    '\n'
    '  ✘  2 tests/hard.spec.js:2:1 › always fails (3ms)\n'
    '  ✘  1 tests/slow.spec.js:2:1 › slow one (1.9s)\n'
    '\n'
    '\n'
    '  1) tests/hard.spec.js:2:1 › always fails ─────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '  1 failed\n'
    '    tests/hard.spec.js:2:1 › always fails ──────────────────────────────────────────────────────────\n'
    '  1 interrupted\n'
    '    tests/slow.spec.js:2:1 › slow one ──────────────────────────────────────────────────────────────\n'
)

PW_LIST_STRAY_ERROR = (
    '\n'
    'Running 2 tests using 1 worker\n'
    '\n'
    '  ✘  1 tests/hard.spec.js:2:1 › always fails (3ms)\n'
    '  ✓  2 tests/stray.spec.js:2:1 › leaves a stray error behind (3ms)\n'
    'Error: stray error after the test\n'
    '\n'
    '\x1b[31mFailed worker ran 1 test:\x1b[39m\n'
    'tests/stray.spec.js:2:1 › leaves a stray error behind\n'
    '\n'
    '   at tests/stray.spec.js:3\n'
    '\n'
    "  1 | const { test, expect } = require('@playwright/test');\n"
    "  2 | test('leaves a stray error behind', async () => {\n"
    "> 3 |   setTimeout(() => { throw new Error('stray error after the test'); }, 0);\n"
    '    |                            ^\n'
    '  4 |   expect(1).toBe(1);\n'
    '  5 | });\n'
    '  6 |\n'
    '    at Timeout._onTimeout (<scratch>/tests/stray.spec.js:3:28)\n'
    '\n'
    '\n'
    '  1) tests/hard.spec.js:2:1 › always fails ─────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '  1 failed\n'
    '    tests/hard.spec.js:2:1 › always fails ──────────────────────────────────────────────────────────\n'
    '  1 passed (1.1s)\n'
    '  1 error was not a part of any test, see above for details\n'
)

# vitest 4.1.10, the copy this repository installs, run from a scratch
# directory as `node <repo>/node_modules/vitest/vitest.mjs run` with
# `NO_COLOR=1`, exit 1: `src/cart.test.js` fails, and `src/stray.test.js`
# passes while throwing from a `setTimeout` - vitest's `Errors  1 error`.
# The scratch path on the `RUN` line is replaced by `<scratch>`.
VITEST_STRAY_ERROR = (
    '\n'
    ' RUN  v4.1.10 <scratch>\n'
    '\n'
    ' ❯ src/cart.test.js (1 test | 1 failed) 4ms\n'
    '   × rejects a negative quantity 3ms\n'
    '\n'
    '⎯⎯⎯⎯⎯⎯⎯ Failed Tests 1 ⎯⎯⎯⎯⎯⎯⎯\n'
    '\n'
    ' FAIL  src/cart.test.js > rejects a negative quantity\n'
    'AssertionError: expected true to be false // Object.is equality\n'
    '\n'
    '- Expected\n'
    '+ Received\n'
    '\n'
    '- false\n'
    '+ true\n'
    '\n'
    ' ❯ src/cart.test.js:2:58\n'
    "      1| import { test, expect } from 'vitest';\n"
    "      2| test('rejects a negative quantity', () => { expect(true).toBe(false); …\n"
    '       |                                                          ^\n'
    '      3|\n'
    '\n'
    '⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯[1/1]⎯\n'
    '\n'
    '⎯⎯⎯⎯⎯⎯ Unhandled Errors ⎯⎯⎯⎯⎯⎯\n'
    '\n'
    'Vitest caught 1 unhandled error during the test run.\n'
    'This might cause false positive tests. Resolve unhandled errors to make sure your tests are not affected.\n'
    '\n'
    '⎯⎯⎯⎯⎯ Uncaught Exception ⎯⎯⎯⎯⎯\n'
    'Error: stray error after the test\n'
    ' ❯ Timeout._onTimeout src/stray.test.js:3:28\n'
    "      1| import { test, expect } from 'vitest';\n"
    "      2| test('leaves a stray error behind', () => {\n"
    "      3|   setTimeout(() => { throw new Error('stray error after the test'); },…\n"
    '       |                            ^\n'
    '      4|   expect(1).toBe(1);\n'
    '      5| });\n'
    ' ❯ listOnTimeout node:internal/timers:585:17\n'
    ' ❯ processTimers node:internal/timers:521:7\n'
    '\n'
    'This error originated in "src/stray.test.js" test file. It doesn\'t mean the error was thrown inside the file itself, but while it was running.\n'
    '⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯\n'
    '\n'
    '\n'
    ' Test Files  1 failed | 1 passed (2)\n'
    '      Tests  1 failed | 1 passed (2)\n'
    '     Errors  1 error\n'
    '   Start at  17:34:42\n'
    '   Duration  104ms (transform 18ms, setup 0ms, import 31ms, tests 5ms, environment 0ms)\n'
    '\n'
)

# jest 30.5.2 (not pinned by this repository - installed into a scratch
# directory for this capture alone), `npx jest` with `collectCoverage` and a
# global lines threshold of 100, exit 1: the one failing test is named and the
# threshold failure beneath the coverage table is not a test at all.
JEST_THRESHOLD_FAIL = (
    'FAIL src/cart.test.js\n'
    '  ● rejects a negative quantity\n'
    '\n'
    '    expect(received).toBe(expected) // Object.is equality\n'
    '\n'
    '    Expected: 0\n'
    '    Received: null\n'
    '\n'
    "      1 | const { price } = require('./price');\n"
    "    > 2 | test('rejects a negative quantity', () => { expect(price(-1)).toBe(0); });\n"
    '        |                                                               ^\n'
    '      3 |\n'
    '\n'
    '      at Object.toBe (src/cart.test.js:2:63)\n'
    '\n'
    '----------|---------|----------|---------|---------|-------------------\n'
    'File      | % Stmts | % Branch | % Funcs | % Lines | Uncovered Line #s \n'
    '----------|---------|----------|---------|---------|-------------------\n'
    'All files |      75 |       50 |     100 |   66.66 |                   \n'
    ' price.js |      75 |       50 |     100 |   66.66 | 3                 \n'
    '----------|---------|----------|---------|---------|-------------------\n'
    'Jest: Coverage for lines (66.66%) does not meet "global" threshold (100%)\n'
    'Test Suites: 1 failed, 1 total\n'
    'Tests:       1 failed, 1 total\n'
    'Snapshots:   0 total\n'
    'Time:        0.196 s\n'
    'Ran all test suites.\n'
)

# HAND-BUILT, and the only fixture in this block that is: the summary counts
# two failures and the short summary names one. No runner run here could be
# made to print that pair, and it is the shape of every reporter that names
# fewer failures than it counts.
PYTEST_COUNTS_MORE_THAN_NAMED = """\
FAILED tests/test_cart.py::test_negative - AssertionError
=== 2 failed, 3 passed in 0.12s ===
"""

# --- fixtures: what a mute must refuse, and what it may honour ---------------
# CAPTURED, NOT WRITTEN, each with the scratch directory it ran in replaced by
# `<scratch>` and nothing else changed. Every install was made for this capture
# alone and deleted after it.
#   pytest 9.1.1 and pytest-cov 7.1.0, in a fresh venv (`python -m pytest`):
#     PYTEST_REAL_FAIL      `pytest -q`, one failing test beside a passing one;
#                           exit 1.
#     PYTEST_RF_WITH_ERROR  `pytest -q -rf`, a failing test and a fixture that
#                           errors at setup - the short summary names only the
#                           failure; exit 1.
#     PYTEST_STOPPED_EARLY  `pytest -q -x`, two failing tests; exit 1.
#     PYTEST_COV_THRESHOLD  `pytest -q --cov=shop --cov-fail-under=100`; exit 1.
# Two lines are BUILT rather than written, with bytes unchanged: ruff's rule
# code, which reads to this tree's citation lint as a register id, and jest's
# suites ratio, which reads to the prose-number lint as a count claim.
#   pre-commit 4.6.2, two `repo: local` hooks (`python -m pytest -q` and
#   `ruff check`), `pre-commit run --all-files`; exit 1:
#     PRECOMMIT_PYTEST_AND_RUFF
#   the same tree, `sh -c 'pytest -q; ruff check .'`; exit 1:
#     PYTEST_THEN_RUFF
#   jest 30.5.2 and mocha 12.0.2, `CI` unset, `FORCE_COLOR=0`:
#     JEST_REAL_FAIL        `npx jest src/cart.test.js`; exit 1.
#     JEST_BAIL             `npx jest --bail -i`, two failing suites; exit 1.
#     MOCHA_THEN_JEST       `sh -c 'npx mocha ...; npx jest src/cart.test.js'`
#                           with `NO_COLOR=1` - one step's output carrying two
#                           runners' summaries; exit 1 (jest's).
#   vitest 4.1.10 with @vitest/coverage-v8 4.1.10, `NO_COLOR=1`:
#     VITEST_REAL_FAIL      `npx vitest run src/cart.test.js`; exit 1.
#     VITEST_BAIL           `npx vitest run --bail=1 --no-file-parallelism`,
#                           two failing files; exit 1.
#     VITEST_COV_THRESHOLD  `npx vitest run src/cart.test.js --coverage.enabled
#                           --coverage.reportOnFailure --coverage.include=...
#                           --coverage.thresholds.lines=100`; exit 1. Without
#                           `reportOnFailure` this version prints no coverage
#                           at all once a test fails.
PYTEST_REAL_FAIL = (
    'F.                                                                       [100%]\n'
    '=================================== FAILURES ===================================\n'
    '________________________________ test_negative _________________________________\n'
    '\n'
    '    def test_negative():\n'
    '>       assert -1 > 0\n'
    'E       assert -1 > 0\n'
    '\n'
    'tests/test_cart.py:2: AssertionError\n'
    '=========================== short test summary info ============================\n'
    'FAILED tests/test_cart.py::test_negative - assert -1 > 0\n'
    '1 failed, 1 passed in 0.01s\n'
)

PYTEST_RF_WITH_ERROR = (
    'FE                                                                       [100%]\n'
    '==================================== ERRORS ====================================\n'
    '______________________ ERROR at setup of test_uses_basket ______________________\n'
    '\n'
    '    @pytest.fixture\n'
    '    def basket():\n'
    '>       raise RuntimeError("fixture setup fails")\n'
    'E       RuntimeError: fixture setup fails\n'
    '\n'
    'tests/test_cart.py:6: RuntimeError\n'
    '=================================== FAILURES ===================================\n'
    '________________________________ test_negative _________________________________\n'
    '\n'
    '    def test_negative():\n'
    '>       assert -1 > 0\n'
    'E       assert -1 > 0\n'
    '\n'
    'tests/test_cart.py:10: AssertionError\n'
    '=========================== short test summary info ============================\n'
    'FAILED tests/test_cart.py::test_negative - assert -1 > 0\n'
    '1 failed, 1 error in 0.01s\n'
)

PYTEST_STOPPED_EARLY = (
    'F\n'
    '=================================== FAILURES ===================================\n'
    '________________________________ test_negative _________________________________\n'
    '\n'
    '    def test_negative():\n'
    '>       assert -1 > 0\n'
    'E       assert -1 > 0\n'
    '\n'
    'tests/test_cart.py:2: AssertionError\n'
    '=========================== short test summary info ============================\n'
    'FAILED tests/test_cart.py::test_negative - assert -1 > 0\n'
    '!!!!!!!!!!!!!!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!!!!!!!!!!!!!!!\n'
    '1 failed in 0.01s\n'
)

PYTEST_COV_THRESHOLD = (
    'F\n'
    'ERROR: Coverage failure: total of 75 is less than fail-under=100\n'
    '                                                                         [100%]\n'
    '=================================== FAILURES ===================================\n'
    '________________________________ test_negative _________________________________\n'
    '\n'
    '    def test_negative():\n'
    '>       assert price(-1) == 0\n'
    'E       assert None == 0\n'
    'E        +  where None = price(-1)\n'
    '\n'
    'tests/test_cart.py:5: AssertionError\n'
    '================================ tests coverage ================================\n'
    '_______________ coverage: platform darwin, python 3.14.7-final-0 _______________\n'
    '\n'
    'Name               Stmts   Miss  Cover\n'
    '--------------------------------------\n'
    'shop/__init__.py       0      0   100%\n'
    'shop/price.py          4      1    75%\n'
    '--------------------------------------\n'
    'TOTAL                  4      1    75%\n'
    'FAIL Required test coverage of 100% not reached. Total coverage: 75.00%\n'
    '=========================== short test summary info ============================\n'
    'FAILED tests/test_cart.py::test_negative - assert None == 0\n'
    '1 failed in 0.01s\n'
)

PRECOMMIT_PYTEST_AND_RUFF = (
    'pytest...................................................................Failed\n'
    '- hook id: pytest\n'
    '- exit code: 1\n'
    '\n'
    'F.                                                                       [100%]\n'
    '=================================== FAILURES ===================================\n'
    '________________________________ test_negative _________________________________\n'
    '\n'
    '    def test_negative():\n'
    '>       assert -1 > 0\n'
    'E       assert -1 > 0\n'
    '\n'
    'tests/test_cart.py:2: AssertionError\n'
    '=========================== short test summary info ============================\n'
    'FAILED tests/test_cart.py::test_negative - assert -1 > 0\n'
    '1 failed, 1 passed in 0.01s\n'
    '\n'
    'ruff.....................................................................Failed\n'
    '- hook id: ruff\n'
    '- exit code: 1\n'
    '\n'
    + ("F%d" % (401,)) + ' [*] `os` imported but unused\n'
    ' --> lint_me.py:1:8\n'
    '  |\n'
    '1 | import os\n'
    '  |        ^^\n'
    'help: Remove unused import: `os`\n'
    '  |\n'
    '  - import os\n'
    '  |\n'
    '\n'
    'PLR0133 Two constants compared in a comparison, consider replacing `1 > 0`\n'
    ' --> tests/test_cart.py:6:12\n'
    '  |\n'
    '5 | def test_positive():\n'
    '6 |     assert 1 > 0\n'
    '  |            ^\n'
    '\n'
    'Found 2 errors.\n'
    '[*] 1 fixable with the `--fix` option.\n'
    '\n'
)

PYTEST_THEN_RUFF = (
    'F.                                                                       [100%]\n'
    '=================================== FAILURES ===================================\n'
    '________________________________ test_negative _________________________________\n'
    '\n'
    '    def test_negative():\n'
    '>       assert -1 > 0\n'
    'E       assert -1 > 0\n'
    '\n'
    'tests/test_cart.py:2: AssertionError\n'
    '=========================== short test summary info ============================\n'
    'FAILED tests/test_cart.py::test_negative - assert -1 > 0\n'
    '1 failed, 1 passed in 0.01s\n'
    + ("F%d" % (401,)) + ' [*] `os` imported but unused\n'
    ' --> lint_me.py:1:8\n'
    '  |\n'
    '1 | import os\n'
    '  |        ^^\n'
    'help: Remove unused import: `os`\n'
    '  |\n'
    '  - import os\n'
    '  |\n'
    '\n'
    'PLR0133 Two constants compared in a comparison, consider replacing `1 > 0`\n'
    ' --> tests/test_cart.py:6:12\n'
    '  |\n'
    '5 | def test_positive():\n'
    '6 |     assert 1 > 0\n'
    '  |            ^\n'
    '\n'
    'Found 2 errors.\n'
    '[*] 1 fixable with the `--fix` option.\n'
)

JEST_REAL_FAIL = (
    'FAIL src/cart.test.js\n'
    '  ● rejects a negative quantity\n'
    '\n'
    '    expect(received).toBe(expected) // Object.is equality\n'
    '\n'
    '    Expected: 0\n'
    '    Received: null\n'
    '\n'
    "      1 | const { price } = require('./price');\n"
    "    > 2 | test('rejects a negative quantity', () => { expect(price(-1)).toBe(0); });\n"
    '        |                                                               ^\n'
    '      3 |\n'
    '\n'
    '      at Object.toBe (src/cart.test.js:2:63)\n'
    '\n'
    'Test Suites: 1 failed, 1 total\n'
    'Tests:       1 failed, 1 total\n'
    'Snapshots:   0 total\n'
    'Time:        0.27 s\n'
    'Ran all test suites matching src/cart.test.js.\n'
)

JEST_BAIL = (
    'FAIL src/cart.test.js\n'
    '  ● rejects a negative quantity\n'
    '\n'
    '    expect(received).toBe(expected) // Object.is equality\n'
    '\n'
    '    Expected: 0\n'
    '    Received: null\n'
    '\n'
    "      1 | const { price } = require('./price');\n"
    "    > 2 | test('rejects a negative quantity', () => { expect(price(-1)).toBe(0); });\n"
    '        |                                                               ^\n'
    '      3 |\n'
    '\n'
    '      at Object.toBe (src/cart.test.js:2:63)\n'
    '\n'
    'Test Suites: 1 failed, ' + ("%d of %d total\n" % (1, 2)) +
    'Tests:       1 failed, 1 total\n'
    'Snapshots:   0 total\n'
    'Time:        0.115 s, estimated 1 s\n'
    'Ran all test suites.\n'
)

MOCHA_THEN_JEST = (
    '\n'
    '\n'
    '  ✔ adds tax\n'
    '\n'
    '  1 passing (1ms)\n'
    '\n'
    'FAIL src/cart.test.js\n'
    '  ● rejects a negative quantity\n'
    '\n'
    '    expect(received).toBe(expected) // Object.is equality\n'
    '\n'
    '    Expected: 0\n'
    '    Received: null\n'
    '\n'
    "      1 | const { price } = require('./price');\n"
    "    > 2 | test('rejects a negative quantity', () => { expect(price(-1)).toBe(0); });\n"
    '        |                                                               ^\n'
    '      3 |\n'
    '\n'
    '      at Object.toBe (src/cart.test.js:2:63)\n'
    '\n'
    'Test Suites: 1 failed, 1 total\n'
    'Tests:       1 failed, 1 total\n'
    'Snapshots:   0 total\n'
    'Time:        0.163 s, estimated 1 s\n'
    'Ran all test suites matching src/cart.test.js.\n'
)

VITEST_REAL_FAIL = (
    '\n'
    ' RUN  v4.1.10 <scratch>\n'
    '\n'
    ' ❯ src/cart.test.js (1 test | 1 failed) 3ms\n'
    '   × rejects a negative quantity 3ms\n'
    '\n'
    '⎯⎯⎯⎯⎯⎯⎯ Failed Tests 1 ⎯⎯⎯⎯⎯⎯⎯\n'
    '\n'
    ' FAIL  src/cart.test.js > rejects a negative quantity\n'
    'AssertionError: expected null to be +0 // Object.is equality\n'
    '\n'
    '- Expected:\n'
    '0\n'
    '\n'
    '+ Received:\n'
    'null\n'
    '\n'
    ' ❯ src/cart.test.js:3:63\n'
    "      1| import { test, expect } from 'vitest';\n"
    "      2| import { price } from './price.js';\n"
    "      3| test('rejects a negative quantity', () => { expect(price(-1)).toBe(0);…\n"
    '       |                                                               ^\n'
    '      4|\n'
    '\n'
    '⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯[1/1]⎯\n'
    '\n'
    '\n'
    ' Test Files  1 failed (1)\n'
    '      Tests  1 failed (1)\n'
    '   Start at  18:01:54\n'
    '   Duration  97ms (transform 10ms, setup 0ms, import 17ms, tests 3ms, environment 0ms)\n'
    '\n'
)

VITEST_BAIL = (
    '\n'
    ' RUN  v4.1.10 <scratch>\n'
    '\n'
    ' ❯ src/cart.test.js (1 test | 1 failed) 4ms\n'
    '   × rejects a negative quantity 3ms\n'
    '\n'
    '⎯⎯⎯⎯⎯⎯⎯ Failed Tests 1 ⎯⎯⎯⎯⎯⎯⎯\n'
    '\n'
    ' FAIL  src/cart.test.js > rejects a negative quantity\n'
    'AssertionError: expected null to be +0 // Object.is equality\n'
    '\n'
    '- Expected:\n'
    '0\n'
    '\n'
    '+ Received:\n'
    'null\n'
    '\n'
    ' ❯ src/cart.test.js:3:63\n'
    "      1| import { test, expect } from 'vitest';\n"
    "      2| import { price } from './price.js';\n"
    "      3| test('rejects a negative quantity', () => { expect(price(-1)).toBe(0);…\n"
    '       |                                                               ^\n'
    '      4|\n'
    '\n'
    '⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯[1/1]⎯\n'
    '\n'
    '\n'
    ' Test Files  1 failed (2)\n'
    '      Tests  1 failed (1)\n'
    '   Start at  18:01:55\n'
    '   Duration  93ms (transform 10ms, setup 0ms, import 17ms, tests 4ms, environment 0ms)\n'
    '\n'
)

VITEST_COV_THRESHOLD = (
    '\n'
    ' RUN  v4.1.10 <scratch>\n'
    '      Coverage enabled with v8\n'
    '\n'
    ' ❯ src/cart.test.js (1 test | 1 failed) 4ms\n'
    '   × rejects a negative quantity 3ms\n'
    '\n'
    '⎯⎯⎯⎯⎯⎯⎯ Failed Tests 1 ⎯⎯⎯⎯⎯⎯⎯\n'
    '\n'
    ' FAIL  src/cart.test.js > rejects a negative quantity\n'
    'AssertionError: expected null to be +0 // Object.is equality\n'
    '\n'
    '- Expected:\n'
    '0\n'
    '\n'
    '+ Received:\n'
    'null\n'
    '\n'
    ' ❯ src/cart.test.js:3:63\n'
    "      1| import { test, expect } from 'vitest';\n"
    "      2| import { price } from './price.js';\n"
    "      3| test('rejects a negative quantity', () => { expect(price(-1)).toBe(0);…\n"
    '       |                                                               ^\n'
    '      4|\n'
    '\n'
    '⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯[1/1]⎯\n'
    '\n'
    '\n'
    ' Test Files  1 failed (1)\n'
    '      Tests  1 failed (1)\n'
    '   Start at  18:02:06\n'
    '   Duration  123ms (transform 11ms, setup 0ms, import 19ms, tests 4ms, environment 0ms)\n'
    '\n'
    ' % Coverage report from v8\n'
    '----------|---------|----------|---------|---------|-------------------\n'
    'File      | % Stmts | % Branch | % Funcs | % Lines | Uncovered Line #s \n'
    '----------|---------|----------|---------|---------|-------------------\n'
    'All files |   66.66 |       50 |     100 |      50 |                   \n'
    ' price.js |   66.66 |       50 |     100 |      50 | 3                 \n'
    '----------|---------|----------|---------|---------|-------------------\n'
    '\n'
    '=============================== Coverage summary ===============================\n'
    'Statements   : 66.66% ( 2/3 )\n'
    'Branches     : 50% ( 1/2 )\n'
    'Functions    : 100% ( 1/1 )\n'
    'Lines        : 50% ( 1/2 )\n'
    '================================================================================\n'
    'ERROR: Coverage for lines (50%) does not meet global threshold (100%)\n'
)

# --- fixtures: what a direct runner call still hides -------------------------
# CAPTURED, NOT WRITTEN; the scratch directory is replaced by `<scratch>` and
# nothing else changed, and every install was deleted after its capture.
#   playwright 1.56.0, `CI` unset, `FORCE_COLOR=0`, `--reporter=list`:
#     PW_LIST_RED_NO_FLAKY   `npx playwright test --retries=1 --workers=1`,
#                            one failing test beside a passing one; exit 1.
#     PW_LIST_FAIL_ON_FLAKY  the same plus a test that passes on retry, with
#                            `--fail-on-flaky-tests`; exit 1.
#   jest 30.5.2, `CI` unset, `FORCE_COLOR=0`, `npx jest`:
#     JEST_OBSOLETE_SNAPSHOT       a failing test beside a snapshot file
#                                  holding an entry no test writes; exit 1.
#     JEST_OVER_SUMMARY_THRESHOLD  one failing suite among more suites than
#                                  jest's `summaryThreshold`, so the failure is
#                                  printed again under `Summary of all failing
#                                  tests`; exit 1.
PW_LIST_RED_NO_FLAKY = (
    '\n'
    'Running 2 tests using 1 worker\n'
    '\n'
    '  ✓  1 tests/fine.spec.js:2:1 › always passes (5ms)\n'
    '  ✘  2 tests/hard.spec.js:2:1 › always fails (1ms)\n'
    '  ✘  3 tests/hard.spec.js:2:1 › always fails (retry #1) (3ms)\n'
    '\n'
    '\n'
    '  1) tests/hard.spec.js:2:1 › always fails ─────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '    Retry #1 ───────────────────────────────────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '  1 failed\n'
    '    tests/hard.spec.js:2:1 › always fails ──────────────────────────────────────────────────────────\n'
    '  1 passed (585ms)\n'
)

PW_LIST_FAIL_ON_FLAKY = (
    '\n'
    'Running 3 tests using 1 worker\n'
    '\n'
    '  ✓  1 tests/fine.spec.js:2:1 › always passes (2ms)\n'
    '  ✘  2 tests/flaky.spec.js:2:1 › settles on retry (0ms)\n'
    '  ✓  3 tests/flaky.spec.js:2:1 › settles on retry (retry #1) (6ms)\n'
    '  ✘  4 tests/hard.spec.js:2:1 › always fails (1ms)\n'
    '  ✘  5 tests/hard.spec.js:2:1 › always fails (retry #1) (3ms)\n'
    '\n'
    '\n'
    '  1) tests/hard.spec.js:2:1 › always fails ─────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '    Retry #1 ───────────────────────────────────────────────────────────────────────────────────────\n'
    '\n'
    '    Error: \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality\x1b[22m\n'
    '\n'
    '    Expected: \x1b[32m2\x1b[39m\n'
    '    Received: \x1b[31m1\x1b[39m\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('always fails', async () => {\n"
    '    > 3 |   expect(1).toBe(2);\n'
    '        |             ^\n'
    '      4 | });\n'
    '      5 |\n'
    '        at <scratch>/tests/hard.spec.js:3:13\n'
    '\n'
    '  2) tests/flaky.spec.js:2:1 › settles on retry ────────────────────────────────────────────────────\n'
    '\n'
    '    Error: first attempt fails\n'
    '\n'
    "      1 | const { test, expect } = require('@playwright/test');\n"
    "      2 | test('settles on retry', async ({}, testInfo) => {\n"
    "    > 3 |   if (testInfo.retry === 0) throw new Error('first attempt fails');\n"
    '        |                                   ^\n'
    '      4 |   expect(1).toBe(1);\n'
    '      5 | });\n'
    '      6 |\n'
    '        at <scratch>/tests/flaky.spec.js:3:35\n'
    '\n'
    '  1 failed\n'
    '    tests/hard.spec.js:2:1 › always fails ──────────────────────────────────────────────────────────\n'
    '  1 flaky\n'
    '    tests/flaky.spec.js:2:1 › settles on retry ─────────────────────────────────────────────────────\n'
    '  1 passed (888ms)\n'
)

JEST_OBSOLETE_SNAPSHOT = (
    'FAIL src/cart.test.js\n'
    '  ● rejects a negative quantity\n'
    '\n'
    '    expect(received).toBe(expected) // Object.is equality\n'
    '\n'
    '    Expected: 0\n'
    '    Received: -1\n'
    '\n'
    "    > 1 | test('rejects a negative quantity', () => { expect(-1).toBe(0); });\n"
    '        |                                                        ^\n'
    "      2 | test('renders a label', () => { expect('label').toMatchSnapshot(); });\n"
    '      3 |\n'
    '\n'
    '      at Object.toBe (src/cart.test.js:1:56)\n'
    '\n'
    ' › 1 snapshot obsolete.\n'
    '   • a test that no longer exists 1\n'
    'Snapshot Summary\n'
    ' › 1 snapshot obsolete from 1 test suite. To remove it, run `npm run npx -- -u`.\n'
    '   ↳ src/cart.test.js\n'
    '       • a test that no longer exists 1\n'
    '\n'
    'Test Suites: 1 failed, 1 total\n'
    'Tests:       1 failed, 1 passed, 2 total\n'
    'Snapshots:   1 obsolete, 1 passed, 1 total\n'
    'Time:        0.154 s\n'
    'Ran all test suites.\n'
)

JEST_OVER_SUMMARY_THRESHOLD = (
    'FAIL src/cart.test.js\n'
    '  ● rejects a negative quantity\n'
    '\n'
    '    expect(received).toBe(expected) // Object.is equality\n'
    '\n'
    '    Expected: 0\n'
    '    Received: -1\n'
    '\n'
    "    > 1 | test('rejects a negative quantity', () => { expect(-1).toBe(0); });\n"
    '        |                                                        ^\n'
    '      2 |\n'
    '\n'
    '      at Object.toBe (src/cart.test.js:1:56)\n'
    '\n'
    '\n'
    'Summary of all failing tests\n'
    'FAIL src/cart.test.js\n'
    '  ● rejects a negative quantity\n'
    '\n'
    '    expect(received).toBe(expected) // Object.is equality\n'
    '\n'
    '    Expected: 0\n'
    '    Received: -1\n'
    '\n'
    "    > 1 | test('rejects a negative quantity', () => { expect(-1).toBe(0); });\n"
    '        |                                                        ^\n'
    '      2 |\n'
    '\n'
    '      at Object.toBe (src/cart.test.js:1:56)\n'
    '\n'
    '\n'
    'Test Suites: 1 failed, 21 passed, 22 total\n'
    'Tests:       1 failed, 21 passed, 22 total\n'
    'Snapshots:   0 total\n'
    'Time:        0.611 s\n'
    'Ran all test suites.\n'
)


def _step(python, script, *args):
    """One gate step that runs `script` and nothing else - quoted, no operators.

    The shell is the product's, not this file's: `_shell` always goes through
    `sh -c`, so the string still has to survive one. Quoting each path is what
    makes a Windows interpreter path with a space in it survive that shell.
    """
    return " ".join('"%s"' % (part,) for part in (python, script) + args)


def _drain_read_cases(M, root):
    """`((facts, asked), (facts, asked))` of `_shell` timing out a sleeping
    child twice: the kill reporting confirmed each time, the drain reporting
    first that it did NOT reach the end of the pipe, then that it did. The real
    teardown and drain run under both stubs, so no child outlives a call;
    `asked` counts the drain calls the reader made."""
    real_tear, real_drain = M._tear_down, M._drain_to_eof
    command = _step(sys.executable, "-c", "import time; time.sleep(30)")
    out = []
    for complete in (False, True):
        asked = []

        def tear(proc):
            real_tear(proc)
            return True

        def drain(proc, complete=complete, asked=asked):
            asked.append(1)
            return real_drain(proc)[0], complete
        M._tear_down, M._drain_to_eof = tear, drain
        try:
            _code, _text, facts = M._shell(root, command, timeout=1)
        finally:
            M._tear_down, M._drain_to_eof = real_tear, real_drain
        out.append((facts, len(asked)))
    return out[0], out[1]


def _on_legacy_codec(run):
    """`run()`'s result, with every child it spawns writing through a cp1252
    stdout, and the caller's `PYTHONIOENCODING` restored afterwards.

    A fixture that stands in for a runner must write the bytes a runner writes;
    one printing through a text stream only fails where the codec cannot spell
    its output. Pinning the codec here measures that on every run, not only on
    the sweep's encoding pass, which a fast local sweep skips.
    """
    was = os.environ.get("PYTHONIOENCODING")
    os.environ["PYTHONIOENCODING"] = "cp1252"
    try:
        return run()
    finally:
        if was is None:
            os.environ.pop("PYTHONIOENCODING", None)
        else:
            os.environ["PYTHONIOENCODING"] = was


def _written(path):
    """How many bytes the survivor has written, or -1 when it never started.

    -1 rather than 0, because "the file is not there" and "the file is there and
    empty" are different findings and a case that merged them could not tell a
    grandchild that died from one that was never spawned.
    """
    try:
        return os.path.getsize(path)
    except OSError:
        return -1


def _pids_in(path):
    """The pids the helper recorded, or [] when it never got that far."""
    try:
        with open(path) as fh:
            return [int(tok) for tok in fh.read().split()]
    except Exception:                                          # noqa: BLE001
        return []


def _force_kill(pid):
    """Best-effort removal of a survivor. CLEANUP, never an assertion.

    Spelled per platform because there is no spelling that names a PID on both:
    `signal.SIGKILL` does not exist on windows, and `os.kill` there takes a
    process GROUP id for the two values it accepts at all.
    """
    if HAS_KILLPG:
        _harness.attempt(os.kill, pid, signal.SIGKILL)
    else:
        _harness.attempt(subprocess.run,
                         ["taskkill", "/F", "/PID", str(pid)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _recorded_rows(directory):
    """Every run the plan beside `directory` holds, oldest first, as the one
    reader gives it back (`_evidence_io.read_rows`): each subject's record,
    each full run a phase holds, and the frozen rows of a ledger there.

    `directory` is the evidence directory every fixture here leaves at its
    default place beside its plan (`<manifest dir>/evidence`), so it names the
    plan whose records are read. A recorded run writes no row into it - a case
    asking whether the directory stayed untouched reads it with `_tree_bytes`.
    A subject's record is its NEWEST run, so a run a later run of the same
    subject replaced is not here.
    """
    manifest = os.path.join(os.path.dirname(directory), "audit-plan.json")
    read = _ev_io.read_rows(_output.project_of_manifest(manifest),
                            manifest_path=manifest)
    return _ev_io.oldest_first(read["rows"])


def _task_run(directory, task_id):
    """The newest run `_recorded_rows` holds for `task_id`, or {} for none.
    By subject, never by position: runs a second apart share a stamp, and
    the order of a tie says nothing about which ran last."""
    rows = [r for r in _recorded_rows(directory) if r.get("taskId") == task_id]
    return rows[-1] if rows else {}


def _printed_run(directory, text):
    """The run `text` (a recorded run's output) names on its `evidence:
    recorded` line, as `_recorded_rows` holds it - {} when the output names
    none or no record holds it."""
    said = re.findall(r"evidence: recorded ([^\s;]+)", text or "")
    if not said:
        return {}
    return next((r for r in _recorded_rows(directory)
                 if r.get("runId") == said[-1]), {})


def _phase_run(directory):
    """The newest run of a phase's own gate (`scope` phase, no task) that
    `_recorded_rows` holds, or {} for none."""
    rows = [r for r in _recorded_rows(directory)
            if r.get("scope") == "phase" and not r.get("taskId")]
    return rows[-1] if rows else {}


def _cases(check):
    # `_harness.fixture_root`, NOT a bare mkdtemp with a trailing rmtree. It is
    # the only spelling that survives windows: git writes its loose objects
    # READ-ONLY, and on windows the read-only attribute is checked on the FILE,
    # so `shutil.rmtree(..., ignore_errors=True)` leaves `.git/objects/**`
    # behind and leaves it behind SILENTLY. This suite once hand-rolled the pair
    # and CI's windows leg caught it through the sweep's own isolation guard -
    # the removal had simply never worked there.
    tmp = _harness.fixture_root("run-test-gate-selftest-")
    _harness.git(None, "init", "-q", tmp, prefix=_PLAIN_GIT)
    with open(os.path.join(tmp, "tracked.txt"), "w") as fh:
        fh.write("x\n")
    _harness.git(tmp, "add", "tracked.txt", prefix=_PLAIN_GIT)

    # --- the gate resolves through meta.buildCommands, once ----------------
    man = {"meta": {"version": 2,
                    "buildCommands": {"lint": "pre-commit run --all-files",
                                      "test": "pytest -q"}},
           "phases": [{"id": "P1", "title": "one", "status": "in_progress",
                       "testGate": ["lint", "test"], "tasks": []},
                      {"id": "P2", "title": "two", "status": "pending",
                       "testGate": [], "tasks": []},
                      {"id": "P3", "title": "three", "status": "pending",
                       "testGate": ["echo literal"], "tasks": []}]}
    cmds, _srcA, err = M.gate_of(man, "P1")
    check("rg1 the gate resolves each entry through meta.buildCommands, "
          "because a second resolution here would be a second answer to "
          "'what is this phase's gate': %r" % (cmds,),
          err is None
          and cmds == [("lint", "pre-commit run --all-files"),
                       ("test", "pytest -q")])
    cmds3, _srcB, _errB = M.gate_of(man, "P3")
    check("rg2 ...and an entry naming no build command is carried VERBATIM - "
          "it may be a literal shell command, and refusing it would make this "
          "script decide what a gate is allowed to be: %r" % (cmds3,),
          cmds3 == [("echo literal", "echo literal")])
    # `orchestrator.md` names `meta.nodePreamble` repeatedly, including "it
    # must run task.tests.gate (running meta.nodePreamble first, un-piped, if set)"
    # — and the script had ZERO occurrences of it. On a real run that cost two gate
    # rows recording exit 127, a PATH problem, as EVIDENCE: the committed ledger
    # carries two false failures for ever. A gate that records a false red is worse
    # than one that does not run.
    _pre_man = {"meta": dict(man["meta"],
                             nodePreamble="source ~/.nvm/nvm.sh && nvm use"),
                "phases": man["phases"]}
    _pre_cmds, _srcP, _errP = M.gate_of(_pre_man, "P1")
    check("rg1b every resolved command carries meta.nodePreamble in front, "
          "because the script spawns its own shell and a preamble the caller "
          "exported into a different one reaches nothing: %r" % (_pre_cmds,),
          _pre_cmds == [
              ("lint", "source ~/.nvm/nvm.sh && nvm use && "
                       "pre-commit run --all-files"),
              ("test", "source ~/.nvm/nvm.sh && nvm use && pytest -q")])
    check("rg1c ...joined with && rather than a pipe, which is what 'un-piped' "
          "in orchestrator.md is asking for - a pipe would hand the gate's exit "
          "code to the preamble's tail and lose the verdict entirely",
          all("|" not in c for _n, c in _pre_cmds), repr(_pre_cmds))
    check("rg1d ...and with NO preamble the command is untouched, so the "
          "overwhelming majority of manifests pay nothing for this",
          [c for _n, c in cmds] == ["pre-commit run --all-files", "pytest -q"],
          repr(cmds))
    _blank = {"meta": dict(man["meta"], nodePreamble="   "),
              "phases": man["phases"]}
    _blank_cmds, _sB, _eB = M.gate_of(_blank, "P1")
    check("rg1e ...and a preamble that is only whitespace is not one. Prefixing "
          "`   && ` would make every gate on that manifest exit 2 with a syntax "
          "error, which is the false-red this entry exists to stop",
          _blank_cmds == cmds, repr(_blank_cmds))
    _none, _srcC, err_none = M.gate_of(man, "P9")
    check("rg3 an unknown phase is an error rather than an empty gate - "
          "'this phase has no gate' and 'there is no such phase' are two "
          "different answers: %r" % (err_none,),
          _none is None and "no phase" in (err_none or ""))

    # --- the mutation bracket, against a REAL repository -------------------
    def _quiet(_project, _command, _timeout=None):
        return 0, "all good\n", {}

    res = M.run_gate(tmp, [("lint", "true")], runner=_quiet)
    check("rg4 a gate that changes nothing reports no mutation, and the basis "
          "says git was actually asked: %r"
          % ((res["treeMutated"], res["treeBasis"]),),
          res["treeMutated"] == [] and res["failed"] == []
          and res["treeBasis"].startswith("git described"))

    def _fix_in_place(project, _command, _timeout=None):
        # `isort`/`black`'s shape: it rewrites and then reports success.
        with open(os.path.join(project, "rewritten.py"), "w") as fh:
            fh.write("import os\n")
        return 0, "Passed\n", {}

    res = M.run_gate(tmp, [("lint", "pre-commit run --all-files")],
                     runner=_fix_in_place)
    check("rg5 THE FAULT: a gate that passed BECAUSE it rewrote the tree is "
          "caught, with the file named - exit 0 said nothing was wrong and "
          "five source files had changed: %r" % (res["treeMutated"],),
          res["failed"] == []
          and any("rewritten.py" in line for line in res["treeMutated"]))
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("rg6 ...and it REFUSES regardless of the gate's own exit code, "
          "naming what to do - a measurement with side effects has answered a "
          "different question, and a commit on it carries work no task owns "
          "and no review saw: %r" % (text[:120],),
          code == M.E_FAIL and "GATE MUTATED THE TREE" in text
          and "Do NOT commit" in text)
    # Leave the fixture as it was: the next case asserts on a clean tree.
    os.remove(os.path.join(tmp, "rewritten.py"))

    # --- the bracket over a WHOLLY UNTRACKED directory ----------------------
    # A SEPARATE FIXTURE, and that is the point rather than tidiness. `tmp` above
    # holds nothing untracked, so every one of rg4-rg6 is green whether the
    # porcelain carries `-uall` or not -- which is how the flag came to be missing
    # here while three sibling readers passed it. What tells the two versions
    # apart is a subject tree with an untracked DIRECTORY in it before the
    # measurement window opens: the day-one shape of a repository nobody has
    # committed yet, and of a new source directory in one that has.
    unt = _harness.fixture_root("run-test-gate-untracked-")
    _harness.git(None, "init", "-q", unt, prefix=_PLAIN_GIT)
    with open(os.path.join(unt, "committed.txt"), "w") as fh:
        fh.write("base\n")
    for arg in (["add", "--", "committed.txt"],
                ["-c", "user.email=t@example.invalid", "-c", "user.name=t",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "base"]):
        _harness.git(unt, *arg, prefix=_PLAIN_GIT)
    os.makedirs(os.path.join(unt, "newdir"))
    with open(os.path.join(unt, "newdir", "already-here.txt"), "w") as fh:
        fh.write("present before the window\n")

    def _writes_into_untracked_dir(project, _command, _timeout=None):
        # The fix-in-place shape again, aimed where the collapsed porcelain hid
        # it: a file the gate CREATES inside a directory git has never tracked.
        with open(os.path.join(project, "newdir", "made-by-the-gate.txt"),
                  "w") as fh:
            fh.write("the gate wrote this\n")
        return 0, "Passed\n", {}

    res = M.run_gate(unt, [("lint", "pre-commit run --all-files")],
                     runner=_writes_into_untracked_dir)
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("ud1 THE FAULT: a gate that CREATES a file inside a wholly untracked "
          "directory is caught and refused. Without `-uall` git collapses that "
          "directory to one `?? newdir/` entry, which is the SAME entry before "
          "and after - so the file appears in no diff, `treeMutated` comes back "
          "the empty list that means KNOWN CLEAN, and the run signs off carrying "
          "work the gate wrote: %r exit=%r" % (res["treeMutated"], code),
          any("newdir/made-by-the-gate.txt" in line
              for line in res["treeMutated"])
          and res["treeMutated"] != [] and res["failed"] == []
          and code == M.E_FAIL and "GATE MUTATED THE TREE" in text)
    os.remove(os.path.join(unt, "newdir", "made-by-the-gate.txt"))

    def _rewrites_untracked_file(project, _command, _timeout=None):
        with open(os.path.join(project, "newdir", "already-here.txt"),
                  "w") as fh:
            fh.write("REWRITTEN by the gate\n")
        return 0, "Passed\n", {}

    res = M.run_gate(unt, [("lint", "pre-commit run --all-files")],
                     runner=_rewrites_untracked_file)
    check("ud2 THE LIMIT `-uall` DOES NOT LIFT, pinned so the flag cannot be "
          "read as a fix for it: porcelain reports STATUS, never bytes, so a "
          "file that was ALREADY untracked keeps its one `?? newdir/"
          "already-here.txt` entry when the gate REWRITES it - identical before "
          "and after, with the flag exactly as without it. This bracket sees "
          "paths appearing and disappearing; `_tree_stamp.DIRTY_LIMIT` states "
          "the matching "
          "limit for an already-dirty TRACKED file. Asserted as the EMPTY LIST "
          "and not merely as falsy, because None here would be git having "
          "refused rather than this limit: %r" % (res["treeMutated"],),
          res["treeMutated"] == [] and res["treeMutated"] is not None)
    with open(os.path.join(unt, "newdir", "already-here.txt"), "w") as fh:
        fh.write("present before the window\n")

    res = M.run_gate(unt, [("lint", "true")], runner=_quiet)
    check("ud3 ...and an untracked directory the gate never touches still "
          "reports NO mutation. THE SECOND-DIRECTION CASE, and it looks vacuous "
          "on purpose: it is the one that goes red when the bracket learns to "
          "over-fire - a `-uall` reaching only the AFTER snapshot, or a delta "
          "widened past `after - before` - either of which accuses a gate of "
          "writing files that were sitting there when it started. rg4 cannot "
          "see that mutation at all, because its fixture has no untracked "
          "directory to expand: %r" % (res["treeMutated"],),
          res["treeMutated"] == [] and res["failed"] == []
          and res["treeBasis"].startswith("git described"))

    # --- whose writes did the bracket catch? --------------------------------
    # `_tree_stamp.porcelain` has no pathspec, so the bracket sees EVERY write in
    # its window and not only the gate's -- and `orchestrator.md` encourages
    # running tasks with disjoint `files` in parallel, which puts a sibling
    # executor's writes in that window as a matter of course. Measured live on a
    # project whose gates are all read-only: one run named a file owned by a
    # DIFFERENT task, another went red across dozens of paths and green on an
    # identical re-run. `GATE MUTATED THE TREE` refuses the commit step whatever
    # the gate's exit code says, so a false positive there halts a correct run.
    #
    # NO CASE ABOVE EXERCISES A CONCURRENT EXTERNAL WRITER, and that gap is
    # exactly why this was reachable: every mutation fixture in this file writes
    # from INSIDE the runner seam, which is the gate's own hand. `ow1` is the one
    # that writes something the work under test does not declare.
    own = _harness.fixture_root("run-test-gate-owned-")
    _harness.git(None, "init", "-q", own, prefix=_PLAIN_GIT)
    os.makedirs(os.path.join(own, "src"))
    os.makedirs(os.path.join(own, "other"))
    with open(os.path.join(own, "base.txt"), "w") as fh:
        fh.write("base\n")
    for arg in (["add", "--", "base.txt"],
                ["-c", "user.email=t@example.invalid", "-c", "user.name=t",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "base"]):
        _harness.git(own, *arg, prefix=_PLAIN_GIT)

    def _sibling_writes(project, _command, _timeout=None):
        # A READ-ONLY gate -- `vitest run` names nothing it writes -- while a
        # parallel task's executor writes a file of ITS own. The bracket cannot
        # tell the two apart by timing, only by ownership.
        with open(os.path.join(project, "other", "sibling.ts"), "w") as fh:
            fh.write("written by somebody else\n")
        return 0, " Tests  3 passed (3)\n", {}

    res = M.run_gate(own, [("test", "npx vitest run")], runner=_sibling_writes,
                     owns=["src/mine.ts"])
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("ow1 THE FAULT: a read-only gate is not accused of a SIBLING's write. "
          "The changed path is not one the work under test declares, so it is "
          "reported as what it is -- something else is writing here -- and the "
          "commit-refusing verdict does NOT fire. Before this, a parallel run "
          "with disjoint files halted on a gate that had written nothing: %r"
          % ((res["treeMutatedOwned"], res["treeMutatedForeign"], code),),
          code == M.E_OK and res["treeMutatedOwned"] == []
          and any("other/sibling.ts" in ln for ln in res["treeMutatedForeign"])
          and "TREE CHANGED OUTSIDE THIS WORK" in text
          and "GATE MUTATED THE TREE" not in text
          and "no declared file changed" in text
          and "tree unchanged" not in text)
    os.remove(os.path.join(own, "other", "sibling.ts"))

    def _rewrites_own_subject(project, _command, _timeout=None):
        with open(os.path.join(project, "src", "mine.ts"), "w") as fh:
            fh.write("rewritten by the gate\n")
        return 0, "Tests:       2 passed, 2 total\n", {}

    res = M.run_gate(own, [("test", "npx jest")], runner=_rewrites_own_subject,
                     owns=["src/mine.ts"])
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("ow2 THE PAIRED POSITIVE, and it is the half that matters: a gate "
          "that rewrote the very file it was grading still says GATE MUTATED "
          "THE TREE and still refuses. A repair that classified everything as "
          "somebody else's would pass ow1 exactly as this does: %r"
          % ((res["treeMutatedOwned"], code),),
          code == M.E_FAIL and res["treeMutatedForeign"] == []
          and any("src/mine.ts" in ln for ln in res["treeMutatedOwned"])
          and "GATE MUTATED THE TREE" in text
          and "TREE CHANGED OUTSIDE THIS WORK" not in text)
    os.remove(os.path.join(own, "src", "mine.ts"))

    def _rewrites_both(project, _command, _timeout=None):
        for rel in (("src", "mine.ts"), ("other", "sibling.ts")):
            with open(os.path.join(project, *rel), "w") as fh:
                fh.write("x\n")
        return 0, "Tests:       2 passed, 2 total\n", {}

    res = M.run_gate(own, [("test", "npx jest")], runner=_rewrites_both,
                     owns=["src/mine.ts"])
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("ow3 ...and a window that caught BOTH says both, in two sentences "
          "with two responses -- the rule `render` already follows for a gate "
          "that failed and also rewrote the tree. One line refuses and the "
          "other reports, and folding them into one set would have to pick a "
          "meaning for paths that have two: %r" % (text[:80],),
          code == M.E_FAIL
          and len(res["treeMutatedOwned"]) == 1
          and len(res["treeMutatedForeign"]) == 1
          and "GATE MUTATED THE TREE" in text
          and "TREE CHANGED OUTSIDE THIS WORK" in text)
    for rel in (("src", "mine.ts"), ("other", "sibling.ts")):
        os.remove(os.path.join(own, *rel))

    _r_out, _r_for, _r_b = M.classify_mutations(
        ["R  src/mine.ts -> other/moved.ts"], ["src/mine.ts"])
    _r_out2, _r_for2, _r_b2 = M.classify_mutations(
        ["R  other/was.ts -> src/mine.ts"], ["src/mine.ts"])
    check("ow4 a RENAME is asked about BOTH of its names. `XY <old> -> <new>` "
          "takes a declared file away under one name and brings one back under "
          "another, and either half is the gate rewriting its own subject -- so "
          "a reader that kept only the name that exists now would hand the "
          "first of these to the half that merely reports: %r / %r"
          % (_r_out, _r_out2),
          _r_out == ["R  src/mine.ts -> other/moved.ts"] and _r_for == []
          and _r_out2 == ["R  other/was.ts -> src/mine.ts"] and _r_for2 == [])
    _q_out, _q_for, _q_b = M.classify_mutations(
        ['?? "src/caf\\303\\251.ts"'], ["src/café.ts"])
    check("ow5 ...and a path git QUOTED is unquoted before it is compared. Git "
          "spells a non-ASCII byte as a three-digit octal escape inside quotes, "
          "so a reader that only stripped the quotes would compare "
          "`caf\\303\\251.ts` against `café.ts`, find no match, and hand a "
          "declared file to the reporting half in silence: %r" % (_q_out,),
          _q_out == ['?? "src/caf\\303\\251.ts"'] and _q_for == [])
    _n_out, _n_for, _n_basis = M.classify_mutations([" M a.py"], [])
    check("ow6 THE SECOND DIRECTION: with NO declared files there is no "
          "ownership to sort by, so both halves are None and the basis says "
          "which -- never an empty `foreign`, which would read as 'nothing was "
          "attributed to the gate' and silence rg5 and ud1 outright. `render` "
          "then attributes the whole set to the gate, the direction a guard may "
          "be wrong in: %r" % ((_n_out, _n_for, _n_basis),),
          _n_out is None and _n_for is None
          and "declares no files" in _n_basis)
    res = M.run_gate(own, [("test", "npx jest")], runner=_rewrites_own_subject,
                     owns=["src/mine.ts"])
    check("ow7 the ownership answer rides on `treeBasis`, the string the LEDGER "
          "and the report already render -- not on a fourth key that would "
          "reach the terminal and none of the three surfaces where a committed "
          "row is read: %r" % (res["treeBasis"],),
          "git described the tree" in res["treeBasis"]
          and "declared by the work under test" in res["treeBasis"])
    with open(os.path.join(_output.PLUGIN_ROOT, "schema",
                           "audit-plan.schema.json"), encoding="utf-8") as fh:
        _gm_enum = ((((json.load(fh).get("$defs") or {}).get("testEvidence")
                      or {}).get("properties") or {})
                    .get("status") or {}).get("enum") or []
    check("ow8 THE FAULT: a gate that passed every command AND rewrote "
          "the file it was grading records `gate-mutated` and NEVER `passed`. "
          "`run_status` took no tree argument and had no tree arm, so this "
          "exact run - the one ow2 shows refusing at the terminal - cached "
          "`passed` onto `task.testEvidence`, where `--fail-on failing-tests` "
          "read it and signed the work off. The record outlives the exit code, "
          "which makes it the worse half: %r"
          % ((res["status"], res["treeMutatedOwned"]),),
          res["status"] == M.GATE_MUTATED
          and res["status"] != "passed"
          # ...and the word is one the PLAN SCHEMA declares, asked of the schema
          # rather than retyped: a status the enum does not carry is a pointer
          # `ajv` refuses, so a verdict spelled only here would be written and
          # then rejected by the validator that guards every manifest write.
          and M.GATE_MUTATED in _gm_enum
          and res["failed"] == [])
    os.remove(os.path.join(own, "src", "mine.ts"))
    res_sib = M.run_gate(own, [("test", "npx vitest run")],
                         runner=_sibling_writes, owns=["src/mine.ts"])
    check("ow9 SECOND DIRECTION, and it is the one an always-firing repair "
          "fails: the SIBLING's write leaves the verdict `passed`. The foreign "
          "half is the half nothing can attribute, and refusing on it is "
          "what halted correct runs, so the word reads the same list `render` "
          "refuses on and not `treeMutated`: %r"
          % ((res_sib["status"], res_sib["treeMutatedForeign"]),),
          res_sib["status"] == "passed"
          and res_sib["treeMutatedOwned"] == []
          and res_sib["treeMutatedForeign"] != [])
    os.remove(os.path.join(own, "other", "sibling.ts"))

    def _fails_and_rewrites(project, _command, _timeout=None):
        with open(os.path.join(project, "src", "mine.ts"), "w") as fh:
            fh.write("rewritten by a gate that also went red\n")
        return 1, "Tests:       1 failed, 2 total\n", {}

    res_fm = M.run_gate(own, [("test", "npx jest")], runner=_fails_and_rewrites,
                        owns=["src/mine.ts"])
    lines = []
    M.render(res_fm, out=lines.append)
    check("ow10 THE PRECEDENCE, UPWARDS: a gate that came back RED and also "
          "rewrote its subject stays `failed`. `gate-mutated` claims the "
          "commands answered green, so every word denying that outranks it - "
          "and nothing is lost, because `render` still prints the rewrite as "
          "its own sentence beside the red one: %r"
          % ((res_fm["status"], res_fm["treeMutatedOwned"]),),
          res_fm["status"] == "failed"
          and res_fm["treeMutatedOwned"] != []
          and "GATE RED" in "\n".join(lines)
          and "GATE MUTATED THE TREE" in "\n".join(lines))
    os.remove(os.path.join(own, "src", "mine.ts"))

    def _skips_and_rewrites(project, _command, _timeout=None):
        with open(os.path.join(project, "src", "mine.ts"), "w") as fh:
            fh.write("rewritten by a hook that skipped every check\n")
        return 0, ("check yaml.....................Skipped\n"
                   "black.........................Skipped\n"), {}

    res_zm = M.run_gate(own, [("lint", "pre-commit run --files src/mine.ts")],
                        runner=_skips_and_rewrites, owns=["src/mine.ts"])
    check("ow11 ...and `no-checks` outranks it at the other end, for the same "
          "one reason: a reader told the gate rewrote the tree would believe "
          "checks had run, and positively zero ran. Both facts still reach "
          "them - the count is on the row and the paths are in `treeMutated`: "
          "%r" % ((res_zm["status"], res_zm["ranTotal"],
                   res_zm["treeMutatedOwned"]),),
          res_zm["status"] == "no-checks" and res_zm["ranTotal"] == 0
          and res_zm["treeMutatedOwned"] != [])
    os.remove(os.path.join(own, "src", "mine.ts"))
    _ok4, _why4 = _harness.attempt(M.run_status, [], [], None, None, [])
    check("ow12 `run_status` takes the refused list AND the unattributable one "
          "WITH NO DEFAULT, so a "
          "caller that forgets it is a TypeError rather than a run silently "
          "spelled `passed`. That is not defensiveness: an argument nobody has "
          "to pass is how a mutated-tree run once got recorded `passed`, and "
          "this is the arm that stops it coming back. %r" % (_why4,),
          _ok4 is False and _why4.startswith("TypeError:")
          # ...and the complete call still answers, so the case above is a
          # missing ARGUMENT and not a function that raises whatever it is given.
          and M.run_status([], [], None, None, [], None) == "passed")
    _am_ref, _am_rep = M.attributed_mutations(None, None, None)
    _am_ref2, _am_rep2 = M.attributed_mutations([" M a.py"], None, None)
    _am_ref3, _am_rep3 = M.attributed_mutations(
        [" M src/mine.ts", " M other/x.ts"], [" M src/mine.ts"],
        [" M other/x.ts"])
    check("ow13 `attributed_mutations` is the ONE expression the verdict, the "
          "terminal and `--json` now share. No comparison refuses nothing (a "
          "comparison nobody made cannot refuse); no ownership charges the "
          "WHOLE set to the gate, which is what this verdict did before the "
          "split existed and the direction a guard may be wrong in; and a "
          "sorted window hands each half to the reader that may act on it: "
          "%r" % ((_am_ref, _am_ref2, _am_ref3, _am_rep3),),
          (_am_ref, _am_rep) == ([], [])
          and (_am_ref2, _am_rep2) == ([" M a.py"], [])
          and _am_ref3 == [" M src/mine.ts"] and _am_rep3 == [" M other/x.ts"])

    # --- the other failure mode: nothing ran -------------------------------
    def _all_skipped(_project, _command, _timeout=None):
        return 0, ("check yaml.....................Skipped\n"
                   "black.........................Skipped\n"), {}

    res = M.run_gate(tmp, [("lint", "pre-commit run --files a.md")],
                     runner=_all_skipped)
    check("rg7 THE OTHER FAULT: a gate where every hook SKIPPED is exit 0 "
          "with zero checks, and the count is read rather than assumed: %r"
          % (res["ranTotal"],),
          res["failed"] == [] and res["treeMutated"] == []
          and res["ranTotal"] == 0)
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("rg8 ...and that is REFUSED too, said as what it is: a gate that "
          "skipped everything and a gate that verified everything are the "
          "same exit code: %r" % (text[:110],),
          code == M.E_FAIL and "NO CHECK RAN" in text)

    def _two_ran(_project, _command, _timeout=None):
        return 0, ("check yaml.....................Passed\n"
                   "black.........................Passed\n"
                   "mypy..........................Skipped\n"), {}

    res = M.run_gate(tmp, [("lint", "pre-commit run --all-files")],
                     runner=_two_ran)
    check("rg9 a run where some hooks executed counts THOSE and not the "
          "skipped one - the paired positive, since a counter that always "
          "answered zero would pass rg7 exactly as the repair does: %r"
          % (res["ranTotal"],),
          res["ranTotal"] == 2)
    lines = []
    check("rg10 ...and it renders GREEN, carrying the count so the reader "
          "sizes the verdict: %r" % (lines,),
          M.render(res, out=lines.append) == M.E_OK
          and "GATE GREEN" in "\n".join(lines)
          and "2 check(s) ran" in "\n".join(lines))

    # --- an unknown runner must not be guessed at -------------------------
    res = M.run_gate(tmp, [("test", "pytest -q")], runner=_quiet)
    check("rg11 a runner that does NOT report its step count yields None, "
          "never zero - guessing zero would refuse a passing gate and "
          "guessing one would bless a skipped one: %r" % (res["ranTotal"],),
          res["ranTotal"] is None)
    lines = []
    check("rg12 ...and that renders as not-knowable rather than as a number, "
          "so the limit is stated instead of filled in: %r" % (lines,),
          M.render(res, out=lines.append) == M.E_OK
          and "not knowable from this runner" in "\n".join(lines))

    # --- the count vocabulary was one entry wide ---------------------------
    # `_STEP_WORDS` held `pre-commit` and nothing else, so jest, vitest, mocha
    # and pytest all answered "not knowable" to "how many ran" -- which made the
    # `NO CHECK RAN` branch, and the whole "gates could NOT run" distinction
    # `execute-task.md` step 4 prescribes, unreachable for every real test
    # runner. Measured live: `mongodb-memory-server` could not bind a port in a
    # sandbox, the suite died at exit 48 with no test executed, and the ledger
    # recorded GATE RED with the task's name on it.
    check("ct1 jest is counted from its own summary, and from the words that "
          "mean a check EXECUTED rather than from `N total` -- jest's total "
          "includes SKIPPED tests, so reading it would bless the gate that "
          "skipped everything -- the same no-checks failure as pre-commit's, "
          "one runner along: %r"
          % (M.summary_count("Tests:  1 failed, 2 skipped, 3 passed, 6 total\n"),),
          M.summary_count("Tests:  1 failed, 2 skipped, 3 passed, 6 total\n") == 4
          and M.summary_count("Tests:       0 total\n") == 0)
    check("ct2 vitest is read off `Tests`, never off `Test Files` -- files are "
          "not checks -- and its own `no tests` is a POSITIVE zero rather than "
          "a runner this cannot read: %r"
          % ((M.summary_count(" Test Files  2 passed (2)\n"
                              "      Tests  1 failed | 4 passed (5)\n"),
              M.summary_count("      Tests  no tests\n")),),
          M.summary_count(" Test Files  2 passed (2)\n"
                          "      Tests  1 failed | 4 passed (5)\n") == 5
          and M.summary_count(" Test Files  1 passed (1)\n"
                              "      Tests  no tests\n") == 0)
    check("ct3 mocha prints its summary across SEPARATE lines, so every match "
          "is joined before the pairs are read out of it -- and `pending` is "
          "counted by neither, because a pending test did not run: %r"
          % (M.summary_count("\n  5 passing (23ms)\n  1 failing\n  2 pending\n"),),
          M.summary_count("\n  5 passing (23ms)\n  1 failing\n  2 pending\n") == 6
          and M.summary_count("\n  0 passing (1ms)\n") == 0)
    check("ct4 pytest is read decorated AND bare -- `-q` drops the `=` rule "
          "entirely -- and both of its zero shapes are POSITIVE zeros: `no "
          "tests ran` collected nothing, and `1 error` is a test that never "
          "started, which is the exact distinction that separates a positive "
          "zero from `None`: %r"
          % ((M.summary_count("1 failed, 2 passed in 0.03s\n"),
              M.summary_count("==== no tests ran in 0.01s ====\n"),
              M.summary_count("==== 1 error in 0.01s ====\n")),),
          M.summary_count("1 failed, 2 passed in 0.03s\n") == 3
          and M.summary_count("===== 3 passed in 0.12s =====\n") == 3
          and M.summary_count("==== no tests ran in 0.01s ====\n") == 0
          and M.summary_count("==== 1 error in 0.01s ====\n") == 0)
    check("ct5 THE RULE THE WIDENING HAD TO KEEP: a runner this still cannot "
          "read answers None and NEVER zero. Returning 0 for 'I did not "
          "recognise this output' would refuse every passing gate whose runner "
          "is not in the table: %r"
          % (M.summary_count("/repo/src/a.ts\n  1:1  error  x\n"
                             "1 problem (1 error, 0 warnings)\n"),),
          M.summary_count("/repo/src/a.ts\n1 problem (1 error, 0 warnings)\n")
          is None
          and M.summary_count("Done in 1.53s.\n") is None
          and M.summary_count("") is None)
    check("ct6 the summary is matched on the OUTPUT and not on the command, "
          "which is the half `_STEP_WORDS` cannot do: a gate entry is as often "
          "`npm test` or `make check` as it is the runner's name, and the "
          "summary line is the runner's signature either way: %r"
          % (M.ran_count("npm test", "Tests:       4 passed, 4 total\n"),),
          M.ran_count("npm test", "Tests:       4 passed, 4 total\n") == 4
          and M.ran_count("make check", "\n  7 passing (9ms)\n") == 7)
    check("ct7 ...and `_STEP_WORDS` is still asked FIRST, so a `pre-commit` "
          "gate wrapping a test hook keeps counting HOOKS and not the tests "
          "inside one of them. Two counters over one text is a number that "
          "changes meaning with the reader that got there first: %r"
          % (M.ran_count("pre-commit run --all-files",
                         "pytest................Passed\n"
                         "1 failed, 2 passed in 0.03s\n"),),
          M.ran_count("pre-commit run --all-files",
                      "pytest................Passed\n"
                      "1 failed, 2 passed in 0.03s\n") == 1)

    # --- a gate that COULD NOT RUN is not a gate that FAILED ----------------
    def _sandbox_died(_project, _command, _timeout=None):
        # The live shape: the port could not be bound, the suite died, and jest
        # still printed its summary -- reporting zero tests.
        return 48, ("MongoMemoryServer: Instance failed to start\n"
                    "Test Suites: 1 failed, 1 total\n"
                    "Tests:       0 total\n"), {}

    res_nr = M.run_gate(tmp, [("test", "npx jest")], runner=_sandbox_died)
    check("nr1 THE FAULT: a step that exited NON-ZERO having run ZERO checks is "
          "an INFRASTRUCTURE failure, not this work's. It was recorded `failed` "
          "with the task's name on a committed row, because the step carried no "
          "outcome and `failed` sits at the top of the precedence: %r"
          % ((res_nr["status"], res_nr["failed"], res_nr["ranTotal"]),),
          res_nr["status"] == M.CANNOT_RUN and res_nr["failed"] == []
          and res_nr["steps"][0].get("outcome") == M.CANNOT_RUN
          and res_nr["ranTotal"] == 0)

    def _real_red(_project, _command, _timeout=None):
        return 1, "Tests:       1 failed, 3 passed, 4 total\n", {}

    res_red = M.run_gate(tmp, [("test", "npx jest")], runner=_real_red)
    check("nr2 THE PAIRED POSITIVE: a suite that RAN and came back non-zero is "
          "still `failed`, and the task still owns it. A repair that read the "
          "exit code alone would pass nr1 by calling every red gate "
          "infrastructure: %r" % ((res_red["status"], res_red["ranTotal"]),),
          res_red["status"] == "failed" and res_red["failed"] == ["test"]
          and res_red["ranTotal"] == 4)
    res_skip = M.run_gate(tmp, [("lint", "pre-commit run --files a.md")],
                          runner=_all_skipped)
    check("nr3 ...and the other direction: exit ZERO with zero checks is still "
          "`no-checks` and not infrastructure. A rule reading only the count "
          "would swallow a skipped-everything gate into a word that names "
          "a different repair: %r" % (res_skip["status"],),
          res_skip["status"] == "no-checks"
          and res_skip["steps"][0].get("outcome") is None)
    check("nr4 ...and a count that is None does not earn it either. `None == 0` "
          "is False rather than a branch to write, and 'the runner does not "
          "say' is not evidence that nothing ran: %r"
          % ((M.never_started(1, None, None), M.never_started(1, 0, None),
              M.never_started(0, 0, None),
              M.never_started(1, 0, M.TIMED_OUT)),),
          M.never_started(1, 0, None) is True
          and M.never_started(1, None, None) is False
          and M.never_started(0, 0, None) is False
          and M.never_started(1, 0, M.TIMED_OUT) is False)
    lines = []
    code = M.render(res_nr, out=lines.append)
    text = "\n".join(lines)
    check("nr5 AND `render` HAD NO ARM FOR IT AT ALL, which is what made the "
          "widening dangerous rather than merely incomplete: with `failed` "
          "empty, the tree clean and the status already reading `could-not-run`, "
          "this printed GATE GREEN and exited 0. A false red became a false "
          "GREEN, which is strictly the worse of the two: %r" % (text[-90:],),
          code == M.E_FAIL and "GATE COULD NOT RUN" in text
          and "GATE GREEN" not in text and "NO CHECK RAN" not in text)

    def _stalled(_project, _command, timeout=None):
        return -9, "", {"outcome": M.TIMED_OUT, "timeoutSeconds": timeout}

    lines = []
    code = M.render(M.run_gate(tmp, [("test", "pytest -q")], runner=_stalled),
                    out=lines.append)
    check("nr6 ...and the same hole was under `timed-out`, so it is closed in "
          "the same place. A run stopped at its bound printed GATE GREEN too, "
          "and no gate in this file could see it because nothing rendered a "
          "timed-out run: %r" % ("\n".join(lines)[-80:],),
          code == M.E_FAIL and "GATE TIMED OUT" in "\n".join(lines)
          and "GATE GREEN" not in "\n".join(lines))

    # --- the count ships with the basis that explains it --------------------
    check("cb1 `countsBasis` is WRITTEN. `_evidence_io.row_for` has copied it "
          "into every row since the ledger existed and nothing ever set it, so "
          "each committed row carried null there and the panel printed a "
          "hard-coded sentence in its place -- a three-valued count shipped "
          "without the basis that explains its unknown arm: %r"
          % (res_red.get("countsBasis"),),
          "summary line" in (res_red.get("countsBasis") or ""))
    def _one_counts(_project, command, _timeout=None):
        if "jest" in command:
            return 0, "Tests:  2 passed, 2 total\n", {}
        return 0, "no findings\n", {}

    res_mixed = M.run_gate(tmp, [("a", "npx jest"), ("b", "eslint .")],
                           runner=_one_counts)
    check("cb2 ...and a MIXED gate says the total is a FLOOR and not a size. "
          "`ranTotal` sums the steps that ANSWERED, so a reader holding the "
          "number alone cannot tell a partial count from a complete one, and "
          "the step that printed no summary is NAMED: %r"
          % ((res_mixed["ranTotal"], res_mixed["countsBasis"]),),
          res_mixed["ranTotal"] == 2
          and "floor and not a size" in (res_mixed["countsBasis"] or "")
          and "b" in (res_mixed["countsBasis"] or ""))
    res_silent = M.run_gate(tmp, [("test", "make check")], runner=_quiet)
    check("cb3 ...and with nothing countable at all the basis says WHICH steps "
          "printed no summary, rather than leaving `ranTotal: null` to be read "
          "as a bug in the gate: %r"
          % ((res_silent["ranTotal"], res_silent["countsBasis"]),),
          res_silent["ranTotal"] is None
          and "not knowable" in (res_silent["countsBasis"] or "")
          and "test" in (res_silent["countsBasis"] or ""))

    # --- P46.5: a total that added a suite to itself ----------------------
    # REPORTED FROM A LIVE AUDIT. `meta.buildCommands` mapped one entry to a
    # plain runner invocation and another to the SAME runner with coverage on.
    # The gate ran both, the identical checks executed twice, and the TOTAL was
    # the suite counted twice - which the operator and the reviewer both read as
    # thoroughness. On a later sign-off the plain step passed and the coverage
    # step came back RED on the identical checks, a flaky index-build race: the
    # duplicate step could only agree with the other or be flaky, so it could
    # only cost. These cases are about the total and about the per-step wall
    # clock that makes a doubled run visible on the first green gate anybody
    # reads.
    def _vitest_plain(_project, _command, _timeout=None):
        return 0, (" src/cart.test.js (12)\n"
                   "Tests  12 passed (12)\n"), {}

    def _vitest_cover(_project, _command, _timeout=None):
        # THE SAME SUITE, AND A DIFFERENT SET OF PRINTED PATHS. `--coverage`
        # adds a table naming the SOURCES under the suite, so a comparison over
        # everything the runner printed would call these two different runs -
        # which is why `suite_paths` narrows before comparing.
        return 0, (" src/cart.test.js (12)\n"
                   "Tests  12 passed (12)\n"
                   " % Coverage report\n"
                   " src/cart.js      |   91.2 |\n"), {}

    def _vitest_other(_project, _command, _timeout=None):
        return 0, (" src/user.test.js (12)\n"
                   "Tests  12 passed (12)\n"), {}

    def _pytest_quiet(_project, _command, _timeout=None):
        # A REAL COUNT FROM A RUNNER THAT NAMED NO SUITE. `-q` prints the
        # arithmetic and no file at all, which is the state where "same suite"
        # can be suspected and not established.
        return 0, "=== 12 passed in 0.30s ===\n", {}

    check("sc1 THE COMPARISON IS OVER THE SUITES A RUNNER SAYS IT RAN, not over "
          "every path it printed. A coverage table names the SOURCES under a "
          "suite, so a set comparison over the whole output would report one "
          "suite run twice as two different runs - and the narrowing is asked "
          "of `_is_suite_path`, which this file already uses for the same "
          "question: %r"
          % ((sorted(M.suite_paths(M.files_named(
              " src/cart.test.js (12)\n src/cart.js | 91.2 |\n"))),
              sorted(M.suite_paths(M.files_named("no paths here\n")) or ())),),
          M.suite_paths(M.files_named(
              " src/cart.test.js (12)\n src/cart.js | 91.2 |\n"))
          == frozenset(["src/cart.test.js"])
          and M.suite_paths(M.files_named("=== 12 passed in 0.30s ===\n"))
          == frozenset())

    def _two_spellings(_project, command, _timeout=None):
        return (_vitest_cover if "coverage" in command
                else _vitest_plain)(_project, command)

    res_dup = M.run_gate(tmp, [("unit", "npx vitest run"),
                               ("unit-cov", "npx vitest run --coverage")],
                         runner=_two_spellings)
    check("sc2 A GATE THAT RUNS ONE SUITE TWICE REPORTS THE SUITE'S SIZE, not "
          "twice it. The reported run printed the sum and both the operator and "
          "the reviewer read it as thoroughness - the number that should have "
          "exposed the duplication is the number that concealed it: %r"
          % ((res_dup["ranTotal"],
              [(g["verdict"], g["names"], g["ran"]) for g in
               res_dup["sharedCounts"]]),),
          res_dup["ranTotal"] == 12
          and [g["verdict"] for g in res_dup["sharedCounts"]] == [M.SAME_SUITE]
          and res_dup["sharedCounts"][0]["names"] == ["unit", "unit-cov"]
          and res_dup["sharedCounts"][0]["files"] == ["src/cart.test.js"])

    lines = []
    code_dup = M.render(res_dup, out=lines.append)
    text_dup = "\n".join(lines)
    check("sc3 ...and the PARTS are printed beside the total, naming both steps "
          "and the suite they share. A total on its own cannot be argued with; "
          "the parts are what let a reader see the second step buys nothing and "
          "costs a re-run every time that suite is flaky: %r"
          % (text_dup,),
          code_dup == M.E_OK and "SAME SUITE COUNTED ONCE" in text_dup
          and "unit, unit-cov" in text_dup and "src/cart.test.js" in text_dup
          and "12 check(s) ran" in text_dup
          and "24 check(s) ran" not in text_dup)

    def _one_quiet(_project, command, _timeout=None):
        return (_pytest_quiet if "pytest" in command
                else _vitest_plain)(_project, command)

    res_maybe = M.run_gate(tmp, [("unit", "npx vitest run"),
                                 ("api", "pytest -q")], runner=_one_quiet)
    lines = []
    code_maybe = M.render(res_maybe, out=lines.append)
    text_maybe = "\n".join(lines)
    check("sc4 WHERE IT CANNOT BE ESTABLISHED IT IS NOT ASSERTED, and the count "
          "is still ADDED. A step that named no suite could be the same run as "
          "the other or a different one of equal size, and silently dropping it "
          "would delete a real measurement to avoid a suspected duplicate - the "
          "same lie in the other direction: %r"
          % ((res_maybe["ranTotal"],
              [(g["verdict"], g["names"], g["silent"]) for g in
               res_maybe["sharedCounts"]]),),
          res_maybe["ranTotal"] == 24
          and [g["verdict"] for g in res_maybe["sharedCounts"]] == [M.MAYBE_SAME]
          and res_maybe["sharedCounts"][0]["silent"] == ["api"]
          and "SAME SUITE NOT ESTABLISHED" in text_maybe
          and "MAY be one suite run twice" in text_maybe
          and "24 check(s) ran" in text_maybe
          # NEITHER NEW LINE IS A REFUSAL, and that is the half
          # `reference/orchestrator.md` had to be able to state: a duplicated
          # or unresolved count costs wall clock and exposure to flakiness,
          # and neither is evidence about the work under test. `sc3` holds the
          # same boundary for the line that DOES change the total.
          and code_maybe == M.E_OK)

    def _two_suites(_project, command, _timeout=None):
        return (_vitest_other if "user" in command
                else _vitest_plain)(_project, command)

    res_diff = M.run_gate(tmp, [("cart", "npx vitest run src/cart.test.js"),
                                ("user", "npx vitest run src/user.test.js")],
                          runner=_two_suites)
    lines = []
    code_diff = M.render(res_diff, out=lines.append)
    text_diff = "\n".join(lines)
    check("sc5 THE ALLOW CASE, AND IT IS THE ONE THIS FUNCTION IS GRADED ON: "
          "two DIFFERENT suites of equal size are added, and nothing is said "
          "about them. Equal counts are ordinary, so a version that collapsed "
          "on the count alone would under-report every such gate - a total that "
          "is too small, which looks like caution and is the harder lie to "
          "notice: %r" % ((res_diff["ranTotal"], res_diff["sharedCounts"]),),
          res_diff["ranTotal"] == 24 and res_diff["sharedCounts"] == []
          and "SAME SUITE" not in text_diff
          and "SAME COUNT" not in text_diff
          and "24 check(s) ran" in text_diff and code_diff == M.E_OK)

    res_zero = M.run_gate(tmp, [("a", "pre-commit run --all-files"),
                                ("b", "pre-commit run --all-files")],
                          runner=_all_skipped)
    check("sc6 A ZERO IS NEVER GROUPED. It is additively identical either way, "
          "so a group over it could only put a second sentence on a run "
          "`NO CHECK RAN` already owns end to end - and that banner, not this, "
          "is what refuses it: %r"
          % ((res_zero["ranTotal"], res_zero["sharedCounts"]),),
          res_zero["ranTotal"] == 0 and res_zero["sharedCounts"] == []
          and res_zero["status"] == "no-checks")

    check("sc7 ...and the finding reaches the COMMITTED row, not only the "
          "terminal. `countsBasis` is what the ledger, the report and the panel "
          "already render, so the clause rides there rather than in a fourth "
          "field that would reach a terminal and none of the three: %r"
          % ((res_dup["countsBasis"], res_maybe["countsBasis"]),),
          "ONCE and is not added" in (res_dup["countsBasis"] or "")
          and "unit-cov" in (res_dup["countsBasis"] or "")
          and "may be one suite twice" in (res_maybe["countsBasis"] or "")
          and "floor and not a size" not in (res_dup["countsBasis"] or ""))

    check("sc8 the duration is spelled in the unit a reader COMPARES two steps "
          "in, and a step carrying no duration says so rather than printing a "
          "zero nobody measured: %r"
          % ([M.human_duration(v) for v in (0, 940, 1500, 125000, None, -1)],),
          M.human_duration(0) == "0 ms" and M.human_duration(940) == "940 ms"
          and M.human_duration(1500) == "1.5 s"
          and M.human_duration(125000) == "2 m 05 s"
          and M.human_duration(None) is None and M.human_duration(-1) is None)
    check("sc8b ...and the name here IS `_fmt`'s function rather than a second "
          "one agreeing with it today: the rendered report prints the same "
          "field now, and an identity is the only assertion a later copy "
          "cannot pass",
          M.human_duration is _rtg_fmt.human_duration)

    check("sc9 EVERY STEP'S LINE CARRIES WHAT THAT STEP COST. `durationMs` was "
          "recorded per step and for the run since this script existed and the "
          "terminal printed neither, so a gate running one suite twice looked "
          "exactly like a gate running two, and 'where does the time go' needed "
          "somebody to decide to go and measure it: %r" % (lines[:2],),
          all(("ms" in ln or " s" in ln) for ln in text_diff.splitlines()[:2])
          and "(not timed)" not in text_diff)
    lines = []
    M.render({"steps": [{"name": "u", "exit": 0, "ran": 3}], "failed": [],
              "treeMutated": [], "treeBasis": "b", "ranTotal": 3,
              "sharedCounts": [], "overlap": None, "coverageBasis": ""},
             out=lines.append)
    check("sc10 ...and a step whose duration was NOT recorded says that, rather "
          "than borrowing the zero a missing key reads as. A fabricated `0 ms` "
          "on a step nobody timed is the shape every other answer in this file "
          "refuses: %r" % (lines[:1],),
          "(not timed)" in lines[0] and "0 ms" not in lines[0])

    check("sc11 ...and the three-way count vocabulary is untouched by the "
          "arithmetic above it. A step whose runner publishes no summary is "
          "still NOT KNOWABLE and never zero, the total over a mixed gate is "
          "still a floor, and a de-duplicated gate is still `passed`: %r"
          % ((res_silent["ranTotal"], res_mixed["ranTotal"],
              res_dup["status"], res_dup["steps"][1]["measured"]),),
          res_silent["ranTotal"] is None
          and "not knowable" in (res_silent["countsBasis"] or "")
          and res_mixed["ranTotal"] == 2
          and "floor and not a size" in (res_mixed["countsBasis"] or "")
          and res_dup["status"] == "passed"
          and res_dup["steps"][1]["measured"] == M.MEASURED_CHECKS)

    # --- render_quiet prints failures and totals, never a plain pass -------
    _res_mixed_render = {
        "steps": [
            {"name": "ok-step", "exit": 0, "ran": 5, "durationMs": 120},
            {"name": "bad-step", "exit": 1, "ran": 5, "durationMs": 80,
             "failing": ["FAIL: something broke"], "failingBasis": "b"}],
        "failed": ["bad-step"], "treeMutated": [], "treeBasis": "b",
        "ranTotal": 10, "sharedCounts": [], "overlap": None,
        "coverageBasis": ""}
    _loud_lines, _quiet_lines = [], []
    _loud_code = M.render(_res_mixed_render, out=_loud_lines.append)
    _quiet_code = M.render_quiet(_res_mixed_render, out=_quiet_lines.append)
    _loud_text, _quiet_text = "\n".join(_loud_lines), "\n".join(_quiet_lines)
    check("rq1 THE LOUD FORM prints a line for a step that simply passed, "
          "unchanged: %r" % (_loud_text,),
          "ok-step" in _loud_text and "exit 0" in _loud_text)
    check("rq2 THE QUIET FORM drops that line - a plain pass has nothing left "
          "to say once the totals below already say the run came back clean: "
          "%r" % (_quiet_text,),
          "ok-step" not in _quiet_text)
    check("rq3 ...and keeps the FAILING step's line and its failing detail IN "
          "FULL, exactly as the loud form does - the shape this task is about "
          "is one line per PASSING file, never a failure: %r" % (_quiet_text,),
          "bad-step" in _quiet_text and "FAIL: something broke" in _quiet_text
          and "bad-step" in _loud_text
          and "FAIL: something broke" in _loud_text)
    check("rq4 THE VERDICT ITSELF DOES NOT MOVE: both forms return the same "
          "exit code and print the identical GATE RED banner - a quiet run is "
          "a second spelling of one run and not a second run: %r"
          % ((_loud_code, _quiet_code),),
          _loud_code == _quiet_code
          and "GATE RED: bad-step" in _loud_text
          and "GATE RED: bad-step" in _quiet_text)

    _res_retried = {
        "steps": [{"name": "flaky", "exit": 0, "ran": 4, "durationMs": 50,
                   "retryBasis": "retried after SIGTERM once"}],
        "failed": [], "treeMutated": [], "treeBasis": "b", "ranTotal": 4,
        "sharedCounts": [], "overlap": None, "coverageBasis": ""}
    _rq_lines = []
    M.render_quiet(_res_retried, out=_rq_lines.append)
    check("rq5 OVER-FIRE GUARD: a step that passed on a RETRY is not a plain "
          "pass, so the quiet form must not drop its own inventory line (the "
          "one carrying ITS exit, ran count and duration, distinct from the "
          "retry banner every form prints) - a quiet form that widened this "
          "far would be hiding a finding rather than an inventory: %r"
          % (_rq_lines,),
          any("flaky" in ln and "exit" in ln for ln in _rq_lines))

    # --- did the step measure anything, said as a word --------------------
    # THE READING, RECORDED WHERE IT WAS TAKEN. Reported from the field: three
    # rows brought as "false reds", two of them withdrawn on the raw evidence
    # because they were real failures. The step that had genuinely produced no
    # verdict about the tests was the one whose count was zero, and the two that
    # were red for cause had counts in the thousands - so the column that
    # separated them was already on every row, as an integer-or-null each reader
    # had to turn into a three-way answer for themselves. These cases are about
    # the word that takes that derivation away from the reader, and about the
    # verdict NOT moving while it is introduced.
    check("ms1 the three answers stay apart, and the one that must never merge "
          "is None against zero: a runner that publishes no count has not told "
          "us that nothing ran, and `not ran` is the spelling that says it did: "
          "%r" % ([M.measured_state(v) for v in (4, 1, 0, None)],),
          M.measured_state(4) == M.MEASURED_CHECKS
          and M.measured_state(1) == M.MEASURED_CHECKS
          and M.measured_state(0) == M.MEASURED_NOTHING
          and M.measured_state(None) == M.MEASURED_UNKNOWN
          and M.MEASURED_NOTHING != M.MEASURED_UNKNOWN)
    check("ms2 THE FIELD'S OWN ROW: a step that exited non-zero having "
          "collected nothing carries `nothing` BESIDE its `ran`, where a reader "
          "of the committed row meets it without doing the arithmetic again - "
          "and the paired positive is the row that was withdrawn, a suite that "
          "came back red having really measured: %r"
          % ([(s["name"], s["exit"], s["ran"], s.get("measured"))
              for s in (res_nr["steps"][0], res_red["steps"][0])],),
          res_nr["steps"][0]["ran"] == 0
          and res_nr["steps"][0].get("measured") == M.MEASURED_NOTHING
          and res_red["steps"][0]["ran"] == 4
          and res_red["steps"][0].get("measured") == M.MEASURED_CHECKS)
    check("ms3 ...and the observation moves NO verdict, which is the boundary "
          "of this change. `failed` is still `failed` and the red gate still "
          "names its step: the word says what was measured, and what a gate is "
          "worth needs a second fact - whether the failure is attributable to "
          "this work - that nothing here has: %r"
          % ((res_red["status"], res_red["failed"], res_nr["status"],
              res_nr["failed"], res_skip["status"]),),
          res_red["status"] == "failed" and res_red["failed"] == ["test"]
          and res_nr["status"] == M.CANNOT_RUN and res_nr["failed"] == []
          # ...and the gate that SKIPPED everything keeps the word that names
          # its own repair. `no-checks` is exit 0 with a positive zero, which is
          # the same observation as the row above and a different verdict, so a
          # status arm reading this word would swallow one into the other.
          and res_skip["status"] == "no-checks")

    def _red_unreadable(_project, _command, _timeout=None):
        # A real red from a runner no reader in the file can count: eslint's
        # shape, which `summary_count` answers None to by design.
        return 1, "/repo/src/a.ts\n1 problem (1 error, 0 warnings)\n", {}

    res_unread = M.run_gate(tmp, [("lint", "eslint .")], runner=_red_unreadable)
    check("ms4 THE OVER-FIRE DIRECTION: a runner that merely does not REPORT a "
          "count is `not-knowable` and never `nothing`. Reading it as nothing "
          "would print 'this step measured nothing' over a suite that may have "
          "measured everything, and it would say it of every runner outside the "
          "summary table rather than of a rare one. The gate is still red, "
          "which is the half a reader acts on: %r"
          % ((res_unread["steps"][0]["ran"],
              res_unread["steps"][0].get("measured"), res_unread["status"],
              res_unread["failed"]),),
          res_unread["steps"][0]["ran"] is None
          and res_unread["steps"][0].get("measured") == M.MEASURED_UNKNOWN
          and res_unread["status"] == "failed"
          and res_unread["failed"] == ["lint"])
    _ident = {"runId": "run-measured", "ts": "2026-09-12T00:00:00Z"}
    _rows = [_ev_io.row_for(tmp, r, "phase", {"phaseId": "P1"}, _ident)
             for r in (res_red, res_nr, res_unread)]
    check("ms5 ...and every one of the answers CROSSES INTO THE ROW, which is "
          "the half `_evidence_io.STEP_KEYS` decides: a key the allow-list does "
          "not name is dropped silently, so the word would exist in memory for "
          "the length of the run and be absent from the only copy anybody reads "
          "afterwards: %r"
          % ([r["steps"][0].get("measured") for r in _rows],),
          "measured" in _ev_io.STEP_KEYS
          and [r["steps"][0].get("measured") for r in _rows]
          == [M.MEASURED_CHECKS, M.MEASURED_NOTHING, M.MEASURED_UNKNOWN]
          # ...beside the number it was read from, never instead of it: the
          # basis for this word IS `ran`, and a row carrying the reading alone
          # would be a claim whose evidence stayed behind.
          and [r["steps"][0].get("ran") for r in _rows] == [4, 0, None])

    # --- fl: a red gate says WHICH checks failed ---------------------------
    # THE COST, reported three times by two projects: a red row carried the
    # status, the failing gate ENTRY names and a check count, and nothing about
    # which TESTS failed. Both operators built their own failing-test reporter
    # around the gate, and one recovered the names twice out of a project
    # artefact the next run overwrites - so the obvious reflex, re-run and read
    # the output, destroys the evidence. The text was in hand the whole time and
    # was thrown away, which is why this is a carrying problem and not a parsing
    # one.
    check("fl0 the two tables are ONE table's worth of runners. A failure "
          "reader for a runner whose summary cannot be counted would name "
          "failures beside `check count not knowable from this runner` - a "
          "claim with no measurement under it - and a counting reader with no "
          "failure reader falls silently through to a tail: %r"
          % (sorted(M._FAILURE_READERS),),
          set(M._FAILURE_READERS)
          == set(name for name, _re, _words in M._SUMMARY_READERS))

    # The readers moved to `_runner_output` so a second entry point can share
    # them; the gate keeps a NAME for each and no table of its own. Identity,
    # not equality: an equal copy is the second table this pins against.
    _shared = [(name, getattr(M, name, None) is getattr(_ro, name))
               for name in ("_SUMMARY_PAIR", "_CSI_TEXT", "_SUMMARY_READERS",
                            "summary_reader", "summary_readers",
                            "summary_count", "_FAILURE_READERS",
                            "JEST_EXEC_ERROR", "_JEST_SUITE_HEADER", "_ANSI",
                            "jest_failures", "_VITEST_FAIL_LINE")]
    check("ro1 the gate's runner readers ARE `_runner_output`'s objects - no "
          "summary or failure table is defined here: %r"
          % ([n for n, ok in _shared if not ok],),
          all(ok for _n, ok in _shared))

    _jest_red = (
        " FAIL  src/checkout/total.test.ts\n"
        "  ● totals > applies the bulk discount\n\n"
        "    expected 90 received 100\n"
        "  ● Console\n\n"
        "    console.log debug noise\n"
        "  ● cart > rejects a negative quantity\n\n"
        "Tests:       2 failed, 7 passed, 9 total\n")
    _named, _basis = M.failing_lines(_jest_red, _ev_io.MAX_FAILING)
    check("fl1 a jest run names the CHECKS that failed, and the basis says the "
          "names were read from jest's own failure lines rather than guessed. "
          "`● Console` is a console dump under the same bullet and is not "
          "one of them: %r" % ((_named, _basis),),
          _named == ["totals > applies the bulk discount",
                     "cart > rejects a negative quantity"]
          and "jest" in _basis and "failure lines" in _basis)

    _others = {
        "vitest": ("❯ src/cart.test.ts (5)\n"
                   "   × cart > rejects a negative quantity\n"
                   "FAIL  src/cart.test.ts > cart > rejects a negative "
                   "quantity\n"
                   " Tests  1 failed | 4 passed (5)\n"),
        "mocha": ("  5 passing (23ms)\n"
                  "  1 failing\n\n"
                  "  1) cart rejects a negative quantity:\n"
                  "     AssertionError\n"),
        "pytest": ("FAILED tests/test_cart.py::test_negative - AssertionError\n"
                   "ERROR tests/test_boot.py\n"
                   "=== 1 failed, 2 passed in 0.12s ===\n"),
    }
    _read = dict((k, M.failing_lines(v, _ev_io.MAX_FAILING))
                 for k, v in _others.items())
    check("fl2 ...and so does every other runner the summary table counts, each "
          "off the mark that runner actually prints - a cross and a `FAIL` line "
          "for vitest, a NUMBERED failure for mocha, the short summary for "
          "pytest. `ERROR` is read for pytest although `error` is deliberately "
          "absent from its COUNTING words: a collection error is not a check "
          "that ran and is still the thing to fix: %r"
          % (dict((k, v[0]) for k, v in _read.items()),),
          _read["vitest"][0] == ["cart > rejects a negative quantity",
                                 "src/cart.test.ts > cart > rejects a negative "
                                 "quantity"]
          and _read["mocha"][0] == ["cart rejects a negative quantity:"]
          and _read["pytest"][0] == ["tests/test_cart.py::test_negative - "
                                     "AssertionError", "tests/test_boot.py"]
          and all("tail" not in v[1] for v in _read.values()))

    _make_red = ("building object files\n"
                 "src/parse.c:44:9: error: implicit declaration\n"
                 "make: *** [build/parse.o] Error 1\n")
    _fl3_step = M.observed_step("build", "make", 1, _make_red, {}, 1)
    check("fl3 output NONE of the readers parses leaves failing EMPTY, and the "
          "basis says no failing case was readable from the step, naming it - "
          "a tail of the output handed over instead would read a compiler line "
          "as a failing check: %r"
          % ((_fl3_step.get("failing"), _fl3_step.get("failingBasis")),),
          _fl3_step.get("failing") == []
          and "no failing case readable from step build"
          in (_fl3_step.get("failingBasis") or "")
          and not any(ln in repr(_fl3_step.get("failing"))
                      for ln in _make_red.strip().split("\n")))

    _quiet_jest = "Tests:       1 failed, 8 passed, 9 total\n"
    _fl4_step = M.observed_step("test", "npx jest", 1, _quiet_jest, {}, 1)
    check("fl4 A RECOGNISED RUNNER THAT NAMED NOTHING says the same, naming "
          "the step: jest was read and printed no bullet, so there is no case "
          "to hand over, and the summary line is not one: %r"
          % ((_fl4_step.get("failing"), _fl4_step.get("failingBasis")),),
          _fl4_step.get("failing") == []
          and "no failing case readable from step test"
          in (_fl4_step.get("failingBasis") or ""))

    _many = "".join("  ● suite > case %d\n" % (n,)
                    for n in range(_ev_io.MAX_FAILING + 3))
    _cut, _cut_basis = M.failing_lines(
        _many + "Tests:  13 failed, 13 total\n", _ev_io.MAX_FAILING)
    check("fl5 THE CAP IS REAL AND THE ROW SAYS SO. A row is hash-chained, so a "
          "field with unbounded content is a row with unbounded size; the list "
          "is cut to `_evidence_io.MAX_FAILING` and the basis carries both "
          "counts, because a truncation nobody announced reads as 'that is all "
          "there was': %r" % ((len(_cut), _cut_basis),),
          len(_cut) == _ev_io.MAX_FAILING
          and _cut[0] == "suite > case 0"
          and ("%d of the %d" % (_ev_io.MAX_FAILING,
                                 _ev_io.MAX_FAILING + 3)) in _cut_basis
          and "not carried" in _cut_basis)

    def _mixed_gate(_project, command, _timeout=None):
        # The green step's runner is RECOGNISED too, so the case turns on the
        # exit code and not on whether anything could have been parsed.
        if "vitest" in command:
            return 0, " Tests  3 passed (3)\n", {}
        return 1, _jest_red, {}

    res_fl = M.run_gate(tmp,
                        [("test", "npx jest"), ("green", "npx vitest run")],
                        runner=_mixed_gate)
    _by_name = dict((s["name"], s) for s in res_fl["steps"])
    check("fl6 ALLOW, AND THE DIRECTION AN OVER-FIRING VERSION BREAKS IN: the "
          "step that came back ZERO carries neither key. The claim is 'here is "
          "what went wrong in this step', and a green step has nothing to say "
          "under it - so a version that carried a tail there would put an "
          "arbitrary slice of a passing runner's output into a committed row on "
          "every run this plugin ever records: %r"
          % (sorted(k for k in _by_name["green"] if k.startswith("failing")),),
          "failing" not in _by_name["green"]
          and "failingBasis" not in _by_name["green"]
          and _by_name["test"]["failing"]
          == ["totals > applies the bulk discount",
              "cart > rejects a negative quantity"]
          # ...and it is an OBSERVATION beside the verdict, never a second
          # verdict: the status word and the failing ENTRY list are what they
          # were before the names existed.
          and res_fl["status"] == "failed" and res_fl["failed"] == ["test"])

    lines = []
    code_fl = M.render(res_fl, out=lines.append)
    text_fl = "\n".join(lines)
    check("fl7 ...and `render` prints them UNDER THE STEP, which is the only "
          "place a per-step fact needs no attribution written beside it - and "
          "RAW, where the row's copy is redacted: a terminal belongs to the "
          "operator whose machine the paths name, and a path rewritten to the "
          "outside token is one they cannot open: %r" % (text_fl[:90],),
          code_fl == M.E_FAIL
          and "      totals > applies the bulk discount" in text_fl
          and "      basis: the 2 check(s) jest named as failing" in text_fl
          # ...above the verdict banners rather than among them:
          # `reference/orchestrator.md` keys its arms on those literal lines.
          and text_fl.index("basis: the 2 check(s)")
          < text_fl.index("GATE RED"))

    # --- and when that zero moves the verdict ------------------------------
    # THE ROW THAT SURVIVED. Of the three "false reds" the operator brought, two
    # were withdrawn on the raw evidence - real failures with counts in the
    # thousands. The third was a task gate whose typecheck exited non-zero and
    # whose jest step collected nothing, run in a tree a SIBLING EXECUTOR was
    # editing at the same time: `tsc` compiles the whole program, so a
    # half-written file belonging to another task fails it regardless of whose
    # file it is.
    #
    # AND ITS `treeMutated` WAS EMPTY, which is what made it unreadable. The
    # mutation bracket compares before to after, the sibling's file was ALREADY
    # half-written when the gate started, so nothing moved inside the window and
    # the row said KNOWN CLEAN. The evidence was in the BEFORE snapshot, which no
    # verdict looked at.
    attrib = _harness.fixture_root("run-test-gate-attribution-")
    _harness.git(None, "init", "-q", attrib, prefix=_PLAIN_GIT)
    os.makedirs(os.path.join(attrib, "src"))
    os.makedirs(os.path.join(attrib, "other"))
    with open(os.path.join(attrib, "base.txt"), "w") as fh:
        fh.write("base\n")
    for arg in (["add", "--", "base.txt"],
                ["-c", "user.email=t@example.invalid", "-c", "user.name=t",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "base"]):
        _harness.git(attrib, *arg, prefix=_PLAIN_GIT)
    _sibling_half = os.path.join(attrib, "other", "sibling.ts")

    def _reported_gate(_project, command, _timeout=None):
        # The two steps of the reported row. `tsc --noEmit` prints diagnostics
        # and no summary any reader here can count, so its `ran` is None; jest
        # with nothing to collect prints a positive zero at a non-zero exit.
        if "tsc" in command:
            return 2, ("other/sibling.ts(2,1): error TS1005: '}' expected.\n"
                       "Found 1 error.\n"), {}
        return 1, "Tests:       0 total\nNo tests found, exiting with code 1\n", {}

    _gate_cmds = [("typecheck", "tsc --noEmit"), ("test", "npx jest")]
    with open(_sibling_half, "w") as fh:
        fh.write("export const half = {\n")
    res_ua = M.run_gate(attrib, _gate_cmds, runner=_reported_gate,
                        owns=["src/mine.ts"])
    lines = []
    code_ua = M.render(res_ua, out=lines.append)
    text_ua = "\n".join(lines)
    check("ua1 THE FAULT: a gate that MEASURED NOTHING and came back red, in a "
          "tree that already carried changes outside the declared scope, is "
          "`could-not-run` and not `failed`. The word costs no retry and signs "
          "nothing off, which is the pair of things this run has earned: %r"
          % ((res_ua["status"], res_ua["failed"], res_ua["notAttributable"]),),
          res_ua["status"] == M.CANNOT_RUN
          # ...and the steps keep their own answers, which is what makes the
          # excuse checkable rather than a mute: the red step is still named.
          and res_ua["failed"] == ["typecheck"]
          and res_ua["notAttributable"] == ["?? other/sibling.ts"]
          and res_ua["ranTotal"] == 0)
    check("ua2 ...and the bracket that was SUPPOSED to see this saw nothing. "
          "`treeMutated` is the EMPTY LIST - the value that means known clean - "
          "because the sibling's file was already half-written when the run "
          "started, so it moved no line between the two snapshots. The fact is "
          "in the BEFORE snapshot and nowhere else, and that is the whole "
          "difference between this condition and `classify_mutations`: %r"
          % ((res_ua["treeMutated"], res_ua["notAttributable"]),),
          res_ua["treeMutated"] == [] and res_ua["treeMutatedForeign"] == []
          and res_ua["notAttributable"])
    check("ua3 ...and the terminal says the same word as the record. `GATE RED` "
          "is gone, the banner is the literal `reference/orchestrator.md` keys "
          "its infrastructure arm on - which is how this member costs no retry, "
          "the script touching `attempts` nowhere - and the line under it names "
          "the paths that were already dirty: %r" % (text_ua[:120],),
          code_ua == M.E_FAIL
          and "GATE COULD NOT RUN" in text_ua and "GATE RED" not in text_ua
          and "do not spend a retry" in text_ua
          and "other/sibling.ts" in text_ua
          and "typecheck" in text_ua.split("GATE COULD NOT RUN")[1]
          # ...and the zero does not get the sentence that calls it exit 0.
          and "NO CHECK RAN" not in text_ua
          and "basis:" in text_ua)

    os.remove(_sibling_half)
    res_clean = M.run_gate(attrib, _gate_cmds, runner=_reported_gate,
                           owns=["src/mine.ts"])
    lines = []
    code_clean = M.render(res_clean, out=lines.append)
    text_clean = "\n".join(lines)
    check("ua4 THE CASE THAT MUST NOT MOVE, and it is the whole reason the "
          "condition has two halves: the SAME gate, measuring the same nothing, "
          "on a tree nobody else was writing to, is still `failed` and still "
          "says GATE RED. A task whose own test file does not compile collects "
          "nothing too, and excusing that records no verdict, spends no retry "
          "and hides the defect: %r"
          % ((res_clean["status"], res_clean["notAttributable"],
              res_clean["attributionBasis"]),),
          res_clean["status"] == "failed" and res_clean["failed"] == ["typecheck"]
          and res_clean["notAttributable"] is None
          and res_clean["attributionBasis"] is None
          and "GATE RED" in text_clean and code_clean == M.E_FAIL)

    def _own_file_broken(_project, command, _timeout=None):
        # THE HONEST RED IN ITS PUREST SHAPE: the work's OWN half-written file,
        # named by its OWN typecheck, with the suite collecting nothing after
        # it. Every clause of the condition is satisfied except the ownership
        # split, so this is the case that goes red the moment that split stops
        # being asked.
        if "tsc" in command:
            return 2, "src/mine.ts(2,1): error TS1005: '}' expected.\n", {}
        return 1, "Tests:       0 total\nNo tests found\n", {}

    with open(os.path.join(attrib, "src", "mine.ts"), "w") as fh:
        fh.write("export const mine = {\n")
    res_owndirt = M.run_gate(attrib, _gate_cmds, runner=_own_file_broken,
                             owns=["src/mine.ts"])
    check("ua5 ...and dirt this work DECLARES excuses nothing either, which is "
          "the same rule read off the other half of the split. The tree is "
          "dirty, nothing was measured, and the only uncommitted file is the "
          "work's own - so there is nobody else to attribute the red to and the "
          "word stays `failed`: %r"
          % ((res_owndirt["status"], res_owndirt["notAttributable"],
              M.dirty_outside(M._tree_stamp.porcelain(attrib), ["src/mine.ts"])),),
          res_owndirt["status"] == "failed"
          and res_owndirt["notAttributable"] is None
          and M.dirty_outside(M._tree_stamp.porcelain(attrib), ["src/mine.ts"])[0] == [])
    os.remove(os.path.join(attrib, "src", "mine.ts"))

    with open(_sibling_half, "w") as fh:
        fh.write("export const half = {\n")
    res_noscope = M.run_gate(attrib, _gate_cmds, runner=_reported_gate, owns=[])
    _no_paths, _no_basis = M.dirty_outside(M._tree_stamp.porcelain(attrib), [])
    check("ua6 THE OVER-FIRE DIRECTION: with NO declared files every dirty path "
          "is trivially 'outside the declared scope', so a reader taking the "
          "empty scope for foreign dirt would excuse every failing run on every "
          "dirty tree - real failures turned into infrastructure, in a "
          "hash-chained row. Nothing is attributed where nothing can be: %r"
          % ((res_noscope["status"], _no_paths, _no_basis),),
          res_noscope["status"] == "failed"
          and res_noscope["notAttributable"] is None
          and _no_paths is None and "declares no files" in _no_basis)

    def _red_with_checks(_project, command, _timeout=None):
        # The two rows the operator WITHDREW: red for cause, having really
        # measured. The tree is as dirty as ua1's and this must stay `failed`.
        if "tsc" in command:
            return 2, "src/mine.ts(2,1): error TS1005: '}' expected.\n", {}
        return 1, "Tests:       3 failed, 1200 passed, 1203 total\n", {}

    res_measured = M.run_gate(attrib, _gate_cmds, runner=_red_with_checks,
                              owns=["src/mine.ts"])
    check("ua7 ...and a red that MEASURED is untouched by a dirty tree. The two "
          "rows withdrawn from the report came back red having run checks in "
          "the thousands, and the column that separated them from ua1 was the "
          "count - so a condition reading the tree alone would have excused "
          "them all: %r"
          % ((res_measured["status"], res_measured["ranTotal"],
              res_measured["notAttributable"]),),
          res_measured["status"] == "failed"
          and res_measured["ranTotal"] == 1203
          and res_measured["notAttributable"] is None)

    def _red_uncountable(_project, _command, _timeout=None):
        # eslint's shape: a real red from a runner no reader here can count. It
        # NAMES the dirty foreign file, so the only thing keeping this red is
        # the count - which is the arm this case is about.
        return 1, "other/sibling.ts\n  2:1  error  Parsing error\n", {}

    res_unknown = M.run_gate(attrib, [("lint", "eslint .")],
                             runner=_red_uncountable, owns=["src/mine.ts"])
    check("ua8 ...and NOT-KNOWABLE is not nothing, on this condition as on "
          "every other one in the file. `ranTotal is None` means no runner in "
          "this gate published a count, which is not evidence that nothing ran "
          "- and reading it as one would excuse every red from every runner "
          "outside the summary table whenever anything else was dirty: %r"
          % ((res_unknown["ranTotal"], res_unknown["steps"][0].get("measured"),
              res_unknown["status"]),),
          res_unknown["ranTotal"] is None
          and res_unknown["steps"][0].get("measured") == M.MEASURED_UNKNOWN
          and res_unknown["status"] == "failed"
          and res_unknown["notAttributable"] is None)

    def _skips_everything(_project, _command, _timeout=None):
        return 0, ("check yaml.....................Skipped\n"
                   "black.........................Skipped\n"), {}

    res_zero_green = M.run_gate(attrib, [("lint", "pre-commit run --all-files")],
                                runner=_skips_everything, owns=["src/mine.ts"])
    lines = []
    M.render(res_zero_green, out=lines.append)
    check("ua9 ...and `failed` is the ONLY word this displaces. A gate that "
          "came back green having measured nothing is `no-checks` - it blames "
          "nobody and names its own repair, the gate skipped everything - and a "
          "tree somebody else made dirty explains none of that. The excuse is "
          "asked only where there is a red to attribute: %r"
          % ((res_zero_green["status"], res_zero_green["ranTotal"],
              res_zero_green["notAttributable"]),),
          res_zero_green["status"] == "no-checks"
          and res_zero_green["notAttributable"] is None
          and "NO CHECK RAN" in "\n".join(lines))

    _ua_row = _ev_io.row_for(attrib, res_ua, "task",
                             {"phaseId": "P1", "taskId": "P1.1"},
                             {"runId": "run-attrib", "ts": "2026-09-13T00:00:00Z"})
    _clean_row = _ev_io.row_for(attrib, res_clean, "task",
                                {"phaseId": "P1", "taskId": "P1.1"},
                                {"runId": "run-clean",
                                 "ts": "2026-09-13T00:00:00Z"})
    check("ua10 ...and the BASIS crosses into the committed row, because this "
          "is the one member of the class the row cannot be read back for: "
          "`steps[].outcome` carries the members a step observes and "
          "`testedState.dirtyBasis` counts the dirty paths without saying whose "
          "they were, so a `could-not-run` recorded here would have arrived "
          "with nothing under it. Written only where there is something to "
          "write, like `cancelledBy`: %r"
          % ((_ua_row.get("attributionBasis"),
              "attributionBasis" in _clean_row),),
          "other/sibling.ts" in (_ua_row.get("attributionBasis") or "")
          and _ua_row.get("status") == M.CANNOT_RUN
          # ...and the raw path list does NOT, which is the division `treeBasis`
          # already makes: the bounded sentence is what a reader needs and an
          # unbounded list is what a committed row may not grow.
          and "notAttributable" not in _ua_row
          and "attributionBasis" not in _clean_row
          and _clean_row.get("status") == "failed")

    # THE SHAPE THAT REACHES THE NEW ARMS, and the mutation battery is what
    # found it missing. In every case above, the step that collected nothing
    # also exited non-zero, so `never_started` had already put `could-not-run`
    # on it - and the status arm, the banner and the `NO CHECK RAN` suppression
    # were all satisfied by that EXISTING member before this one was consulted.
    # Deleting each of the three new branches left the suite green. Here the
    # zero comes back at exit 0, so no step carries an outcome at all and the
    # run-level condition is the only thing that can move anything.
    def _red_then_silent_zero(_project, command, _timeout=None):
        if "tsc" in command:
            return 2, "other/sibling.ts(2,1): error TS1005: '}' expected.\n", {}
        return 0, "Tests:       0 total\n", {}

    res_runlevel = M.run_gate(attrib, _gate_cmds, runner=_red_then_silent_zero,
                              owns=["src/mine.ts"])
    lines = []
    code_rl = M.render(res_runlevel, out=lines.append)
    text_rl = "\n".join(lines)
    check("ua11 a run whose steps each carry NO outcome of their own still "
          "moves: the zero came back at exit 0, so nothing inferred "
          "`could-not-run` for a step, and the red belongs to a step that "
          "published no count. The word, the banner and the retry sentence "
          "come from the run-level condition or from nowhere: %r"
          % ((res_runlevel["status"],
              [st.get("outcome") for st in res_runlevel["steps"]],
              res_runlevel["failed"], code_rl),),
          res_runlevel["status"] == M.CANNOT_RUN
          and [st.get("outcome") for st in res_runlevel["steps"]] == [None, None]
          and res_runlevel["failed"] == ["typecheck"] and code_rl == M.E_FAIL
          and "GATE COULD NOT RUN" in text_rl and "GATE RED" not in text_rl
          and "do not spend a retry" in text_rl
          # ...and the zero is not handed the sentence that calls it exit 0.
          # One step here really did exit 0 and the other exited 2, so `NO CHECK
          # RAN: ... That is exit 0` would be false of the run it described.
          and "NO CHECK RAN" not in text_rl)

    os.remove(_sibling_half)
    res_rl_clean = M.run_gate(attrib, _gate_cmds, runner=_red_then_silent_zero,
                              owns=["src/mine.ts"])
    lines = []
    code_rlc = M.render(res_rl_clean, out=lines.append)
    check("ua12 ...and the same run on a tree nobody else was writing to is "
          "`failed` and says GATE RED, which is the half a repair that always "
          "fires would take away. Both of these reach the new arms; only one of "
          "them may come out of them: %r"
          % ((res_rl_clean["status"], res_rl_clean["notAttributable"],
              code_rlc),),
          res_rl_clean["status"] == "failed"
          and res_rl_clean["notAttributable"] is None
          and code_rlc == M.E_FAIL and "GATE RED" in "\n".join(lines)
          and "GATE COULD NOT RUN" not in "\n".join(lines))

    # THE THIRD CONJUNCT, AND IT WAS MEASURED RATHER THAN REASONED. Driven end
    # to end on a scratch project, the SECOND run of this gate was excused by
    # the FIRST run's own bookkeeping: the manifest pointer, the evidence ledger
    # and the journal are dirty, undeclared by any task, and incapable of
    # failing a typecheck. `reference/execute-task.md` step 2 makes that the
    # normal state rather than an accident - it edits the phase's manifest file
    # before the executor is spawned - so a rule reading tree state alone
    # excuses every red that measured nothing and ua4 becomes unreachable in the
    # real workflow. The dirty path has to be one the RUN ITSELF BLAMED.
    with open(os.path.join(attrib, "other", "bookkeeping.json"), "w") as fh:
        fh.write("{\"attempts\": 2}\n")
    res_ambient = M.run_gate(attrib, _gate_cmds, runner=_red_then_silent_zero,
                             owns=["src/mine.ts"])
    _amb_paths, _amb_basis = M.dirty_outside(M._tree_stamp.porcelain(attrib),
                                             ["src/mine.ts"])
    check("ua13 ...and dirt the run NEVER NAMED excuses nothing, which is what "
          "keeps ua4 reachable outside a fixture. The tree carries an "
          "undeclared file - the shape the orchestrator's own `attempts` edit "
          "has at every gate run - and no step's output mentions it, so there "
          "is no evidence tying the red to it and the red stands: %r"
          % ((res_ambient["status"], _amb_paths,
              res_ambient["notAttributable"]),),
          res_ambient["status"] == "failed"
          and res_ambient["notAttributable"] is None
          # ...and the path really WAS foreign dirt, so the case is about the
          # naming arm and not about a tree that happened to be clean.
          and _amb_paths == ["?? other/bookkeeping.json"])
    with open(_sibling_half, "w") as fh:
        fh.write("export const half = {\n")
    res_blamed = M.run_gate(attrib, _gate_cmds, runner=_red_then_silent_zero,
                            owns=["src/mine.ts"])
    check("ua14 ...and the PAIRED POSITIVE separates the two in one tree: with "
          "both files dirty and undeclared, only the one the typecheck printed "
          "is carried. A repair that handed over the whole foreign set would "
          "pass ua1 exactly as this does and would name a file nothing blamed: "
          "%r" % ((res_blamed["status"], res_blamed["notAttributable"]),),
          res_blamed["status"] == M.CANNOT_RUN
          and res_blamed["notAttributable"] == ["?? other/sibling.ts"]
          # ...and the basis keeps the two apart rather than merging them: the
          # whole foreign set is what was dirty, and the tail is the part the
          # run blamed. A reader gets both and can tell which is which.
          and "bookkeeping" in (res_blamed["attributionBasis"] or "")
          and "bookkeeping" not in
          (res_blamed["attributionBasis"] or "").split("the run named")[-1]
          and "sibling.ts" in
          (res_blamed["attributionBasis"] or "").split("the run named")[-1])
    os.remove(os.path.join(attrib, "other", "bookkeeping.json"))
    os.remove(_sibling_half)

    # --- a failing gate, and both facts at once ---------------------------
    def _fail_and_rewrite(project, _command, _timeout=None):
        with open(os.path.join(project, "also.py"), "w") as fh:
            fh.write("x = 1\n")
        return 1, "Failed\n", {}

    res = M.run_gate(tmp, [("lint", "pre-commit run --all-files")],
                     runner=_fail_and_rewrite)
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("rg13 a gate that failed AND rewrote the tree says both - a reader "
          "who only fixed the failure would meet the rewrite next: %r"
          % (text[:100],),
          code == M.E_FAIL and "GATE RED" in text
          and "GATE MUTATED THE TREE" in text)
    os.remove(os.path.join(tmp, "also.py"))

    # --- git that cannot answer is UNKNOWN, not clean ---------------------
    notrepo = _harness.fixture_root("run-test-gate-norepo-")
    if True:
        res = M.run_gate(notrepo, [("lint", "true")], runner=_quiet)
        check("rg14 where git cannot describe the tree, mutation is UNKNOWN - "
              "and unknown is None, NOT an empty list. The empty list was the "
              "conflation: it reads as 'nothing changed' to every truthy test, "
              "so the third state survived only in the prose beside it: %r"
              % ((res["treeMutated"], res["treeBasis"]),),
              res["treeMutated"] is None
              and res["treeBasis"].startswith("git could not"))
        lines = []
        M.render(res, out=lines.append)
        check("rg15 ...and the basis is printed, so a green verdict over an "
              "unaskable tree carries its own limit",
              "git could not describe the tree" in "\n".join(lines))

    # --- did the run touch anything the work declares? ----------------------
    # The third way a gate says nothing, after doing too much and doing nothing.
    # Measured live: a UI vitest suite, two files, nine tests, all green, against
    # a diff that was a one-value edit to a JSON manifest. Exit 0, a real
    # NON-ZERO count, and no relationship between what ran and what changed --
    # which is why `ranTotal` could not catch it and needed a fact of its own.
    #
    # REPORTED, NEVER REFUSED, and that was the operator's decision taken with
    # both options named. The overlap comes from paths a runner HAPPENS to print,
    # so it is a heuristic; a heuristic that refuses manufactures false refusals,
    # and the exit code deliberately does not read it.
    def _vitest_green(_project, _command, _timeout=None):
        return 0, ("\u2713 tools/ui-tests/panel.test.js (5 tests)\n"
                   "\u2713 tools/ui-tests/report.test.js (4 tests)\n"
                   "Test Files  2 passed (2)\n"), {}

    res = M.run_gate(tmp, [("test", "npx vitest run")], runner=_vitest_green,
                     owns=["docs/audit/audit-plan.json"])
    check("cv1 THE FAULT: a gate that RAN, passed, and named nothing the work "
          "owns is reported as exactly that - the count is non-zero, so the "
          "zero-check rule cannot see it: %r"
          % ((res["overlap"], res["coverageBasis"]),),
          res["failed"] == [] and res["overlap"] == []
          and "the runner named" in res["coverageBasis"])
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("cv2 ...printed with its basis, and NOT refused - exit stays 0, "
          "because refusing on a heuristic would make this script decide what a "
          "gate may be, which its own header declines: %r" % (text[-160:],),
          code == M.E_OK and "NO OVERLAP WITH THIS WORK" in text
          and "the runner named" in text)
    # THE PAIRED POSITIVE, and it is the half that matters: a renderer that
    # printed the warning unconditionally would pass cv1 and cv2 exactly as the
    # repair does.
    res = M.run_gate(tmp, [("test", "npx vitest run")], runner=_vitest_green,
                     owns=["tools/ui-tests/panel.test.js", "docs/plan.json"])
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("cv3 a run that DOES name a declared file says so instead, and names "
          "which - the warning is conditional, which a warning printed on every "
          "run would not be: %r" % ((res["overlap"], text[-120:]),),
          code == M.E_OK
          and res["overlap"] == ["tools/ui-tests/panel.test.js"]
          and "NO OVERLAP" not in text and "coverage: 1 declared file" in text)

    def _no_paths(_project, _command, _timeout=None):
        return 0, "OK\n9 tests passed\n", {}

    res = M.run_gate(tmp, [("test", "make check")], runner=_no_paths,
                     owns=["docs/audit/audit-plan.json"])
    lines = []
    M.render(res, out=lines.append)
    check("cv4 a runner that prints NO paths yields not-knowable, never 'no "
          "overlap' - `porcelain`'s rule one question over, and the difference "
          "between a measurement and a claim: %r" % (res["coverageBasis"],),
          res["overlap"] is None
          and "not knowable from its output" in "\n".join(lines)
          and "NO OVERLAP" not in "\n".join(lines))
    res = M.run_gate(tmp, [("test", "npx vitest run")], runner=_vitest_green,
                     owns=[])
    check("cv5 ...and work declaring no files is the same answer for the other "
          "reason, said as itself: there is nothing to relate a run TO, which is "
          "not the same as a run that covered nothing: %r"
          % (res["coverageBasis"],),
          res["overlap"] is None and "declares no files" in res["coverageBasis"])
    # Two field reports disagreed about `NO OVERLAP` and both were right
    # about their own run: one saw it on 9 of 12 tasks because jest prints SUITE
    # paths while `task.files` lists the sources under them; the other called this
    # line the best thing in the plugin because eslint and tsc named real files and
    # none was the Markdown that task owned. The repair is the MATCH, and these two
    # cases are the pair - quieten the first without preserving the second and the
    # feature is gone.
    _hit, _b = M.coverage(["src/parser.ts", "src/other.ts"],
                          set(["tests/parser.spec.ts", "tests/misc.test.ts"]))
    check("cv5b a runner that printed only SUITE paths still names the work: "
          "`tests/parser.spec.ts` is about `src/parser.ts`, matched on the stem "
          "the test is named after and across directories, because src/ tested "
          "from tests/ is the ordinary layout: %r / %r" % (_hit, _b),
          _hit == ["src/parser.ts"] and "test paths" in _b)
    _miss, _b2 = M.coverage(["docs/handbook.md", "docs/guide.md"],
                            set(["src/a.ts", "src/b.ts"]))
    check("cv5c ...and NO OVERLAP still fires where it was earned: eslint and "
          "tsc named real source files and none of them is the Markdown this "
          "task owns. This is the case the second report says stopped it reading "
          "green as verified: %r" % (_miss,),
          _miss == [])
    _cross, _b3 = M.coverage(["src/parser.ts"], set(["tests/lexer.spec.ts"]))
    check("cv5d ...and a test named after a DIFFERENT file is not a match. The "
          "match only widens onto test-shaped paths and only onto the exact stem "
          "they carry - a false overlap tells the reader their work was "
          "exercised when it was not, which is the comfort NO OVERLAP exists to "
          "refuse. THE MATCH IS ASSERTED SEPARATELY from the verdict, because "
          "this shape must read as NOT KNOWABLE: the suite really is about "
          "`lexer` and not about `parser`, so nothing matched - and a `None` "
          "here that came from a match quietly widening would look identical to "
          "one that came from the population test: %r / %r"
          % (_cross, M._subject_of("tests/lexer.spec.ts")),
          _cross is None
          and M._subject_of("tests/lexer.spec.ts") == "lexer"
          and M.coverage(["src/lexer.ts"],
                         set(["tests/lexer.spec.ts"]))[0] == ["src/lexer.ts"])

    # --- an empty overlap is only evidence from comparable paths -------------
    # `NO OVERLAP WITH THIS WORK` fired on roughly 20 of 30 runs in one jest
    # repository, INCLUDING runs whose coverage was obvious, because jest prints
    # the SUITE it ran while `task.files` lists the sources under it. The stem
    # bridge above is the only relation there is, so a suite named for a
    # FEATURE rather than for a file leaves a real empty set over a real path
    # set - literally true, and useless. At two firings in three a reader learns
    # to skim the block a real finding appears in.
    #
    # THE REPAIR IS ON WHAT COUNTS AS EVIDENCE AND NOT ON THE MATCH, which is
    # why cv14 and cv15 are a PAIR: widening the stem match would satisfy cv14
    # and destroy the two firings cv15 and cv5c/cv11 pin.
    _f307 = ["src/services/order.ts", "src/cart.ts"]
    _f307_named = set(["src/services/__tests__/checkout-flow.test.ts",
                       "src/misc.test.ts"])
    _nk, _nkb = M.coverage(_f307, _f307_named)
    check("cv14 THE FAULT: a jest gate printed two suites named after FEATURES, "
          "the task declares the sources under them, and the answer is NOT "
          "KNOWABLE rather than `no overlap`. A runner that prints what it RAN "
          "has not said which sources it exercised, so the empty set measured "
          "the naming convention: %r" % (_nkb[-190:],),
          _nk is None and "NOT KNOWABLE from its output" in _nkb
          and "not evidence that it did not" in _nkb
          and M.evidence_paths(_f307, _f307_named) == [])
    _j_hit, _ = M.coverage(["docs/audit/audit-plan.json"],
                           set(["tools/ui-tests/panel.test.js",
                                "tools/ui-tests/report.test.js"]))
    _e_hit, _ = M.coverage(["src/mine.ts"], set(["src/a.ts", "src/b.ts"]))
    check("cv15 SECOND DIRECTION, AND IT IS TWO RUNS BECAUSE THE REPAIR HAS TWO "
          "HALVES. The run that motivated this feature - a vitest UI suite, "
          "two `.test.js` files, nine tests green, against a one-value edit "
          "to a `.json` "
          "manifest - printed nothing spelled like that manifest, so those "
          "suites demonstrably are not about it and NO OVERLAP is the finding. "
          "And eslint naming real `.ts` sources against a `.ts`-owning task it "
          "never linted is the half a rule reading EXTENSIONS ALONE would have "
          "silenced - the suite/processed split is what keeps it: %r / %r"
          % (_j_hit, _e_hit),
          _j_hit == [] and _e_hit == [])
    _vend = set(["src/flow.test.ts", "src/checkout.test.ts",
                 "node_modules/jest-runner/build/index.js"])
    _v_hit, _v_b = M.coverage(["src/order.ts"], _vend)
    _cfg = set(["jest.config.js", "package.json"])
    check("cv16 ...and a VENDORED path is not evidence either, which is what "
          "keeps cv14 true on a FAILING jest run: the stack frames under "
          "`node_modules` are the bulk of what `_PATHISH` harvests there, and a "
          "dependency is not a file any task declares. A CONFIG file is the "
          "paired half and stays NO OVERLAP - `jest.config.js` is a repo file "
          "the runner really did read, and cv11's whole set is built from those: "
          "%r / %r" % (_v_hit, M.coverage(["src/mine.ts"], _cfg)[0]),
          _v_hit is None and M.evidence_paths(["src/order.ts"], _vend) == []
          and M.coverage(["src/mine.ts"], _cfg)[0] == []
          and M.evidence_paths(["src/mine.ts"], _cfg) == ["jest.config.js",
                                                          "package.json"])
    check("cv17 `_is_suite_path` reads the DIRECTORY too - `__tests__/order.ts` "
          "is jest's own layout and carries no `.test` mark at all - while "
          "`_subject_of` still does NOT, because that one re-spells a path onto "
          "another file's stem and a directory is far too weak to justify it. "
          "One signal for classifying, a stricter one for matching: %r"
          % ([M._is_suite_path(p) for p in
              ("src/__tests__/order.ts", "src/order.ts", "test/order.ts")],),
          M._is_suite_path("src/__tests__/order.ts") is True
          and M._is_suite_path("src/order.ts") is False
          and M._subject_of("src/__tests__/order.ts") is None)
    check("cv18 `_extension` reads the BASENAME, so a dotted DIRECTORY lends no "
          "suffix to a file that has none and a leading dot is a NAME rather "
          "than a suffix - `.gitignore` has no extension, and getting that "
          "wrong would put every dotfile in its own population: %r"
          % ([M._extension(p) for p in
              ("src/a.TS", "my.dir/Makefile", ".gitignore", "a")],),
          [M._extension(p) for p in
           ("src/a.TS", "my.dir/Makefile", ".gitignore", "a")]
          == ["ts", "", "", ""])
    check("cv5e `_subject_of` answers only for test-shaped paths, so an "
          "ordinary source file is never re-spelled into somebody else's stem",
          M._subject_of("src/foo.ts") is None
          and M._subject_of("src/foo.test.ts") == "foo"
          and M._subject_of("tests/foo_spec.rb") == "foo"
          and M._subject_of("src/.spec.ts") is None,
          repr([M._subject_of(p) for p in
                ("src/foo.ts", "src/foo.test.ts", "tests/foo_spec.rb",
                 "src/.spec.ts")]))
    check("mp1 `_subject_of`, `_is_suite_path`, `_TEST_MARKS`, `_TEST_DIRS` "
          "and `_segments` are ALIASES of `_manifest_phases`'s public "
          "functions, not a second body: `is` rather than a behavioural "
          "match, because a re-pasted copy would pass every case above and "
          "still be the second definition an entry point cannot share with "
          "audit-task.py",
          getattr(M, "_subject_of", None)
          is getattr(_phases, "subject_of", object())
          and getattr(M, "_is_suite_path", None)
          is getattr(_phases, "is_suite_path", object())
          and getattr(M, "_TEST_MARKS", None)
          is getattr(_phases, "TEST_MARKS", object())
          and getattr(M, "_TEST_DIRS", None)
          is getattr(_phases, "TEST_DIRS", object())
          and getattr(M, "_segments", None)
          is getattr(_phases, "path_segments", object()))
    check("cv6 `files_named` reads a path out of runner prose and leaves the "
          "words alone - a grammar that swallowed `Passed` or `2` would make "
          "every run overlap everything: %r"
          % (sorted(M.files_named("Passed\n  src/a.ts:12 ok\n2 files\n") or []),),
          M.files_named("Passed 9 tests ok") is None
          and "src/a.ts" in (M.files_named("  src/a.ts:12 ok") or set()))
    # THE SEPARATOR SURVIVES, and what it costs to lose it is not a lost match.
    # These paths travel into the coverage basis and from there into a COMMITTED
    # row, where every reader downstream decides by asking whether the path is
    # absolute - so a leading `/` this function removed was a home directory
    # that nothing below could see, in the one file whose subject that is. The
    # dotfile is here for the same cut: `.claude/x.json` came back as
    # `claude/x.json`, a path no repository has.
    _cv6_abs = "/Users/someone/proj/node_modules/x.js"
    check("cv6a an absolute path keeps its separator and a dotfile keeps its "
          "dot - only a leading `./` comes off, because the strip that took "
          "more handed the next reader a machine path wearing a "
          "repo-relative spelling: %r"
          % (sorted(M.files_named("%s\n.claude/x.json\n./src/a.ts\n"
                                  % _cv6_abs) or []),),
          M.files_named("%s\n.claude/x.json\n./src/a.ts\n" % _cv6_abs)
          == set([_cv6_abs, ".claude/x.json", "src/a.ts"]))
    # ...and the match the strip was there for is unaffected, which is the case
    # that fails if the repair is taken as licence to stop normalising at all.
    check("cv6b a runner's absolute spelling of a declared file still counts as "
          "coverage - the comparison relates a path to a suffix of itself, so "
          "keeping the separator costs no overlap",
          M.coverage(["src/a.ts"],
                     M.files_named("PASS /Users/someone/proj/src/a.ts\n"))[0]
          == ["src/a.ts"])

    # --- NO OVERLAP has to be diagnosable when it fires ---------------------
    # Reported firing on every gate run of one session, including tasks whose own
    # suite went green -- and at that rate the line becomes noise people skip,
    # which is the opposite of what it is for. THE REPORTED MECHANISM WAS WRONG:
    # `named` is not empty (`files_named` already answers None for that, and
    # `coverage` already renders it as not-knowable -- cv4 above). `named` is
    # NON-EMPTY and simply unrelated, because `_PATHISH` harvests stack frames,
    # config files, the echoed command line and dotted identifiers. So the
    # verdict is literally true over a real path set, and two counts cannot show
    # a reader why.
    _noise = (["jest.config.js", "package.json"]
              + ["node_modules/pkg%02d/dist/index.js" % n for n in range(40)])
    _miss270, _b270 = M.coverage(["src/mine.ts"], set(_noise))
    check("cv11 THE FAULT: the basis NAMES what the runner printed, so a reader "
          "sees in one second that these are config files and stack frames "
          "rather than suites. Two counts -- 42 named, 1 declared -- are both "
          "true and neither is a diagnosis, and `named` escaped `run_gate` "
          "nowhere at all before this: %r" % (_b270,),
          _miss270 == [] and "node_modules/pkg00/dist/index.js" in _b270
          and "jest.config.js" in _b270)
    _shown270 = len([p for p in _noise if p in _b270])
    check("cv12 ...and the sample is BOUNDED and says exactly how many it did "
          "NOT show, never silently short -- `_output.some_of`'s whole "
          "contract, and the reason a count printed in front of a list and the "
          "list itself cannot disagree about how much of the set is on screen. "
          "This string is copied verbatim into a COMMITTED row, so the budget "
          "is a limit on the record and not only on a terminal: shown=%d of %d"
          % (_shown270, len(_noise)),
          0 < _shown270 < len(_noise)
          and "and %d more" % (len(_noise) - _shown270) in _b270)
    _hit270, _bhit = M.coverage(["src/mine.ts"], set(["src/mine.ts", "x/y.ts"]))
    check("cv13 ...and the sample rides on the SAME basis the overlapping case "
          "prints, so the ledger, the report and the panel all get it without a "
          "field of their own. A sample attached only to the empty verdict "
          "would be missing from every row that is worth comparing it with: %r"
          % (_bhit,),
          _hit270 == ["src/mine.ts"] and "among them:" in _bhit
          and "src/mine.ts" in _bhit)

    # --- the complement: what a green gate did NOT touch ---------------------
    # An operator running this on a live engagement singled out the coverage
    # line unprompted: it is the only place connecting a green gate to the
    # files a phase claimed, and the complement - what was declared but never
    # named - is the interesting half of that. `hits` and `owned` are both
    # live inside `coverage()` where the overlap is built, so that is where
    # the subtraction has to happen; a print site downstream only ever sees
    # whichever one it was handed.
    _some, _sb = M.coverage(["src/a.ts", "src/b.ts", "src/c.ts"],
                            set(["src/a.ts"]))
    check("cv19 THE FAULT, FIXED: a partial hit used to report only the file "
          "it named, saying nothing about the two it declared and never "
          "touched - the complement was computed nowhere. It now rides the "
          "same basis the hit count comes from: %r" % (_sb,),
          _some == ["src/a.ts"]
          and "declared but not named by the run" in _sb
          and "src/b.ts" in _sb and "src/c.ts" in _sb)
    _all, _ab = M.coverage(["src/a.ts", "src/b.ts"],
                           set(["src/a.ts", "src/b.ts"]))
    check("cv20 AN EMPTY COMPLEMENT IS ITS OWN SENTENCE, not a basis that "
          "just stops after the count: 'every declared file was touched' is "
          "a claim the run earned, and a reader must be told that rather "
          "than inferring it from a missing clause: %r" % (_ab,),
          _all == ["src/a.ts", "src/b.ts"]
          and "every declared file was named by the run" in _ab
          and "declared but not named by the run" not in _ab)
    _none, _nb = M.coverage([], set(["src/a.ts"]))
    check("cv21 ...and it must not be the SAME sentence as 'nothing was "
          "declared' - the two are different facts and a reader comparing "
          "two rows cannot be made to tell them apart from a blank: %r / %r"
          % (_ab, _nb),
          "declares no files" in _nb
          and "every declared file was named" not in _nb
          and _ab != _nb)
    _wide = ["src/keep%02d.ts" % n for n in range(40)]
    _whit, _wb = M.coverage(_wide, set(["src/keep00.ts"]))
    _wshown = len([p for p in _wide[1:] if p in _wb])
    check("cv22 the untouched list is truncated the way its neighbour two "
          "statements above already is - `_output.some_of`, not a second "
          "mechanism invented for this line - so a row this wide still says "
          "how many it left out rather than growing the ledger unbounded: "
          "shown=%d of %d" % (_wshown, len(_wide) - 1),
          _whit == ["src/keep00.ts"]
          and 0 < _wshown < len(_wide) - 1
          and "and %d more" % (len(_wide) - 1 - _wshown) in _wb)
    res = M.run_gate(tmp, [("test", "npx vitest run")], runner=_vitest_green,
                     owns=["tools/ui-tests/panel.test.js", "docs/plan.json"])
    lines = []
    M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("cv23 END TO END: the printed line and the recorded basis agree - "
          "the run named one of two declared files, and the line a reader "
          "actually sees says which one it missed, not only which one it "
          "hit: %r" % (text[-160:],),
          "coverage: 1 declared file" in text
          and "declared but not named by the run: docs/plan.json" in text)

    # P59.6: a `:line-range` suffix must not defeat the match. The schema
    # allows one on a `files` entry and nothing a runner prints ever carries
    # it, so comparing the raw entry against `named` used to drop a suffixed
    # declaration out of `hits` and into the complement - "declared but not
    # named by the run" about a file the run named exactly.
    _sfx_hit, _sfx_b = M.coverage(["src/a.ts:12-34", "src/missing.ts"],
                                  set(["src/a.ts"]))
    check("cv24 a suffixed entry naming a path the runner DID print is a HIT, "
          "asked of the file it names rather than of its own spelling: %r"
          % (_sfx_hit,),
          _sfx_hit == ["src/a.ts:12-34"])
    check("cv25 SECOND-DIRECTION CASE: the UNSUFFIXED entry in the SAME call "
          "that really was not named still lands in the complement - the "
          "repair reads the suffix away, it does not widen what counts as "
          "named: %r" % (_sfx_b,),
          "declared but not named by the run: src/missing.ts" in _sfx_b)

    # --- what the manifest says the work owns -----------------------------
    check("cv7 the phase's declaration is the UNION of its tasks' files, "
          "de-duplicated - the phase gate is this script's actual call site, so "
          "asking only about a named task would be a flag with no caller: %r"
          % (M.owned_files(man, "P1"),),
          M.owned_files(man, "P1") == ([], None))
    _cvman = {"meta": {"version": 2},
              "phases": [{"id": "PA", "title": "a", "status": "in_progress",
                          "testGate": [], "tasks": [
                              {"id": "PA.1", "files": ["x.ts", "shared.ts"]},
                              {"id": "PA.2", "files": ["y.ts", "shared.ts"]}]}]}
    check("cv8 ...in manifest order and without a repeat, which is what makes "
          "the printed count a basis rather than a number: %r"
          % (M.owned_files(_cvman, "PA"),),
          M.owned_files(_cvman, "PA") == (["x.ts", "shared.ts", "y.ts"], None))
    check("cv9 ...and --task narrows it to that task alone",
          M.owned_files(_cvman, "PA", "PA.2") == (["y.ts", "shared.ts"], None))
    _cvnone, _cverr = M.owned_files(_cvman, "PA", "PA.9")
    check("cv10 ...while an unknown task is an ERROR rather than an empty "
          "declaration - 'this task owns nothing' and 'there is no such task' "
          "are two different answers, exactly as rg3 draws it for a phase: %r"
          % (_cverr,),
          _cvnone is None and "no task" in (_cverr or ""))

    # --- the empty gate is a designed state, not a pass -------------------
    mpath = os.path.join(tmp, "audit-plan.json")
    with open(mpath, "w") as fh:
        json.dump(man, fh)
    lines = []
    code = M.main([mpath, "P2", "--project-dir", tmp], out=lines.append)
    check("rg16 an EMPTY gate exits 0 and is reported AS the empty gate - "
          "`_phase_gate` documents it as a designed state, and printing "
          "'green' would claim a measurement nobody made: %r"
          % ("\n".join(lines)[:100],),
          code == M.E_OK and "EMPTY gate" in "\n".join(lines)
          and "GATE GREEN" not in "\n".join(lines))
    lines = []
    code = M.main([mpath, "P9", "--project-dir", tmp], out=lines.append)
    check("rg17 ...and a phase that does not exist is exit 2, the code for "
          "'could not be asked' rather than 'failed'",
          code == M.E_ASK and "no phase" in "\n".join(lines))

    # --- lifecycle: what did not finish, and what it cost ------------------
    # A timeout and a failure to START were ONE answer before this: `_shell`
    # swallowed both into `except Exception` and reported exit 127 for each, so
    # "the suite hung" and "the binary is missing" were the same row. They are
    # different repairs, so they are different words - and `lc2` is the pair that
    # says so, because either alone passes with the two collapsed.
    def _timed_out(_project, _command, timeout=None):
        return -9, "partial output\n", {"outcome": M.TIMED_OUT,
                                        "timeoutSeconds": timeout}

    def _cannot_run(_project, _command, _timeout=None):
        return 127, "could not run: no such file\n", {"outcome": M.CANNOT_RUN}

    res_t = M.run_gate(tmp, [("test", "pytest -q")], runner=_timed_out,
                       timeout=7)
    check("lc1 a step that did not finish is `timed-out`, not `failed` - a "
          "verdict was never reached, and spelling that as red would claim a "
          "measurement nobody completed: %r"
          % ((res_t.get("status"), res_t["steps"][0].get("outcome")),),
          res_t.get("status") == "timed-out"
          and res_t["steps"][0].get("outcome") == M.TIMED_OUT)

    res_c = M.run_gate(tmp, [("test", "pytest -q")], runner=_cannot_run)
    check("lc2 ...and a step that never STARTED is a third word again. The two "
          "are asserted as DIFFERENT rather than each against a literal, which "
          "is the half that fails while both are exit 127: %r vs %r"
          % (res_t.get("status"), res_c.get("status")),
          res_c.get("status") == "could-not-run"
          and res_c.get("status") != res_t.get("status"))

    check("lc3 the timeout that applied is recorded on the step, so `timed-out` "
          "carries the basis that makes it actionable rather than leaving a "
          "reader to guess which bound was hit: %r"
          % (res_t["steps"][0].get("timeoutSeconds"),),
          res_t["steps"][0].get("timeoutSeconds") == 7)

    def _fail_then_timeout(project, command, timeout=None):
        if "first" in command:
            return 1, "boom\n", {}
        return -9, "", {"outcome": M.TIMED_OUT, "timeoutSeconds": timeout}

    res_ft = M.run_gate(tmp, [("a", "first"), ("b", "second")],
                        runner=_fail_then_timeout)
    check("lc4 a run that FAILED and also timed out reads `failed` - a certain "
          "red must not be downgraded to an uncertain one - and the timeout "
          "survives on its own step, so neither fact is lost: %r"
          % ((res_ft.get("status"), [st.get("outcome") for st in res_ft["steps"]]),),
          res_ft.get("status") == "failed" and res_ft["failed"] == ["a"]
          and res_ft["steps"][1].get("outcome") == M.TIMED_OUT)

    check("lc5 ON A TIMEOUT THE TREE COMPARISON IS NOT MADE: `treeMutated` is "
          "None and the basis names the race, because a survivor of a torn-down "
          "group keeps writing. `porcelain` already refuses to call an "
          "unanswerable tree clean; this is the same refusal one cause over: %r"
          % ((res_t.get("treeMutated"), res_t.get("treeBasis")),),
          res_t.get("treeMutated") is None
          and "interrupted" in (res_t.get("treeBasis") or ""))

    res_ok = M.run_gate(tmp, [("lint", "true")], runner=_quiet)
    check("lc6 ...and the pair that keeps that honest: a run that COMPLETED "
          "reports `treeMutated == []`, a list. Empty and None are the two "
          "readings a truthy test would merge, which is the whole reason the "
          "field is three-valued: %r" % (res_ok.get("treeMutated"),),
          res_ok.get("treeMutated") == []
          and res_ok.get("treeMutated") is not None)

    check("lc7 a completed run with every step at exit 0 is `passed`, and an "
          "unknowable check count does NOT make it `no-checks` - None is 'not "
          "knowable', and only a POSITIVE zero earns that word: %r"
          % ((res_ok.get("status"), res_ok["ranTotal"]),),
          res_ok.get("status") == "passed" and res_ok["ranTotal"] is None)

    res_zero = M.run_gate(tmp, [("lint", "pre-commit run --files a.md")],
                          runner=_all_skipped)
    check("lc8 ...while a count that is POSITIVELY zero is `no-checks`, which "
          "is the one status that is exit 0 and still not a verdict: %r"
          % ((res_zero.get("status"), res_zero["ranTotal"]),),
          res_zero.get("status") == "no-checks" and res_zero["ranTotal"] == 0)

    check("lc9 the run and every step carry a duration, as non-negative "
          "integers - `run_gate` measures around the seam, so a fixture runner "
          "needs to know nothing about time: %r"
          % ((res_ok.get("durationMs"), res_ok["steps"][0].get("durationMs")),),
          isinstance(res_ok.get("durationMs"), int)
          and res_ok.get("durationMs") >= 0
          and all(isinstance(st.get("durationMs"), int)
                  and st["durationMs"] >= 0 for st in res_ok["steps"]))

    # --- the REAL runner, against a real process tree ----------------------
    # The one case that cannot be written with a fixture: `subprocess.run`'s own
    # timeout kills the direct child, and under `sh -c` that child is the
    # shell. A grandchild outlives it, keeps writing, and is exactly what makes
    # the after-snapshot a race. Proven by what the survivor WRITES, not by prose
    # and not by a pid probe - `CHILD_SOURCE` carries why.
    #
    # ITS OWN ROOT, because the survivor is writing a file for as long as the
    # teardown fails to stop it, and `tmp` is the git fixture several later cases
    # take a `git status --porcelain` of.
    treeroot = _harness.fixture_root("run-test-gate-tree-")
    helper = os.path.join(treeroot, "child_helper.py")
    with open(helper, "w") as fh:
        fh.write(CHILD_SOURCE)
    beat = os.path.join(treeroot, "beat.txt")
    pidpath = os.path.join(treeroot, "pids.txt")
    code, text, facts = M._shell(
        treeroot, _step(sys.executable, helper, "spawn", beat, pidpath),
        timeout=TREE_TIMEOUT)
    # Sampled TWICE, after the teardown and half a second apart. One sample can
    # only say the grandchild ran; two say whether it is still running, which is
    # the question. The first also has to be positive: a grandchild that never
    # started writes nothing, and "nothing was written" would otherwise read
    # exactly like "the teardown worked".
    tree_pids = _pids_in(pidpath)
    time.sleep(0.5)
    wrote = _written(beat)
    time.sleep(0.5)
    wrote_later = _written(beat)
    if wrote_later != wrote:
        for _pid in tree_pids:
            _force_kill(_pid)
    # The guard the mutation battery found, covered WITHOUT the suite ever
    # signalling its own group. An earlier case called the real `_tear_down` on a
    # same-group child; with the guard defeated that killpg reaches this runner,
    # so the suite DIED instead of going red - detection of the worst kind, since
    # a dead suite reads as infrastructure trouble. The decision and its use site
    # are covered separately below, and neither can take this process with it.
    #
    # THE PREDICATE IS THE ONE THING HERE THAT IS GENUINELY HALF A SPLIT.
    # `shares_our_group` calls `os.getpgid`, which exists on posix and nowhere
    # else; on a platform without it every call raises, the `except` returns True,
    # and `_tear_down` never asks - it took the `taskkill` arm two lines earlier.
    # So the two halves are asserted separately and each says which platform it
    # is about, rather than one of them being softened until it passes on both.
    # Each skip below is GRADED on a fresh `hasattr`, not on the constant the
    # `if` read - see `console_events()` for why a skip graded on its own branch
    # condition is a check that cannot fail.
    #
    # THE SPLIT IS TAKEN ON `os.killpg`, WHICH IS THE EXPRESSION `_tear_down`
    # ITSELF BRANCHES ON, and that is a safety property and not a tidiness one.
    # The windows arm below calls `_tear_down` with the predicate forced FALSE,
    # which on posix is the spelling that reaches `os.killpg` on a child sharing
    # this runner's group - the call that once killed the suite mid-run. Reading
    # the same name the product reads makes that call unreachable there rather
    # than merely unlikely. Each case still declares the mechanism IT needs, so a
    # platform where the two names came apart is reported and not assumed.
    if HAS_KILLPG:
        plain = subprocess.Popen("sleep 30", shell=True, cwd=tmp,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
        detached = subprocess.Popen("sleep 30", shell=True, cwd=tmp,
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT,
                                    start_new_session=True)
        try:
            check("lc11 the predicate tells the two apart: a child of our own "
                  "group WOULD signal us, one given its own session would not. "
                  "Both ends asserted, because a predicate stuck at either "
                  "constant is half right and wholly useless: same=%r detached=%r"
                  % (_pg.shares_our_group(plain.pid),
                     _pg.shares_our_group(detached.pid)),
                  _pg.shares_our_group(plain.pid) is True
                  and _pg.shares_our_group(detached.pid) is False)
            check("lc12 ...and an unanswerable pid is True, the SAFE direction: "
                  "not knowing whether we would hit ourselves must never read as "
                  "permission to aim at the group",
                  _pg.shares_our_group(-1) is True)

            real = _pg.shares_our_group
            try:
                _pg.shares_our_group = lambda _pid: True
                narrow = M._tear_down(detached)
            finally:
                _pg.shares_our_group = real
            check("lc13 ...and `_tear_down` READS it: told the child shares our "
                  "group, it takes the narrow kill and reports UNCONFIRMED, even "
                  "though this child had a session of its own. The use site, "
                  "covered by swapping the name rather than by signalling "
                  "ourselves - `test__journal_io` uses the same seam: %r"
                  % (narrow,),
                  narrow is False and detached.returncode is not None)
        finally:
            for proc in (plain, detached):
                if proc.poll() is None:
                    proc.kill()
                try:
                    proc.communicate(timeout=5)
                except Exception:
                    pass
        _harness.skip(check, "lc11w",
                      "the constant this asserts is what a platform with no "
                      "`os.getpgid` reports, and this one HAS it - lc11 and "
                      "lc12 assert the answering predicate instead",
                      hasattr(os, "getpgid"))
        _harness.skip(check, "lc13w",
                      "`_tear_down` reads the predicate here, which is lc13; "
                      "the arm that ignores it is the one guarded by "
                      "`hasattr(os, \"killpg\")` being false",
                      hasattr(os, "killpg"))
    else:
        _harness.skip(check, "lc11",
                      "no `os.getpgid`, so `shares_our_group` cannot answer the "
                      "question this case puts to it and returns its safe "
                      "constant for every pid - lc11w asserts that constant",
                      not hasattr(os, "getpgid"))
        _harness.skip(check, "lc12",
                      "no `os.getpgid`, so EVERY pid takes the same `except` and "
                      "an unanswerable one is indistinguishable from the rest - "
                      "the case would pass while separating nothing",
                      not hasattr(os, "getpgid"))
        _harness.skip(check, "lc13",
                      "no `os.killpg`, so `_tear_down` never reaches the branch "
                      "that reads the predicate - lc13w asserts the arm it "
                      "reaches instead",
                      not hasattr(os, "killpg"))
        # Through `_step`, like every other command here: it is the one spelling
        # already known to survive both shells, and `sys.executable` is not
        # guaranteed to be a path without a space in it.
        _stall = _step(sys.executable, helper, "stall", beat)
        detached = subprocess.Popen(_stall, shell=True, cwd=tmp,
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT)
        ignored = subprocess.Popen(_stall, shell=True, cwd=tmp,
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT)
        try:
            check("lc11w the predicate is the SAFE CONSTANT here, for every pid "
                  "including our own: with no `os.getpgid` there is no question "
                  "it can answer, and True is 'do not aim at the group'. This is "
                  "the platform half of lc11, and it is only honest beside "
                  "lc13w - a constant nobody reads: same=%r detached=%r own=%r"
                  % (_pg.shares_our_group(detached.pid),
                     _pg.shares_our_group(ignored.pid),
                     _pg.shares_our_group(os.getpid())),
                  _pg.shares_our_group(detached.pid) is True
                  and _pg.shares_our_group(ignored.pid) is True
                  and _pg.shares_our_group(os.getpid()) is True
                  and _pg.shares_our_group(-1) is True)

            real = _pg.shares_our_group
            try:
                _pg.shares_our_group = lambda _pid: True
                forced_true = M._tear_down(detached)
                _pg.shares_our_group = lambda _pid: False
                forced_false = M._tear_down(ignored)
            finally:
                _pg.shares_our_group = real
            _harness.attempt(detached.wait, 10)
            _harness.attempt(ignored.wait, 10)
            check("lc13w ...and `_tear_down` does NOT read it here: swung to "
                  "both constants it gives the same answer, because the arm it "
                  "takes is `taskkill /T /F` and that arm is chosen before the "
                  "predicate is mentioned. Asserted as INVARIANCE plus a dead "
                  "child, so an arm that answered False for a kill that never "
                  "happened could not pass it: told-true=%r told-false=%r "
                  "rc=%r %r" % (forced_true, forced_false,
                                detached.returncode, ignored.returncode),
                  forced_true == forced_false
                  and detached.returncode is not None
                  and ignored.returncode is not None)
        finally:
            for proc in (detached, ignored):
                if proc.poll() is None:
                    proc.kill()
                try:
                    proc.communicate(timeout=5)
                except Exception:
                    pass

    check("lc10 THE FAULT: the real runner tears down the whole process tree, so "
          "a grandchild the step started does not outlive the timeout. "
          "`subprocess.run(timeout=)` kills the shell alone and leaves it "
          "running - and a survivor keeps writing into the tree the gate is "
          "about to describe. Whichever teardown this platform has is the one "
          "under test, because `_tear_down` picks it the same way this file "
          "does: pids=%r outcome=%r wrote=%r then=%r"
          % (tree_pids, facts.get("outcome"), wrote, wrote_later),
          facts.get("outcome") == M.TIMED_OUT
          and len(tree_pids) == 2 and wrote > 0 and wrote_later == wrote)
    check("lc10b ...and the teardown was CONFIRMED, which is the return value "
          "and not the silence around it. `_tear_down` answers False for a kill "
          "it could not account for and the row then says `unconfirmed`, so a "
          "run whose facts carry no teardown key is the one claiming a clean "
          "stop. This is the half that reaches the platform's own arm - killpg "
          "returning, or taskkill exiting 0: %r" % (facts,),
          facts.get("outcome") == M.TIMED_OUT
          and facts.get("teardown") is None)

    # The confirmation is a fact about the ROOT PROCESS, so it is pinned on every
    # OS by swapping the kill command (`_pg._kill`) for one that fails: what the
    # kill command's exit code says is then held apart from whether the child is
    # gone. A real `taskkill` exits non-zero ("not found") when the tree ended
    # between the timeout firing and the kill - a clean stop.
    real_kill = _pg._kill
    _pg._kill = lambda _proc: False
    try:
        gone_child = subprocess.Popen([sys.executable, "-c", "pass"],
                                      **_pg.group_kwargs())
        _harness.attempt(gone_child.wait, 10)
        gone_read = M._tear_down(gone_child)
        live_child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            **_pg.group_kwargs())
        try:
            live_read = M._tear_down(live_child)
            still_running = live_child.poll() is None
        finally:
            if live_child.poll() is None:
                live_child.kill()
            _harness.attempt(live_child.wait, 10)
    finally:
        _pg._kill = real_kill
    check("lc10c a teardown whose kill command FAILS because the child had "
          "already exited reads confirmed - the process is gone, which is what "
          "the confirmation is about: %r" % (gone_read,), gone_read is True)
    check("lc10d ...and one whose kill command fails while the child is STILL "
          "RUNNING reads unconfirmed, so the liveness fact cannot be read "
          "as an unconditional pass: read=%r running=%r"
          % (live_read, still_running),
          live_read is False and still_running is True)

    # A kill that reports success is half the confirmation: on Windows
    # `taskkill` returning only asked for the kill, and a drain that ran out of
    # time means a process still holds the pipe. The real teardown and drain
    # run underneath, so the child is gone whichever answer is forced; only
    # what each reports is swapped. lc10e fails a reader judging from the kill
    # alone, lc10f one that calls every timed-out teardown unconfirmed.
    lc10e, lc10f = _drain_read_cases(M, treeroot)
    check("lc10e a timed-out step whose kill reports confirmed while its drain "
          "did NOT reach the end of the pipe records the teardown `unconfirmed` "
          "- the drain was asked once: %r" % (lc10e,),
          lc10e[0].get("outcome") == M.TIMED_OUT
          and lc10e[0].get("teardown") == "unconfirmed" and lc10e[1] == 1)
    check("lc10f ...and the same kill with a drain that reached the end of the "
          "pipe records no teardown fact, the clean stop: %r" % (lc10f,),
          lc10f[0].get("outcome") == M.TIMED_OUT
          and "teardown" not in lc10f[0] and lc10f[1] == 1)

    # --- the real runner's other two answers -------------------------------
    code, text, facts = M._shell(os.path.join(tmp, "no-such-dir"), "true")
    check("lc14 a command that could not be STARTED is `could-not-run` from the "
          "real runner, not only from a fixture - this is the Popen failure "
          "itself, and it is the half that never reaches a stub: %r"
          % ((code, facts.get("outcome")),),
          facts.get("outcome") == M.CANNOT_RUN and code == 127
          and "could not run" in text)

    # `echo marker; sleep 30` was two things `cmd.exe` does not read as two
    # commands, so on the windows leg this step printed the whole string and
    # exited - and the case went red about a drain that had nothing to drain.
    # The guarantee is not platform-split, only its spelling was.
    code, text, facts = M._shell(
        treeroot, _step(sys.executable, helper, "stall", beat),
        timeout=TREE_TIMEOUT)
    check("lc15 ...and a timed-out step still returns what the child had "
          "already written. The drain runs AFTER the kill, never instead of it: "
          "a timed-out child is often blocked on a full pipe, so reading first "
          "would wait on a process nothing is going to stop: %r"
          % ((text.strip()[:24], facts.get("timeoutSeconds")),),
          facts.get("outcome") == M.TIMED_OUT and "marker" in text
          and facts.get("timeoutSeconds") == TREE_TIMEOUT)

    res_127 = M.run_gate(tmp, [("x", "definitely-not-a-real-binary-xyz")])
    # ONE EXPECTATION ON EVERY HOST. A plan command runs under the POSIX `sh`
    # `_proc_group` resolves, Windows included, so the missing program is read
    # off that shell's diagnostic everywhere; the arm that once expected
    # cmd.exe's silence on Windows described a spawn that no longer happens.
    check("lc16 a MISSING BINARY under `sh -c` is `could-not-run`, read "
          "off the SHELL'S OWN DIAGNOSTIC and not off the number: the shell "
          "started, could not find the program, and said so before printing "
          "any report a runner prints at its end. 127 alone stays a failure - "
          "`nv2` pins that half - because a real command may return it: %r"
          % ((res_127["status"], res_127["steps"][0].get("outcome"),
              res_127["steps"][0].get("outcomeBasis")),),
          res_127["status"] == M.CANNOT_RUN
          and res_127["steps"][0].get("outcome") == M.CANNOT_RUN
          and res_127["failed"] == []
          and "could not find" in (res_127["steps"][0].get("outcomeBasis")
                                   or ""))

    # --- a signal-killed runner is not a failing test -----------------------
    # DRIVEN, and the two commands are the whole fault: `sh -c 'kill -9 $$'`
    # came back exit -9 and `sh -c 'exit 1'` came back exit 1, and the verdict
    # read them as ONE answer - GATE RED, recorded `failed`, a retry spent. The
    # signal was already on the record as `steps[].exit`, so this runner had
    # observed it and the verdict threw the observation away.
    #
    # `hasattr(signal, "SIGKILL")` IS THE MECHANISM READ, not a platform name:
    # windows' `signal` module has no SIGKILL, so a case that guessed
    # by platform could be right about the name and wrong about the thing it
    # needed. It is read fresh here rather than off a constant a branch above
    # already consulted, for `console_events()`'s reason.
    if not hasattr(signal, "SIGKILL"):
        print("SKIP sk1/sk3 (no SIGKILL on this platform)")
    else:
        res_kill = M.run_gate(tmp, [("test", "kill -9 $$")])
        res_one = M.run_gate(tmp, [("test", "exit 1")])
        # THE SHELL'S OWN SPELLING OF A SEGFAULT, driven rather than stubbed:
        # this is the code `sh` returns when the command it ran died of signal
        # 11, and it is the only channel a grandchild's kill can reach us
        # through under `sh -c`.
        res_139 = M.run_gate(tmp, [("test", "exit 139")])
        kill_lines, one_lines = [], []
        kill_code = M.render(res_kill, out=kill_lines.append)
        one_code = M.render(res_one, out=one_lines.append)
        kill_text, one_text = "\n".join(kill_lines), "\n".join(one_lines)
        check("sk1 THE FAULT, BOTH HALVES IN ONE CASE: a child the OS killed is "
              "`could-not-run` carrying the signal, while an HONEST non-zero "
              "exit beside it is still a failing test. Asserted as DIFFERENT and "
              "not each against a literal, which is the half that fails both "
              "when the kill is graded red AND when nothing is ever graded red "
              "again: %r vs %r"
              % ((res_kill["steps"][0]["exit"], res_kill["status"],
                  res_kill["steps"][0].get("signal"), res_kill["failed"]),
                 (res_one["steps"][0]["exit"], res_one["status"],
                  res_one["failed"])),
              res_kill["steps"][0]["exit"] < 0
              and res_kill["steps"][0].get("outcome") == M.CANNOT_RUN
              and res_kill["steps"][0].get("signal") == "SIGKILL"
              and res_kill["status"] == M.CANNOT_RUN
              and res_kill["failed"] == []
              and res_one["steps"][0]["exit"] == 1
              and res_one["steps"][0].get("outcome") is None
              and res_one["status"] == "failed"
              and res_one["failed"] == ["test"]
              and res_kill["status"] != res_one["status"])
        check("sk2 ...and THE RULE THE DOCUMENT ALREADY STATES BECOMES "
              "REACHABLE, which is the difference between correcting a word and "
              "repairing the defect. `reference/orchestrator.md` keys its "
              "infrastructure arm on the literal `GATE COULD NOT RUN` - 'not the "
              "task's failure ... do NOT spend a retry' - so a kill printed "
              "under a banner of its own would fall through to 'gates RAN and "
              "are red' and burn all three maxAttempts. The banner is the CLASS; "
              "the OS sentence under it is the member, and neither run prints "
              "the other's: %r / %r"
              % (kill_text[:78], one_text[-40:]),
              kill_code == M.E_FAIL and one_code == M.E_FAIL
              and "GATE COULD NOT RUN" in kill_text
              and "THE OS ENDED test (SIGKILL)" in kill_text
              and "do not spend a retry on the task" in kill_text
              and "GATE RED" not in kill_text
              and "GATE RED: test" in one_text
              and "GATE COULD NOT RUN" not in one_text
              and "THE OS ENDED" not in one_text
              # ...and it does NOT claim the step never got as far as a check,
              # which is the sentence `could-not-run`'s OTHER member owns and is
              # false of a suite killed mid-run. That half of the old single
              # sentence was wrong for this member before the split.
              and "never got as far as a check" not in kill_text)
        check("sk3 THE CHANNEL THE FIELD ACTUALLY MEASURED: under `sh -c` "
              "the negative code stops at the shell, so a runner two levels down "
              "that segfaults arrives as exit 139 - and 2 of 10 recorded failures "
              "on one project were exactly that. A reader taking only the OS's "
              "own report would have left every one of them unchanged: %r"
              % ((res_139["steps"][0]["exit"], res_139["status"],
                  res_139["steps"][0].get("signal")),),
              res_139["steps"][0]["exit"] == 139
              and res_139["steps"][0].get("signal") == "SIGSEGV"
              and res_139["status"] == M.CANNOT_RUN
              and res_139["failed"] == [])

    # ...and the rest is a PURE table, so it runs on both platforms. SIGSEGV is
    # 11 everywhere `signal.Signals` exists, which is why every portable case
    # below is written on it rather than on SIGKILL.
    _honest = [(code, M.ended_by_signal(code, "")[0])
               for code in (1, 2, 5, 48, 101, 127, 128, 255)]
    check("sk4 SECOND DIRECTION, SPELLED AS A TABLE: every honest non-zero exit "
          "is still no signal at all. A version answering `could-not-run` for "
          "any non-zero code passes sk1's first half and fails here, and 127 is "
          "on the list on purpose - `lc16` pins that a missing binary under a "
          "shell is a FAILURE, because 127 is a code a real command may return "
          "and reading a category out of a number lets a child claim it: %r"
          % (_honest,),
          [name for _code, name in _honest] == [None] * len(_honest))
    check("sk5 the convention arm YIELDS to a runner that reached the end of its "
          "run, and mocha is why: it exits with the NUMBER OF FAILING TESTS, so "
          "139 failures really is exit 139. A reader that trusted the number "
          "alone would record a suite with 139 real failures as infrastructure, "
          "and one that trusted an EMPTY output would refuse every real kill: "
          "ran=%r" % (M.summary_count(MOCHA_MIN),),
          M.summary_count(MOCHA_MIN) == 140
          and M.ended_by_signal(139, MOCHA_MIN)[0] is None
          and M.ended_by_signal(139, "")[0] == "SIGSEGV")
    # THE FIXTURES BELOW ARE REAL REPORTER OUTPUT rather than a shape written
    # to match the reader: a hand-made fixture and the parser under it would
    # encode one assumption twice. These are what `mocha` emits under each
    # `--reporter`, trimmed.
    _reporters = [(name, M.ran_count("npx mocha", text),
                   M.reached_a_verdict(text),
                   M.ended_by_signal(139, text)[0])
                  for name, text in (("json", MOCHA_JSON),
                                     ("xunit", MOCHA_XUNIT),
                                     ("min", MOCHA_MIN))]
    check("sk5b THE FAULT: the narrowing rested on whether THIS READER had "
          "recognised the output, and every counting reader here answers None to "
          "`mocha --reporter json`. So exit 139 - mocha's spelling of 139 FAILING "
          "TESTS - was recorded `could-not-run`, landed in "
          "`_status_facts.NO_VERDICT_EVIDENCE` and told the orchestrator not to "
          "spend a retry: real failures as an infrastructure excuse, permanently, "
          "in a hash-chained row. Driven across the reporters, with the count "
          "STILL None on two of them - which is what fails a repair that merely "
          "taught the counter another shape: %r" % (_reporters,),
          [(n, verdict) for n, _ran, _end, verdict in _reporters]
          == [("json", None), ("xunit", None), ("min", None)]
          and [(n, ran) for n, ran, _end, _v in _reporters]
          == [("json", None), ("xunit", None), ("min", 140)]
          and all(end for _n, _ran, end, _v in _reporters))
    check("sk5c SECOND DIRECTION, and it is the one that makes this a NARROWING "
          "rather than a mute: a step whose output carries no end-of-run report "
          "at all is still read as a kill. A version that answered "
          "`reached_a_verdict` True unconditionally passes sk5b and fails here, "
          "and the fixtures are the shapes a killed runner really leaves - "
          "nothing, a partial line, and a `pre-commit` log with hooks already "
          "logged: %r"
          % ([M.ended_by_signal(139, t)[0]
              for t in ("", "collecting ...", PRECOMMIT_KILLED)],),
          all(M.ended_by_signal(139, t)[0] == "SIGSEGV"
              for t in ("", "collecting ...", PRECOMMIT_KILLED))
          and not M.reached_a_verdict(PRECOMMIT_KILLED))

    if hasattr(signal, "SIGKILL"):
        def _precommit_killed(_project, _command, _timeout=None):
            return 137, PRECOMMIT_KILLED, {}

        res_pc = M.run_gate(tmp, [("hooks", "pre-commit run --all-files")],
                            runner=_precommit_killed)
        pc_lines = []
        pc_code = M.render(res_pc, out=pc_lines.append)
        pc_text = "\n".join(pc_lines)
        check("sk5d ...AND THE PRE-COMMIT CONFIGURATION THE ARM COULD NEVER REACH. "
              "`pre-commit` is the only entry in `_STEP_WORDS`, so `ran_count` tallies "
              "LINES for it and never answers None - an OOM-killed "
              "`pre-commit run --all-files` that had logged one hook came back "
              "`GATE RED: hooks`, recorded `failed` against the task, and spent a "
              "retry on something no code change fixes. The line tally is still "
              "there and is no longer a verdict: ran=%r %r"
              % (res_pc["steps"][0]["ran"],
                 (res_pc["status"], res_pc["steps"][0].get("signal"))),
              res_pc["steps"][0]["ran"] == 1
              and res_pc["steps"][0].get("outcome") == M.CANNOT_RUN
              and res_pc["steps"][0].get("signal") == "SIGKILL"
              and res_pc["status"] == M.CANNOT_RUN
              and res_pc["failed"] == []
              and pc_code == M.E_FAIL
              and "GATE COULD NOT RUN" in pc_text
              and "GATE RED" not in pc_text)
    else:
        _harness.skip(check, "sk5d",
                      "the case drives an OOM kill as exit 137 and asserts it names SIGKILL; `ended_by_signal` resolves that through `signal.Signals` on THIS machine, which defines no SIGKILL, so the arm cannot fire here by construction",
                      not hasattr(signal, "SIGKILL"))
    _machine = [(name, M.reached_a_verdict(text))
                for name, text in (("nunit3-console", NUNIT_REPORT),
                                   ("checkstyle", CHECKSTYLE_REPORT),
                                   ("tap tallies", TAP_REPORT),
                                   ("tap plan last", TAP_PLAN_LAST),
                                   ("dotnet test", VSTEST_REPORT))]
    check("sk5e ...and the other runners whose EXIT STATUS IS A COUNT are reached "
          "by the same table. `nunit3-console` and `checkstyle` both encode a "
          "tally in their status, so a status in the terminating band is as "
          "ambiguous for them as it is for mocha - and none of them prints a "
          "summary any counting reader in that file knows. Their reports are "
          "recognised without teaching the counter to parse them, which is the "
          "whole point of asking the weaker question. THE TWO TAP SHAPES ARE "
          "SEPARATE FIXTURES: a single one carrying the opening plan AND the "
          "closing tallies would match whichever alternative survived and "
          "deleting either would keep this green: %r" % (_machine,),
          all(seen for _n, seen in _machine)
          # ...and none of them is COUNTED, which is what separates "the runner
          # finished" from "this reader has a number": a repair that widened
          # `summary_count` instead would make these non-None and change what
          # `ranTotal` claims about runs nobody asked it to size.
          and all(M.summary_count(t) is None
                  for t in (NUNIT_REPORT, CHECKSTYLE_REPORT, VSTEST_REPORT,
                            TAP_REPORT, TAP_PLAN_LAST, TAP_KILLED)))

    if hasattr(signal, "SIGKILL"):
        def _tap_killed(_project, _command, _timeout=None):
            return -9, TAP_KILLED, {}

        res_tap = M.run_gate(tmp, [("tap", "npx tape test/*.js")],
                             runner=_tap_killed)
        check("sk5f THE MARKER A RUNNER WRITES BEFORE ITS FIRST TEST. A TAP "
              "plan is legal at either end of the stream and the CLASSIC form "
              "prints `1..N` first, so the row that read it anywhere was matching "
              "a marker emitted at the START of a run - which is the one thing the "
              "table's own header says none of these may be. Driven: the same "
              "classic stream killed after its second test was read as having "
              "spoken for its exit code, so a SIGKILLed suite came back `failed`, "
              "recorded a red row against the task and spent a retry on work never "
              "measured. The tallies are what close a TAP stream and the plan does "
              "so only where it is LAST: %r"
              % ((M.reached_a_verdict(TAP_KILLED),
                  M.ended_by_signal(137, TAP_KILLED)[0], res_tap["status"]),),
              M.reached_a_verdict(TAP_KILLED) is False
              and M.ended_by_signal(137, TAP_KILLED)[0] == "SIGKILL"
              and res_tap["status"] == M.CANNOT_RUN
              and res_tap["failed"] == []
              # ...and the two complete shapes are still verdicts, so this is a
              # NARROWING and not a mute - the same pairing sk5c makes for the
              # convention arm.
              and M.reached_a_verdict(TAP_REPORT) is True
              and M.reached_a_verdict(TAP_PLAN_LAST) is True)
    else:
        _harness.skip(check, "sk5f",
                      "the case asserts -9 and 137 both name SIGKILL, which this platform does not define - the narrowing it proves (a TAP plan printed FIRST is not an end-of-run marker) is asserted platform-free by sk5e's fixtures",
                      not hasattr(signal, "SIGKILL"))

    if hasattr(signal, "SIGKILL"):
        def _precommit_hook_summary(_project, _command, _timeout=None):
            return 137, PRECOMMIT_HOOK_SUMMARY, {}

        res_ph = M.run_gate(tmp, [("hooks", "pre-commit run --all-files")],
                            runner=_precommit_hook_summary)
        check("sk5g ...AND THE SAME CLASS THROUGH THE SUMMARY ARM, which is the "
              "half a fix to the TAP row alone would leave open. `pre-commit` runs "
              "OTHER runners, so a pytest hook's closing line is that HOOK's "
              "end-of-run report and the step's mid-flight - `mypy` had not "
              "finished. `summary_count` reads it, so the arm answered True and an "
              "OOM-killed composite was graded `failed`: the same OOM-killed "
              "configuration again, one arm along from the line tally sk5d "
              "covers. The count is still taken and is still not a verdict: "
              "count=%r ran=%r %r"
              % (M.summary_count(PRECOMMIT_HOOK_SUMMARY),
                 res_ph["steps"][0]["ran"],
                 (res_ph["status"], res_ph["steps"][0].get("signal"))),
              M.summary_count(PRECOMMIT_HOOK_SUMMARY) == 4
              and M.reached_a_verdict(PRECOMMIT_HOOK_SUMMARY,
                                      "pre-commit run --all-files") is False
              # ...off `_STEP_WORDS` and not off a second table, which is the
              # DRY half of the repair: a runner is in there precisely because
              # its output is a list of other runs, so the table that tells
              # `ran_count` to tally lines is the one that answers this.
              and M.wrapper_words("pre-commit run --all-files")
              == M._STEP_WORDS["pre-commit"]
              and M.wrapper_words("npx mocha") is None
              and M.wrapper_words(None) is None
              and res_ph["status"] == M.CANNOT_RUN
              and res_ph["steps"][0].get("signal") == "SIGKILL"
              and res_ph["failed"] == []
              # SECOND DIRECTION, and it is the one that fails a repair that simply
              # deleted the summary arm: a runner that is NOT a wrapper still
              # speaks for its exit code through its own summary line, which is
              # what keeps mocha's 139 failures a red suite rather than a kill.
              and M.reached_a_verdict(MOCHA_MIN, "npx mocha") is True
              and M.ended_by_signal(139, MOCHA_MIN, "npx mocha")[0] is None)
    else:
        _harness.skip(check, "sk5g",
                      "the case drives a composite runner killed at 137 and asserts SIGKILL, which this platform does not define; the summary-arm narrowing it proves is the same `reached_a_verdict(text, command)` rule sk5e drives without a signal",
                      not hasattr(signal, "SIGKILL"))
    # THE ACCEPTED CODES ARE PRINTED, not described. The field report names a
    # band of `128` to `165`; what this reader asks instead is whether
    # `code - 128` names a signal ON THIS MACHINE that terminates by default -
    # narrower at the top, where nothing is a signal, and narrower inside, where
    # SIGCHLD/SIGCONT/SIGURG/SIGWINCH all live. So the band is DERIVED and the
    # case shows what it came to rather than restating a number.
    _band = [(c, M.ended_by_signal(c, "")[0]) for c in range(128, 166)]
    _taken = [c for c, name in _band if name]
    _left = [c for c, name in _band if not name]
    check("sk6 ...and a signal that does not TERMINATE by default is not a kill "
          "either: `128 + SIGWINCH` is an exit code, because nothing was ever "
          "killed by SIGWINCH. The table is spelled as NAMES and resolved on "
          "THIS machine, since `SIGBUS` is 7 on linux and 10 on darwin - a "
          "numeric table would name the wrong signal on one of the two "
          "platforms and there would be no way to see it from the other. "
          "Accepted inside the reported band: %r; declined: %r"
          % (_taken, _left),
          M.ended_by_signal(128 + getattr(signal, "SIGWINCH", 28),
                            "")[0] is None
          and "SIGWINCH" not in M.TERMINATING_SIGNALS
          and "SIGSEGV" in M.TERMINATING_SIGNALS
          and M._signal_name(11) == "SIGSEGV"
          and M._signal_name(9999) is None
          # BOTH ENDS OF THE BAND ARE NON-EMPTY, which is what stops this
          # reading as "the table accepts everything" or "accepts nothing" -
          # either would satisfy a one-sided assertion.
          and 139 in _taken and 128 in _left and _taken and _left)

    def _our_teardown(_project, _command, timeout=None):
        return -9, "", {"outcome": M.TIMED_OUT, "timeoutSeconds": timeout}

    res_td = M.run_gate(tmp, [("test", "pytest -q")], runner=_our_teardown,
                        timeout=3)
    check("sk7 OUR OWN TEARDOWN IS NOT THE OS ENDING THE RUN: a timed-out step "
          "arrives at `-9` because `_tear_down` killed the group, and reading "
          "that here would relabel EVERY timeout as infrastructure. The "
          "wrapper's own observation outranks this inference, so the step keeps "
          "`timed-out` and carries no signal at all: %r"
          % ((res_td["status"], res_td["steps"][0].get("outcome"),
              res_td["steps"][0].get("signal")),),
          res_td["status"] == M.TIMED_OUT
          and res_td["steps"][0].get("outcome") == M.TIMED_OUT
          and res_td["steps"][0].get("signal") is None)
    _obs = M.ended_by_signal(-11, "")[1]
    _conv = M.ended_by_signal(139, "")[1]
    check("sk8 THE TWO CHANNELS CARRY DIFFERENT BASES, because they are not "
          "equally strong: a negative code is what the OS REPORTED and no child "
          "can return one, while `128 + N` is the shell's CONVENTION and a real "
          "program may choose that number. A reader deciding whether to believe "
          "the word needs to know which they have, so the sentences are "
          "asserted as MUTUALLY EXCLUSIVE and not merely as different, which is "
          "the clause a single collapsed sentence carrying both words would "
          # SLICED THROUGH `or ""` SO THE LABEL CANNOT RAISE. Both of these are
          # None on a version where the arm does not fire, and a subscript in the
          # label then escapes before `check()` is ever entered - which took 83
          # later cases out of a mutation run and named none of them. The
          # assertion below is what decides; the label only has to survive being
          # written.
          "satisfy: %r / %r" % ((_obs or "")[:60], (_conv or "")[:60]),
          # ...and the `or ""` is the assertion's, not only the label's: both are
          # None on a version where the arm never fires, and `in None` RAISES
          # rather than answering False - a case that cannot go red because it
          # takes the suite down instead is the same silence as one that cannot
          # go red at all.
          "observed and not inferred" in (_obs or "")
          and "convention" not in (_obs or "")
          and "shell's convention" in (_conv or "")
          and "observed" not in (_conv or "")
          and _obs and _conv and _obs != _conv)
    check("sk9 a garbage exit code is `(None, None)` rather than a raise - "
          "`run_gate` hands this whatever the runner seam returned, and a "
          "fixture that answered None must not take the whole run down. The TEXT "
          "side takes the same treatment: `_shell` returns None for a step it "
          "could not decode, and `reached_a_verdict` has to read that as 'no "
          "report' rather than raising inside a verdict: %r"
          % ([M.ended_by_signal(v, None) for v in (None, "x", "")],),
          all(M.ended_by_signal(v, None) == (None, None)
              for v in (None, "x", "", 3.5j))
          and M.reached_a_verdict(None) is False
          and M.ended_by_signal(139, None)[0] == "SIGSEGV")

    def _zero_then_killed(_project, _command, _timeout=None):
        return -11, "Tests  no tests\n", {}

    res_zk = M.run_gate(tmp, [("test", "npx jest")], runner=_zero_then_killed)
    lines_zk = []
    M.render(res_zk, out=lines_zk.append)
    check("sk10 ...and `NO CHECK RAN` does NOT also fire over a killed run that "
          "reached a positive zero. That sentence's claim is 'that is exit 0', "
          "which `-11` makes false - the same zero, a different fact, and the "
          "kill line already said which. The count still travels on the run, so "
          "nothing is lost by the silence: ranTotal=%r"
          % (res_zk["ranTotal"],),
          res_zk["ranTotal"] == 0
          and res_zk["status"] == M.CANNOT_RUN
          and "THE OS ENDED" in "\n".join(lines_zk)
          and "NO CHECK RAN" not in "\n".join(lines_zk))
    check("sk11 THE RECORD KEEPS ENOUGH TO RE-DERIVE THE SIGNAL AND NO COPY OF "
          "IT. `exit` and `outcome` are both already in `_evidence_io.STEP_KEYS`, "
          "so a committed row carries `-9` beside `could-not-run` and a reader a "
          "week later can name the signal - while `signal` and `signalBasis` "
          "stay off the row, because a claim a row can be read for is not cached "
          "twice (`row_for` makes that argument for `treeMutatedOwned`): %r"
          % (sorted(_ev_io.STEP_KEYS),),
          "exit" in _ev_io.STEP_KEYS and "outcome" in _ev_io.STEP_KEYS
          and "signal" not in _ev_io.STEP_KEYS
          and "signalBasis" not in _ev_io.STEP_KEYS)

    # --- rk: a step the OS ended is run once more, and says so -------------
    # THE ORDER OF THIS BLOCK IS THE ARGUMENT IT MAKES. The inverse risk is the
    # one that has actually cost this project - a real failure excused as
    # infrastructure, re-run, and passed on a later roll - so the case that pins
    # a genuine red as neither retried nor reclassified is written FIRST, before
    # any case that asserts a retry happens at all. It asserts the thing a
    # loosened guard breaks: the runner seam is asked once.
    #
    # EVERY CASE HERE IS WRITTEN ON A NEGATIVE EXIT CODE, which is the channel
    # the OS reports rather than the one a shell converts, so none of them needs
    # a platform skip: `SIGSEGV` and `SIGABRT` are defined wherever
    # `signal.Signals` is, while `SIGKILL` is not.
    def _answers(replies):
        """A runner that answers from a list and RECORDS what it was asked.

        The COMMAND each call received is the evidence, not only the number of
        calls: a retry that fired and changed nothing and a retry that never
        fired are different defects, and a tally cannot tell them apart.
        """
        asked = []

        def _run(_project, command, _timeout=None):
            asked.append(command)
            return replies[min(len(asked) - 1, len(replies) - 1)]

        return asked, _run

    rk_gate = "npx mocha --parallel --jobs 4"
    rk_red_asked, rk_red_runner = _answers([(139, MOCHA_JSON, {})])
    res_rk_red = M.run_gate(tmp, [("test", rk_gate)], runner=rk_red_runner)
    check("rk0 A GENUINE RED IS NEITHER RE-ROLLED NOR RECLASSIFIED, and this is "
          "the case that had to exist before the retry did. `mocha --reporter "
          "json` at exit 139 carries an END-OF-RUN REPORT, so the step measured "
          "and spoke for its own status - it is asked ONCE, it stays `failed`, "
          "and it carries no retry field. A retry keyed on the exit code rather "
          "than on the signal passes every case below and fails here: %r"
          % ((rk_red_asked, res_rk_red["status"], res_rk_red["failed"]),),
          rk_red_asked == [rk_gate]
          and res_rk_red["status"] == "failed"
          and res_rk_red["failed"] == ["test"]
          and res_rk_red["steps"][0].get("outcome") is None
          and res_rk_red["steps"][0].get("retriedAfterSignal") is None
          and res_rk_red["steps"][0].get("retryBasis") is None
          # ...and this gate DOES declare a bound the retry could have lowered,
          # so the case cannot pass by the retry having nothing to act on - the
          # only thing stopping it is the report the step printed.
          and M.lowered_parallelism(rk_gate)[0]
          == "npx mocha --parallel --jobs 2")

    rk_ok_asked, rk_ok_runner = _answers([(-11, "", {}),
                                          (0, "Tests  4 passed (4)\n", {})])
    res_rk_ok = M.run_gate(tmp, [("test", "npx vitest run --maxWorkers=4")],
                           runner=rk_ok_runner)
    rk_ok_lines = []
    rk_ok_code = M.render(res_rk_ok, out=rk_ok_lines.append)
    rk_ok_text = "\n".join(rk_ok_lines)
    check("rk1 ...AND A STEP THE OS ENDED IS RUN ONCE MORE, AT A BOUND THE "
          "FIRST ATTEMPT DID NOT HAVE. Before this the run stopped at "
          "`could-not-run` and an operator re-ran it by hand, which is where a "
          "session of them went. The second command is the first with its "
          "worker bound lowered, and the verdict on the row is the SECOND "
          "attempt's - its exit, its count and its duration: %r"
          % ((rk_ok_asked, res_rk_ok["status"],
              res_rk_ok["steps"][0]["exit"], res_rk_ok["steps"][0]["ran"]),),
          rk_ok_asked == ["npx vitest run --maxWorkers=4",
                          "npx vitest run --maxWorkers=2"]
          and res_rk_ok["status"] == "passed"
          and res_rk_ok["steps"][0]["exit"] == 0
          and res_rk_ok["steps"][0]["ran"] == 4
          and res_rk_ok["steps"][0].get("outcome") is None
          and res_rk_ok["steps"][0].get("signal") is None
          # ...while the row still names what ended the first attempt. That is
          # the one fact no other field on the row can be read for, which is why
          # it is the one the retry has to write down.
          and res_rk_ok["steps"][0].get("retriedAfterSignal") == "SIGSEGV"
          and rk_ok_code == M.E_OK
          # A READER WHO SEES ONLY THE GREEN LINE HAS BEEN MISLED, so the note
          # sits ABOVE the banner and names the signal, the flag and both
          # values. The banner literal another document keys its arms on is
          # left unbroken.
          and "RETRIED AFTER A SIGNAL: test" in rk_ok_text
          and "SIGSEGV" in rk_ok_text
          and "`--maxWorkers` was lowered from 4 to 2" in rk_ok_text
          and "different measurement" in rk_ok_text
          # `find`, NEVER `index`. Both are None-free, but `index` RAISES on the
          # version where the note is gone - and an escape here leaves every
          # case after this one out of the run and names none of them, which is
          # the same silence as a case that cannot go red at all.
          and 0 <= rk_ok_text.find("RETRIED AFTER A SIGNAL")
          < rk_ok_text.find("GATE GREEN"))

    _lowered = [(cmd, M.lowered_parallelism(cmd)[0])
                for cmd in ("make -j8 check", "pytest -n 4 -q",
                            "npx jest --maxWorkers=3",
                            "npx playwright test --workers 2",
                            "nvm use 20 && npx jest --maxWorkers=4")]
    check("rk2 THE NEW BOUND IS DERIVED FROM THE COMMAND AND IS NOWHERE "
          "WRITTEN DOWN. A worker count pasted into the script would be a claim "
          "about somebody else's host - the ceiling is memory per worker, so it "
          "moves with the machine and with the suite. Every spelling is read "
          "where it sits and spliced in place, so the rest of the command comes "
          "through byte for byte, preamble and all: %r" % (_lowered,),
          [new for _cmd, new in _lowered]
          == ["make -j4 check", "pytest -n 2 -q", "npx jest --maxWorkers=1",
              "npx playwright test --workers 1",
              "nvm use 20 && npx jest --maxWorkers=2"]
          # SECOND DIRECTION, and it is what makes the short spelling a
          # NARROWING rather than a guess: one letter is the worker count for
          # one runner and the LINE COUNT for a pager, and a gate entry is as
          # often a pipeline as it is one command. So the short flag is read
          # only where the program it sits beside is the runner that spells it
          # that way - asking whether the whole STRING names that runner is the
          # version that lowers a pager's line count and calls the result a
          # smaller measurement.
          and M.lowered_parallelism("npm test | head -n 20")[0] is None
          and M.lowered_parallelism("pytest -q | head -n 20")[0] is None
          # ...and the pager is left alone in the run that really does declare
          # a bound, which is what stops the narrowing above being a mute.
          and M.lowered_parallelism("pytest -n 4 | tail -n 20")[0]
          == "pytest -n 2 | tail -n 20")

    _cannot_cmds = ("npx vitest run", "pytest -n auto", "pytest -n 1",
                    "make -j8 check && pytest -n 4")
    _cannot = [M.lowered_parallelism(cmd)[1] for cmd in _cannot_cmds]
    check("rk3 ...AND WHERE NOTHING CAN BE LOWERED IT SAYS SO RATHER THAN "
          "PRETENDING IT DID. Four states reach that answer and each names "
          "itself: no bound this reader can see, a bound whose value is not a "
          "number, a bound with nothing below it that is still a run, and a "
          "gate entry chaining two runners that each declare one. Asserted as "
          "MUTUALLY DISTINCT, which is what fails a version that collapsed them "
          "into one sentence - and the second attempt then claims only the "
          "moment it ran, never a smaller measurement: %r"
          % ([(b or "")[:44] for b in _cannot],),
          all(M.lowered_parallelism(cmd)[0] is None for cmd in _cannot_cmds)
          and len(set(_cannot)) == len(_cannot)
          and "no worker bound this reader can see" in _cannot[0]
          and "not a number this reader can lower" in _cannot[1]
          and "no bound below it that is still a run" in _cannot[2]
          and "not knowable from the string" in _cannot[3]
          # ...and none of the four claims a reduction. The word the note is
          # built on is what a reader acts on, so a basis that said "lowered"
          # with nothing lowered would be the false half of this whole change.
          and not any("was lowered" in b for b in _cannot))

    rk_run_asked, rk_run_runner = _answers([(-11, "", {}), (0, "", {})])
    res_rk_run = M.run_gate(tmp, [("test", "npx vitest run")],
                            runner=rk_run_runner)
    check("rk3b ...and a gate with no bound to lower is STILL run a second "
          "time, because the first attempt measured nothing at all and a host "
          "that was starving one measurement of CPU may not be starving the "
          "next. What must not happen is the claim: the same command ran twice, "
          "so the note says the moment changed and refuses to say the work "
          # READ THROUGH `.get(..., "")`, for the reason sk8 states: the key is
          # absent on a version where the retry does not happen, and a subscript
          # in the label escapes before `check()` is ever entered.
          "did: %r"
          % ((rk_run_asked,
              res_rk_run["steps"][0].get("retryBasis", "")[-60:]),),
          rk_run_asked == ["npx vitest run", "npx vitest run"]
          and res_rk_run["steps"][0].get("retriedAfterSignal") == "SIGSEGV"
          and "only the moment it ran" in res_rk_run["steps"][0].get(
              "retryBasis", "")
          and "was lowered" not in res_rk_run["steps"][0].get("retryBasis", ""))

    rk_red2_asked, rk_red2_runner = _answers(
        [(-11, "", {}), (1, "Tests  1 failed | 3 passed (4)\n", {})])
    res_rk_red2 = M.run_gate(tmp, [("test", "npx vitest run --maxWorkers=4")],
                             runner=rk_red2_runner)
    rk_red2_lines = []
    M.render(res_rk_red2, out=rk_red2_lines.append)
    rk_red2_text = "\n".join(rk_red2_lines)
    check("rk4 A RETRY MAY NOT TURN A RED INTO A RUN THAT REACHED NO VERDICT, "
          "which is the same fault as rk0 with the attempts the other way "
          "round. The second attempt came back red HAVING MEASURED, so the "
          "verdict is `failed` and the banner is `GATE RED` - the kill that "
          "ended the first attempt is an observation beside it and not a word "
          "that outranks it. A version that carried the first attempt's outcome "
          "forward would print an infrastructure banner over a measured red: %r"
          % ((res_rk_red2["status"], res_rk_red2["failed"],
              res_rk_red2["steps"][0].get("outcome")),),
          res_rk_red2["status"] == "failed"
          and res_rk_red2["failed"] == ["test"]
          and res_rk_red2["steps"][0].get("outcome") is None
          and "GATE RED: test" in rk_red2_text
          and "GATE COULD NOT RUN" not in rk_red2_text
          # ...and the run is STILL legible as a second attempt, which is the
          # half that separates this from simply forgetting the first one.
          and res_rk_red2["steps"][0].get("retriedAfterSignal") == "SIGSEGV"
          and "RETRIED AFTER A SIGNAL: test" in rk_red2_text)

    # THE THIRD REPLY EXISTS SO A THIRD ATTEMPT IS OBSERVABLE RATHER THAN
    # ENDLESS, and it is GREEN on purpose: a version that kept retrying while
    # the step came back killed would reach it, print `GATE GREEN` over a run
    # that was ended by a signal twice, and hang instead of failing if the only
    # reply left were another kill. The correct runner never asks for it.
    #
    # THE SECOND KILL IS `-signal.SIGABRT`, NEVER THE LITERAL `-6`. SIGSEGV is
    # 11 on both POSIX and windows, which is what let every case above get away
    # with pasting the number - but SIGABRT is 6 on POSIX and 22 in the windows
    # CRT's own `<signal.h>`, so a hardcoded `-6` asks `_signal_name` a question
    # windows answers "signal 6", not "SIGABRT" - failing this case for a wrong
    # fixture rather than a wrong reader. Reading the platform's own constant is
    # the fix; `-11` above is left as a literal deliberately, because THAT
    # number is not the bug and does not need the same asking.
    rk_twice_asked, rk_twice_runner = _answers(
        [(-11, "", {}), (-signal.SIGABRT, "", {}),
         (0, "Tests  1 passed (1)\n", {})])
    res_rk_twice = M.run_gate(tmp, [("test", "make -j8 check")],
                              runner=rk_twice_runner)
    rk_twice_lines = []
    rk_twice_code = M.render(res_rk_twice, out=rk_twice_lines.append)
    rk_twice_text = "\n".join(rk_twice_lines)
    check("rk5 A SECOND SIGNAL DEATH IS NOT A THIRD ATTEMPT. The seam is asked "
          "exactly twice and the run is an honest `could-not-run` naming BOTH "
          "attempts and both signals - a step ended by a signal under the bound "
          "it declared and again under a smaller one is a host that cannot run "
          "this gate, which is a thing to repair rather than to keep rolling "
          "for. A loop, a budget or a configurable count fails here: %r"
          % ((len(rk_twice_asked), res_rk_twice["status"],
              res_rk_twice["steps"][0].get("signal"),
              res_rk_twice["steps"][0].get("retriedAfterSignal")),),
          rk_twice_asked == ["make -j8 check", "make -j4 check"]
          and res_rk_twice["status"] == M.CANNOT_RUN
          and res_rk_twice["failed"] == []
          and res_rk_twice["steps"][0].get("signal") == "SIGABRT"
          and res_rk_twice["steps"][0].get("retriedAfterSignal") == "SIGSEGV"
          and rk_twice_code == M.E_FAIL
          # THE BANNER IS THE ONE ANOTHER DOCUMENT ALREADY KEYS ITS
          # INFRASTRUCTURE ARM ON, so a second kill costs no retry of the
          # orchestrator's either - and the two signals are printed apart,
          # because they are two observations and a reader deciding what to fix
          # needs both.
          and "GATE COULD NOT RUN" in rk_twice_text
          and "THE OS ENDED test (SIGABRT)" in rk_twice_text
          and "ended by SIGSEGV" in rk_twice_text
          and "there is no third" in rk_twice_text
          and "GATE RED" not in rk_twice_text)

    _ident_rk = {"runId": "run-retried", "ts": "2026-09-12T00:00:00Z"}
    row_rk = _ev_io.row_for(tmp, res_rk_ok, "phase", {"phaseId": "P1"},
                            _ident_rk)
    check("rk6 AND ALL THREE SURFACES CARRY IT, because the row is the one read "
          "a week later. `_evidence_io.STEP_KEYS` is what decides: a key the "
          "allow-list does not name is dropped in silence, so the fact would "
          "live in memory for the length of the run and be absent from the only "
          "copy anybody keeps - and unlike the signal it can be re-derived from "
          "NOTHING else on the row, since exit, count, duration and outcome all "
          "describe the attempt that answered: %r"
          % ((row_rk["steps"][0].get("retriedAfterSignal"),
              row_rk["steps"][0].get("retryBasis", "")[:40]),),
          "retriedAfterSignal" in _ev_io.STEP_KEYS
          and "retryBasis" in _ev_io.STEP_KEYS
          and row_rk["steps"][0].get("retriedAfterSignal") == "SIGSEGV"
          and "lowered from 4 to 2" in row_rk["steps"][0].get("retryBasis", "")
          # ...and the MACHINE-READABLE half is the same dict `main`'s `--json`
          # arm dumps, so it is asserted through a real round trip rather than
          # by reading the key off the object that produced it.
          and json.loads(json.dumps(res_rk_ok))["steps"][0]["retriedAfterSignal"]
          == "SIGSEGV"
          # ...while a step nothing happened to carries NEITHER key, so an
          # ordinary row does not grow two fields to say so.
          and _ev_io.row_for(tmp, res_rk_red, "phase", {"phaseId": "P1"},
                             _ident_rk)["steps"][0].get("retryBasis") is None
          and _ev_io.row_for(tmp, res_rk_red, "phase", {"phaseId": "P1"},
                             _ident_rk)["steps"][0]
          .get("retriedAfterSignal") is None)

    rk_to_asked, rk_to_runner = _answers(
        [(-9, "", {"outcome": M.TIMED_OUT, "timeoutSeconds": 3})])
    res_rk_to = M.run_gate(tmp, [("test", "pytest -n 8")], runner=rk_to_runner,
                           timeout=3)
    rk_ns_asked, rk_ns_runner = _answers(
        [(127, "could not run: no such file", {"outcome": M.CANNOT_RUN})])
    res_rk_ns = M.run_gate(tmp, [("test", "pytest -n 8")], runner=rk_ns_runner)
    check("rk7 THE OTHER TWO NO-VERDICT MEMBERS ARE NOT RETRIED, and each is "
          "declined for its own reason. A timed-out step arrives at a negative "
          "code because OUR teardown killed it, so re-running it buys a second "
          "wait at the same bound; a runner that never started answers the same "
          "way however many workers it is asked for. Both commands declare a "
          "bound this reader CAN lower, so neither passes by having nothing to "
          "act on: %r"
          % ((rk_to_asked, res_rk_to["status"], rk_ns_asked,
              res_rk_ns["status"]),),
          len(rk_to_asked) == 1 and len(rk_ns_asked) == 1
          and res_rk_to["status"] == M.TIMED_OUT
          and res_rk_ns["status"] == M.CANNOT_RUN
          and res_rk_to["steps"][0].get("retriedAfterSignal") is None
          and res_rk_ns["steps"][0].get("retriedAfterSignal") is None
          and M.lowered_parallelism("pytest -n 8")[0] == "pytest -n 4")

    # --- what state was actually tested ------------------------------------
    # `head` alone cannot answer this and never could: a TASK gate runs BEFORE the
    # task commit, so a run executes against HEAD plus staged edits plus unstaged
    # ones plus untracked files. Two failed retries at one HEAD were
    # indistinguishable, which defeats the point of recording retries at all.
    # The fixture had staged `tracked.txt` and never committed, so `rev-parse
    # HEAD` had nothing to answer with - and "the two runs share a head" would
    # then have been None == None, true with the field absent. One commit gives
    # the comparison something real to be about. Identity is passed per command
    # rather than written into the repo config, so the fixture keeps no state a
    # later case could read.
    _harness.git(tmp, "-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-q", "-m", "base", prefix=_PLAIN_GIT)

    scope_a = os.path.join(tmp, "scope_a.py")
    owns = ["scope_a.py"]

    def _write(path, text):
        with open(path, "w") as fh:
            fh.write(text)

    _write(scope_a, "v = 1\n")
    r1 = M.run_gate(tmp, [("lint", "true")], runner=_quiet, owns=owns)
    _write(scope_a, "v = 2\n")
    r2 = M.run_gate(tmp, [("lint", "true")], runner=_quiet, owns=owns)
    st1, st2 = r1.get("testedState") or {}, r2.get("testedState") or {}
    check("ts1 THE REQUIREMENT: two runs at the SAME head against different "
          "declared content are told apart by `scopeDigest`. Asserted as a pair "
          "- the heads equal AND the digests differing - because either half "
          "alone passes with the field absent: head=%r digests differ=%r"
          % (st1.get("head") == st2.get("head"),
             st1.get("scopeDigest") != st2.get("scopeDigest")),
          st1.get("head") is not None
          and st1.get("head") == st2.get("head")
          and st1.get("scopeDigest") is not None
          and st1.get("scopeDigest") != st2.get("scopeDigest"))

    _write(scope_a, "v = 1\n")

    def _rewrites_scope(project, _command, _timeout=None):
        # `isort`/`black`'s shape again, but aimed at a file the work DECLARES.
        with open(os.path.join(project, "scope_a.py"), "w") as fh:
            fh.write("v = 999\n")
        return 0, "Passed\n", {}

    r_mut = M.run_gate(tmp, [("lint", "true")], runner=_rewrites_scope, owns=owns)
    r_post = M.run_gate(tmp, [("lint", "true")], runner=_quiet, owns=owns)
    st_mut, st_post = r_mut.get("testedState") or {}, r_post.get("testedState") or {}
    check("ts2 THE PLACEMENT: a gate that REWRITES a declared file leaves "
          "`scopeDigest` at the content it was asked to judge, not the content "
          "it produced. Taken before the first command for exactly this - a "
          "fix-in-place runner rewrites the files it checks, and a digest read "
          "afterwards would answer a different question than the one asked: "
          "pre==mut %r, post!=mut %r"
          % (st_mut.get("scopeDigest") == st1.get("scopeDigest"),
             st_post.get("scopeDigest") != st_mut.get("scopeDigest")),
          st_mut.get("scopeDigest") == st1.get("scopeDigest")
          and st_post.get("scopeDigest") != st_mut.get("scopeDigest"))

    _write(scope_a, "v = 1\n")
    r_before = M.run_gate(tmp, [("lint", "true")], runner=_quiet, owns=owns)
    stray = os.path.join(tmp, "stray_outside_scope.txt")
    _write(stray, "x\n")
    r_after = M.run_gate(tmp, [("lint", "true")], runner=_quiet, owns=owns)
    sb, sa = r_before.get("testedState") or {}, r_after.get("testedState") or {}
    check("ts3 a file appearing OUTSIDE the declared scope moves `dirtyDigest` "
          "while `scopeDigest` holds still - the two answer different questions "
          "and are asserted apart, since one field doing both would hide "
          "whichever it was not looking at: scope same=%r dirty differs=%r"
          % (sb.get("scopeDigest") == sa.get("scopeDigest"),
             sb.get("dirtyDigest") != sa.get("dirtyDigest")),
          sb.get("scopeDigest") == sa.get("scopeDigest")
          and sb.get("dirtyDigest") is not None
          and sb.get("dirtyDigest") != sa.get("dirtyDigest"))

    _write(stray, "x changed but still untracked\n")
    r_limit = M.run_gate(tmp, [("lint", "true")], runner=_quiet, owns=owns)
    sl = r_limit.get("testedState") or {}
    check("ts4 THE LIMIT, PINNED RATHER THAN HIDDEN: editing an ALREADY-DIRTY "
          "file outside the declared scope moves NEITHER digest. `dirtyDigest` "
          "records which paths were dirty, not their contents - so this evidence "
          "distinguishes the realistic retry and must never be sold as a "
          "reproducible snapshot of the repository: %r"
          % ((sl.get("scopeDigest") == sa.get("scopeDigest"),
              sl.get("dirtyDigest") == sa.get("dirtyDigest")),),
          sl.get("scopeDigest") is not None
          and sl.get("dirtyDigest") is not None
          and sl.get("scopeDigest") == sa.get("scopeDigest")
          and sl.get("dirtyDigest") == sa.get("dirtyDigest"))
    os.remove(stray)

    r_missing = M.run_gate(tmp, [("lint", "true")], runner=_quiet,
                           owns=["scope_a.py", "no_such_file.py"])
    sm = r_missing.get("testedState") or {}
    check("ts5 a declared file that is NOT THERE is hashed as null and counted "
          "in the basis - absent is itself evidence about the state under test, "
          "and dropping it would let two different scopes share a digest: %r"
          % (sm.get("scopeBasis"),),
          sm.get("scopeDigest") is not None
          and sm.get("scopeDigest") != st1.get("scopeDigest")
          and "1 missing" in (sm.get("scopeBasis") or ""))

    r_noscope = M.run_gate(tmp, [("lint", "true")], runner=_quiet, owns=[])
    sn = r_noscope.get("testedState") or {}
    check("ts6 work that declares no files has no scope digest and SAYS so - "
          "the shape `coverage` already uses for the same question, because a "
          "digest of nothing would compare equal across every such run: %r"
          % ((sn.get("scopeDigest"), sn.get("scopeBasis")),),
          sn.get("scopeDigest") is None
          and "declares no files" in (sn.get("scopeBasis") or ""))

    r_norepo = M.run_gate(notrepo, [("lint", "true")], runner=_quiet, owns=owns)
    sr = r_norepo.get("testedState") or {}
    check("ts7 where git cannot describe the tree, `dirtyDigest` is None - not "
          "a hash of an empty set, which is a real digest that would compare "
          "equal to any other unanswerable run and read as agreement: %r"
          % ((sr.get("dirtyDigest"), sr.get("dirtyBasis")),),
          sr.get("dirtyDigest") is None
          and sr.get("head") is None
          and "git could not" in (sr.get("dirtyBasis") or "")
          and sr.get("scopeDigest") is not None)

    check("ts8 `head` carries the basis that says what it is NOT. It is the "
          "repository HEAD at execution time and it does not identify the "
          "tested state, because a task gate runs before the task commit - a "
          "field that claimed otherwise would be the overclaim this block "
          "exists to retire: %r" % (st1.get("headBasis"),),
          "does not identify the tested state" in (st1.get("headBasis") or ""))

    # --- whose gate is this, anyway ----------------------------------------
    # `--task` narrowed only the COVERAGE question before this: `gate_of` read
    # `phase.testGate` whatever it was handed, so a task declaring its own
    # `tests.gate` had no way to be run through this bracket at all. That is the
    # level every question the evidence has to answer actually lives at.
    gman = {"meta": {"version": 2,
                     "buildCommands": {"unit": "pytest -q tests/unit",
                                       "lint": "ruff check ."}},
            "phases": [{"id": "PG", "title": "g", "status": "in_progress",
                        "testGate": ["lint"], "tasks": [
                            {"id": "PG.1", "files": ["a.py"],
                             "tests": {"mode": "tdd", "gate": ["unit"]}},
                            {"id": "PG.2", "files": ["b.py"],
                             "tests": {"mode": "gate-only", "gate": []}},
                            {"id": "PG.3", "files": ["c.py"],
                             "tests": {"mode": "gate-only",
                                       "gate": ["echo literal-task"]}},
                            {"id": "PG.4", "files": ["d.py"]}]},
                       {"id": "PH", "title": "h", "status": "pending",
                        "testGate": [], "tasks": [
                            {"id": "PH.1", "files": ["e.py"],
                             "tests": {"mode": "tdd", "gate": ["unit"]}}]}]}

    cmds, source, err = M.gate_of(gman, "PG", "PG.1")
    check("gs1 a task that declares `tests.gate` is run through ITS commands, "
          "resolved by the same `meta.buildCommands` pass the phase gate uses - "
          "a second resolution would be a second answer to what a gate is: "
          "%r %r" % (cmds, source),
          err is None and source == "task"
          and cmds == [("unit", "pytest -q tests/unit")])

    cmds, source, err = M.gate_of(gman, "PG", "PG.2")
    check("gs2 ...and a task declaring an EMPTY gate falls back to the phase's, "
          "SAYING which it used. The fallback is the half that must not be "
          "silent: a phase gate measured against one task's files is a "
          "different claim from that task's own gate: %r %r" % (cmds, source),
          err is None and source == "phase"
          and cmds == [("lint", "ruff check .")])

    cmds4, source4, _e4 = M.gate_of(gman, "PG", "PG.4")
    check("gs3 ...and so does a task with no `tests` block at all - absent and "
          "empty are the same answer to 'does this task declare a gate', and "
          "they must not be two code paths: %r %r" % (cmds4, source4),
          source4 == "phase" and cmds4 == cmds)

    cmds3, source3, _e3 = M.gate_of(gman, "PG", "PG.3")
    check("gs4 a task gate entry naming no build command is carried VERBATIM, "
          "exactly as rg2 draws it for a phase - refusing it here would make "
          "this script decide what a task's gate may be: %r" % (cmds3,),
          source3 == "task" and cmds3 == [("echo literal-task",
                                           "echo literal-task")])

    cmdsh, sourceh, _eh = M.gate_of(gman, "PH", "PH.1")
    check("gs5 a task gate wins even where the PHASE declares nothing - the "
          "empty phase gate is a designed state for sign-off, not a veto over "
          "the task that ran under it: %r %r" % (cmdsh, sourceh),
          sourceh == "task" and cmdsh == [("unit", "pytest -q tests/unit")])

    _cn, _sn, errn = M.gate_of(gman, "PG", "PG.9")
    check("gs6 an unknown task is an ERROR, never a silent fall back to the "
          "phase - 'this task declares no gate' and 'there is no such task' are "
          "two different answers, the distinction rg3 already draws one noun "
          "up: %r" % (errn,),
          _cn is None and "no task" in (errn or ""))

    gman_cleared = json.loads(json.dumps(gman))
    gman_cleared["phases"][0]["tasks"][1]["tests"]["gateBasis"] = "cleared"
    cmdsc, sourcec, errc = M.gate_of(gman_cleared, "PG", "PG.2")
    check("gs8 a task whose gate was CLEARED (`gateBasis: cleared`) resolves "
          "EMPTY at task scope, as `commands/task.md` promises for "
          "`--gate-clear`: the operator said nothing here can grade this task, "
          "and borrowing the phase's gate would grade it anyway. gs2 is the "
          "other half - an empty gate with no such basis still falls back: %r"
          % ((cmdsc, sourcec, errc),),
          errc is None and cmdsc == [] and sourcec == "task")

    cmdsp, sourcep, _ep = M.gate_of(gman, "PG")
    check("gs7 ...and with no task named at all the answer is the phase's gate, "
          "unchanged - this is the call site the script has had all along and "
          "it must not move: %r %r" % (cmdsp, sourcep),
          sourcep == "phase" and cmdsp == [("lint", "ruff check .")])

    # --- every declared entry runs, and in declaration order ---------------
    # THE MEASUREMENT CAME FIRST AND IS WHAT MADE THIS A PIN RATHER THAN A
    # CHANGE. Field data on a large phase: the suite dominated every recorded
    # gate, the typecheck entry was a small fraction of it, and the one genuine
    # cross-task breakage of that phase surfaced as a TYPE error rather than as a
    # failing test - a required parameter added to a service method, breaking call
    # sites in a test file the task never opened. The obvious conclusion, put the
    # cheap entry first and stop at the first red, rests on a premise nobody had
    # checked: that `run_gate` stops at all. IT DOES NOT. Every entry runs, in
    # declaration order, whatever an earlier one exited - so there was no ordering
    # to change, and the saving that report wanted could only come from ADDING a
    # short circuit.
    #
    # WHICH IS THE CHANGE THESE CASES REFUSE, and `steps` is the reason. Today
    # `steps` is both what ran and the whole declared list, so `failed` can be
    # read against it and `ranTotal` is a total rather than a floor. Stop at the
    # first red and a one-step `failed` row can no longer be told from a
    # one-entry gate, while `ranTotal`, `countsBasis` and the coverage answer -
    # each summed or scraped over EVERY step - quietly begin describing a prefix.
    # That is a record that can no longer be audited, the same defect already
    # repaired one field over for `gateSource`, and it would be paid on every
    # red run to save time on the runs that are already going to be re-run.
    #
    # AND THE TRAP, WHICH NO ORDERING MAY EVER BE READ AS PERMISSION TO SPRING. A
    # task gate of the cheap entry alone is not a narrowed suite; it is a
    # different question. The suite asks whether behaviour still holds and the
    # typecheck asks whether the program still type-checks, and the same phase
    # carried a task that changed a validation decorator so every schema default
    # began taking effect on every route - types impeccable throughout. So the
    # measurement says the cheap entry caught THAT breakage, never that it catches
    # breakages, and the entry that asks the behaviour question has to run on
    # every run that could pass.
    ordroot = _harness.fixture_root("run-test-gate-order-")
    _harness.git(None, "init", "-q", ordroot, prefix=_PLAIN_GIT)
    with open(os.path.join(ordroot, "src.py"), "w") as fh:
        fh.write("x = 1\n")
    for arg in (["add", "--", "src.py"],
                ["-c", "user.email=t@example.invalid", "-c", "user.name=t",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "base"]):
        _harness.git(ordroot, *arg, prefix=_PLAIN_GIT)

    # A DIFFERENT CHECK COUNT PER ENTRY, so a prefix sum and a total sum are
    # different numbers. With equal counts both readings produce the same
    # `ranTotal` and the case survives the mutation it exists for.
    order_checks = {"cheap": 1, "middle": 2, "expensive": 4}
    seen = []

    def _counting(_project, command, _timeout=None):
        seen.append(command)
        return ((1 if command == "cheap" else 0),
                "=== %d passed in 0.01s ===\n" % (order_checks[command],), {})

    ordered = M.run_gate(ordroot, [("typecheck", "cheap"), ("lint", "middle"),
                                   ("suite", "expensive")], runner=_counting)
    check("eo1 a FAILING first entry does not stop the run: the runner is called "
          "for every declared entry, in declaration order. This is the answer the "
          "field report needed and nothing had established - the gate has no "
          "short circuit to reorder, so a cheap entry placed first buys a reader "
          "the earlier line and buys the clock nothing: %r" % (seen,),
          seen == ["cheap", "middle", "expensive"])

    check("eo2 ...and every one of them is on the record, in the same order, "
          "with its own exit. `steps` is what ran AND the whole declared list, "
          "which is what lets `failed` be read against it: %r"
          % ([(s["name"], s["exit"]) for s in ordered["steps"]],),
          [(s["name"], s["exit"]) for s in ordered["steps"]]
          == [("typecheck", 1), ("lint", 0), ("suite", 0)]
          and ordered["failed"] == ["typecheck"]
          and ordered["status"] == "failed")

    check("eo3 ...so `ranTotal` is a TOTAL and not a floor, and its basis says so "
          "over every step. A run that stopped at the first red would answer 1 "
          "here and carry a sentence about a complete count, which is the reading "
          "that turns a prefix into a measurement: %r"
          % ((ordered["ranTotal"], ordered["countsBasis"]),),
          ordered["ranTotal"] == sum(order_checks.values())
          and "floor" not in ordered["countsBasis"])

    green = []

    def _all_green(_project, command, _timeout=None):
        green.append(command)
        return 0, "=== 3 passed in 0.01s ===\n", {}

    passing = M.run_gate(ordroot, [("typecheck", "cheap"),
                                   ("suite", "expensive")], runner=_all_green)
    check("eo4 SECOND DIRECTION, and it is the one that looks vacuous: a run "
          "whose CHEAP entry passes still runs the expensive one. It is green by "
          "construction on a build that stops only at a red, which is exactly why "
          "it is here - it is the only case that fails when a stop becomes "
          "unconditional, and the expensive entry is the one that asks whether "
          "behaviour still holds. A typecheck cannot answer that question for it: "
          "%r" % (green,),
          green == ["cheap", "expensive"] and passing["status"] == "passed")

    # --- which attempt, read off the plan ----------------------------------
    # EVERY TASK HERE RECORDS SOMETHING DIFFERENT, and the values are picked so a
    # wrong reading cannot land on the right answer: the phase's first task
    # records a count, so an implementation that answered the phase scope with
    # "the phase's first task" would return that number instead of nothing.
    aman = {"meta": {"version": 2},
            "phases": [{"id": "PA", "title": "a", "tasks": [
                {"id": "PA.1", "attempts": 3},
                {"id": "PA.2", "attempts": 0},
                {"id": "PA.3"},
                {"id": "PA.4", "attempts": True},
                {"id": "PA.5", "attempts": "2"}]}]}

    check("ao1 the attempt a run is stamped with comes from the task's own "
          "`attempts`, unchanged - this runner does not count the execution it "
          "is part of, because the orchestrator owns that number: %r"
          % (M.attempt_of(aman, "PA.1"),),
          M.attempt_of(aman, "PA.1") == 3)

    check("ao2 a recorded 0 travels as 0. The plan takes this count back down on "
          "a reverted increment and on a reset, so it is a value the plan WROTE "
          "and reading it as one attempt would report a run the plan denies: %r"
          % (M.attempt_of(aman, "PA.2"),),
          M.attempt_of(aman, "PA.2") == 0
          and M.attempt_of(aman, "PA.2") is not None)

    check("ao3 a task that records NO attempts answers None, which the row "
          "spells as an absent field - 'the plan does not say how many times "
          "this ran' has no number, and any number here would be invented: %r"
          % (M.attempt_of(aman, "PA.3"),),
          M.attempt_of(aman, "PA.3") is None)

    check("ao4 a PHASE-scope run answers None even where the phase's tasks each "
          "record a count. `attempts` is a task field, so there is nothing to "
          "read and nothing to borrow from a neighbour: %r"
          % (M.attempt_of(aman, None),),
          M.attempt_of(aman, None) is None)

    check("ao5 `attempts: true` and `attempts: \"2\"` record nothing either - "
          "`True` is an `int` in Python, so a plan carrying it would otherwise "
          "read as one attempt: %r"
          % ((M.attempt_of(aman, "PA.4"), M.attempt_of(aman, "PA.5")),),
          M.attempt_of(aman, "PA.4") is None
          and M.attempt_of(aman, "PA.5") is None)

    check("ao6 a task this manifest does not carry answers None rather than "
          "raising - `gate_of` and `owned_files` have already refused an unknown "
          "id by the time a row is being assembled, and a recorder that raised "
          "here would lose a run that DID happen: %r"
          % (M.attempt_of(aman, "PA.9"),),
          M.attempt_of(aman, "PA.9") is None)

    # --- the measurement boundary, end to end ------------------------------
    # THE HEADLINE OF THE RECORDING CHANGE. The evidence file, the journal and the
    # manifest all live INSIDE the repository this run has just described with
    # `git status --porcelain`. A write above the post-run snapshot would appear
    # in the very comparison it is being judged by, and the gate would report
    # itself as having rewritten the tree.
    recroot = _harness.fixture_root("run-test-gate-record-")
    os.makedirs(os.path.join(recroot, "docs", "audit", "phases"))
    os.makedirs(os.path.join(recroot, ".claude"))
    with open(os.path.join(recroot, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    rmpath = os.path.join(recroot, "docs", "audit", "audit-plan.json")
    with open(rmpath, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": {"ok": "true"}},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"}]}, fh)
    rshard = os.path.join(recroot, "docs", "audit", "phases", "P1.json")
    # THE THREE TASKS ARE THE THREE ANSWERS `attempts` HAS, and the values are
    # chosen so a wrong implementation cannot produce them: P1.2 records TWO, so
    # the `or 1` shape reads 1 and disagrees; P1.3 records ZERO, which is a value
    # the plan wrote and not a gap; P1.1 records nothing at all, which no number
    # may stand in for.
    with open(rshard, "w") as fh:
        json.dump({"id": "P1", "title": "one", "status": "in_progress",
                   "testGate": ["ok"], "tasks": [
                       {"id": "P1.1", "title": "t", "status": "in_progress",
                        "files": []},
                       {"id": "P1.2", "title": "retried", "status": "in_progress",
                        "attempts": 2, "files": []},
                       {"id": "P1.3", "title": "reset", "status": "pending",
                        "attempts": 0, "files": []},
                       # THE ONLY TASK HERE THAT DECLARES A GATE, and it exists
                       # so the provenance cases below have both answers to
                       # compare inside ONE fixture. Its entry is the phase's
                       # own `ok`, deliberately: two rows whose `steps` are
                       # identical and whose provenance differs is the pair a
                       # reader cannot separate without the field, and a task
                       # gate spelled differently would let a case pass by
                       # reading the step name instead.
                       {"id": "P1.4", "title": "own gate", "status": "pending",
                        "files": [], "tests": {"mode": "gate-only",
                                               "gate": ["ok"]}}]}, fh)
    _harness.git(None, "init", "-q", recroot, prefix=_PLAIN_GIT)
    # AND THE FIXTURE IS COMMITTED, which is load-bearing here rather than tidy.
    # `git status --porcelain` collapses an UNTRACKED directory to one
    # `?? docs/` line, so on an uncommitted fixture a write into
    # `docs/audit/audit-plan.json` inside the measurement window changes no
    # porcelain line at all: rc1's `"MUTATED" not in text` clause then has
    # nothing to compare and the case stands on its exit code alone, which is
    # green whatever the placement. Measured both ways with a recording write
    # injected between the two snapshots - uncommitted rc1 stayed GREEN, and on
    # this committed fixture it goes red naming the write.
    for arg in (["add", "--", "docs", ".claude"],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(recroot, *arg, prefix=_PLAIN_GIT)

    lines = []
    code = M.main([rmpath, "P1", "--project-dir", recroot, "--record"],
                  out=lines.append)
    text = "\n".join(lines)
    shard_after = json.loads(open(rshard).read())
    ev_files = _tree_bytes(os.path.join(recroot, "docs", "audit", "evidence"))
    check("rc1 THE BOUNDARY: recording writes the record, the pointer, the "
          "boundary's stamp and its journal row during this invocation - and "
          "no evidence row - and the gate still reports the tree UNCHANGED. "
          "Move any of those writes above the post-run snapshot and the runner "
          "accuses itself of the rewrite it exists to catch: exit=%r green=%r "
          "evidence=%r" % (code, "GATE GREEN" in text, ev_files),
          code == M.E_OK and "GATE GREEN" in text
          and "MUTATED" not in text and ev_files is None
          and isinstance(shard_after.get("lastRun"), dict))

    check("rc2 ...and the pointer landed on the phase, naming the run just "
          "recorded - the two halves are asserted together because a recorded "
          "run nothing points at and a pointer at no run are both half-done: %r"
          % (shard_after.get("testEvidence"),),
          shard_after.get("testEvidence", {}).get("status") == "passed"
          and shard_after["testEvidence"]["runId"] in text)

    lines = []
    code = M.main([rmpath, "P1", "--project-dir", recroot, "--reconcile"],
                  out=lines.append)
    check("rc3 reconcile over an already-correct plan moves nothing, says so, "
          "and exits 0 - the repair a refused pointer names has to be safe to "
          "run when nothing is wrong, or nobody will run it: %r"
          % ("\n".join(lines)[:90],),
          code == M.E_OK and "already:" in "\n".join(lines)
          and "moved:" not in "\n".join(lines))

    # --- which attempt the run was, end to end -----------------------------
    # THE FIELD HAD NO WRITER. `_evidence_io.row_for` has always copied `attempt`
    # out of the identity and both renderers have always shown it, while the only
    # thing that ever set it was the demo generator - so every row a user could
    # produce left the column blank and the demo advertised a capability the
    # product did not have. These cases are driven through `main` for that reason:
    # what was missing was the WIRING, and a case against the helper alone would
    # have passed on the broken build.
    evdir = os.path.join(recroot, "docs", "audit", "evidence")
    two = []
    code_two = M.main([rmpath, "P1", "--task", "P1.2", "--project-dir", recroot,
                       "--record"], out=two.append)
    row_two = _task_run(evdir, "P1.2")
    check("at1 a task whose plan RECORDS attempts stamps that number on the row, "
          "beside the `via` no real run could carry it with before: exit=%r %r"
          % (code_two, (row_two.get("taskId"), row_two.get("attempt"),
                        row_two.get("via"))),
          code_two == M.E_OK and row_two.get("taskId") == "P1.2"
          and row_two.get("attempt") == 2 and row_two.get("via") == "cli")

    zero = []
    M.main([rmpath, "P1", "--task", "P1.3", "--project-dir", recroot,
            "--record"], out=zero.append)
    row_zero = _task_run(evdir, "P1.3")
    check("at2 a RECORDED zero is a value and is written as one - the plan takes "
          "this count back down on a reverted increment and on a reset, so a row "
          "reading it as 'surely at least one' would report an attempt the plan "
          "says never happened: %r"
          % (("attempt" in row_zero, row_zero.get("attempt")),),
          row_zero.get("taskId") == "P1.3" and "attempt" in row_zero
          and row_zero["attempt"] == 0)

    none = []
    M.main([rmpath, "P1", "--task", "P1.1", "--project-dir", recroot,
            "--record"], out=none.append)
    row_none = _task_run(evdir, "P1.1")
    check("at3 a task whose plan records NO attempts leaves the field off the "
          "row entirely. Absent means 'the plan does not say how many times this "
          "ran', and a 0 or a 1 invented here would be a claim with no basis - "
          "the failure the whole record exists to prevent: %r" % (sorted(row_none),),
          row_none.get("taskId") == "P1.1" and "attempt" not in row_none)

    check("at4 ...and a PHASE-scope run carries no attempt either, which is the "
          "plan being read correctly rather than a gap: `attempts` is a task "
          "field, so a phase has none to report: %r"
          % (sorted(_phase_run(evdir)),),
          _phase_run(evdir).get("scope") == "phase"
          and "attempt" not in _phase_run(evdir))

    check("ms6 ...and the word reaches a row ON DISK, through `main` and the "
          "writer rather than through a helper called by hand. `true` prints no "
          "summary, so the committed row says `not-knowable` beside a null "
          "count - the state a reader must never meet as 'this gate measured "
          "nothing', and the one a case against the helper alone could not "
          "prove had survived the allow-list: %r"
          % (row_none.get("steps"),),
          [(s.get("ran"), s.get("measured")) for s in row_none.get("steps")]
          == [(None, M.MEASURED_UNKNOWN)])

    # --- which gate ran, end to end -----------------------------------------
    # DRIVEN THROUGH `main` FOR `attempt`'s REASON. `gateSource` is set on the
    # result by `main` and read by `_evidence_io.row_for`, so a case against
    # either half alone passes on a build where the two are not wired together -
    # which is exactly the state `attempt` shipped in for as long as it did.
    #
    # AND THE PAIR IS WHAT MAKES IT A MEASUREMENT. P1.4 declares `gate: ["ok"]`
    # and P1.2 declares nothing, so both runs execute the same entry and record
    # the same `steps`; the rows differ in this field and in nothing else a
    # reader could use. A row that answered "task" for both, or "phase" for
    # both, passes half of this and fails the other.
    own = []
    code_own = M.main([rmpath, "P1", "--task", "P1.4", "--project-dir", recroot,
                       "--record"], out=own.append)
    row_own = _task_run(evdir, "P1.4")
    row_fell_back = _task_run(evdir, "P1.2")
    check("gp1 a task measured by its OWN `tests.gate` records that, and a task "
          "measured by the PHASE's records that instead - two rows whose `steps` "
          "are byte-identical, told apart by the one field that says where the "
          "list came from: exit=%r %r"
          % (code_own, ((row_own.get("taskId"), row_own.get("gateSource")),
                        (row_fell_back.get("taskId"),
                         row_fell_back.get("gateSource")))),
          code_own == M.E_OK
          and row_own.get("gateSource") == "task"
          and row_fell_back.get("gateSource") == "phase"
          and ([s.get("name") for s in row_own.get("steps") or []]
               == [s.get("name") for s in row_fell_back.get("steps") or []]))

    check("gp2 ...and `scope` is NOT that answer, which is why the field exists: "
          "the fallback row says `phase` for the pointer subject while carrying "
          "`taskId`, and the task row says `task` - so one field is answering "
          "two questions and a reader taking it for provenance is reading a "
          "contract about where the POINTER went: %r"
          % ((row_fell_back.get("scope"), row_fell_back.get("taskId")),),
          row_fell_back.get("scope") == "phase"
          and row_fell_back.get("taskId") == "P1.2"
          and row_own.get("scope") == "task")

    check("gp3 THE OTHER DIRECTION, and it is the one that looks vacuous: a "
          "PHASE-scope run with no --task at all still records `phase` rather "
          "than leaving the field off. A writer that only stamped the fallback "
          "would pass gp1 and leave every sign-off run with no provenance at "
          "all: %r" % (_phase_run(evdir).get("gateSource"),),
          _phase_run(evdir).get("gateSource") == "phase"
          and "taskId" not in _phase_run(evdir))

    check("gp4 the SUBJECT is not recorded beside it, because the row can be "
          "read for it: it is the `taskId` when the gate was the task's and the "
          "`phaseId` otherwise. A second field carrying that would be a cached "
          "claim of the kind this ledger refuses everywhere else: %r"
          % (sorted(k for k in row_own if k.startswith(("gate", "subj"))),),
          "subject" not in row_own and "subject" not in row_fell_back)

    # --- the evidence boundary, end to end ---------------------------------
    # THE MID-FLIGHT ADOPTER'S SHAPE, built rather than described: a plan with no
    # `meta.evidenceSince` and an empty ledger, which is every repository the day
    # it upgrades. A FRESH fixture, never `recroot`: that one has recorded runs
    # by now, so a boundary case against it would be reading somebody else's
    # first run as its own.
    bdroot = _harness.fixture_root("run-test-gate-boundary-")
    os.makedirs(os.path.join(bdroot, "docs", "audit", "phases"))
    os.makedirs(os.path.join(bdroot, ".claude"))
    with open(os.path.join(bdroot, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    bdpath = os.path.join(bdroot, "docs", "audit", "audit-plan.json")
    with open(bdpath, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": {"ok": "true"}},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"}]}, fh)
    with open(os.path.join(bdroot, "docs", "audit", "phases", "P1.json"), "w") as fh:
        json.dump({"id": "P1", "title": "one", "status": "in_progress",
                   "testGate": ["ok"], "tasks": [
                       {"id": "P1.1", "title": "t", "status": "in_progress",
                        "files": []}]}, fh)
    _harness.git(None, "init", "-q", bdroot, prefix=_PLAIN_GIT)
    # AND THE FIXTURE IS COMMITTED, for the reason spelled out at `recroot`'s
    # own commit above: an uncommitted fixture is one `?? docs/` line, so a write
    # inside the measurement window moves no porcelain line and bd2 could never
    # go red.
    for arg in (["add", "-A"],
                ["-c", "user.email=t@example.invalid", "-c", "user.name=t",
                 "commit", "-qm", "fixture"]):
        _harness.git(bdroot, *arg, prefix=_PLAIN_GIT)
    bd_before = json.loads(open(bdpath).read())["meta"]

    bd1_lines = []
    bd1_code = M.main([bdpath, "P1", "--project-dir", bdroot, "--record"],
                      out=bd1_lines.append)
    bd1_text = "\n".join(bd1_lines)
    bd_meta = json.loads(open(bdpath).read())["meta"]
    bd_row = _phase_run(os.path.join(bdroot, "docs", "audit", "evidence"))
    check("bd1 a plan with no boundary and no ledger gets one from its FIRST "
          "recorded run: the key names that run, dates it from that run's own "
          "stamp, and carries the sentence that licenses it. Before this, "
          "`no-test-evidence` had no setting for a plan adopted mid-flight - "
          "every task finished before the recorder existed failed a condition "
          "it could not have passed: %r -> %r" % (bd_before, bd_meta.get("evidenceSince")),
          bd1_code == M.E_OK and "evidenceSince" not in bd_before
          and (bd_meta.get("evidenceSince") or {}).get("at") == bd_row["ts"]
          and (bd_meta.get("evidenceSince") or {}).get("runId") == bd_row["runId"]
          and str((bd_meta.get("evidenceSince") or {}).get("basis") or "").strip() != ""
          and "boundary: recording began" in bd1_text)

    check("bd2 ...and the gate STILL reports the tree unchanged, which is the "
          "same boundary rc1 pins one write over: this one touches the INDEX, "
          "the file the run has just described with `git status --porcelain`. "
          "Move it above the post-run snapshot and the runner accuses itself of "
          "the rewrite it exists to catch: green=%r" % ("GATE GREEN" in bd1_text,),
          "GATE GREEN" in bd1_text and "MUTATED" not in bd1_text)

    bd_j = [r for r in _journal_io.read_all(bdroot)
            if r.get("action") == "meta.evidenceSince"]
    check("bd3 the stamp is anchored in the hash chain by a row of its own, "
          "naming both ends. A DETAIL on the row that anchors the RUN would not "
          "do: that row is written before the plan is touched and stays true "
          "whatever happens to it, so hanging a plan-movement claim on it would "
          "put a transition in the chain that had not happened yet: %r"
          % (bd_j[0]["details"] if bd_j else None,),
          len(bd_j) == 1 and bd_j[0]["details"]["field"] == "evidenceSince"
          and bd_j[0]["details"]["from"] is None
          and bd_j[0]["details"]["to"] == (bd_meta.get("evidenceSince") or {}).get("at")
          and bd_j[0]["details"]["runId"] == bd_row["runId"])

    bd2_lines = []
    M.main([bdpath, "P1", "--project-dir", bdroot, "--record"],
           out=bd2_lines.append)
    bd_meta2 = json.loads(open(bdpath).read())["meta"]
    bd_j2 = [r for r in _journal_io.read_all(bdroot)
             if r.get("action") == "meta.evidenceSince"]
    check("bd4 a SECOND recorded run does not move it, says the plan already "
          "states it, and draws no second row. THE ROW COUNT IS THE SEPARATOR "
          "here and the value is not: a writer that re-derived on every run "
          "would compute the same earliest stamp and leave the block looking "
          "untouched, while quietly asserting a transition in the chain each "
          "time (eb19 is where the VALUE tells them apart): %r"
          % (bd_meta2.get("evidenceSince"),),
          bd_meta2.get("evidenceSince") == bd_meta.get("evidenceSince")
          and bd_meta2.get("evidenceSince") is not None and len(bd_j2) == 1
          and "already stated by the plan" in "\n".join(bd2_lines)
          and _phase_run(os.path.join(bdroot, "docs", "audit", "evidence")).get(
              "runId") in "\n".join(bd2_lines)
          and _phase_run(os.path.join(bdroot, "docs", "audit", "evidence")).get(
              "runId") != bd_row["runId"])

    # --- a run that was STOPPED, not answered ------------------------------
    # `cancelled` was a `testEvidence.status` member with NO WRITER: it sat in the
    # schema enum, in both renderers and in two documents listing what gets
    # written, while `run_status` could answer only the four words around it. The
    # cost was not cosmetic - the negative-evidence policy's fourth commit point,
    # the sweep at `/audit:resume`, existed to make an interrupted run durable and
    # had nothing to sweep, because the local write it was meant to sweep was
    # never built.
    def _interrupt_second(_project, command, _timeout=None):
        if "first" in command:
            return 0, "all good\n", {}
        raise KeyboardInterrupt("SIGTERM")

    res_i = M.run_gate(tmp, [("a", "first"), ("b", "second")],
                       runner=_interrupt_second)
    check("ic1 a run a stop signal cut short is `cancelled`, and it carries the "
          "steps that FINISHED and no others - the step that was in flight "
          "reported nothing, so a row for it would be an invented entry in the "
          "one record that exists to be true: %r"
          % ((res_i.get("status"), [st["name"] for st in res_i["steps"]],
              res_i.get("cancelledBy")),),
          res_i.get("status") == M.CANCELLED
          and [st["name"] for st in res_i["steps"]] == ["a"]
          and res_i.get("cancelledBy") == "SIGTERM")

    def _fail_then_interrupt(_project, command, _timeout=None):
        if "first" in command:
            return 1, "boom\n", {}
        raise KeyboardInterrupt("SIGINT")

    res_fi = M.run_gate(tmp, [("a", "first"), ("b", "second")],
                        runner=_fail_then_interrupt)
    check("ic2 THE PRECEDENCE DECISION: a run whose first step FAILED and whose "
          "second was interrupted reads `failed`. A signal does not retract a "
          "measurement that already completed, and spelling a certain red "
          "`cancelled` would downgrade a finding a reader can act on into one "
          "they have to reproduce - the same rule lc4 pins for a timeout. Both "
          "facts survive, one level down: %r"
          % ((res_fi.get("status"), res_fi.get("failed"),
              res_fi.get("cancelledBy")),),
          res_fi.get("status") == "failed" and res_fi.get("failed") == ["a"]
          and res_fi.get("cancelledBy") == "SIGINT")

    def _timeout_then_interrupt(_project, command, timeout=None):
        if "first" in command:
            return -9, "", {"outcome": M.TIMED_OUT, "timeoutSeconds": timeout}
        raise KeyboardInterrupt("SIGINT")

    res_ti = M.run_gate(tmp, [("a", "first"), ("b", "second")],
                        runner=_timeout_then_interrupt)
    check("ic3 ...and a step that TIMED OUT outranks the interrupt too, one "
          "step weaker and for the same reason: a timeout is a finding with a "
          "repair attached (raise the bound, or fix the hang), and `cancelled` "
          "names none - it is a fact about the operator, not about the work: %r"
          % ((res_ti.get("status"), res_ti.get("cancelledBy")),),
          res_ti.get("status") == M.TIMED_OUT
          and res_ti.get("cancelledBy") == "SIGINT")

    def _cannot_then_interrupt(_project, command, _timeout=None):
        if "first" in command:
            return 127, "could not run: no such file\n", {"outcome": M.CANNOT_RUN}
        raise KeyboardInterrupt("SIGINT")

    res_ci = M.run_gate(tmp, [("a", "first"), ("b", "second")],
                        runner=_cannot_then_interrupt)
    check("ic4 ...and so does a runner that never STARTED, which points at "
          "`meta.buildCommands` and at not burning a retry. Every word that "
          "names a repair sits above the one that names none: %r"
          % ((res_ci.get("status"), res_ci.get("cancelledBy")),),
          res_ci.get("status") == M.CANNOT_RUN
          and res_ci.get("cancelledBy") == "SIGINT")

    def _skipped_then_interrupt(_project, command, _timeout=None):
        if "first" in command:
            return 0, ("check yaml.....................Skipped\n"
                       "black.........................Skipped\n"), {}
        raise KeyboardInterrupt("SIGINT")

    res_zi = M.run_gate(tmp, [("a", "pre-commit run --files first.md"),
                              ("b", "second")], runner=_skipped_then_interrupt)
    check("ic5 THE OTHER END OF THAT PRECEDENCE: a completed step reporting "
          "positively zero checks does NOT make an interrupted run `no-checks`. "
          "A zero taken over a TRUNCATED run is not the 'the gate ran and "
          "skipped everything' claim that word makes, and reading it as one "
          "would sign off a gate that never finished: %r"
          % ((res_zi.get("status"), res_zi.get("ranTotal")),),
          res_zi.get("status") == M.CANCELLED and res_zi["ranTotal"] == 0)

    res_ni = M.run_gate(tmp, [("lint", "true")], runner=_quiet)
    check("ic6 SECOND DIRECTION, and it is the case that looks vacuous: a run "
          "NOTHING stopped reports `cancelledBy` None and a real tree "
          "comparison. It passes on the build that has no interrupt path at "
          "all, and it is the only case that fails when the interrupt arm "
          "becomes unconditional: %r"
          % ((res_ni.get("cancelledBy"), res_ni.get("status"),
              res_ni.get("treeMutated")),),
          res_ni.get("cancelledBy") is None
          and res_ni.get("status") == "passed"
          and res_ni.get("treeMutated") == [])

    check("ic7 ON AN INTERRUPT THE TREE COMPARISON IS NOT MADE EITHER, and the "
          "value is None and not `[]`. `[]` is the one value that means KNOWN "
          "CLEAN, and a killed child may still have been writing - this "
          "repository has conflated null with empty three times and this is the "
          "fourth place it could have: %r"
          % ((res_i.get("treeMutated"), res_i.get("treeBasis")),),
          res_i.get("treeMutated") is None and res_i.get("treeMutated") != []
          and "interrupted" in (res_i.get("treeBasis") or ""))

    def _interrupt_unnamed(_project, _command, _timeout=None):
        raise KeyboardInterrupt()

    res_un = M.run_gate(tmp, [("a", "first")], runner=_interrupt_unnamed)
    check("ic8 an interrupt carrying no name still says so rather than writing "
          "`cancelled` with nothing beside it. `run_gate` is a library function, "
          "so a caller that never armed the handlers meets Python's own bare "
          "KeyboardInterrupt - and a status whose basis is missing must say THAT "
          "is what is missing: %r" % (res_un.get("cancelledBy"),),
          res_un.get("status") == M.CANCELLED
          and res_un.get("cancelledBy") == M.UNNAMED_SIGNAL)

    check("ic9 ...and that run has NO steps at all, which is where the status "
          "has to come from `cancelledBy` rather than from a step's `outcome`: "
          "an interrupt lands on this process, not on one command, so there is "
          "nothing for it to hang off: %r" % (res_un.get("steps"),),
          res_un.get("steps") == [])

    def _explodes(_project, _command, _timeout=None):
        raise MemoryError("not an interrupt")

    _ok_mem, _mem = _harness.attempt(M.run_gate, tmp, [("a", "first")],
                                     runner=_explodes)
    check("ic10 ...and something that is NOT an interrupt still escapes. The "
          "catch is `KeyboardInterrupt` and not `BaseException` on purpose: "
          "`_shell`'s wide arm is doing TEARDOWN, which every escape owes, while "
          "this one assigns a MEANING, and calling a MemoryError `cancelled` "
          "would be the silent mislabel the rest of this file exists to end: %r"
          % (_mem,),
          _ok_mem is False and "MemoryError" in str(_mem))

    rl = []
    code_i = M.render(res_i, out=rl.append)
    rtext = "\n".join(rl)
    check("ic11 render REFUSES a cancelled run, and the refusal is the point: "
          "with no failed step and no mutation this run is exit 0 everywhere "
          "else, so a missing arm here spells a stopped gate GREEN: exit=%r %r"
          % (code_i, rtext[:60]),
          code_i == M.E_FAIL and "GATE CANCELLED" in rtext
          and "GATE GREEN" not in rtext and "SIGTERM" in rtext)

    check("ic12 ...and it says the row is written locally and committed by "
          "nobody. Git belongs to the orchestrator: a commit made while stopping "
          "is a half-made one nobody reviewed, on the one path where nobody is "
          "going to look - so the sentence names the sweep that makes it durable "
          "instead: %r" % (rtext[-90:],),
          "committed by nobody" in rtext
          and "commit-task-work.py --state" in rtext
          and "/audit:resume" in rtext)

    rl2 = []
    M.render(res_fi, out=rl2.append)
    check("ic13 ...and a run that FAILED and was also stopped prints BOTH "
          "sentences, from the fact rather than from the status word. "
          "Precedence gives `failed` the one word; a reader who saw only that "
          "would believe the remaining steps had their say: %r"
          % ("\n".join(rl2)[:70],),
          "GATE RED" in "\n".join(rl2) and "GATE CANCELLED" in "\n".join(rl2))

    # --- the handlers that make a signal reachable at all ------------------
    # `_spawn_kwargs` detaches every step into a session of its own, so a
    # terminal's Ctrl-C arrives HERE and at nothing else - its docstring has named
    # "the handler in `main`" as the other half of that trade since before one
    # existed. SIGTERM had no default that could stand in: with no handler the
    # interpreter dies, the detached group outlives it, and the run leaves neither
    # a record nor a stopped child.
    def _fires(handler, sig):
        """What the installed handler raises, as a word.

        NOT `_harness.attempt`: that catches `Exception`, and the whole point of
        raising a `KeyboardInterrupt` is that it is a `BaseException` and travels
        past every such arm between the handler and `run_gate`. Caught here by the
        name the production code catches it by.
        """
        try:
            handler(sig, None)
        except KeyboardInterrupt as exc:
            return str(exc)
        return "no interrupt raised"

    before_int = signal.getsignal(signal.SIGINT)
    before_term = signal.getsignal(signal.SIGTERM)
    armed = M._arm_interrupt()
    try:
        during_int = signal.getsignal(signal.SIGINT)
        during_term = signal.getsignal(signal.SIGTERM)
        _raised_i = _fires(during_int, signal.SIGINT)
        _raised_t = _fires(during_term, signal.SIGTERM)
    finally:
        M._disarm_interrupt(armed)
    check("ia1 arming installs a handler for each stop signal and disarming puts "
          "back exactly what it displaced - `main` is a function the suites drive "
          "many times in one process, so a handler left behind outlives its run: "
          "%r" % ((during_int is not before_int,
                   signal.getsignal(signal.SIGINT) is before_int),),
          during_int is not before_int and during_term is not before_term
          and signal.getsignal(signal.SIGINT) is before_int
          and signal.getsignal(signal.SIGTERM) is before_term)

    check("ia2 ...and each handler raises an interrupt NAMING its own signal. "
          "Both ends are asserted because a handler stuck on one word is half "
          "right and wholly useless - the name is the whole of a cancelled row's "
          "basis: %r vs %r" % (_raised_i, _raised_t),
          _raised_i == "SIGINT" and _raised_t == "SIGTERM")

    M._disarm_interrupt([(signal.SIGTERM, None)])
    restored = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, before_term)
    check("ia3 a displaced handler of None is restored as the DEFAULT rather "
          "than handed back: None is what `getsignal` answers for a handler that "
          "was not set from Python, and `signal.signal(sig, None)` is a "
          "TypeError - which would take the whole run down inside a `finally`: %r"
          % (restored,),
          restored == signal.SIG_DFL)


def _real_interrupt_cases(check):
    """The real-interrupt block where a signal can be delivered, and the seven
    cases that say why they did not run where one cannot."""
    # --- a REAL signal, through a real process tree -------------------------
    # THE MECHANISM, NOT THE PLATFORM'S NAME, IS WHAT DECIDES. These cases put
    # the one question the `runner` seam cannot: whether a signal SENT TO THIS
    # PROGRAM arrives at `run_gate` as an interrupt. Sending it needs `os.kill`
    # to be signal delivery, and where `signal.CTRL_C_EVENT` exists it is not:
    # python documents `os.kill` there as generating a console-control event for
    # that value and CTRL_BREAK_EVENT, and as terminating the target through
    # TerminateProcess for every other value - so `os.kill(child, SIGINT)` would
    # KILL the run rather than interrupt it, and there would be no interrupted
    # run to record. CTRL_BREAK is not the way round it either: it reaches the
    # child as SIGBREAK, which `main` does not arm and cannot, since the row it
    # writes is the row a SIGINT and a SIGTERM produce.
    #
    # So the cases skip, and say so. Weakening them into something that passes
    # on both would mean asserting a `cancelled` row nothing cancelled.
    if SENDS_REAL_SIGNALS:
        _interrupt_cases(check)
    else:
        for _id, _asserts in (
                ("is1", "a real SIGINT mid-step lands a `cancelled` row"),
                ("is2", "the row carries the step that finished"),
                ("is3", "`treeMutated` is null with the race named"),
                ("is4", "the torn-down group takes the grandchild with it"),
                ("is5", "the process exits saying it was cancelled"),
                ("is6", "nothing was committed while stopping"),
                ("is7", "the plan pointer names the cancelled run")):
            _harness.skip(
                check, _id,
                "%s - and no signal can be DELIVERED to a child here: `os.kill` "
                "terminates the target for every value but the two console "
                "events, so there would be no interrupted run to look at"
                % (_asserts,),
                console_events() and signal.SIGINT not in console_events())


NESTED_GATE_CLAUSE = ("nested project - a gate rewriting a declared file is "
                      "owned and refused; dirt outside the declared files is "
                      "foreign")


def _nested_gate_cases(check):
    """A real `git init` with the project at `member/`: `git status` names the
    checkout's paths, the work declares the project's."""
    root = os.path.realpath(_harness.fixture_root("run-test-gate-member-"))
    proj = os.path.join(root, "member")
    os.makedirs(os.path.join(proj, "src"))
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    with open(os.path.join(proj, "src", "mine.ts"), "w") as fh:
        fh.write("mine\n")
    for arg in (["add", "-A"],
                ["-c", "user.email=fixture@example.com", "-c", "user.name=Fixture",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)

    def _rewrites_own_subject(project, _command, _timeout=None):
        with open(os.path.join(project, "src", "mine.ts"), "w") as fh:
            fh.write("rewritten by the gate\n")
        return 0, "Tests:       2 passed, 2 total\n", {}

    res = M.run_gate(proj, [("test", "npx jest")], runner=_rewrites_own_subject,
                     owns=["src/mine.ts"])
    lines = []
    code = M.render(res, out=lines.append)
    check("ng1 %s (the gate's rewrite of the declared file is owned, so the run "
          "refuses: %r)" % (NESTED_GATE_CLAUSE,
                            (res["treeMutatedOwned"], res["treeMutatedForeign"],
                             code)),
          code == M.E_FAIL and res["treeMutatedForeign"] == []
          and len(res["treeMutatedOwned"]) == 1
          and "GATE MUTATED THE TREE" in "\n".join(lines))

    os.makedirs(os.path.join(proj, "other"))
    with open(os.path.join(proj, "other", "sib.ts"), "w") as fh:
        fh.write("a sibling's\n")
    before = _tree_stamp.porcelain(proj)
    foreign, basis = M.dirty_outside(before, ["src/mine.ts"])
    check("ng2 %s (dirt at run start: the declared file is the work's own and "
          "the sibling's file is foreign: %r)"
          % (NESTED_GATE_CLAUSE, (foreign, basis)),
          foreign is not None and len(foreign) == 1
          and foreign[0].endswith("other/sib.ts"))

    # A member tree's own records, git-root-relative, against the listing its
    # tree prints from the project's directory.
    os.makedirs(os.path.join(proj, "docs", "audit"))
    with open(os.path.join(proj, "docs", "audit", "audit-plan.json"), "w") as fh:
        fh.write("{}\n")
    changed, why = M.task_changed_paths(
        proj, ["src/mine.ts"], True,
        records=["member/docs/audit/audit-plan.json", "member/other"])
    check("ng3 %s (a member tree's changed paths leave its git-root-relative "
          "records out and keep the declared work: %r)"
          % (NESTED_GATE_CLAUSE, (changed, why)),
          why is None and changed == ["src/mine.ts"])


def _no_verdict_cases(check):
    """A step that never answered, a jest suite that never ran, and whose gate
    graded the work.

    THE FIXTURES ARE CAPTURED OUTPUT (see the block above `_step`), because the
    readers under test match shapes and a fixture written beside them would
    share their assumption. The second direction is here for every rule: a
    runner that printed its own end-of-run report keeps its red whatever else
    its output says, and a jest run with one real failure beside a killed
    worker stays a verdict.
    """
    def _obs(code, text, command="gate"):
        return M.observed_step("gate", command, code, text, {}, 1)

    # --- a non-zero exit with no report and a could-not-run signature -------
    shells = [(label, _obs(127, text)) for label, text in (
        ("sh", SH_NOT_FOUND), ("dash", DASH_NOT_FOUND), ("zsh", ZSH_NOT_FOUND),
        ("bash", BASH_NOT_FOUND))]
    check("nv1 each shell's own `not found` diagnostic, at exit 127 with no "
          "report after it, is `could-not-run` with a basis naming what was "
          "read - the spelling differs per shell and every one was captured: %r"
          % ([(label, st.get("outcome")) for label, st in shells],),
          all(st.get("outcome") == M.CANNOT_RUN
              and "127" in (st.get("outcomeBasis") or "")
              for _label, st in shells))

    bare = _obs(127, "")
    chose = _obs(127, "custom tool: refusing, exit 127 is my own answer\n")
    other = _obs(1, SH_NOT_FOUND)
    check("nv2 SECOND DIRECTION: 127 with no diagnostic is a code the command "
          "CHOSE, so it keeps its red - reading the category out of the number "
          "would let any child claim it by exiting 127 - and the diagnostic "
          "beside a DIFFERENT code is a script that carried on and answered: %r"
          % ((bare.get("outcome"), chose.get("outcome"), other.get("outcome")),),
          bare.get("outcome") is None and chose.get("outcome") is None
          and other.get("outcome") is None)

    vit = _obs(1, VITEST_NO_FILES, "vitest run src/a.ts")
    check("nv3 vitest's `No test files found` is `could-not-run`: the filter "
          "selected nothing, so no test was asked anything, and a red would "
          "grade the work on a question nobody put: %r"
          % ((vit.get("outcome"), vit.get("outcomeBasis")),),
          vit.get("outcome") == M.CANNOT_RUN
          and "No test files found" in (vit.get("outcomeBasis") or ""))

    counted = _obs(127, MOCHA_MIN + SH_NOT_FOUND, "mocha")
    passing_vitest = _obs(0, VITEST_NO_FILES)
    check("nv4 `reached_a_verdict` STAYS THE GUARD: a runner whose report is "
          "in the output has spoken for its exit code, so a signature printed "
          "beside that report grades nothing - and an exit of 0 is never "
          "reclassified at all: %r"
          % ((counted.get("outcome"), passing_vitest.get("outcome")),),
          counted.get("outcome") is None
          and passing_vitest.get("outcome") is None)

    # --- overlap is asked only of steps that reached a verdict --------------
    def _canned(outputs):
        queue = list(outputs)

        def _runner(_project, _command, _timeout):
            code, text = queue.pop(0)
            return code, text, {}
        return _runner

    root = _harness.fixture_root("run-test-gate-noverdict-")
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    res_sh = M.run_gate(root, [("lint,format,typecheck,test",
                                "lint,format,typecheck,test")],
                        runner=_canned([(127, SH_NOT_FOUND)]),
                        owns=["src/a.ts"])
    sh_lines = []
    M.render(res_sh, out=sh_lines.append)
    sh_text = "\n".join(sh_lines)
    check("nv5 THE FIELD REPORT'S RUN: a comma-joined entry the shell could "
          "not find is GATE COULD NOT RUN, not GATE RED, and `/bin/sh` from "
          "its diagnostic is not read as a path the run printed - so there is "
          "no NO OVERLAP either, only the sentence that no step answered: %r"
          % ((res_sh["status"], res_sh["overlap"], sh_text[-160:]),),
          res_sh["status"] == M.CANNOT_RUN
          and "GATE COULD NOT RUN" in sh_text
          and "GATE RED" not in sh_text
          and "NO OVERLAP" not in sh_text
          and "/bin/sh" not in (res_sh["coverageBasis"] or "")
          and res_sh["overlap"] is None
          and "no step reached a verdict" in (res_sh["coverageBasis"] or ""))

    res_mix = M.run_gate(root, [("broken", "broken"), ("unit", "jest")],
                         runner=_canned([(127, SH_NOT_FOUND),
                                         (0, " PASS  src/a.test.ts\n"
                                             "Tests:       3 passed, 3 total\n")]),
                         owns=["src/a.ts"])
    check("nv6 ALLOW: a step that DID answer beside one that did not still "
          "carries the coverage question, from its own output only: %r"
          % ((res_mix["overlap"], res_mix["coverageBasis"]),),
          res_mix["overlap"] == ["src/a.ts"]
          and "/bin/sh" not in (res_mix["coverageBasis"] or ""))

    # --- jest: a failed-to-run names its suite, its reason, and its signal --
    named_mix, _basis_mix = M.failing_lines(JEST_KILLED_AND_RED,
                                            _ev_io.MAX_FAILING)
    check("jf1 a `Test suite failed to run` is PAIRED with the `FAIL <path>` "
          "above it and its first reason line, so the failure names WHICH "
          "suite and WHY - the bare heading named neither, and an ordinary "
          "assertion bullet beside it is unchanged: %r" % (named_mix,),
          len(named_mix) == 2 and named_mix[0] == "f"
          and named_mix[1].startswith("(signal=SIGSEGV) " + JEST_KILLED_SUITE
                                      + ": Test suite failed to run - A jest "
                                      "worker process"))

    killed = _obs(1, JEST_WORKER_KILLED, "jest")
    check("jf2 EVERY failure a killed worker: `could-not-run`, the signal "
          "named, and the basis says the channel was jest's own report - exit "
          "1 carries no signal at all, so the code could never have said it: %r"
          % ((killed.get("outcome"), killed.get("signal"),
              killed.get("signalBasis")),),
          killed.get("outcome") == M.CANNOT_RUN
          and killed.get("signal") == "SIGSEGV"
          and "jest" in (killed.get("signalBasis") or "")
          and JEST_KILLED_SUITE in (killed.get("signalBasis") or ""))

    mixed = _obs(1, JEST_KILLED_AND_RED, "jest")
    check("jf3 SECOND DIRECTION: one real assertion failure beside the kill "
          "is a VERDICT, so the step stays failed - and its failing list names "
          "both, the assertion and the killed suite with its signal: %r"
          % ((mixed.get("outcome"), mixed.get("failing")),),
          mixed.get("outcome") is None and mixed.get("signal") is None
          and any(JEST_KILLED_SUITE in f and "SIGSEGV" in f
                  for f in (mixed.get("failing") or []))
          and "f" in (mixed.get("failing") or []))

    unparse = _obs(1, JEST_UNPARSEABLE, "jest")
    check("jf4 a suite that failed to run with NO signal is not read as a "
          "kill: it names its path and reason, and carries no `signal`: %r"
          % ((unparse.get("signal"), unparse.get("failing")),),
          unparse.get("signal") is None
          and unparse.get("failing") == [
              "src/features/projects/syntax.test.js: Test suite failed to run"
              " - Jest encountered an unexpected token"])

    colored = JEST_WORKER_KILLED.replace(
        "FAIL src/features/projects/create",
        "\x1b[0m\x1b[7m\x1b[1m\x1b[31m FAIL \x1b[39m\x1b[22m\x1b[27m\x1b[0m "
        "\x1b[2msrc/features/projects/\x1b[22m\x1b[1mcreate")
    colored_named, _cb = M.failing_lines(colored, _ev_io.MAX_FAILING)
    check("jf5 jest's COLOURED header (FORCE_COLOR through a pipe) pairs the "
          "same way - the escapes are jest's chalk calls around ` FAIL ` and "
          "around the dirname, and they are not part of the path: %r"
          % (colored_named,),
          len(colored_named) == 1
          and colored_named[0].startswith("(signal=SIGSEGV) "
                                          + JEST_KILLED_SUITE + ": "))

    res_jest = M.run_gate(root, [("test", "jest")],
                          runner=_canned([(1, JEST_WORKER_KILLED),
                                          (1, JEST_WORKER_KILLED)]),
                          owns=["src/features/projects/list.ts"])
    jrow = _ev_io.row_for(root, res_jest, "task",
                          {"phaseId": "P1", "taskId": "P1.1"},
                          {"runId": "run-jest", "ts": "2026-09-25T00:00:00Z"})
    row_failing = " ".join(f for st in jrow.get("steps") or []
                           for f in (st.get("failing") or []))
    check("jf6 ...and the EVIDENCE ROW carries both: the suite path and the "
          "signal are in the failing record a reader opens a week later, and "
          "the run is `could-not-run` rather than `failed`: %r"
          % ((jrow.get("status"), row_failing[:120]),),
          jrow.get("status") == M.CANNOT_RUN
          and JEST_KILLED_SUITE in row_failing
          and "SIGSEGV" in row_failing)

    # --- the repeat's first line says how to re-measure ---------------------
    rep_lines = []
    M.render_reuse(M.reused_result({"key": "k", "basis": "b"},
                                   {"runId": "r1", "ts": "t", "status": "failed",
                                    "failed": ["test"]}, 0),
                   out=rep_lines.append)
    check("rb1 a repeated verdict's FIRST line carries `--no-reuse`: a reader "
          "who stops at the banner is the one who needs the way back to a "
          "measurement, and the red it repeats is still printed under it: %r"
          % (rep_lines[0][:90],),
          rep_lines[0].startswith("GATE VERDICT REUSED")
          and "--no-reuse" in rep_lines[0]
          and "GATE RED: test" in rep_lines)

    # --- a task gate much wider than the task -------------------------------
    suites = ["src/features/projects/s%02d.test.ts" % i for i in range(12)]
    declared = ["src/features/projects/s00.ts", suites[0]]
    _o, wide = M.coverage(declared, set(suites), task_scope=True)
    check("br1 under --task, a run naming suites the task does not declare "
          "adds ONE breadth clause with both counts - the suites the run "
          "named and the files the task declares - and refuses nothing: %r"
          % (wide[-200:],),
          wide.count("breadth:") == 1
          and "12 suite path(s)" in wide and "2 file(s)" in wide
          and "11 of them" in wide)
    _o, phase_wide = M.coverage(declared, set(suites))
    _o, narrow = M.coverage(declared, set(suites[:1]), task_scope=True)
    check("br2 ALLOW, both ways: at phase scope the question is not asked, and "
          "a task whose run named only its own suite hears nothing about "
          "breadth: %r" % (("breadth:" in phase_wide, "breadth:" in narrow),),
          "breadth:" not in phase_wide and "breadth:" not in narrow)
    _o, subject = M.coverage(["src/features/projects/s03.ts"],
                             set(suites[3:4]), task_scope=True)
    check("br3 ALLOW: a suite NAMED AFTER a declared file is that file's test "
          "and not breadth - `_subject_of` already relates the two: %r"
          % (subject[-80:],),
          "breadth:" not in subject)

    # --- whose gate graded the work, printed where the verdict is read ------
    # Echoed as BYTES, and the file written as UTF-8: the output carries jest's
    # bullet, which a text stream on a legacy code page cannot encode.
    say = os.path.join(root, "say.py")
    with open(say, "w") as fh:
        fh.write("import sys\n"
                 "if len(sys.argv) > 3:\n"
                 "    open(sys.argv[3], 'w').close()\n"
                 "sys.stdout.buffer.write(open(sys.argv[1], 'rb').read())\n"
                 "raise SystemExit(int(sys.argv[2]))\n")
    red_out = os.path.join(root, "red.txt")
    with open(red_out, "w", encoding="utf-8") as fh:
        fh.write(" FAIL  src/sibling.test.ts\n  ● sibling > regressed\n\n"
                 "Tests:       1 failed, 4 passed, 5 total\n")
    ran_marker = os.path.join(root, "phase-gate-ran")
    mp = os.path.join(root, "audit-plan.json")
    with open(mp, "w") as fh:
        json.dump({"meta": {"version": 2, "buildCommands": {
            "suite": _step(sys.executable, say, red_out, "1", ran_marker),
            "own": _step(sys.executable, say, red_out, "1")}},
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "testGate": ["suite"], "tasks": [
                            {"id": "P1.1", "title": "docs", "status":
                             "in_progress", "files": ["docs/guide.md"],
                             "tests": {"mode": "gate-only", "add": [],
                                       "gate": [], "gateBasis": "cleared"}},
                            {"id": "P1.2", "title": "src", "status":
                             "in_progress", "files": ["src/a.ts"]},
                            {"id": "P1.3", "title": "own", "status":
                             "in_progress", "files": ["src/b.ts"],
                             "tests": {"mode": "gate-only", "add": [],
                                       "gate": ["own"]}}]}]}, fh)
    # A COMMITTED REPOSITORY, as every project the gate measures is: a task
    # graded by its own gate is asked what its change touched, and a tree git
    # cannot answer for widens the run to the phase gate - which is not the
    # question these cases put.
    for arg in (["init", "-q"], ["add", "--", "."],
                ["-c", "user.email=fixture@example.com", "-c", "user.name=Fixture",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)

    def _main(*extra):
        lines = []
        code = M.main([mp, "P1", "--project-dir", root, "--no-reuse"]
                      + list(extra), out=lines.append)
        return code, lines

    c_code, c_lines = _main("--task", "P1.1")
    c_text = "\n".join(c_lines)
    check("gb1 a CLEARED task gate is EMPTY at task scope: the phase's suite "
          "does not run, the line names the TASK rather than the phase, and it "
          "says what does still grade it: %r" % (c_text[:160],),
          c_code == M.E_OK and "EMPTY gate" in c_text
          and "P1.1" in c_text and "GATE" not in c_text
          and "command(s)" not in c_text
          and not os.path.exists(ran_marker))

    f_code, f_lines = _main("--task", "P1.2")
    pre = [ln for ln in f_lines if ln.startswith("[run-test-gate]")]
    banner = [i for i, ln in enumerate(f_lines) if ln.startswith("GATE RED:")]
    check("gb2 a task borrowing the PHASE'S gate says so twice: the preamble "
          "names the task and the phase, and a `graded by:` line sits directly "
          "under the banner - which is left exactly `GATE RED: suite`, the "
          "literal the orchestrator keys on: %r"
          % ((pre, [f_lines[i:i + 2] for i in banner]),),
          f_code == M.E_FAIL and len(pre) == 1
          and "P1.2" in pre[0] and "P1" in pre[0].replace("P1.2", "")
          and len(banner) == 1 and f_lines[banner[0]] == "GATE RED: suite"
          and f_lines[banner[0] + 1].strip().startswith("graded by:")
          and "phase P1" in f_lines[banner[0] + 1])

    o_code, o_lines = _main("--task", "P1.3")
    o_banner = [i for i, ln in enumerate(o_lines) if ln.startswith("GATE RED:")]
    check("gb3 ...and a task graded by its OWN gate says that instead, so the "
          "line is never read as a fallback it was not: %r"
          % ([o_lines[i:i + 2] for i in o_banner],),
          o_code == M.E_FAIL and len(o_banner) == 1
          and o_lines[o_banner[0]] == "GATE RED: own"
          and "P1.3's own" in o_lines[o_banner[0] + 1]
          and "phase" not in o_lines[o_banner[0] + 1])

    p_code, p_lines = _main()
    check("gb4 ALLOW: a phase-scope run has no task to contrast, so it prints "
          "no `graded by:` line - the preamble already names the phase: %r"
          % ([ln for ln in p_lines if "graded by" in ln],),
          p_code == M.E_FAIL
          and not any("graded by" in ln for ln in p_lines))

    e_code, e_lines = _on_legacy_codec(lambda: _main("--task", "P1.2"))
    e_text = "\n".join(e_lines)
    check("gb6 on a child stream that cannot spell jest's bullet, the gate still "
          "reads the runner's own output - the bullet's title reaches the "
          "report and no encode traceback stands in for it: %r"
          % ([ln for ln in e_lines if "regressed" in ln or "Error" in ln],),
          e_code == M.E_FAIL and "sibling > regressed" in e_text
          and "UnicodeEncodeError" not in e_text)

    # --- the breadth clause, end to end ---------------------------------------
    # `coverage()` is pinned directly by br1-br3; these pin that `main` hands it
    # `task_scope` at all, which is a keyword a merge can drop without any of
    # those going red.
    wide_suites = ["src/features/projects/s%02d.test.ts" % i for i in range(12)]
    wide_out = os.path.join(root, "wide.txt")
    with open(wide_out, "w") as fh:
        fh.write("".join(" PASS  %s\n" % s for s in wide_suites)
                 + "Tests:       12 passed, 12 total\n")
    wide_mp = os.path.join(root, "wide-plan.json")
    with open(wide_mp, "w") as fh:
        json.dump({"meta": {"version": 2, "buildCommands": {
            "wide": _step(sys.executable, say, wide_out, "0")}},
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "testGate": ["wide"], "tasks": [
                            {"id": "P1.1", "title": "one suite's worth",
                             "status": "in_progress",
                             "files": ["src/features/projects/s00.ts",
                                       wide_suites[0]]}]}]}, fh)

    def _wide(*extra):
        lines = []
        M.main([wide_mp, "P1", "--project-dir", root, "--no-reuse"]
               + list(extra), out=lines.append)
        return "\n".join(lines)
    at_task = _wide("--task", "P1.1")
    at_phase = _wide()
    check("br4 `main` under --task asks the breadth question: a run naming "
          "suites the task neither declares nor is named after prints exactly "
          "ONE `breadth:` clause: %r" % (at_task.count("breadth:"),),
          at_task.count("breadth:") == 1)
    check("br5 ...and the same run at phase scope prints none, so the clause is "
          "the task scope's and not the run's: %r"
          % (at_phase.count("breadth:"),),
          at_phase.count("breadth:") == 0 and "wide" in at_phase)


def _empty_and_retry_cases(check):
    """An EMPTY answer is a recorded one, a jest kill is retried on the terms
    the retry was built for, and the signal survives the row's cut.

    A FUNCTION SO THE BLOCK CAN BE NAMED: the fixture is a real repository with
    a real manifest and a real `audit-status` read of it.
    """
    def _obs(code, text, command="gate"):
        return M.observed_step("gate", command, code, text, {}, 1)

    cmd = _obs(9009, CMD_NOT_RECOGNIZED)
    cmd1 = _obs(1, CMD_NOT_RECOGNIZED)
    check("nv7 cmd.exe's wording is NOT read, at either exit code: nothing here "
          "captured it, and an unanchored phrase at exit 1 would excuse a real "
          "windows failure as infrastructure: %r"
          % ((cmd.get("outcome"), cmd1.get("outcome")),),
          cmd.get("outcome") is None and cmd1.get("outcome") is None)

    # --- the signal is the FIRST thing in the entry -------------------------
    long_suite = ("packages/storefront-admin/src/features/projects/"
                  "duplicate-detection/__tests__/"
                  "create-project-duplicate-title.e2e.test.tsx")
    long_text = JEST_WORKER_KILLED.replace(JEST_KILLED_SUITE, long_suite)

    def _canned(outputs, seen=None):
        queue = list(outputs)

        def _runner(_project, command, _timeout):
            if seen is not None:
                seen.append(command)
            code, text = queue.pop(0)
            return code, text, {}
        return _runner

    root = _harness.fixture_root("run-test-gate-empty-")
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    res_long = M.run_gate(root, [("test", "jest")],
                          runner=_canned([(1, long_text), (1, long_text)]),
                          owns=["src/a.ts"])
    lrow = _ev_io.row_for(root, res_long, "task",
                          {"phaseId": "P1", "taskId": "P1.1"},
                          {"runId": "run-long", "ts": "2026-09-25T00:00:00Z"})
    lfail = [f for st in lrow.get("steps") or [] for f in st.get("failing") or []]
    check("jf7 a suite path past a hundred characters still leaves SIGSEGV in "
          "the committed row: the row keeps each line only up to the journal's "
          "value cap, so the signal is the entry's FIRST word, not its middle: %r"
          % (lfail,),
          len(long_suite) > 100 and len(lfail) == 1
          and lfail[0].startswith("(signal=SIGSEGV) ")
          and "SIGSEGV" in lfail[0])

    # --- a jest-reported kill is retried at a lowered bound -----------------
    seen = []
    res_retry = M.run_gate(root, [("test", "jest --maxWorkers=4")],
                           runner=_canned([(1, JEST_WORKER_KILLED),
                                           (0, " PASS  src/a.test.ts\n"
                                               "Tests:       3 passed, 3 total\n")],
                                          seen),
                           owns=["src/a.ts"])
    rstep = res_retry["steps"][0]
    check("jr1 A WORKER jest reports killed is the case the retry was built for "
          "- a parallel suite bounded by memory per worker - so the step is run "
          "once more at half the declared bound, and the row says so: %r"
          % ((seen, rstep.get("retriedAfterSignal"), rstep.get("retryBasis")),),
          seen == ["jest --maxWorkers=4", "jest --maxWorkers=2"]
          and rstep.get("retriedAfterSignal") == "SIGSEGV"
          and "from 4 to 2" in (rstep.get("retryBasis") or "")
          and res_retry["status"] == "passed")

    # --- the EMPTY answer, recorded and read back ----------------------------
    os.makedirs(os.path.join(root, "docs", "audit"))
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    say = os.path.join(root, "say.py")
    with open(say, "w") as fh:
        fh.write("import sys\nsys.stdout.write(sys.argv[1])\n"
                 "raise SystemExit(int(sys.argv[2]))\n")
    mp = os.path.join(root, "docs", "audit", "audit-plan.json")

    def _plan(phase_gate):
        cleared = {"mode": "gate-only", "add": [], "gate": [],
                   "gateBasis": "cleared"}
        plan = {"meta": {"version": 2, "evidenceSince": {"at": "2026-01-01T00:00:00Z"},
                         "buildCommands": {
                             "suite": _step(sys.executable, say, "ok", "0"),
                             "zero": _step(sys.executable, say,
                                           "Tests:       0 total", "0")}},
                "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                            "desiredOutcome": "p", "testGate": phase_gate,
                            "tasks": [
                                {"id": "P1.1", "title": "docs",
                                 "status": "in_progress", "files": ["d.md"],
                                 "tests": cleared},
                                {"id": "P1.4", "title": "zero",
                                 "status": "in_progress", "files": ["z.py"],
                                 "tests": {"mode": "gate-only", "add": [],
                                           "gate": ["zero"]}}]}],
                "fileIndex": {"d.md": ["P1.1"], "z.py": ["P1.4"]}, "bugs": []}
        with open(mp, "w") as fh:
            json.dump(plan, fh, indent=2)

    def _main(*extra):
        lines = []
        code = M.main([mp, "P1", "--project-dir", root, "--no-reuse"]
                      + list(extra), out=lines.append)
        return code, lines

    _plan(["suite"])
    e_code, e_lines = _main("--task", "P1.1", "--record")
    with open(mp) as fh:
        plan = json.load(fh)
    t11 = plan["phases"][0]["tasks"][0]
    evdir = os.path.join(root, "docs", "audit", "evidence")
    rows = _recorded_rows(evdir)
    check("ce1 a cleared task's EMPTY answer under --record is RECORDED: an "
          "`empty-gate` row and a pointer the plan carries, the one word the "
          "enum has for 'no gate was configured' - so a reader never has to "
          "read a missing answer as missing evidence: %r"
          % ((e_code, [r.get("status") for r in rows],
              (t11.get("testEvidence") or {}).get("status")),),
          e_code == M.E_OK and len(rows) == 1
          and rows[0].get("status") == "empty-gate"
          and rows[0].get("taskId") == "P1.1" and rows[0].get("steps") == []
          and (t11.get("testEvidence") or {}).get("status") == "empty-gate")

    t11["status"] = "done"
    t11["completedAt"] = "2026-09-25T12:00:00Z"
    t11["commit"] = "0" * 40
    with open(mp, "w") as fh:
        json.dump(plan, fh, indent=2)
    status_mod = _loader.load_script("audit-status.py", "ast_ce")
    buf = _io.StringIO()
    with _ctx.redirect_stdout(buf):
        s_code = status_mod.main([mp, "--gate", "--fail-on",
                                  "no-test-evidence"])
    check("ce2 THE REPRO: a done task whose gate was cleared no longer fails "
          "`audit-status --gate --fail-on no-test-evidence` - its pointer is "
          "the recorded EMPTY answer, not an absence the repair text could "
          "never fix: exit=%r %r" % (s_code, buf.getvalue()[-160:]),
          s_code == 0 and "GATE PASSED: no-test-evidence" in buf.getvalue()
          and "GATE FAILED" not in buf.getvalue())

    j_code, j_lines = _main("--task", "P1.1", "--json")
    try:
        j_obj = json.loads("\n".join(j_lines))
    except ValueError:
        j_obj = None
    check("ce3 ...and under --json the EMPTY answer is a JSON object, never a "
          "prose line a machine reader cannot parse: %r" % (j_lines[:1],),
          j_code == M.E_OK and isinstance(j_obj, dict)
          and j_obj.get("status") == "empty-gate")

    _plan([])
    n_code, n_lines = _main("--task", "P1.1")
    n_text = "\n".join(n_lines)
    check("ce4 a cleared task in a phase whose gate is EMPTY too is graded by "
          "NOTHING, and the line says review alone rather than pointing at a "
          "phase gate that does not exist: %r" % (n_text[:200],),
          n_code == M.E_OK and "review alone" in n_text
          and "testGate at sign-off is what still does" not in n_text)

    _plan(["suite"])
    z_code, z_lines = _main("--task", "P1.4")
    z_at = [i for i, ln in enumerate(z_lines) if ln.startswith("NO CHECK RAN:")]
    check("gb5 `NO CHECK RAN` is a verdict banner too, so the `graded by:` line "
          "sits directly under it: %r" % ([z_lines[i:i + 2] for i in z_at],),
          z_code == M.E_FAIL and len(z_at) == 1
          and z_lines[z_at[0] + 1].strip().startswith("graded by:"))


def _suite_files_cases(check):
    """`failing_suites` names the FILE a failing check lives in, which `failing`
    (the check's own name) cannot - and `suiteReader` records, on every step,
    whether this gate could even tell a test suite from a hook list.
    """
    def _obs(code, text, command="gate"):
        return M.observed_step("gate", command, code, text, {}, 1)

    named, basis = M.failing_lines(JEST_CART_FAIL, _ev_io.MAX_FAILING)
    suites, s_basis = M.failing_suites(JEST_CART_FAIL)
    check("sf1 THE FAULT, READ DIRECTLY: an ordinary jest assertion failure "
          "records the bullet TITLE in `failing` and the suite it lives in "
          "NOWHERE - `failing_suites` is the reader that answers the second "
          "question: %r" % ((named, suites, s_basis),),
          named == ["cart > rejects a negative quantity"]
          and "cart > rejects a negative quantity" not in " ".join(
              suites or [])
          and suites == ["src/cart.test.ts"]
          and "jest" in s_basis and "named as failing" in s_basis)

    v_suites, v_basis = M.failing_suites(VITEST_CART_FAIL)
    check("sf2 vitest: the FILE PART of `FAIL <file> > <suite> > <name>`, "
          "never the cross line beside it in the file tree (it carries no "
          "`FAIL` word at all): %r" % ((v_suites, v_basis),),
          v_suites == ["src/cart.test.ts"] and "vitest" in v_basis)

    p_suites, p_basis = M.failing_suites(PYTEST_CART_FAIL)
    check("sf3 pytest: the path BEFORE `::` on its FAILED/ERROR line(s): %r"
          % ((p_suites, p_basis),),
          p_suites == ["tests/test_cart.py"] and "pytest" in p_basis)

    m_suites, m_basis = M.failing_suites(MOCHA_CART_FAIL)
    check("sf4 mocha is a RECOGNISED runner whose failure lines name only the "
          "check, never a file - so this is `(None, <a basis saying so>)`, "
          "never an empty list that would read as nothing failed: %r"
          % ((m_suites, m_basis),),
          m_suites is None and "mocha" in m_basis)

    u_suites, u_basis = M.failing_suites(
        "building object files\nmake: *** [build/parse.o] Error 1\n")
    check("sf5 a runner NONE of the readers recognises answers `(None, ...)` "
          "too, and the basis says so rather than naming a runner: %r"
          % ((u_suites, u_basis),),
          u_suites is None and "no runner" in u_basis)

    vend_suites, vend_basis = M.failing_suites(JEST_VENDOR_ONLY_FAIL)
    check("sf6 a `FAIL` header naming ONLY a vendored path is not a suite this "
          "work owns - `_VENDOR_DIRS` filters it out, and the empty result "
          "reads as `(None, ...)` and never as an empty list: %r"
          % ((vend_suites, vend_basis),),
          vend_suites is None and "node_modules" not in (vend_basis or ""))

    mixed = _obs(1, JEST_KILLED_AND_RED, "jest")
    check("sf7 a real assertion failure beside a killed worker is a VERDICT, "
          "so the step's `failingSuites` names BOTH suites - the broken one "
          "and the one jest reports as killed: %r" % (mixed.get("failingSuites"),),
          mixed.get("outcome") is None
          and set(mixed.get("failingSuites") or [])
          == {"src/features/projects/broken.test.js", JEST_KILLED_SUITE})

    killed = _obs(1, JEST_WORKER_KILLED, "jest")
    check("sf8 THE OUTCOME GUARD: a jest run whose ONLY failures are workers "
          "the OS killed is `could-not-run`, and a killed worker's `FAIL` "
          "header is not a failing TEST - so the step carries NEITHER "
          "`failingSuites` nor `failingSuitesBasis` at all: %r"
          % (sorted(k for k in killed if k.startswith("failingSuite")),),
          killed.get("outcome") == M.CANNOT_RUN
          and "failingSuites" not in killed
          and "failingSuitesBasis" not in killed)

    passing = _obs(0, "Tests:       4 passed, 4 total\n", "jest")
    check("sf9 ALLOW: a step that simply passed carries neither key either - "
          "the guard above is `exit != 0`, not `outcome is None`, so a green "
          "step never gains a `failingSuites` of its own: %r"
          % (sorted(k for k in passing if k.startswith("failingSuite")),),
          "failingSuites" not in passing and "failingSuitesBasis" not in passing)

    jest_step = _obs(1, JEST_CART_FAIL, "jest")
    vitest_step = _obs(1, VITEST_CART_FAIL, "vitest run src/cart.test.ts")
    precommit_step = _obs(
        0, "check yaml................................................"
           ".............Passed\n", "pre-commit run --all-files")
    unknown_step = _obs(1, "building object files\nError 1\n", "make check")
    check("sf10 EVERY STEP RECORDS `suiteReader`, passing ones included - the "
          "name the counts reader gave its output, or `none` when it "
          "recognised no test runner's summary at all: %r"
          % ((jest_step.get("suiteReader"), vitest_step.get("suiteReader"),
              precommit_step.get("suiteReader"),
              unknown_step.get("suiteReader")),),
          jest_step.get("suiteReader") == "jest"
          and vitest_step.get("suiteReader") == "vitest"
          and precommit_step.get("suiteReader") == "none"
          and unknown_step.get("suiteReader") == "none")

    check("sf11 A `pre-commit` WRAPPER'S OWN LINE TALLY IS NOT A SUITE: "
          "`suiteReader` is read off `summary_reader`, never off `measured` "
          "or `ran` - a hook list that `_STEP_WORDS` counts perfectly well is "
          "still `none` here: %r" % (precommit_step.get("measured"),),
          precommit_step.get("measured") is not None
          and precommit_step.get("suiteReader") == "none")

    # A child on Windows ends its lines `\r\n` and the gate decodes its bytes
    # without universal newlines, so each fixture below is read twice: as
    # written, and with every line ending CRLF. The pytest and vitest names
    # carry a `\r` when a `$`-anchored pattern reads the raw text; the house
    # run (a red suite inside the sweep) is the arm already read line by line,
    # held here so a reader moved off that path is held to the same answer.
    # The last line is filled through the sweep's own summary format string,
    # the one its render writes, so the fixture is the bytes a sweep prints.
    house_red = ("--- tests/test_cart.py: exited 1 ---\n"
                 "FAIL ct3 a negative quantity is refused\n"
                 "SELFTEST FAILED: 2/3 cases passed\n"
                 "FAIL  tests/test_cart.py: exited 1\n"
                 "%d/%d files ok, %d cases\n" % (1, 2, 5))
    pytest_red = ("FAILED tests/test_cart.py::test_negative - AssertionError\n"
                  "ERROR tests/test_boot.py\n"
                  "=== 1 failed, 2 passed in 0.12s ===\n")

    def _crlf(text):
        return text.replace("\n", "\r\n")

    def _names(text):
        step = _obs(1, text, "gate")
        return (M.failing_lines(text, _ev_io.MAX_FAILING)[0],
                M.failing_suites(text)[0],
                step.get("failing"), step.get("failingSuites"))

    ends = dict((runner, (_names(text), _names(_crlf(text))))
                for runner, text in (("pytest", pytest_red),
                                     ("vitest", VITEST_CART_FAIL),
                                     ("house", house_red)))
    check("sf12 a pytest, vitest and house run printed with CRLF yields the "
          "same failing names and suites as with LF - in the readers and in "
          "the step a red row records - and none of them carries a `\\r`: %r"
          % (dict((r, v) for r, v in ends.items() if v[0] != v[1]),),
          all(lf == crlf for lf, crlf in ends.values())
          and ends["pytest"][0][0] == ["tests/test_cart.py::test_negative - "
                                       "AssertionError", "tests/test_boot.py"]
          and ends["pytest"][0][1] == ["tests/test_cart.py",
                                       "tests/test_boot.py"]
          and ends["vitest"][0][1] == ["src/cart.test.ts"]
          and ends["house"][0][1] == ["tests/test_cart.py"]
          and "\\r" not in repr(ends))

    # The other readers of a run's text answer a verdict rather than a name,
    # and each is a pattern anchored at the end of a line: TAP's closing
    # tallies, vitest's `Test Files` count a bail is read from, and jest's
    # `Summary of all failing tests` heading that a failure count stops at.
    verdicts = (
        ("tap tallies close the run",
         M.reached_a_verdict, TAP_REPORT, True),
        ("a vitest bail stopped early",
         lambda t: "stopped early" in (M.mute_ineligible(
             "npx vitest run --bail=1", 1, t) or ""), VITEST_BAIL, True),
        ("jest past its summary threshold is one failure",
         lambda t: M.mute_ineligible("npx jest", 1, t),
         JEST_OVER_SUMMARY_THRESHOLD, None))
    read = [(what, ask(text), ask(_crlf(text)), want)
            for what, ask, text, want in verdicts]
    check("sf13 ...and the verdict readers - TAP's tallies, vitest's bail, "
          "jest's summary-threshold split - answer a CRLF run as they answer "
          "the LF one: %r" % ([r for r in read if r[1] != r[2]
                              or r[1] != r[3]],),
          all(lf == crlf == want for _w, lf, crlf, want in read))


def _mini_repo(prefix):
    """A real, empty git repository: `run_gate` asks git for the tree bracket."""
    root = _harness.fixture_root(prefix)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    return root


def _scripted(outputs, calls=None):
    """A runner answering each command from `outputs[command]`, counting calls."""
    def run(_project, command, _timeout=None):
        if calls is not None:
            calls.append(command)
        code, text = outputs[command]
        return code, text, {}
    return run


# A real sweep run, trimmed: two files red, their three FAIL case lines far
# above the end, and the end itself a run of PASS lines, the two files' own
# FAIL lines and the summary - so the last lines of the output hold no failing
# case at all. The FAIL labels are verbatim; the PASS labels are cut short,
# the paths name the suites where they live now, and the counts are filled
# through the sweep's own summary format.
_K03R_LOCKS_FAILS = (
    "FAIL pz0 the fixture is an unreaped zombie the bare signal probe still "
    "sees (state '', kill(pid, 0) answered: success)",
    "FAIL pid_alive reads an unreaped zombie as gone and a live process as "
    "alive (zombie answered True, live answered True)")
_K03R_GATE_FAIL = (
    "FAIL a torn-down group's grandchild is judged gone by one deadline helper "
    "on the product's liveness rule, a zombie counts as gone, and no suite "
    "reads a killed process's liveness once after a fixed sleep "
    "(first_look=True solo_gone=False product_pid_alive=True group_gone=False "
    "self_gone=False offenders={})")
SWEEP_K03R = "\n".join(
    ["budget: 8 slots; per-file timeout 300s",
     "sweep: 340 files, 8 workers",
     "  ok      tests/test__loader.py          %s cases  [0.1s]" % ("32",),
     "  FAILED  tests/test__locks.py           exited 1  [14.3s]",
     "  FAILED  tests/test_run_test_gate.py    exited 1  [84.4s]",
     "  ok      tools/where.py                 %s cases  [0.1s]" % ("7",),
     "",
     "--- tests/test__locks.py: exited 1 ---",
     "PASS b1 audit-lock.py re-exports the shared names as its own objects",
     "PASS pl2 ...while this very process answers True",
     _K03R_LOCKS_FAILS[0],
     _K03R_LOCKS_FAILS[1],
     "PASS pz1 the same pid still reads gone once it is reaped",
     "PASS a1 acquire on a free lock returns 0 and says what it did",
     "",
     "SELFTEST FAILED: 136/138 cases passed",
     "",
     "--- tests/test_run_test_gate.py: exited 1 ---",
     "PASS fow1 a run whose steps name no follower writes no followersOwed",
     "PASS dg21 RED-FIRST: the step's own no-verdict signature stays put",
     _K03R_GATE_FAIL,
     "PASS ng1 nested project - a gate rewriting a declared file is owned"]
    + ["PASS sm%d a selection-miss case, its label cut short here" % (n,)
       for n in range(1, 15)]
    + ["",
       "SELFTEST FAILED: 556/557 cases passed",
       "",
       "FAIL  tests/test__locks.py: exited 1",
       "FAIL  tests/test_run_test_gate.py: exited 1",
       "%s/%s files ok, %s migrated to tests/, %s cases"
       % ("338", "340", "155", "15914")]) + "\n"


# Two suites fail in ONE jest step, and a mute names only the first of them.
JEST_TWO_SUITES_FAIL = """\
FAIL src/cart.test.ts
  ● cart > rejects a negative quantity
FAIL src/pay.test.ts
  ● pay > declines an expired card

Tests:       2 failed, 3 passed, 5 total
"""


def _mute_plan(mute, fix_status="in_progress", gate_command=None):
    """A plan whose bug B1 is fixed by task P1.2 and muted by `mute`; P1.3 is
    another task of the same phase. `gate_command`, when given, is the one
    `test` build command both tasks' gates run."""
    tasks = [{"id": "P1.2", "title": "fix the cart", "status": fix_status,
              "bugId": "B1", "files": ["src/cart.js"]},
             {"id": "P1.3", "title": "other work", "status": "in_progress",
              "files": ["src/pay.js"]}]
    meta = {"version": 3, "muted": [mute]}
    if gate_command is not None:
        meta["buildCommands"] = {"test": gate_command}
        for task in tasks:
            task["tests"] = {"mode": "gate-only", "add": [], "gate": ["test"]}
    return {"meta": meta,
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "testGate": ["test"], "tasks": tasks}],
            "bugs": [{"id": "B1", "title": "cart rejects a quantity",
                      "status": "open", "severity": "med", "taskId": "P1.2"}]}


def _withheld_mute_cases(check, repo, mute, today, outputs, commands):
    """A mute never holds inside the gate of its own bug's fix task, nor once
    its bug is closed; every other mute holds exactly as before."""
    plan = _mute_plan(mute)
    own = M.run_gate(repo, commands, runner=_scripted(outputs), muted=[mute],
                     today=today, withheld=M.withheld_mutes(plan, "P1.2"))
    shown = []
    own_code = M.render(own, out=shown.append)
    own_step = [st for st in own["steps"] if st["name"] == "test"][0]
    check("mw1 RED-FIRST: the gate of bug B1's own fix task (P1.2) does NOT "
          "honour B1's mute - the run fails, the step keeps no `muted`, and "
          "the line says why the mute did not hold: %r"
          % ((own["status"], own_code,
              [ln for ln in shown if "muted" in ln]),),
          own["status"] == "failed" and own_code != M.E_OK
          and not own_step.get("muted")
          and "bug B1 is the one task P1.2 fixes" in "\n".join(shown)
          and "so this failure blocks" in "\n".join(shown))
    other = M.run_gate(repo, commands, runner=_scripted(outputs),
                       muted=[mute], today=today,
                       withheld=M.withheld_mutes(plan, "P1.3"))
    check("mw2 ALLOW: another task's gate (P1.3) still honours the mute on "
          "an open bug, and a phase or full run (no task) does too: %r"
          % ((other["status"], M.withheld_mutes(plan, "P1.3"),
              M.withheld_mutes(plan, None)),),
          other["status"] == "passed" and other.get("muted")
          and M.withheld_mutes(plan, "P1.3") == {}
          and M.withheld_mutes(plan, None) == {})
    closed_plan = _mute_plan(mute, fix_status="done")
    closed = M.run_gate(repo, commands, runner=_scripted(outputs),
                        muted=[mute], today=today,
                        withheld=M.withheld_mutes(closed_plan, None))
    closed_step = [st for st in closed["steps"] if st["name"] == "test"][0]
    check("mw3 RED-FIRST: a mute whose bug is effectively closed (its fix "
          "task is done) blocks for every run, naming the effective status: "
          "%r" % ((closed["status"], closed_step.get("muteRefused")),),
          closed["status"] == "failed" and not closed_step.get("muted")
          and any("bug B1 is closed (fixed)" in (r.get("why") or "")
                  for r in closed_step.get("muteRefused") or []))

    # THE WIRING: `main --task P1.2` hands the runner the task under test.
    # The shell is replaced so the gate's one step prints a real jest capture
    # whose only failure is the muted suite.
    command = "npx jest src/cart.test.js"
    task_mute = dict(mute, test="src/cart.test.js", until="9999-12-31")
    mp = os.path.join(repo, "mute-plan.json")
    with open(mp, "w") as fh:
        json.dump(_mute_plan(task_mute, gate_command=command), fh)
    real_shell = M._shell
    M._shell = lambda _project, _command, _timeout=None: (
        1, JEST_REAL_FAIL, {})
    try:
        runs = {}
        for task in ("P1.2", "P1.3"):
            said = []
            runs[task] = (M.main([mp, "P1", "--task", task, "--project-dir",
                                  repo, "--no-reuse"], out=said.append),
                          "\n".join(said))
    finally:
        M._shell = real_shell
    check("mw4 RED-FIRST: `run-test-gate.py <plan> P1 --task P1.2` over a run "
          "whose only failure is B1's muted suite exits red and says the "
          "mute did not hold; the same run for P1.3 is green: %r"
          % ((runs["P1.2"][0], runs["P1.3"][0],
              [ln for ln in runs["P1.2"][1].splitlines() if "muted" in ln]),),
          runs["P1.2"][0] != M.E_OK
          and "bug B1 is the one task P1.2 fixes" in runs["P1.2"][1]
          and runs["P1.3"][0] == M.E_OK)


def _muted_cases(check):
    """A muted suite's failure is recorded and does not fail the run - only
    when every suite the runner NAMED as failing is muted by an entry that
    still holds. Everything else blocks exactly as it did before a mute
    existed: an expired entry, a second failing suite nobody muted, and a
    failure whose names could not be read at all.
    """
    repo = _mini_repo("run-test-gate-muted-")
    today = datetime.date(2026, 9, 27)
    mute = {"test": "src/cart.test.ts", "bugId": "B1", "until": "2026-10-01",
            "reason": "flaky on the shared runner", "owner": "shop team"}
    outputs = {"ruff check .": (0, "All checks passed!\n"),
               "npx jest": (1, JEST_CART_FAIL)}
    commands = [("lint", "ruff check ."), ("test", "npx jest")]

    calls = []
    res = M.run_gate(repo, commands, runner=_scripted(outputs, calls),
                     muted=[mute], today=today)
    test_step = [st for st in res["steps"] if st["name"] == "test"][0]
    check("mu1 THE FAULT: a run whose ONLY failing suite is muted by an "
          "unexpired entry comes back `passed`, and the failing step keeps its "
          "exit, its failing names and its failing suites: %r"
          % ((res["status"], res["failed"], test_step.get("exit"),
              test_step.get("failingSuites")),),
          res["status"] == "passed" and res["failed"] == []
          and test_step["exit"] == 1
          and test_step.get("failing") == ["cart > rejects a negative quantity"]
          and test_step.get("failingSuites") == ["src/cart.test.ts"])
    check("mu2 ...and the run carries the mute it honoured as "
          "`{test, bugId, until}`: %r" % (res.get("muted"),),
          res.get("muted") == [{"test": "src/cart.test.ts", "bugId": "B1",
                                "until": "2026-10-01"}])
    lines = []
    code = M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("mu3 ...the terminal says so in its own line, and the exit code is "
          "the green one: %r" % ((code, [ln for ln in lines if "muted" in ln]),),
          code == M.E_OK
          and "muted: src/cart.test.ts failed (bug B1, until 2026-10-01)"
          in text)
    check("mu4 THE RUNNER NEVER RETRIES A FAILURE, muted or not - a retry "
          "stays reserved for a signal death: %r" % (calls,),
          calls == ["ruff check .", "npx jest"])

    same_day = M.run_gate(repo, commands, runner=_scripted(outputs),
                          muted=[dict(mute, until="2026-09-27")], today=today)
    check("mu5 `until` IS INCLUSIVE: a mute until today still holds today: %r"
          % ((same_day["status"], same_day.get("muted")),),
          same_day["status"] == "passed" and same_day["failed"] == [])

    expired = M.run_gate(repo, commands, runner=_scripted(outputs),
                         muted=[dict(mute, until="2026-09-26")], today=today)
    exp_lines = []
    exp_code = M.render(expired, out=exp_lines.append)
    check("mu6 ALLOW: an EXPIRED entry is not honoured - the failure blocks "
          "and the line says why: %r"
          % ((expired["status"], expired["failed"],
              [ln for ln in exp_lines if "muted" in ln]),),
          expired["status"] == "failed" and expired["failed"] == ["test"]
          and not expired.get("muted") and exp_code != M.E_OK
          and "muted until 2026-09-26 - expired, so this failure blocks"
          in "\n".join(exp_lines))

    two = M.run_gate(repo, [("test", "npx jest")],
                     runner=_scripted({"npx jest": (1, JEST_TWO_SUITES_FAIL)}),
                     muted=[mute], today=today)
    check("mu7 ALLOW: a muted suite BESIDE an unmuted failing suite in the "
          "same step fails as it always did - a mute covers what it names "
          "and nothing next to it: %r" % ((two["status"], two["failed"]),),
          two["status"] == "failed" and two["failed"] == ["test"]
          and not two.get("muted"))

    tail = M.run_gate(repo, [("test", "make check")],
                      runner=_scripted({"make check": (
                          1, "src/cart.test.ts\nmake: *** [check] Error 1\n")}),
                      muted=[mute], today=today)
    check("mu8 ALLOW: a failure whose names could not be READ (a tail, not "
          "a runner's failure lines) fails as today - a mute is never "
          "assumed, even when the muted path appears in the output: %r"
          % ((tail["status"], tail["failed"],
              tail["steps"][0].get("failingBasis")),),
          tail["status"] == "failed" and tail["failed"] == ["test"]
          and not tail.get("muted"))

    unmuted = M.run_gate(repo, commands, runner=_scripted(outputs),
                         muted=[], today=today)
    check("mu9 ALLOW: with no mute at all the same output is `failed`, which "
          "is what makes `mu1` a statement about the mute: %r"
          % ((unmuted["status"], unmuted["failed"]),),
          unmuted["status"] == "failed" and unmuted["failed"] == ["test"]
          and not unmuted.get("muted"))

    old = M.run_gate(repo, commands, runner=_scripted(outputs),
                     muted=[dict(mute, until="2000-01-01")])
    far = M.run_gate(repo, commands, runner=_scripted(outputs),
                     muted=[dict(mute, until="9999-12-31")])
    check("mu10 WITH NO `today` THE RUNNER ASKS THE ONE CLOCK the validator "
          "asks (`_manifest_vocab.mute_today`), never none at all: a mute "
          "long past blocks, one far ahead holds: %r"
          % ((old["status"], far["status"]),),
          old["status"] == "failed" and far["status"] == "passed")

    bad = M.run_gate(repo, commands, runner=_scripted(outputs),
                     muted=[dict(mute, until="soon")], today=today)
    check("mu11 ALLOW: an `until` that is not a day is not honoured - an "
          "unreadable expiry is not read as a live one: %r"
          % ((bad["status"],),),
          bad["status"] == "failed" and not bad.get("muted"))

    _row = _ev_io.row_for(repo, res, "task", {"taskId": "P1.2"},
                          {"runId": "R-mute"}, published=["npx jest"])
    check("mu12 THE COMMITTED ROW carries the mute beside the failing step "
          "it excused: %r" % ((_row.get("status"), _row.get("muted")),),
          _row.get("status") == "passed"
          and _row.get("muted") == res.get("muted")
          and [s["exit"] for s in _row["steps"]] == [0, 1])

    _withheld_mute_cases(check, repo, mute, today, outputs, commands)

    # --- a mute applies only when the NAMED failures are the whole failure ---
    def _one(label, command, code, text, test):
        """One step, one mute naming `test`: `(result, step, rendered)`."""
        got = M.run_gate(repo, [("e2e", command)],
                         runner=_scripted({command: (code, text)}),
                         muted=[dict(mute, test=test)], today=today)
        shown = []
        M.render(got, out=shown.append)
        return got, got["steps"][0], "\n".join(shown)

    pw_red, pw_red_step, _t = _one("pw", "npx playwright test", 1,
                                   PW_LIST_RED, "tests/hard.spec.js")
    check("mu13 A FLAKY TEST BESIDE A MUTED FAILURE REFUSES THE MUTE: "
          "playwright fails a run on flaky tests when `failOnFlakyTests` is "
          "set, and the config form of that is invisible from the command - "
          "so a non-zero flaky count is a failure this cannot rule out: %r"
          % ((pw_red["status"], [r.get("why") for r in
                                  pw_red_step.get("muteRefused") or []]),),
          pw_red["status"] == "failed" and not pw_red_step.get("muted")
          and any("flaky" in (r.get("why") or "")
                  for r in pw_red_step.get("muteRefused") or []))
    for case, command, code, text, test, word in (
            ("mu14 playwright `did not run`", "npx playwright test", 1,
             PW_LIST_DID_NOT_RUN, "tests/serial.spec.js", "did not run"),
            ("mu15 playwright `error was not a part of any test`",
             "npx playwright test", 1, PW_LIST_STRAY_ERROR,
             "tests/hard.spec.js", "not a part of any test"),
            ("mu16 vitest's `Errors` summary", "npx vitest run", 1,
             VITEST_STRAY_ERROR, "src/cart.test.js", "error"),
            ("mu17 jest's failed coverage threshold", "npx jest", 1,
             JEST_THRESHOLD_FAIL, "src/cart.test.js", "threshold"),
            ("mu18 a summary counting more failures than were named",
             "pytest -q", 1, PYTEST_COUNTS_MORE_THAN_NAMED,
             "tests/test_cart.py", "named")):
        got, step, shown = _one(case, command, code, text, test)
        refused = step.get("muteRefused") or []
        check("%s: ALLOW - the named failure is muted and the runner reported "
              "a failure beyond it, so the mute is REFUSED with its own `why` "
              "and the failure blocks: %r"
              % (case, (got["status"], got["failed"],
                        [r.get("why") for r in refused]),),
              got["status"] == "failed" and got["failed"] == ["e2e"]
              and not got.get("muted") and not step.get("muted")
              and any(word in (r.get("why") or "") for r in refused)
              and "so this failure blocks" in shown)

    # The interrupted capture exited 130, the code a shell gives a SIGINT, so
    # the whole run is judged before any mute is asked; the refusal itself is
    # read off the same bytes with the exit a `--max-failures` stop gives.
    intr, intr_step, _t = _one("intr", "npx playwright test", 130,
                               PW_LIST_INTERRUPTED, "tests/hard.spec.js")
    _h, _r, _u = M.mute_decision(
        {"exit": 1, "command": "npx playwright test"}, PW_LIST_INTERRUPTED,
        [dict(mute, test="tests/hard.spec.js")], today)
    check("mu19 playwright `interrupted`: the captured run is not green, and "
          "a muted failure beside an interrupted test is REFUSED: %r"
          % ((intr["status"], _h, [r.get("why") for r in _r]),),
          intr["status"] != "passed" and not intr.get("muted")
          and _h == [] and any("interrupted" in (r.get("why") or "")
                               for r in _r))

    rel, rel_step, rel_text = _one(
        "rel", "npx jest", 1, JEST_CART_FAIL.replace("src/cart", "cart"),
        "src/cart.test.ts")
    check("mu20 A MUTE THAT MATCHES NO PATH THE RUNNER NAMED says so - the "
          "runner printed paths relative to its own directory and the mute "
          "spells them from the repository root: %r"
          % ([ln for ln in rel_text.splitlines() if "mute" in ln],),
          rel["status"] == "failed"
          and "the mute on src/cart.test.ts (bug B1) matches no path the "
          "runner named" in rel_text
          and "cart.test.ts" in rel_text)
    check("mu21 ALLOW: a mute that DID match is never reported as matching "
          "nothing: %r" % ([ln for ln in lines if "mute" in ln],),
          "matches no path" not in text)

    # --- FAIL CLOSED: a mute is honoured only when the step is ONE listed
    # runner, exiting with its failed-tests code, whose named failures are its
    # whole tally, with no early stop and no coverage threshold. Every shape
    # below breaks exactly one of those, and each is a real capture.
    for case, command, code, text, test, word in (
            ("mu22 a pre-commit WRAPPER step", "pre-commit run --all-files", 1,
             PRECOMMIT_PYTEST_AND_RUFF, "tests/test_cart.py", "wraps"),
            ("mu23 a COMPOUND command", "pytest -q; ruff check .", 1,
             PYTEST_THEN_RUFF, "tests/test_cart.py", "shell clause"),
            ("mu24 TWO runners' summaries in one step", "npx jest", 1,
             MOCHA_THEN_JEST, "src/cart.test.js", "more than one runner"),
            ("mu25 a pytest-cov threshold", "pytest -q --cov=shop "
             "--cov-fail-under=100", 1, PYTEST_COV_THRESHOLD,
             "tests/test_cart.py", "coverage threshold"),
            ("mu26 a vitest coverage threshold", "npx vitest run "
             "src/cart.test.js --coverage.enabled", 1, VITEST_COV_THRESHOLD,
             "src/cart.test.js", "coverage threshold"),
            ("mu27 pytest -x", "pytest -q -x", 1, PYTEST_STOPPED_EARLY,
             "tests/test_cart.py", "stopped early"),
            ("mu28 jest --bail", "npx jest --bail -i", 1, JEST_BAIL,
             "src/cart.test.js", "stopped early"),
            ("mu29 vitest --bail", "npx vitest run --bail=1", 1, VITEST_BAIL,
             "src/cart.test.js", "stopped early"),
            ("mu30 pytest -rf with an error the short summary leaves out",
             "pytest -q -rf", 1, PYTEST_RF_WITH_ERROR, "tests/test_cart.py",
             "named"),
            ("mu31 an exit code that is not the runner's failed-tests code",
             "npx jest src/cart.test.js", 3, JEST_REAL_FAIL,
             "src/cart.test.js", "failed-tests code")):
        got, step, shown = _one(case, command, code, text, test)
        refused = step.get("muteRefused") or []
        check("%s: ALLOW - the named failure is muted and the mute is REFUSED "
              "with its own `why`, so the failure blocks: %r"
              % (case, (got["status"], got["failed"],
                        [r.get("why") for r in refused]),),
              got["status"] == "failed" and got["failed"] == ["e2e"]
              and not got.get("muted") and not step.get("muted")
              and any(word in (r.get("why") or "") for r in refused)
              and "so this failure blocks" in shown)

    _hc, _rc, _uc = M.mute_decision(
        {"exit": 1, "command": "npx jest src/cart.test.js"}, JEST_REAL_FAIL,
        [dict(mute, test="src/cart.test.js")], today, runners={})
    check("mu32 ALLOW: a runner NOT on the allow-list never mutes, however "
          "clean its output: %r" % ([r.get("why") for r in _rc],),
          _hc == [] and any("allow-list" in (r.get("why") or "") for r in _rc))
    check("mu33 THE ALLOW-LIST says which runners' failed-tests exit was read "
          "off a real run, and what that code is: %r" % (M.MUTE_RUNNERS,),
          M.MUTE_RUNNERS == {"pytest": 1, "jest": 1, "vitest": 1,
                             "playwright": 1})

    for case, command, text, test in (
            ("mu34 pytest", "pytest -q", PYTEST_REAL_FAIL,
             "tests/test_cart.py"),
            ("mu35 jest", "npx jest src/cart.test.js", JEST_REAL_FAIL,
             "src/cart.test.js"),
            ("mu36 vitest", "npx vitest run src/cart.test.js",
             VITEST_REAL_FAIL, "src/cart.test.js"),
            ("mu37 playwright", "npx playwright test", PW_LIST_RED_NO_FLAKY,
             "tests/hard.spec.js")):
        got, step, _shown = _one(case, command, 1, text, test)
        check("%s: a bare, muted-only failure from an allow-listed runner "
              "STAYS passed - the refusals above are about what surrounds "
              "the failure, never the failure itself: %r"
              % (case, (got["status"], step.get("muteRefused"))),
              got["status"] == "passed" and step.get("muted")
              and not step.get("muteRefused"))

    # --- FAIL CLOSED ON THE COMMAND: only a DIRECT runner call mutes -------
    for case, command, text, test, word in (
            ("mu40 npm test", "npm test", JEST_REAL_FAIL,
             "src/cart.test.js", "package script"),
            ("mu41 npm run", "npm run test:unit", JEST_REAL_FAIL,
             "src/cart.test.js", "package script"),
            ("mu42 yarn test", "yarn test", JEST_REAL_FAIL,
             "src/cart.test.js", "package script"),
            ("mu43 yarn jest (a same-named script runs first)", "yarn jest",
             JEST_REAL_FAIL, "src/cart.test.js", "package script"),
            ("mu44 pnpm test", "pnpm test", JEST_REAL_FAIL,
             "src/cart.test.js", "package script"),
            ("mu45 a script file", "./scripts/test.sh", PYTEST_REAL_FAIL,
             "tests/test_cart.py", "script file"),
            ("mu46 make", "make test", PYTEST_REAL_FAIL, "tests/test_cart.py",
             "task runner"),
            ("mu47 tox", "tox -e py", PYTEST_REAL_FAIL, "tests/test_cart.py",
             "task runner"),
            ("mu48 nox", "nox -s tests", PYTEST_REAL_FAIL,
             "tests/test_cart.py", "task runner"),
            ("mu49 run-s behind npx", "npx run-s -c lint test:unit",
             JEST_REAL_FAIL, "src/cart.test.js", "task runner"),
            ("mu50 npm-run-all", "npx npm-run-all test", JEST_REAL_FAIL,
             "src/cart.test.js", "task runner"),
            ("mu51 turbo", "npx turbo run test", JEST_REAL_FAIL,
             "src/cart.test.js", "task runner"),
            ("mu52 nx", "npx nx test shop", JEST_REAL_FAIL,
             "src/cart.test.js", "task runner"),
            ("mu53 a DIFFERENT runner than the output names",
             "npx vitest run", JEST_REAL_FAIL, "src/cart.test.js",
             "not a direct call of jest"),
            ("mu54 anything unrecognised", "bash run-tests", JEST_REAL_FAIL,
             "src/cart.test.js", "not a direct call of jest")):
        got, step, shown = _one(case, command, 1, text, test)
        refused = step.get("muteRefused") or []
        check("%s: ALLOW - the command is not a direct runner call, so the "
              "mute is REFUSED with its own `why` and the failure blocks: %r"
              % (case, (got["status"], [r.get("why") for r in refused]),),
              got["status"] == "failed" and not step.get("muted")
              and any(word in (r.get("why") or "") for r in refused)
              and "so this failure blocks" in shown)

    for case, command, text, test in (
            ("mu55 a leading VAR=value word", "CI=1 npx jest src/cart.test.js",
             JEST_REAL_FAIL, "src/cart.test.js"),
            ("mu56 python3 -m pytest", "python3 -m pytest -q",
             PYTEST_REAL_FAIL, "tests/test_cart.py"),
            ("mu57 python -m pytest", "python -m pytest -q", PYTEST_REAL_FAIL,
             "tests/test_cart.py"),
            ("mu58 yarn exec", "yarn exec jest src/cart.test.js",
             JEST_REAL_FAIL, "src/cart.test.js"),
            ("mu59 pnpm exec", "pnpm exec vitest run src/cart.test.js",
             VITEST_REAL_FAIL, "src/cart.test.js"),
            ("mu60 a bare runner binary", "jest src/cart.test.js",
             JEST_REAL_FAIL, "src/cart.test.js"),
            ("mu61 jest past its summary threshold", "npx jest",
             JEST_OVER_SUMMARY_THRESHOLD, "src/cart.test.js")):
        got, step, _shown = _one(case, command, 1, text, test)
        check("%s: a DIRECT call of the runner the output names mutes: %r"
              % (case, (got["status"], [r.get("why") for r in
                                        step.get("muteRefused") or []])),
              got["status"] == "passed" and step.get("muted")
              and not step.get("muteRefused"))

    for case, command, text, test, word in (
            ("mu62 playwright --fail-on-flaky-tests",
             "npx playwright test --fail-on-flaky-tests",
             PW_LIST_FAIL_ON_FLAKY, "tests/hard.spec.js", "flaky"),
            ("mu63 an obsolete jest snapshot", "npx jest",
             JEST_OBSOLETE_SNAPSHOT, "src/cart.test.js", "snapshot")):
        got, step, shown = _one(case, command, 1, text, test)
        refused = step.get("muteRefused") or []
        check("%s: ALLOW - the runner fails the run for something its test "
              "tally does not count, so the mute is REFUSED: %r"
              % (case, (got["status"], [r.get("why") for r in refused]),),
              got["status"] == "failed" and not step.get("muted")
              and any(word in (r.get("why") or "") for r in refused))

    pre = "source ~/.nvm/nvm.sh && nvm use"
    with_pre = M.run_gate(
        repo, [("unit", "%s && npx jest src/cart.test.js" % (pre,))],
        runner=_scripted({"%s && npx jest src/cart.test.js" % (pre,):
                          (1, JEST_REAL_FAIL)}),
        muted=[dict(mute, test="src/cart.test.js")], today=today, preamble=pre)
    no_pre = M.run_gate(
        repo, [("unit", "%s && npx jest src/cart.test.js" % (pre,))],
        runner=_scripted({"%s && npx jest src/cart.test.js" % (pre,):
                          (1, JEST_REAL_FAIL)}),
        muted=[dict(mute, test="src/cart.test.js")], today=today)
    check("mu38 `meta.nodePreamble` IS NOT A SECOND CLAUSE: the exact "
          "preamble the manifest prefixes is read off before the one-runner "
          "rule, and the same command with it undeclared is refused: %r"
          % ((with_pre["status"], no_pre["status"]),),
          with_pre["status"] == "passed" and no_pre["status"] == "failed")

    _shadow_man = {"meta": {"phaseGate": {"mode": "shadow"}},
                   "phases": [{"id": "P1", "testGateBasis": "declared",
                               "testGateDerived": {"tests": ["tests/a.py"]}}]}
    _muted_only = [{"name": "unit", "exit": 1,
                    "failingSuites": ["src/cart.test.js"],
                    "failingSuitesBasis": "named as failing",
                    "muted": [{"test": "src/cart.test.js", "bugId": "B1",
                               "until": "2026-10-01"}]}]
    _unmuted = [dict(_muted_only[0], muted=None)]
    check("mu39 A SHADOW RUN WHOSE ONLY FAILURE IS MUTED has nothing the "
          "derived gate 'would have missed' - a quarantined failure is not a "
          "catch: %r" % (M.shadow_gate_claim(_shadow_man, "P1", _muted_only),),
          M.shadow_gate_claim(_shadow_man, "P1", _muted_only) is None
          and M.shadow_gate_claim(_shadow_man, "P1", _unmuted) is not None)

    # A sweep step's failing CASES are readable, each under its script; which
    # suites a mute may excuse is a separate question, and the answer to it
    # stays what it was before the cases were read: a sweep step is not muted.
    sweep = [("selftests", "python3 tools/sweep-selftests.py")]
    locks, gate = ("tests/test__locks.py",
                   "tests/test_run_test_gate.py")
    one = M.run_gate(repo, sweep,
                     runner=_scripted({sweep[0][1]: (1, SWEEP_K03R)}),
                     muted=[dict(mute, test=locks)], today=today)
    both = M.run_gate(repo, sweep,
                      runner=_scripted({sweep[0][1]: (1, SWEEP_K03R)}),
                      muted=[dict(mute, test=locks),
                             dict(mute, test=gate, bugId="B2")], today=today)
    check("mu64 a sweep step whose red files are BOTH muted still fails and "
          "honours no mute, as it did when its cases were unread - the cases "
          "it now names change the excerpt, not what a mute excuses: %r"
          % ((both["status"], both.get("muted"),
              both["steps"][0].get("failing")),),
          both["status"] == "failed" and both["failed"] == ["selftests"]
          and not both.get("muted") and not both["steps"][0].get("muted")
          and not both["steps"][0].get("muteRefused")
          and len(both["steps"][0].get("failing") or []) == 3)
    check("mu65 ...and one muted file beside an unmuted one fails the same "
          "way: %r" % ((one["status"], one.get("muted")),),
          one["status"] == "failed" and not one.get("muted"))


# --- fc: a red step's excerpt is its failing CASES, read by one reader ------
# A sweep step's red was handed back as the last lines of its output - the
# summary and a run of PASS lines - while the three FAIL case lines sat far
# above them, because no failure reader knew the sweep. A writer told to fix
# that excerpt has nothing to fix. The cases are read with the script whose
# block printed them, and a red whose output no reader parses says so in its
# basis instead of handing over a tail that reads like a list of failures.
def _failing_case_cases(check):
    sweep_cmd = "python3 tools/sweep-selftests.py"
    locks, gate = ("tests/test__locks.py",
                   "tests/test_run_test_gate.py")
    want = ["%s: %s" % (locks, _K03R_LOCKS_FAILS[0]),
            "%s: %s" % (locks, _K03R_LOCKS_FAILS[1]),
            "%s: %s" % (gate, _K03R_GATE_FAIL)]
    red = M.observed_step("selftests", sweep_cmd, 1, SWEEP_K03R, {}, 1)
    check("fc1 THE REPLAY: a red sweep step's failing holds each failing case "
          "as `<script>: FAIL <label>`, in printed order, with no PASS line "
          "and no summary among them, and the basis names the sweep: %r"
          % ((red.get("failing"), red.get("failingBasis")),),
          red.get("failing") == want
          and "the sweep" in (red.get("failingBasis") or "")
          and "tail" not in (red.get("failingBasis") or "")
          and "last" not in (red.get("failingBasis") or ""))

    repo = _mini_repo("run-test-gate-failing-cases-")
    try:
        res = M.run_gate(repo, [("selftests", sweep_cmd)],
                         runner=_scripted({sweep_cmd: (1, SWEEP_K03R)}))
        row = _ev_io.row_for(repo, res, "task", {"taskId": "P1.2"},
                             {"runId": "R-fc"}, published=[sweep_cmd])
    finally:
        _harness.remove_tree(repo)
    carried = row["steps"][0].get("failing") or []
    check("fc2 ...and the committed row carries them, each still opening with "
          "its script after the row's per-value cut, which is what a reader "
          "matching a suite against a line finds: %r" % (carried,),
          len(carried) == 3
          and [c.split(": FAIL ", 1)[0] for c in carried] == [locks, locks, gate]
          and all(len(c) <= _journal_io.MAX_VALUE_CHARS + len(" [truncated]")
                  for c in carried)
          and "the sweep" in (row["steps"][0].get("failingBasis") or ""))

    house = ("PASS ct1 a positive quantity is kept\n"
             "FAIL ct3 a negative quantity is refused\n"
             "PASS ct4 the total is summed\n"
             "SELFTEST FAILED: 2/3 cases passed\n")
    one = M.observed_step("suite", "python3 tests/test_cart.py --selftest", 1,
                          house, {}, 1)
    check("fc3 a house run of ONE suite is named the same way, the script read "
          "off the command that ran it: %r"
          % ((one.get("failing"), one.get("failingBasis")),),
          one.get("failing")
          == ["tests/test_cart.py: FAIL ct3 a negative quantity is refused"]
          and "house" in (one.get("failingBasis") or ""))

    crashed = ("--- tests/test_boot.py: exited 1 ---\n"
               "Traceback (most recent call last):\n"
               "ImportError: no module named cart\n\n"
               "FAIL  tests/test_boot.py: exited 1\n"
               "%s/%s files ok, %s cases\n" % ("3", "4", "40"))
    none = M.observed_step("selftests", sweep_cmd, 1, crashed, {}, 1)
    check("fc4 a red sweep file whose block printed no case line leaves "
          "failing EMPTY and the basis says no case was readable from the "
          "step - never the traceback's tail as if it named a case: %r"
          % ((none.get("failing"), none.get("failingBasis")),),
          none.get("failing") == []
          and "no failing case readable from step selftests"
          in (none.get("failingBasis") or ""))

    green_text = ("  ok      tests/test_cart.py   %s cases  [0.1s]\n%s/%s files "
                  "ok, %s cases\n" % ("3", "1", "1", "3"))
    green = M.observed_step("selftests", sweep_cmd, 0, green_text, {}, 1)
    house_green = M.observed_step("suite", "python3 tests/test_cart.py", 0,
                                  "PASS ct1 kept\nALL PASS: 1/1 cases passed\n",
                                  {}, 1)
    check("fc5 ALLOW: a GREEN sweep step and a green house step carry neither "
          "key - the over-firing direction would put cases (or a sentence "
          "saying there are none) under a step that exited zero: %r"
          % (sorted(k for st in (green, house_green) for k in st
                    if k.startswith("failing")),),
          not any(k in st for st in (green, house_green)
                  for k in ("failing", "failingBasis")))

    slow = ("building the fixture\nstarting suite tests/test_slow.py\n"
            "still waiting on the server\n")
    timed = M.observed_step("slow", "make check", -9, slow,
                            {"outcome": M.TIMED_OUT, "timeoutSeconds": 5}, 1)
    check("fc7 a step that reached NO verdict (timed out) names no failing "
          "case, so it keeps the last lines of its output as the record of how "
          "far it got - under a basis saying exactly that, and never as "
          "failing checks; `fl3` is the verdict-reaching twin that keeps none: "
          "%r" % ((timed.get("failing"), timed.get("failingBasis")),),
          timed.get("failing") == slow.strip().split("\n")
          and "step slow reached no verdict" in (timed.get("failingBasis") or "")
          and "NOT a list of failing checks" in (timed.get("failingBasis") or ""))

    lines = []
    M.render(res, out=lines.append)
    text = "\n".join(lines)
    check("fc6 `render` prints each case under the red step with its script, "
          "and none of the PASS lines the old tail carried: %r"
          % ([ln for ln in lines if "FAIL" in ln or "PASS" in ln][:4],),
          all(("      " + w) in text for w in want)
          and "PASS sm" not in text)


def _playwright_cases(check):
    """Playwright Test is a runner this gate can count, and a test it reports
    as FLAKY - failed, then passed on retry - is named on the step as an
    observation: the step exited 0 and the run passed, with a named doubt.
    Every fixture is a captured run (see the fixture block's header).
    """
    def _obs(code, text):
        return M.observed_step("e2e", "npx playwright test", code, text, {}, 1)

    flaky_name = "tests/flaky.spec.js:2:1 › settles on retry"
    green = _obs(0, PW_LIST_FLAKY)
    check("pw1 THE FAULT: Playwright's list output reporting one flaky test "
          "records a step that NAMES it, on a step that exited 0: %r"
          % ((green.get("flaky"), green.get("flakyBasis")),),
          green.get("flaky") == [flaky_name]
          and "playwright" in (green.get("flakyBasis") or ""))
    check("pw2 ...and FLAKY IS NOT AN OUTCOME: no `outcome`, no `failing`, "
          "and the count reads the summary - the flaky test and the passing "
          "one both ran: %r"
          % ((green.get("outcome"), green.get("failing"), green.get("ran"),
              green.get("suiteReader")),),
          green.get("outcome") is None and green.get("failing") is None
          and green.get("ran") == 2 and green.get("suiteReader") == "playwright")
    line = _obs(0, PW_LINE_FLAKY)
    check("pw3 ...the LINE reporter, cursor escapes and all, answers the same: "
          "%r" % ((line.get("flaky"), line.get("ran")),),
          line.get("flaky") == [flaky_name] and line.get("ran") == 2)

    repo = _mini_repo("run-test-gate-playwright-")
    res = M.run_gate(repo, [("e2e", "npx playwright test")],
                     runner=_scripted({"npx playwright test":
                                       (0, PW_LIST_FLAKY)}))
    row = _ev_io.row_for(repo, res, "task", {"taskId": "P1.2"},
                         {"runId": "R-pw"}, published=["npx playwright test"])
    check("pw4 THE RUN PASSES, and the committed row keeps the flaky name "
          "while every tally still counts the step as a pass - "
          "`gate_tally` reads any `outcome` as not-passed: %r"
          % ((res["status"], row["steps"][0].get("flaky"),
              _ev_io.gate_tally([row], "e2e")),),
          res["status"] == "passed" and res["failed"] == []
          and row["steps"][0].get("flaky") == [flaky_name]
          and _ev_io.gate_tally([row], "e2e") == (1, 0))
    lines = []
    M.render(res, out=lines.append)
    check("pw5 ...and the terminal names the flaky test under its step: %r"
          % ([ln for ln in lines if "flaky" in ln],),
          any(flaky_name in ln for ln in lines))

    for label, text in (("pw6 list", PW_LIST_RED), ("pw7 line", PW_LINE_RED)):
        red = _obs(1, text)
        check("%s reporter, a HARD failure beside a flaky one: the failing "
              "check and its suite are named off the `N failed` block, the "
              "flaky one off the `N flaky` block, and the count reads all "
              "three tests: %r"
              % (label, (red.get("failing"), red.get("failingSuites"),
                         red.get("flaky"), red.get("ran"))),
              red.get("failing") == ["tests/hard.spec.js:2:1 › always fails"]
              and red.get("failingSuites") == ["tests/hard.spec.js"]
              and red.get("flaky") == [flaky_name]
              and red.get("ran") == 3 and red.get("outcome") is None
              and "playwright" in (red.get("failingBasis") or ""))

    proj = _obs(1, PW_LIST_PROJECT_RED)
    check("pw8 a PROJECT-prefixed name keeps its project, and the suite is "
          "still the file: %r"
          % ((proj.get("failing"), proj.get("failingSuites")),),
          proj.get("failing")
          == ["[alpha] › tests/hard.spec.js:2:1 › always fails"]
          and proj.get("failingSuites") == ["tests/hard.spec.js"]
          and proj.get("flaky")
          == ["[alpha] › tests/flaky.spec.js:2:1 › settles on retry"])

    plain = _obs(0, "  3 passed (1.2s)\n")
    check("pw9 ALLOW: a run with nothing flaky carries NO `flaky` key - an "
          "empty list would read as a claim somebody measured: %r"
          % (sorted(k for k in plain if k.startswith("flaky")),),
          "flaky" not in plain and "flakyBasis" not in plain
          and plain.get("ran") == 3)
    jest_green = _obs(0, "Tests:       4 passed, 4 total\n")
    check("pw10 ALLOW: another runner's summary is still read as that runner "
          "and grows no `flaky` key: %r" % (jest_green.get("suiteReader"),),
          jest_green.get("suiteReader") == "jest" and "flaky" not in jest_green)


def _remedy_cases(check):
    """The remedy line under `SAME SUITE COUNTED ONCE`, phase-scope only.

    THE REPRO: a phase gate `[test, coverage]` whose two steps print the same
    suite and the same count prints the duplication with no runnable way out
    of it - `main` has `res['subject']` (the phase id) and the manifest PATH
    in hand, and printed nothing that used either.
    """
    root = _harness.fixture_root("run-test-gate-remedy-")
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    say = os.path.join(root, "say.py")
    with open(say, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write(open(sys.argv[1]).read())\n"
                 "raise SystemExit(int(sys.argv[2]))\n")
    dup_out = os.path.join(root, "dup.txt")
    with open(dup_out, "w") as fh:
        fh.write(" PASS  src/cart.test.js\nTests  5 passed (5)\n")

    def _plan(gate, at=None):
        mp = os.path.join(at or root, "audit-plan.json")
        with open(mp, "w") as fh:
            json.dump({"meta": {"version": 2, "buildCommands": {
                "test": _step(sys.executable, say, dup_out, "0"),
                "coverage": _step(sys.executable, say, dup_out, "0")}},
                "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                            "testGate": gate, "tasks": [
                                {"id": "P1.1", "title": "t", "status":
                                 "in_progress", "files": ["src/a.ts"]}]}]},
                      fh)
        return mp

    mp = _plan(["test", "coverage"])
    lines = []
    code = M.main([mp, "P1", "--project-dir", root, "--no-reuse"],
                  out=lines.append)
    text = "\n".join(lines)
    remedy = [ln.strip() for ln in lines if ln.strip().startswith("remedy:")]
    check("rv1 THE REPRO: a phase gate whose two steps report the SAME suite "
          "and the SAME count prints the duplication with a runnable way out "
          "of it - a `retarget --gate-drop` line naming the SECOND entry, "
          "`coverage`, and the manifest path `main` already holds: %r"
          % (remedy,),
          code == M.E_OK and "SAME SUITE COUNTED ONCE" in text
          and len(remedy) == 1 and "retarget P1 --gate-drop coverage" in remedy[0]
          and mp in remedy[0] and "CLAUDE_PLUGIN_ROOT" in remedy[0]
          and "audit-task.py" in remedy[0])

    def _run_printed(line, project):
        """The printed remedy, run the way the plan's own commands run - under
        the POSIX shell `_proc_group` resolves, never `shell=True`, which is
        `cmd.exe` on Windows and would leave `${CLAUDE_PLUGIN_ROOT}` unexpanded.
        Nothing is added but the project directory a real terminal would
        already be standing in, itself quoted."""
        env = dict(os.environ)
        env["CLAUDE_PLUGIN_ROOT"] = _output.PLUGIN_ROOT
        argv, env, why = _pg.shell_invocation(
            line[len("remedy:"):].strip()
            + " --project-dir " + shlex.quote(project), env)
        if argv is None:
            return None, why
        proc = subprocess.run(argv, cwd=project, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        return proc.returncode, proc.stdout.decode("utf-8", "replace")[-400:]

    rv2_code, rv2_text = _run_printed(remedy[0], root)
    with open(mp, encoding="utf-8") as fh:
        after = json.load(fh)
    check("rv2 RUNNING THE PRINTED COMMAND, argv split and nothing added but "
          "the project directory a real terminal would already be standing "
          "in, drops `coverage` from the phase's own testGate: %r"
          % ((rv2_code, rv2_text, after["phases"][0].get("testGate")),),
          rv2_code == 0 and after["phases"][0]["testGate"] == ["test"])

    # A MANIFEST WHOSE PATH HAS A SPACE IN IT: the remedy printed it unquoted,
    # so the shell split it into two words and the command named a plan that
    # does not exist - on every platform, not only on Windows.
    spaced = os.path.join(root, "with space")
    os.mkdir(spaced)
    _harness.git(None, "init", "-q", spaced, prefix=_PLAIN_GIT)
    # Written fresh and not copied from `mp`: rv2's command saved `mp` through
    # the plan writer, which spells every path inside ITS checkout
    # repo-relative, and a step reading `say.py` from `root` runs nothing from
    # this one.
    sp_mp = _plan(["test", "coverage"], at=spaced)
    sp_lines = []
    M.main([sp_mp, "P1", "--project-dir", spaced, "--no-reuse"],
           out=sp_lines.append)
    sp_remedy = [ln.strip() for ln in sp_lines
                 if ln.strip().startswith("remedy:")]
    sp_code, sp_text = (_run_printed(sp_remedy[0], spaced) if sp_remedy
                        else (None, "no remedy printed"))
    with open(sp_mp, encoding="utf-8") as fh:
        sp_after = json.load(fh)
    check("rv5 RED-FIRST: from a manifest path WITH A SPACE the remedy carries "
          "the path as ONE quoted word, and runs as printed to drop `coverage` "
          "(mutation: print the path unquoted -> the command names a plan that "
          "does not exist -> red): %r"
          % ((sp_remedy, sp_code, sp_text,
              sp_after["phases"][0].get("testGate")),),
          len(sp_remedy) == 1 and shlex.quote(sp_mp) in sp_remedy[0]
          and shlex.split(sp_remedy[0])[-1] == sp_mp
          and sp_code == 0 and sp_after["phases"][0]["testGate"] == ["test"])

    task_lines = []
    M.main([mp, "P1", "--project-dir", root, "--no-reuse", "--task", "P1.1"],
          out=task_lines.append)
    _plan(["test", "coverage"])
    task_lines = []
    M.main([mp, "P1", "--project-dir", root, "--no-reuse", "--task", "P1.1"],
          out=task_lines.append)
    task_text = "\n".join(task_lines)
    check("rv3 ALLOW: a TASK-scope run of the same duplicated gate prints the "
          "duplication line and NO remedy - a phase retarget there would drop "
          "the wrong declaration, since the narrowing rules a task's own "
          "gate is corrected by are `_invariants`'s and not "
          "`meta.phaseGate`'s: %r"
          % ([ln for ln in task_lines if "remedy:" in ln],),
          "SAME SUITE COUNTED ONCE" in task_text
          and not any("remedy:" in ln for ln in task_lines))

    def _vitest_other(_project, command, _timeout=None):
        return 0, (" PASS  src/user.test.js\nTests  5 passed (5)\n"
                   if "user" in command else
                   " PASS  src/cart.test.js\nTests  5 passed (5)\n"), {}

    res_diff = M.run_gate(root, [("cart", "npx vitest run src/cart.test.js"),
                                 ("user", "npx vitest run src/user.test.js")],
                          runner=_vitest_other)
    res_diff["manifestPath"] = mp
    res_diff["subject"] = "P1"
    diff_lines = []
    M.render(res_diff, out=diff_lines.append)
    check("rv4 ALLOW: two steps of equal count over DIFFERENT suites print "
          "neither the duplication line nor a remedy (`sc5` stays green) - "
          "even with `manifestPath` present, there is no `SAME SUITE` group "
          "to hang a remedy off of: %r"
          % ([ln for ln in diff_lines if "remedy:" in ln],),
          not any("SAME SUITE" in ln for ln in diff_lines)
          and not any("remedy:" in ln for ln in diff_lines))


def _record_order_cases(check):
    """A PIN, NO BEHAVIOUR CHANGE: the ledger row is written before the first
    verdict banner, so a run cut off mid-render still leaves its row.
    """
    root = _harness.fixture_root("run-test-gate-order-")
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    say = os.path.join(root, "say.py")
    with open(say, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write('Tests: 1 failed, 0 passed, 1 total\\n')\n"
                 "raise SystemExit(1)\n")
    mp = os.path.join(root, "audit-plan.json")
    with open(mp, "w") as fh:
        json.dump({"meta": {"version": 2, "buildCommands": {
            "test": _step(sys.executable, say)}},
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "testGate": ["test"], "tasks": []}]}, fh)

    class _CutOff(Exception):
        pass

    seen = []

    def _raising_out(line):
        seen.append(line)
        if str(line).startswith(M._VERDICT_BANNERS):
            raise _CutOff("cut off at the first verdict banner")

    try:
        M.main([mp, "P1", "--project-dir", root, "--no-reuse", "--record"],
              out=_raising_out)
        raised = False
    except _CutOff:
        raised = True
    recorded_line = [ln for ln in seen if ln.startswith("  evidence: recorded")]
    rows = _ev_io.read_rows(root, manifest_path=mp)["rows"]
    check("dg22 THE RECORD IS WRITTEN BEFORE THE BANNER: `_record_run` already "
          "runs before `render`, so a run cut off AT the first verdict "
          "banner still leaves `evidence: recorded <runId>` printed and the "
          "run held as its record in the plan - never a run that answered "
          "and left no trace of it: %r"
          % ((raised, len(recorded_line), len(rows)),),
          raised and len(recorded_line) == 1 and len(rows) == 1)


def _excluded_cases(check):
    """The declared narrowing, printed rather than silently applied - and the
    statement that nothing here could tell a suite from a hook list.
    """
    root = _harness.fixture_root("run-test-gate-excluded-")
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    lint_out = os.path.join(root, "lint.txt")
    with open(lint_out, "w") as fh:
        fh.write("check yaml.................................."
                 "............................Passed\n")
    # NAMED FOR THE WRAPPER IT STANDS IN FOR, not "say.py" - `wrapper_words`
    # (and so `ran_count`/`measured_state`) matches on the COMMAND STRING, and
    # this is the one case here that needs the lint step to measure real HOOK
    # checks (`MEASURED_CHECKS`) rather than an unknowable count, so the
    # `suiteReader`-vs-`measured` mutation has something to disagree about.
    say = os.path.join(root, "pre-commit-lint.py")
    with open(say, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write(open(sys.argv[1]).read())\n"
                 "raise SystemExit(0)\n")

    def _plan(exclude):
        mp = os.path.join(root, "audit-plan.json")
        meta = {"version": 2, "buildCommands": {
            "lint": _step(sys.executable, say, lint_out),
            "test": _step(sys.executable, say, lint_out)}}
        if exclude:
            meta["phaseGate"] = {"exclude": exclude}
        with open(mp, "w") as fh:
            json.dump({"meta": meta,
                       "phases": [{"id": "P1", "title": "p", "status":
                                   "in_progress", "testGate": ["lint"],
                                   "tasks": []}]}, fh)
        return mp

    mp = _plan(["test"])
    lines = []
    M.main([mp, "P1", "--project-dir", root, "--no-reuse"], out=lines.append)
    check("xg1 RED-FIRST: a phase gate excluding `test` prints, under its "
          "header, which buildCommands key `meta.phaseGate.exclude` "
          "declares out of this gate - naming it rather than leaving a "
          "reader to diff `meta.buildCommands` against `testGate` by hand: %r"
          % ([ln for ln in lines if "excluded:" in ln],),
          any("excluded:" in ln and "test" in ln for ln in lines))
    check("xg2 RED-FIRST: a lint-only gate under that exclude - a "
          "`pre-commit`-shaped step that MEASURED real checks and recognised "
          "no test runner's summary - prints `PHASE GATE RAN NO SUITE` "
          "above the verdict: %r"
          % ([ln for ln in lines if "PHASE GATE RAN NO SUITE" in ln],),
          any(ln.startswith("PHASE GATE RAN NO SUITE") for ln in lines)
          and "test" in [ln for ln in lines
                        if ln.startswith("PHASE GATE RAN NO SUITE")][0])

    mp_none = _plan(None)
    lines_none = []
    M.main([mp_none, "P1", "--project-dir", root, "--no-reuse"],
          out=lines_none.append)
    check("xg3 ALLOW: a plan with no `meta.phaseGate.exclude` at all prints "
          "NEITHER line - there is nothing declared out of this gate to "
          "name, and nothing here refuses a green verdict either way: %r"
          % ([ln for ln in lines_none
              if "excluded:" in ln or "PHASE GATE RAN NO SUITE" in ln],),
          not any("excluded:" in ln or "PHASE GATE RAN NO SUITE" in ln
                 for ln in lines_none))

    # --- xg4: RED-FIRST - `meta.phaseGate.exclude` edited AFTER `testGate` -
    # `phase_gate_default` alone answers "what would a gate built TODAY drop",
    # which is a DIFFERENT claim from "was not run here": a phase's own
    # `testGate` can still carry a key `exclude` now lists, and that key RUNS.
    # The fixture is built so the two readings disagree - `test` is excluded
    # AND still in `testGate` (stale), `coverage` is excluded and genuinely
    # absent from `testGate` (true) - so a version reading `exclude` alone
    # cannot tell them apart and this case can.
    stale_mp = os.path.join(root, "audit-plan-stale.json")
    with open(stale_mp, "w") as fh:
        json.dump({"meta": {"version": 2, "buildCommands": {
            "lint": _step(sys.executable, say, lint_out),
            "test": _step(sys.executable, say, lint_out),
            "coverage": _step(sys.executable, say, lint_out)},
            "phaseGate": {"exclude": ["test", "coverage"]}},
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "testGate": ["lint", "test"], "tasks": []}]}, fh)
    stale_lines = []
    M.main([stale_mp, "P1", "--project-dir", root, "--no-reuse"],
          out=stale_lines.append)
    excluded_line = [ln for ln in stale_lines if "excluded:" in ln]
    check("xg4 RED-FIRST: `test` is STILL in this phase's `testGate` - it "
          "RAN, whatever `meta.phaseGate.exclude` now says - so the line "
          "must not name it; `coverage` truly is not in `testGate`, so the "
          "line must name that one instead: %r" % (excluded_line,),
          len(excluded_line) == 1
          and excluded_line[0]
          == "  excluded: coverage - meta.phaseGate.exclude declares them "
             "out of this phase's gate; they were not run here")

    # --- xg5: a `review-only:` step handed to the gate anyway (an older plan) -
    ro_mp = os.path.join(root, "audit-plan-review-only.json")
    with open(ro_mp, "w") as fh:
        json.dump({"meta": {"version": 2, "buildCommands": {
            "lint": _step(sys.executable, say, lint_out),
            "claimsMatchCode": "review-only: sign-off reviewer refuses "
                               "diff prose that (claims) more than the code"}},
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "testGate": ["lint", "claimsMatchCode"],
                        "tasks": []}]}, fh)
    ro_lines = []
    ro_code = M.main([ro_mp, "P1", "--project-dir", root, "--no-reuse"],
                     out=ro_lines.append)
    ro_text = "\n".join(ro_lines)
    check("xg5 RED-FIRST: a `review-only:` gate step is recorded as not a "
          "command - no shell run (a shell would exit non-zero on it), the "
          "gate stays green, and the line names the remedy: %r"
          % ((ro_code, [ln for ln in ro_lines if "not a command" in ln]),),
          ro_code == 0 and "GATE GREEN" in ro_text
          and "claimsMatchCode" in ro_text
          and any("not a command" in ln and "claimsMatchCode" in ln
                  and "derive" in ln for ln in ro_lines)
          and len([ln for ln in ro_lines if "claimsMatchCode" in ln]) == 1)


def _derived_gate_cases(check):
    """The derived sign-off gate, in shadow first: a phase's `testGateDerived`
    either replaces the phase's gate (`meta.phaseGate.mode == "enforce"`) or
    rides beside it (`"shadow"`), and this run has to grade itself against
    whichever one it actually was measured under.
    """
    def _plan(root, say, phase_extra, meta_extra):
        mp = os.path.join(root, "audit-plan.json")
        meta = {"version": 2,
                "buildCommands": {"pytest": _step(sys.executable, say)}}
        meta.update(meta_extra)
        phase = {"id": "P1", "title": "p", "status": "in_progress",
                 "testGate": ["pytest"], "tasks": []}
        phase.update(phase_extra)
        with open(mp, "w") as fh:
            json.dump({"meta": meta, "phases": [phase]}, fh)
        return mp

    # --- dg3: a derived (enforce) run that skipped a listed suite ----------
    root = _harness.fixture_root("run-test-gate-derived-")
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    say = os.path.join(root, "say.py")
    with open(say, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write('tests/test_a.py::"
                 "test_one PASSED\\n')\n"
                 "sys.stdout.write('tests/test_b.py::"
                 "test_two PASSED\\n')\n"
                 "sys.stdout.write('2 passed in 0.01s\\n')\n"
                 "raise SystemExit(0)\n")
    derived = {"entry": "pytest",
               "tests": ["tests/test_a.py",
                        "tests/test_b.py",
                        "tests/test_c.py"],
               "narrowed": True}
    mp = _plan(root, say,
              {"testGateBasis": "derived", "testGateDerived": derived},
              {"phaseGate": {"mode": "enforce"}})
    lines = []
    M.main([mp, "P1", "--project-dir", root, "--no-reuse", "--record"],
          out=lines.append)
    check("dg3 RED-FIRST: a derived gate listing three suites whose run "
          "named only two comes back `GATE COULD NOT RUN`, never `GATE "
          "GREEN` - the step's own exit code answered a narrower question "
          "than the phase recorded, and that is not this run's verdict: %r"
          % ([ln for ln in lines
              if "DERIVED RUN NAMED" in ln or ln.startswith(
                  M._VERDICT_BANNERS)],),
          any(ln.startswith("GATE COULD NOT RUN:") for ln in lines)
          and not any(ln.startswith("GATE GREEN:") for ln in lines)
          and any("DERIVED RUN NAMED 2 OF 3 LISTED SUITES" in ln
                  and "test_c.py" in ln for ln in lines))
    check("dg3n RED-FIRST: `testGateDerived.narrowed` is true, but this run "
          "did not name every listed suite - the derived-step gap already "
          "graded it `could-not-run` - so the sign-off line must not claim "
          "this run MEASURED the derived gate; the two sentences cannot "
          "both be true of one run: %r"
          % ([ln for ln in lines if ln.startswith("NARROWED sign-off:")],),
          not any(ln.startswith("NARROWED sign-off:")
                 and "measured the DERIVED gate" in ln for ln in lines)
          and any(ln.startswith("NARROWED sign-off:")
                 and "did not name every listed suite" in ln
                 and "certifies nothing" in ln for ln in lines))

    # --- dg3g: a derived run that DID name every listed suite -- the allow -
    # narrowed sign-off's measured line still prints exactly as before, which
    # is the direction `dg3n` above must not have broken.
    root1b = _harness.fixture_root("run-test-gate-derived-full-")
    _harness.git(None, "init", "-q", root1b, prefix=_PLAIN_GIT)
    say1b = os.path.join(root1b, "say.py")
    with open(say1b, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write('tests/test_a.py::"
                 "test_one PASSED\\n')\n"
                 "sys.stdout.write('tests/test_b.py::"
                 "test_two PASSED\\n')\n"
                 "sys.stdout.write('2 passed in 0.01s\\n')\n"
                 "raise SystemExit(0)\n")
    derived_full = {"entry": "pytest",
                    "tests": ["tests/test_a.py", "tests/test_b.py"],
                    "narrowed": True}
    mp1b = _plan(root1b, say1b,
                {"testGateBasis": "derived", "testGateDerived": derived_full},
                {"phaseGate": {"mode": "enforce"}})
    lines1b = []
    M.main([mp1b, "P1", "--project-dir", root1b, "--no-reuse", "--record"],
          out=lines1b.append)
    check("dg3g ALLOW: a run that named every listed suite still prints the "
          "measured NARROWED line unchanged - suppressing it is only for a "
          "run the derived-step gap actually graded `could-not-run`: %r"
          % ([ln for ln in lines1b if ln.startswith("NARROWED sign-off:")],),
          any(ln.startswith("NARROWED sign-off:")
              and "measured the DERIVED gate" in ln
              and "2 of 2 listed checks" in ln
              and "before P1 is whole" in ln for ln in lines1b))
    rows_derived = _ev_io.read_rows(root, manifest_path=_ev_io.plan_file_of(root))["rows"]
    check("dg3s ALLOW: an ENFORCE-mode run - `phase.testGateBasis` is "
          "already `derived` - prints no `shadow:` line and records no "
          "`shadow` field: asking whether the derived gate `would have` "
          "caught what it just ran is a question with no content",
          not any(ln.startswith("shadow:") for ln in lines)
          and "shadow" not in (rows_derived[0] if rows_derived else {}))

    root2 = _harness.fixture_root("run-test-gate-derived-narrow-off-")
    _harness.git(None, "init", "-q", root2, prefix=_PLAIN_GIT)
    say2 = os.path.join(root2, "say.py")
    with open(say2, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write('tests/test_a.py::"
                 "test_one PASSED\\n')\n"
                 "sys.stdout.write('1 passed in 0.01s\\n')\n"
                 "raise SystemExit(0)\n")
    derived_off = {"entry": "pytest", "tests": ["tests/test_a.py"],
                  "narrowed": False}
    mp2 = _plan(root2, say2,
               {"testGateBasis": "derived", "testGateDerived": derived_off},
               {"phaseGate": {"mode": "enforce"}})
    lines2 = []
    M.main([mp2, "P1", "--project-dir", root2, "--no-reuse", "--record"],
          out=lines2.append)
    check("dg3-allow NARROWED prints NOTHING when `testGateDerived.narrowed` "
          "is false - a derivation that computed nothing to narrow to earns "
          "no claim that a narrower gate ran",
          not any(ln.startswith("NARROWED sign-off:") for ln in lines2))

    # --- dg19: a wide (shadow) run over two failing suites, one listed -----
    root3 = _harness.fixture_root("run-test-gate-shadow-")
    _harness.git(None, "init", "-q", root3, prefix=_PLAIN_GIT)
    say3 = os.path.join(root3, "say.py")
    with open(say3, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write('FAILED tests/test_a.py::"
                 "test_one - AssertionError\\n')\n"
                 "sys.stdout.write('FAILED tests/"
                 "test_other.py::test_two - AssertionError\\n')\n"
                 "sys.stdout.write('2 failed in 0.02s\\n')\n"
                 "raise SystemExit(1)\n")
    derived_shadow = {"entry": "pytest",
                      "tests": ["tests/test_a.py"],
                      "narrowed": False}
    mp3 = _plan(root3, say3, {"testGateDerived": derived_shadow},
               {"phaseGate": {"mode": "shadow"}})
    lines3 = []
    M.main([mp3, "P1", "--project-dir", root3, "--no-reuse", "--record"],
          out=lines3.append)
    rows3 = _ev_io.read_rows(root3, manifest_path=mp3)["rows"]
    check("dg19 RED-FIRST: a WIDE run of a shadow-mode phase with two "
          "failing suites, one of them listed in `testGateDerived.tests`, "
          "records `shadow.missed` of one - the suite the derived gate "
          "would NOT have caught: %r"
          % ([ln for ln in lines3 if ln.startswith("shadow:")],),
          any(ln == "shadow: derived would have listed 1 of 2 failing "
                     "suite(s)" for ln in lines3)
          and len(rows3) == 1
          and rows3[0].get("shadow", {}).get("listed") == 1
          and rows3[0].get("shadow", {}).get("full") == 2
          and rows3[0].get("shadow", {}).get("missed")
          == ["tests/test_other.py"])

    # --- dg19-allow: a plan with no meta.phaseGate.mode records no shadow --
    root4 = _harness.fixture_root("run-test-gate-shadow-off-")
    _harness.git(None, "init", "-q", root4, prefix=_PLAIN_GIT)
    say4 = os.path.join(root4, "say.py")
    with open(say4, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write('FAILED tests/test_a.py::"
                 "test_one - AssertionError\\n')\n"
                 "sys.stdout.write('FAILED tests/"
                 "test_other.py::test_two - AssertionError\\n')\n"
                 "sys.stdout.write('2 failed in 0.02s\\n')\n"
                 "raise SystemExit(1)\n")
    mp4 = _plan(root4, say4, {"testGateDerived": derived_shadow}, {})
    lines4 = []
    M.main([mp4, "P1", "--project-dir", root4, "--no-reuse", "--record"],
          out=lines4.append)
    rows4 = _ev_io.read_rows(root4, manifest_path=_ev_io.plan_file_of(root4))["rows"]
    check("dg19-allow: a plan with no `meta.phaseGate.mode` at all records "
          "no `shadow` field and prints no shadow line, even with the same "
          "two failing suites and a `testGateDerived` on the phase",
          not any(ln.startswith("shadow:") for ln in lines4)
          and "shadow" not in (rows4[0] if rows4 else {}))

    # --- dg20: SHADOW mode with `testGateBasis` already `derived` -----------
    # An independent case from `dg3s` above: that one is mode `enforce`, so
    # `shadow_gate_claim`'s own first line - `mode != "shadow"` - already
    # returns None before its `testGateBasis` guard is ever reached. This
    # fixture sets mode to `shadow` so the FIRST guard cannot be what is
    # doing the work, and isolates the second one alone.
    root5 = _harness.fixture_root("run-test-gate-shadow-derived-")
    _harness.git(None, "init", "-q", root5, prefix=_PLAIN_GIT)
    say5 = os.path.join(root5, "say.py")
    with open(say5, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write('FAILED tests/test_a.py::"
                 "test_one - AssertionError\\n')\n"
                 "sys.stdout.write('FAILED tests/"
                 "test_other.py::test_two - AssertionError\\n')\n"
                 "sys.stdout.write('2 failed in 0.02s\\n')\n"
                 "raise SystemExit(1)\n")
    mp5 = _plan(root5, say5,
               {"testGateBasis": "derived", "testGateDerived": derived_shadow},
               {"phaseGate": {"mode": "shadow"}})
    lines5 = []
    M.main([mp5, "P1", "--project-dir", root5, "--no-reuse", "--record"],
          out=lines5.append)
    rows5 = _ev_io.read_rows(root5, manifest_path=_ev_io.plan_file_of(root5))["rows"]
    check("dg20 RED-FIRST: mode `shadow` AND `phase.testGateBasis == "
          "\"derived\"` together still record no `shadow` field and print "
          "no `shadow:` line, on the SAME two failing suites `dg19` reads a "
          "shadow claim from - the `testGateBasis` guard has to fire on its "
          "own, not only alongside `mode != \"shadow\"`",
          not any(ln.startswith("shadow:") for ln in lines5)
          and "shadow" not in (rows5[0] if rows5 else {}))

    # --- dg21: the derived-step gap must not overwrite an earlier no-verdict
    # outcome/outcomeBasis a step already carries - it appends its own reason
    # instead. The entry here reports one no-verdict signature of its own
    # (a vitest-shaped "no test files" exit) AND names fewer of the listed
    # suites than `testGateDerived.tests` records, so both arms fire on the
    # SAME step. Driven through `run_gate` directly, the same seam `lc16`
    # above uses, because `outcomeBasis` is an in-memory field - it is not
    # among `_evidence_io.STEP_KEYS`, so a committed row is the wrong place
    # to read it back from.
    root6 = _harness.fixture_root("run-test-gate-derived-gap-keeps-")
    _harness.git(None, "init", "-q", root6, prefix=_PLAIN_GIT)
    say6 = os.path.join(root6, "say6.py")
    with open(say6, "w") as fh:
        fh.write("import sys\n"
                 "sys.stdout.write('tests/test_a.py::test_one\\n')\n"
                 "sys.stdout.write('No test files found, exiting with "
                 "code 1\\n')\n"
                 "raise SystemExit(1)\n")
    res6 = M.run_gate(root6, [("pytest", _step(sys.executable, say6))],
                      derived_check={"entry": "pytest",
                                     "tests": ["tests/test_a.py",
                                              "tests/test_b.py"]})
    step6 = res6["steps"][0]
    check("dg21 RED-FIRST: the step's own no-verdict signature ('vitest "
          "found no test file to run') stays on `outcomeBasis`, and the "
          "derived-gap reason is APPENDED to it rather than replacing it: %r"
          % (step6.get("outcomeBasis"),),
          step6.get("outcome") == M.CANNOT_RUN
          and "vitest found no test file to run" in
              (step6.get("outcomeBasis") or "")
          and "DERIVED RUN NAMED 1 OF 2 LISTED SUITES" in
              (step6.get("outcomeBasis") or ""))


def _own_cases(check):
    """`--own`: an executor's own tests, through the runner rather than bare
    Bash - the bounded render reaches the caller, the whole raw output
    reaches a local log file nobody's context ever sees, and nothing here
    is ever recorded.
    """
    root = _harness.fixture_root("run-test-gate-own-")
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    big_n = _ev_io.MAX_FAILING + 20
    big_script = os.path.join(root, "big_fail.py")
    with open(big_script, "w") as fh:
        fh.write("import sys\n"
                 "N = %d\n" % (big_n,)
                 + "for i in range(N):\n"
                   "    print('FAILED tests/test_a.py::test_%d - "
                   "AssertionError' % i)\n"
                   "print('=== %d failed in 0.01s ===' % N)\n"
                   "sys.exit(1)\n")
    entry = "%s tests/test_a.py" % (_step(sys.executable, big_script),)

    def _plan(gate, add=None, files=None, gate_basis="declared",
             task_id="P1.1"):
        mp = os.path.join(root, "audit-plan.json")
        tests = {"gateBasis": gate_basis}
        if gate is not None:
            tests["gate"] = gate
        if add is not None:
            tests["add"] = add
        task = {"id": task_id, "title": "t", "status": "in_progress",
               "tests": tests}
        if files is not None:
            task["files"] = files
        with open(mp, "w") as fh:
            json.dump({"meta": {"version": 2, "buildCommands": {
                "lint": "true"}},
                "phases": [{"id": "P1", "title": "p", "status":
                            "in_progress", "testGate": ["lint"],
                            "tasks": [task]}]}, fh)
        return mp

    mp = _plan([entry], add=["tests/test_a.py: covers a"])

    def _run_own(*extra):
        lines = []
        code = M.main([mp, "P1", "--project-dir", root, "--own",
                      "--task", "P1.1"] + list(extra), out=lines.append)
        return code, lines

    code, lines = _run_own("--quiet")
    named = [ln for ln in "\n".join(lines).splitlines()
            if "tests/test_a.py::test_" in ln]
    log_lines = [ln for ln in lines if ln.strip().startswith("raw log:")]
    check("tk1 THE REPRO/RED-FIRST: a fake runner printing far more lines "
          "than the bound, through `--own --quiet`, renders no more than "
          "the bounded failing lines - never the %d this step actually "
          "printed: %r" % (big_n, (len(named), len(log_lines))),
          code == M.E_FAIL and len(named) == _ev_io.MAX_FAILING
          and len(log_lines) == 1)
    log_path = log_lines[0].split("raw log:", 1)[1].strip()
    with open(log_path, encoding="utf-8") as fh:
        log_text = fh.read()
    check("tk1b ...and the LOG holds every line the bounded render dropped: "
          "%r" % (log_text.count("FAILED tests/test_a.py::test_"),),
          log_text.count("FAILED tests/test_a.py::test_") == big_n)

    # A COLON IS NOT A LEGAL CHARACTER IN A WINDOWS FILE NAME, and the run id's
    # time stamp carries two - so a log named by the raw id died on `open` and
    # every `--own` run there crashed. The name is made portable; the id is not.
    log_name = os.path.basename(log_path)
    fresh_id = _ev_io.new_run_id()
    check("own11 RED-FIRST: the raw log's FILE NAME is portable - the run id "
          "with every character outside `[A-Za-z0-9._-]` made `-`, so no colon "
          "(mutation: name the log by the raw run id -> red): %r"
          % ((log_name, M.own_log_name("2026-09-29T10:20:02Z.536528")),),
          ":" not in log_name
          and re.match(r"^\d{4}-\d\d-\d\dT\d\d-\d\d-\d\dZ\.[0-9a-f]{6}\.log$",
                        log_name) is not None
          and M.own_log_name("2026-09-29T10:20:02Z.536528")
          == "2026-09-29T10-20-02Z.536528.log")
    check("own12 ALLOW: ...and the RUN ID ITSELF is untouched - the ledger's "
          "`runId` keeps its colons, because only the file name was the "
          "problem and the id is a recorded value readers already hold: %r"
          % (fresh_id,),
          re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\.[0-9a-f]{6}$",
                    fresh_id) is not None)

    own2_lines = []
    own2_code = M.main([mp, "P1", "--project-dir", root, "--own"],
                       out=own2_lines.append)
    check("own2 ALLOW: `--own` requires `--task` - an executor's own tests "
          "are a task's claim, never a phase's, and the sentence names "
          "THAT reason rather than merely refusing by some other path: %r"
          % (own2_lines,),
          own2_code == M.E_ASK
          and any("--own requires --task" in ln for ln in own2_lines))
    own3_lines = []
    own3_code = M.main([mp, "P1", "--project-dir", root, "--own", "--task",
                       "P1.1", "--record"], out=own3_lines.append)
    check("own3 ALLOW: `--own` refuses `--record` - this run writes no row "
          "and no pointer, ever, and the sentence names `--record` rather "
          "than refusing by some other path: %r" % (own3_lines,),
          own3_code == M.E_ASK
          and any("--own refuses --record" in ln for ln in own3_lines))
    own4_lines = []
    own4_code = M.main([mp, "P1", "--project-dir", root, "--own", "--task",
                       "P1.1", "--reconcile"], out=own4_lines.append)
    check("own4 ALLOW: `--own` refuses `--reconcile` - there is no pointer "
          "from this path for it to repair, and the sentence names "
          "`--reconcile`: %r" % (own4_lines,),
          own4_code == M.E_ASK
          and any("--own refuses --reconcile" in ln for ln in own4_lines))

    gate_only_mp = _plan(None, gate_basis="cleared", task_id="P1.1")
    go_lines = []
    go_code = M.main([gate_only_mp, "P1", "--project-dir", root, "--own",
                      "--task", "P1.1"], out=go_lines.append)
    check("own5 A GATE-ONLY TASK HEARS THE IDENTICAL SENTENCE: nothing of "
          "its own points at its own tests, whether that is because it "
          "declared no entries at all or because every entry it declared "
          "got filtered out - exit 2, naming the task and its gateBasis: %r"
          % (go_lines,),
          go_code == M.E_ASK
          and any("P1.1 declares no gate entry pointed at its own "
                  "tests.add paths (tests.gateBasis=cleared)" in ln
                  and "nothing of its own to run" in ln
                  for ln in go_lines))

    log_dir = os.path.dirname(log_path)
    check("own6 the log directory carries the .gitignore marker "
          "`ensure_local_dir` drops - self-ignoring the moment it exists, "
          "whatever the repository's own `.gitignore` does or does not say: "
          "%r" % (log_dir,),
          os.path.isfile(os.path.join(log_dir, ".gitignore"))
          and open(os.path.join(log_dir, ".gitignore")).read().strip()
          .endswith("*"))
    check("own7 ABSENT `logsDir` MEANS THE CONFIG DEFAULT: no config file "
          "exists in this fixture project at all, and the log still lands "
          "under `.claude/logs/gate-raw` - the same default "
          "`hooks/_config.DEFAULTS['logsDir']` names: %r" % (log_dir,),
          log_dir.replace("\\", "/").endswith(
              ".claude/logs/gate-raw"))

    before_rows = _ev_io.read_rows(root, manifest_path=_ev_io.plan_file_of(root))["rows"]
    _run_own()
    after_rows = _ev_io.read_rows(root, manifest_path=_ev_io.plan_file_of(root))["rows"]
    check("own8 NOTHING IS RECORDED: the ledger carries exactly as many "
          "rows after an `--own` run as before it - no row, and so no "
          "pointer either, whatever the plan's own testEvidence says: %r"
          % ((len(before_rows), len(after_rows)),),
          len(before_rows) == 0 and len(after_rows) == 0)

    # --- own_gate_of, at the unit level: what gets kept and what does not --
    shared_mp_manifest = {
        "meta": {"version": 2, "buildCommands": {"lint": "true",
                                                  "test": "pytest -q"}},
        "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                    "testGate": ["lint", "test"], "tasks": [
                        {"id": "P1.1", "title": "own", "status":
                         "in_progress",
                         "tests": {"gateBasis": "declared",
                                  "gate": ["test", entry,
                                          "%s tests/other.py"
                                          % (_step(sys.executable,
                                                  big_script),)],
                                  "add": ["tests/test_a.py: covers a"]}},
                        {"id": "P1.2", "title": "borrowed", "status":
                         "in_progress"}]}]}
    own_kept, own_source, own_err = M.own_gate_of(
        shared_mp_manifest, "P1", "P1.1")
    check("own9 A `meta.buildCommands` KEY IS NEVER KEPT, whatever it is "
          "spelled - `test` names a build step this task's own claim "
          "cannot narrow, so only the LITERAL command pointed at "
          "`tests/test_a.py` survives, and the entry pointed at "
          "`tests/other.py` (not this task's own path) is dropped too: %r"
          % (own_kept,),
          own_err is None and own_source == "task" and len(own_kept) == 1
          and own_kept[0][0] == entry)
    borrowed_kept, borrowed_source, borrowed_err = M.own_gate_of(
        shared_mp_manifest, "P1", "P1.2")
    check("own10 A TASK MEASURED BY ITS PHASE'S GATE HAS NOTHING OF ITS "
          "OWN, by definition - `own_gate_of` refuses it exactly as it "
          "refuses a task whose every entry got filtered out, never by "
          "falling back to the phase's gate: %r" % (borrowed_err,),
          borrowed_kept is None and borrowed_source is None
          and "P1.2 declares no gate entry" in (borrowed_err or ""))
    # own10's borrowed task names no test, so a rule that let the phase's
    # gate count as the task's own would still keep nothing there. This one
    # declares the very test file the phase's gate names, which is the shape
    # that tells "the phase's entry is never the task's own" from a rule that
    # merely filters it out by path.
    named_manifest = json.loads(json.dumps(shared_mp_manifest))
    named_manifest["phases"][0]["testGate"] = ["lint", entry]
    named_manifest["phases"][0]["tasks"].append(
        {"id": "P1.3", "title": "named by the phase", "status": "in_progress",
         "tests": {"add": ["tests/test_a.py: covers a"]}})
    named_kept, named_source, named_err = M.own_gate_of(
        named_manifest, "P1", "P1.3")
    check("own13 a task with no gate of its own is refused even when the "
          "PHASE's gate names exactly its tests.add file - that entry is the "
          "phase's, not the task's: %r" % ((named_kept, named_err),),
          named_kept is None and named_source is None
          and "P1.3 declares no gate entry" in (named_err or ""))


def _unrecorded_cases(check):
    """A `--record` run that stored nothing, a repeat of a banner, and the
    ownership test behind the tree-changed banner.

    A FUNCTION SO THE BLOCK CAN BE NAMED, for `_interrupt_cases`' reason: the
    fixture is a real committed repository, and an escape while it is built has
    to arrive as one failing case.
    """
    # --- _declared_by through classify_mutations ---------------------------
    # EXACT MATCH IS THE REVERSION THIS PAIR GOES RED ON: a `files` entry of
    # `src/a.ts:12-20` names a line range of a file, and one naming `lib` means
    # every file under it, so a write to either is the gate rewriting its subject.
    _rng = M.classify_mutations([" M src/a.ts"], ["src/a.ts:12-20"])
    _dir = M.classify_mutations(["?? lib/deep/x.ts"], ["lib"])
    _sib = M.classify_mutations(["?? lib-old/x.ts"], ["lib"])
    check("ur1 a change to a file declared with a line range is OWNED: %r"
          % (_rng,), _rng[0] == [" M src/a.ts"] and _rng[1] == [])
    check("ur2 ...a change under a declared DIRECTORY entry is owned: %r"
          % (_dir,), _dir[0] == ["?? lib/deep/x.ts"] and _dir[1] == [])
    check("ur3 ...and a sibling that only shares the prefix is foreign, the "
          "direction that fails if the directory rule is widened to a bare "
          "prefix: %r" % (_sib,),
          _sib[0] == [] and _sib[1] == ["?? lib-old/x.ts"])

    root = _harness.fixture_root("run-test-gate-unrecorded-")
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    os.makedirs(os.path.join(root, ".claude"))
    os.makedirs(os.path.join(root, "src"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    with open(os.path.join(root, "src", "a.py"), "w") as fh:
        fh.write("declared = 1\n")
    # A gate that passes and names a suite file the work does not own, so the
    # runner reader finds a path and the overlap is EMPTY rather than unknown.
    with open(os.path.join(root, "emit.py"), "w") as fh:
        # Bytes, not print(): the gate child inherits PYTHONIOENCODING, and a
        # legacy code page cannot encode the tick the runner reader keys on.
        fh.write("import sys\n"
                 "sys.stdout.buffer.write(('\\u2713 other/x.test.js (1 tests)\\n'"
                 "\n                          'Test Files  1 passed (1)\\n')"
                 ".encode('utf-8'))\n")
    mp = os.path.join(root, "docs", "audit", "audit-plan.json")
    with open(mp, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": {
                       "ok": "true", "emit": "python3 emit.py",
                       "red": "false"}},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"},
                              {"id": "P2", "title": "two",
                               "shard": "phases/P2.json"}]}, fh)
    for pid, gate in (("P1", ["ok"]), ("P2", ["emit"])):
        with open(os.path.join(root, "docs", "audit", "phases", pid + ".json"),
                  "w") as fh:
            json.dump({"id": pid, "title": pid, "status": "in_progress",
                       "testGate": gate, "tasks": [
                           {"id": pid + ".1", "title": "t",
                            "status": "in_progress", "files": ["src/a.py"]}]},
                      fh)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "docs", ".claude", "src", "emit.py"],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    evdir = os.path.join(root, "docs", "audit", "evidence")

    def _run(phase, *extra):
        lines = []
        code = M.main([mp, phase, "--project-dir", root] + list(extra),
                      out=lines.append)
        return code, "\n".join(lines)

    # --- a --record run that stored nothing --------------------------------
    first_code, _first = _run("P1", "--record", "--no-reuse")
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json")) as fh:
        first_record = json.load(fh).get("lastRun")
    check("ur4 SETUP: a first --record run stores its record in the shard, "
          "writes no evidence directory, and exits 0: %r"
          % ((first_code, os.path.isdir(evdir), bool(first_record)),),
          first_code == M.E_OK and not os.path.isdir(evdir)
          and isinstance(first_record, dict))
    # THE PLAN-FILE LOCK HELD PAST THE WAIT is what leaves a run unrecorded now:
    # with no row written, the record is all `--record` stores.
    import _locks
    was_session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    was_wait = getattr(_ev_io, "RECORD_WAIT_SECONDS", None)
    os.environ["CLAUDE_CODE_SESSION_ID"] = "ur-gate-run"
    _ev_io.RECORD_WAIT_SECONDS = 0.3
    _locks.acquire(root, "index", session="ur-holder", out=lambda *_a: None)
    try:
        bad_code, bad = _run("P1", "--record", "--no-reuse")
        plain_code, plain = _run("P1", "--no-reuse")
        json_code, _json = _run("P1", "--record", "--no-reuse", "--json")
        full_code, full = _run("P1", "--record", "--no-reuse", "--quiet")
    finally:
        _locks.release(root, "index", session="ur-holder", out=lambda *_a: None)
        if was_session is None:
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        else:
            os.environ["CLAUDE_CODE_SESSION_ID"] = was_session
        if was_wait is None:
            delattr(_ev_io, "RECORD_WAIT_SECONDS")
        else:
            _ev_io.RECORD_WAIT_SECONDS = was_wait
    check("ur5 THE FAULT: --record whose record cannot be written stores "
          "nothing, and the exit says so with the distinct code and prints no "
          "GATE GREEN: %r" % ((bad_code, bad[-300:]),),
          bad_code == M.E_UNRECORDED and bad_code not in (M.E_OK, M.E_FAIL,
                                                          M.E_ASK)
          and "evidence: NOT recorded" in bad and "GATE GREEN" not in bad)
    check("ur6 ...and the SAME run without --record is unchanged, exit 0 and "
          "green: %r" % ((plain_code, plain[-120:]),),
          plain_code == M.E_OK and "GATE GREEN" in plain)
    check("ur7 ...--json takes the same exit: %r" % (json_code,),
          json_code == M.E_UNRECORDED)
    check("ur8 ...and --quiet does not fold the unrecorded green into a one-"
          "line success: %r" % ((full_code, full[-200:]),),
          full_code == M.E_UNRECORDED and "GATE GREEN" not in full)

    # --- a reused verdict repeats the banners the measured run printed -----
    m_code, measured = _run("P2", "--record", "--no-reuse")
    rows = [r for r in _recorded_rows(evdir) if r.get("phaseId") == "P2"]
    check("ur9 SETUP: a measured run whose gate names nothing owned prints NO "
          "OVERLAP and stores that banner on its row: %r"
          % ((m_code, rows[-1:] and rows[-1].get("banners")),),
          m_code in (M.E_OK, M.E_UNRECORDED)
          and "NO OVERLAP WITH THIS WORK" in measured
          and rows and rows[-1].get("banners") == ["NO OVERLAP WITH THIS WORK"])
    _r_code, reused = _run("P2")
    check("ur10 THE FAULT: the same tree, re-run, is a repeat - and it prints "
          "NO OVERLAP again, beside the reuse line: %r"
          % ((_r_code, reused[-300:]),),
          "GATE VERDICT REUSED" in reused
          and "NO OVERLAP WITH THIS WORK" in reused)
    # THE ROW FROM BEFORE THE KEY: said as not recorded, never as none.
    old = {"runId": "OLD", "ts": "2026-01-01T00:00:00Z", "status": "passed",
           "failed": []}
    lines = []
    M.render_reuse(M.reused_result({"key": "k", "basis": "b"}, old, 1),
                   out=lines.append)
    text = "\n".join(lines)
    check("ur11 ...and a repeated row that predates the key says its banners "
          "were not recorded, not that there were none: %r" % (text[-200:],),
          "banners not recorded" in text and "NO OVERLAP" not in text)


def _left_word_cases(check):
    """An entry names a left-out path through a WHOLE name, never a bare substring.

    The over-fire these exist for was driven: a sweep step listing the suites
    named after the evidence and journal modules read as grading the evidence
    and the journal, because the directory's last component sat inside a test's
    file name - so a green sweep was measured again on every unchanged tree.
    Each repair case has its keep case beside it, because the cheap repair (stop
    reading the command at all) passes every over-fire case and repeats a
    verdict over a plan nobody validated.
    """
    excluded = ["docs/audit/audit-plan.json", "docs/audit/phases/P1.json",
                "docs/audit/evidence", "docs/audit/journal"]
    sweep = ("python3 tools/sweep-selftests.py tests/test__evidence_io.py "
             "tests/test__journal_io.py")
    got = M.grades_left_out([("sweep", sweep)], excluded)
    check("lw1 a sweep step listing the suites named after the evidence and "
          "journal modules names no left-out path - a word that only CONTAINS a "
          "left-out name inside a longer file name is not that path: %r" % (got,),
          got == [])
    shell = [("sh", "sh -c 'cd tools && python3 sweep-selftests.py "
                    "../tests/test__evidence_io.py | tee run.log'"),
             ("near", "cat docs/audit/evidence-old/x.jsonl docs/audit/journal.md "
                      "src/check-audit-plan.json")]
    got = M.grades_left_out(shell, excluded)
    check("lw2 ...nor does the same suite inside a quoted shell body with a "
          "pipe, nor a sibling whose name only begins with a left-out "
          "directory's or ends with the manifest's: %r" % (got,),
          got == [])

    named = [("path", "python3 v.py docs/audit/audit-plan.json"),
             ("cd", "cd docs/audit && python3 v.py audit-plan.json"),
             ("body", "sh -c \"cd docs/audit && python3 v.py ./audit-plan.json -q\""),
             ("pipe", "cat docs/audit/audit-plan.json|python3 -m json.tool"),
             ("opt", "python3 v.py --manifest=docs/audit/audit-plan.json"),
             ("shard", "python3 v.py docs/audit/phases/../phases/P1.json")]
    got = M.grades_left_out(named, excluded)
    check("lw3 THE KEEP CASE: an entry reading the manifest by its path, by its "
          "base name after a cd, inside a quoted shell body, before a pipe, as "
          "an option's value, or a shard through a dotted path, still names "
          "it: %r" % (got,),
          got == [("path", "docs/audit/audit-plan.json"),
                  ("cd", "docs/audit/audit-plan.json"),
                  ("body", "docs/audit/audit-plan.json"),
                  ("pipe", "docs/audit/audit-plan.json"),
                  ("opt", "docs/audit/audit-plan.json"),
                  ("shard", "docs/audit/phases/P1.json")])

    under = [("row", "python3 read.py docs/audit/evidence/2026-11.jsonl"),
             ("dir", "ls docs/audit/journal/"),
             ("same", "python3 r.py ./docs/audit/evidence"),
             ("opt", "python3 r.py --ledger=docs/audit/evidence/x.jsonl")]
    got = M.grades_left_out(under, excluded)
    check("lw4 ...and a file under a left-out directory, or the directory "
          "itself, or one given as an option's value, is that directory: %r"
          % (got,),
          got == [("row", "docs/audit/evidence"),
                  ("dir", "docs/audit/journal"),
                  ("same", "docs/audit/evidence"),
                  ("opt", "docs/audit/evidence")])

    # NO LEXER DECIDES. A quote left open is read like any other text: the
    # path written in it grades, and an entry naming nothing left out grades
    # nothing - a shell would refuse to run it, so there is no verdict over the
    # plan for a repeat to make stale.
    unsplit = M.grades_left_out(
        [("v", "python3 v.py \"unterminated"),
         ("p", "python3 v.py \"docs/audit/audit-plan.json")], excluded)
    check("lw5 a command with a quote left open is read for the paths written "
          "in it: one naming the plan grades it, one naming nothing does not: "
          "%r" % (unsplit,),
          unsplit == [("p", "docs/audit/audit-plan.json")])
    body = M.grades_left_out(
        [("v", "sh -c 'python3 v.py \"unterminated'"),
         ("p", "sh -c 'python3 v.py \"docs/audit/evidence/x.jsonl'")], excluded)
    check("lw6 ...and so is a quoted shell body with one: %r" % (body,),
          body == [("p", "docs/audit/evidence")])

    # A DIRECTORY IS NOT ITS BASE NAME. Given the directories, a bare selector
    # word spelled like one (`-k journal`) is not the journal, while the same
    # word still names a FILE by its base name. Without `directories` every
    # path is read as a file - the conservative reading, a run measured.
    sel = [("k", "pytest -k journal tests/")]
    as_dir = M.grades_left_out(sel, excluded, directories=["docs/audit/journal"])
    as_file = M.grades_left_out(sel, excluded)
    check("lw7 a bare word spelled like a left-out DIRECTORY's last component "
          "names nothing once the directory is known to be one, and names it "
          "while it is not: %r" % ((as_dir, as_file),),
          as_dir == [] and as_file == [("k", "docs/audit/journal")])

    root = os.path.realpath(_harness.fixture_root("run-test-gate-leftword-"))
    absw = M.grades_left_out(
        [("abs", "cat %s" % shlex.quote(os.path.join(root, "docs", "audit",
                                                     "evidence", "x.jsonl")))],
        excluded, directories=["docs/audit/evidence"])
    check("lw8 an absolute path under the project holds the left-out path's "
          "own text, so a row file spelled from the root still names the "
          "evidence: %r" % (absw,),
          absw == [("abs", "docs/audit/evidence")])

    path_line = M.left_out_line("validate", "docs/audit/audit-plan.json")
    odd = M.grades_left_out([("v", None)], excluded)
    why_line = M.left_out_line("v", odd[0][1] if odd else "")
    check("lw9 the line saying why the run is MEASURED still names the entry "
          "and the path, and an entry whose command is not text names the "
          "entry and the reason instead: %r" % ((path_line, why_line),),
          "validate names docs/audit/audit-plan.json" in path_line
          and "MEASURED and not repeated" in path_line
          and why_line.startswith("[run-test-gate] v cannot be read for the "
                                  "paths it names")
          and "not text" in why_line
          and "MEASURED and not repeated" in why_line)

    _spaced_word_cases(check, root, excluded)
    _literal_reading_cases(check, excluded)
    _plan_reader_cases(check, excluded)


def _grading_or_raise(gate, excluded, directories=()):
    """`grades_left_out`'s answer, or the escape it raised as a string - so a
    reading that dies on an input is one named failing case, not the end of the
    block. `BaseException` on purpose: the escape this exists for was a
    `RecursionError`, and a narrower catch lets the next one out."""
    try:
        return M.grades_left_out(gate, excluded, directories=directories)
    except BaseException as exc:
        return "RAISED %s: %s" % (type(exc).__name__, str(exc)[:80])


def _literal_reading_cases(check, excluded):
    """A literal left-out path in the command grades it, whatever surrounds it.

    Each input here was driven by a review probe against an export of the
    phase's base and head: a word reading lost the path behind a delimiter it
    did not enumerate, recursed until the interpreter stopped it on a whitespace
    kind it did not enumerate, and called an apostrophe inside double quotes an
    unsplittable command. So none of these is a shell shape to support; each is
    a place where the text holds the path and the answer must not depend on
    what is around it. The allow block beside them is what a reading widened to
    "any mention" breaks.
    """
    dirs = ["docs/audit/evidence", "docs/audit/journal"]
    plan = "docs/audit/audit-plan.json"
    glued = [("comma", "python3 v.py --files=docs/audit/audit-plan.json,src/a.py"),
             ("lead", "python3 v.py --files=src/a.py,docs/audit/audit-plan.json"),
             ("colon", "python3 v.py docs/audit/audit-plan.json:3"),
             ("trail", "jq -e .meta docs/audit/audit-plan.json,"),
             ("brace", "python3 -c \"import json; d={'p': "
                       "'docs/audit/audit-plan.json'}; json.load(open(d['p']))\""),
             ("bracket", "python3 -c \"x=['docs/audit/evidence/a.jsonl']\""),
             # A shell glues `'s` onto this word and reads another file; the
             # literal path between its quotes still grades - more, never less.
             ("literal", "echo \"docs/audit/audit-plan.json\"'s copy'")]
    got = _grading_or_raise(glued, excluded, directories=dirs)
    check("lw16 a left-out path followed or preceded by a comma, a colon, a "
          "closing brace or a bracket inside a quoted body, or written "
          "literally between quotes a shell would glue a word onto, names it: "
          "%r" % (got,),
          got == [("comma", plan), ("lead", plan), ("colon", plan),
                  ("trail", plan), ("brace", plan),
                  ("bracket", "docs/audit/evidence"), ("literal", plan)])

    # Every whitespace kind a reader might split on, and a nesting deep enough
    # that a reader re-reading each quoted body would exhaust the stack.
    kinds = [("nbsp", u"\u00a0"), ("formfeed", "\x0c"), ("vtab", "\x0b"),
             ("emspace", u"\u2003"), ("ideographic", u"\u3000")]
    spaced = []
    for tag, ws in kinds:
        spaced.append((tag, "python3 v.py%sdocs/audit/audit-plan.json" % ws))
        spaced.append((tag + "-none", "python3 v.py --title a%sb" % ws))
        spaced.append((tag + "-quoted", "echo 'x%sy' docs/audit/audit-plan.json"
                       % ws))
    spaced.append(("deep", "sh -c " + "'\"" * 400 + plan + "\"'" * 400))
    got = _grading_or_raise(spaced, excluded, directories=dirs)
    want = []
    for tag, _ws in kinds:
        want.extend([(tag, plan), (tag + "-quoted", plan)])
    want.append(("deep", plan))
    check("lw17 an entry holding a non-breaking space, a form feed, a vertical "
          "tab or another whitespace kind, or quotes nested hundreds deep, "
          "raises nothing, grades the plan where it is written and nothing "
          "where it is not: %r" % (got,),
          got == want)

    apostrophe = [("dq", "python3 -c \"print(\\\"it's fine\\\")\""),
                  ("k", "pytest -k \"not don't_run\""),
                  ("then", "echo \"it's\" && python3 v.py docs/audit/audit-plan.json")]
    got = _grading_or_raise(apostrophe, excluded, directories=dirs)
    lines = ([M.left_out_line(name, what) for name, what in got]
             if isinstance(got, list) else [])
    check("lw18 an apostrophe inside a double-quoted body is no reason to "
          "measure: an entry naming nothing grades nothing, and one naming the "
          "plan says it NAMES it - no line claims it cannot be read: %r"
          % (lines or got,),
          got == [("then", plan)] and len(lines) == 1
          and "then names docs/audit/audit-plan.json" in lines[0]
          and not any("cannot be read" in ln for ln in lines))

    # WINDOWS-SHAPED, BUILT BY HAND so every leg runs them: on Windows a path's
    # own separators are backslashes, and a reading that treats a backslash as
    # a POSIX escape eats them - which is how `lw10`'s escaped-space form named
    # nothing on CI's windows legs while every posix leg was green.
    base = "C:\\Users\\a b\\proj"
    row = base + "\\docs\\audit\\evidence\\x.jsonl"
    wplan = base + "\\docs\\audit\\audit-plan.json"
    windows = [("dq", "python3 v.py \"%s\"" % wplan),
               ("sq", "type '%s'" % row),
               ("esc", "type %s" % row.replace(" ", "\\ ")),
               ("body", "sh -c 'type \"%s\" | more'" % row),
               ("mixed", "python3 v.py %s" % wplan.replace("\\", "/")
                .replace(" ", "\\ ")),
               ("bare", "python3 v.py docs\\audit\\audit-plan.json")]
    got = _grading_or_raise(windows, excluded, directories=dirs)
    check("lw19 a Windows-shaped absolute path - backslash separators, a "
          "directory whose name holds a space, quoted, single-quoted, with the "
          "space escaped, inside a shell body, or written with forward "
          "slashes - and a relative backslash path each name the record: %r"
          % (got,),
          got == [("dq", plan), ("sq", "docs/audit/evidence"),
                  ("esc", "docs/audit/evidence"), ("body", "docs/audit/evidence"),
                  ("mixed", plan), ("bare", plan)])

    # THE ALLOW CASES, for the mutation that widens the reading until it fires
    # on any mention: a left-out name inside a longer file name - before or
    # after it, behind a delimiter, under a Windows path - is not that path.
    allow = [("sweep", "python3 tools/sweep-selftests.py --files="
                       "tests/test__evidence_io.py,tests/test__journal_io.py"),
             ("win", "python3 tools\\sweep-selftests.py "
                     "C:\\a b\\tests\\test__evidence_io.py:3"),
             ("near", "cat docs/audit/audit-plan.json.bak my-audit-plan.json "
                      "docs/audit/evidence-old/x docs/audit/journal_io.md"),
             ("k", "pytest -k journal tests/"),
             ("plain", "pytest -q tests/ && ruff check src")]
    got = _grading_or_raise(allow, excluded, directories=dirs)
    check("lw20 THE ALLOW CASE: an entry naming only suites whose file names "
          "contain the evidence's or the journal's name, a backup or a sibling "
          "whose name runs on past a left-out one, a bare selector, or nothing "
          "left out at all, grades nothing: %r" % (got,),
          got == [])

    odd = _grading_or_raise([("v", 3)], excluded, directories=dirs)
    line = (M.left_out_line("v", odd[0][1])
            if isinstance(odd, list) and odd else "")
    check("lw21 a command that is not text cannot be read at all, so it is "
          "measured - and its line says it cannot be read, in the sentence "
          "the drive matches by prefix: %r" % (line or odd,),
          isinstance(odd, list) and len(odd) == 1
          and line.startswith("[run-test-gate] v cannot be read for the paths "
                              "it names")
          and "MEASURED and not repeated" in line)

    # THE LIMITS THE READING STATES, held to what it does. Each `kept` entry is
    # a stale green the comment above `run-test-gate.UNREADABLE` says it
    # accepts; each `read` entry is one it says it does not. A change closing a
    # limit turns this red, and the comment is then the thing to correct.
    kept = [("var", "python3 v.py \"$AUDIT_PLAN\""),
            ("glob", "python3 v.py docs/audit/*.json"),
            ("ancestor", "python3 v.py docs/audit"),
            ("dot", "python3 v.py ."),
            ("cd", "cd docs/audit && ls journal"),
            ("brace", "python3 v.py docs/audit/audit-{plan,x}.json"),
            # A suite that opens the plan's phases itself, run by a gate that
            # runs no plan reader: nothing in the command says the plan.
            ("suite", "python3 tools/sweep-selftests.py tests/test_reads_tasks.py")]
    read = [("quoted", "python3 v.py docs/audit/audit-\"plan\".json"),
            ("dotted", "ls docs/audit/phases/../journal/x.jsonl")]
    got = (_grading_or_raise(kept, excluded, directories=dirs),
           _grading_or_raise(read, excluded, directories=dirs))
    check("lw22 the limits the reading documents are what it does: a "
          "variable, a glob, an ancestor directory, a directory's bare name "
          "after a cd, a brace expansion and a suite that opens the plan "
          "itself name nothing, while a name assembled from quoted pieces and "
          "a path through `..` are read: %r"
          % (got,),
          got == ([], [("quoted", plan), ("dotted", "docs/audit/journal")]))


def _plan_reader_cases(check, excluded):
    """More names for the one search: a script the plugin ships, a name in
    another case, a backslash a shell drops, the directory the shards live in.

    Each was a stale green a review probe drove on an export of the phase: a
    gate entry running `audit-status.py --gate` reads the plan through the
    configured path and names none of it; `AUDIT-PLAN.JSON` is the plan on a
    file system that folds case; `audit-pl\\an.json` is the plan once a shell
    has dropped the backslash; `ls docs/audit/phases` lists the shards. Every
    repair has its allow case beside it, because the cheap repair - grade any
    mention - passes every repair case and repeats nothing at all.
    """
    plan = "docs/audit/audit-plan.json"
    dirs = ["docs/audit/evidence", "docs/audit/journal"]
    names = M.plugin_script_names()
    check("lw23 the script names the reading searches are the ones the plugin "
          "ships, asked of the module that resolves scripts by basename rather "
          "than typed into the runner: same=%r readers=%r"
          % (sorted(names) == sorted(_loader.script_index()),
             [n for n in ("audit-status.py", "validate-manifest.py")
              if n in names]),
          len(names) > 0 and sorted(names) == sorted(_loader.script_index())
          and "audit-status.py" in names and "validate-manifest.py" in names)

    readers = [("status", "python3 plugins/audit/scripts/status/audit-status.py "
                          "--gate"),
               ("validate",
                "python3 plugins/audit/scripts/manifest/validate-manifest.py"),
               ("bare", "validate-manifest.py -q")]
    got = _grading_or_raise(readers, excluded, directories=dirs)
    check("lw24 an entry running one of the plugin's own scripts with no path "
          "argument - `audit-status.py --gate`, `validate-manifest.py` - grades "
          "the plan it reads, and says which script: %r" % (got,),
          got == [("status", "%s through audit-status.py" % (plan,)),
                  ("validate", "%s through validate-manifest.py" % (plan,)),
                  ("bare", "%s through validate-manifest.py" % (plan,))])
    line = (M.left_out_line("status", got[0][1])
            if isinstance(got, list) and got else "")
    check("lw25 ...and its line is the sentence the drive matches by prefix: "
          "%r" % (line,),
          line.startswith("[run-test-gate] status names ")
          and "audit-status.py" in line and "MEASURED and not repeated" in line)

    suites = [("suite", "python3 tools/sweep-selftests.py "
                        "tests/test_run_test_gate.py tests/test_audit_status.py "
                        "tests/test_validate_manifest.py tests/test__evidence_io.py"),
              ("near", "python3 my-audit-status.py audit-status.pyc "
                       "x/validate-manifest.py.bak")]
    got = _grading_or_raise(suites, excluded, directories=dirs)
    check("lw26 THE ALLOW CASE: a suite whose file name merely contains a "
          "script's name - `test_run_test_gate.py` does not name "
          "`run-test-gate.py`, `test__evidence_io.py` does not name "
          "`_evidence_io.py` - and a script name run on into a longer one "
          "grade nothing: %r" % (got,),
          got == [])

    folded = [("upper", "cat DOCS/AUDIT/AUDIT-PLAN.JSON"),
              ("mixed", "ls docs/audit/Evidence/x.jsonl"),
              ("script", "python3 C:\\Plugin\\Audit-Status.py --gate")]
    got = _grading_or_raise(folded, excluded, directories=dirs)
    check("lw27 a name written in another case is the same file on a file "
          "system that folds case - the plan, a left-out directory, a "
          "script: %r" % (got,),
          got == [("upper", plan), ("mixed", "docs/audit/evidence"),
                  ("script", "%s through audit-status.py" % (plan,))])
    near = [("near", "cat MY-AUDIT-PLAN.JSON docs/audit/EVIDENCE-OLD/x"),
            ("suite", "python3 tools/sweep-selftests.py TESTS/TEST__EVIDENCE_IO.PY "
                      "TESTS/TEST_AUDIT_STATUS.PY"),
            ("k", "pytest -k Journal tests/")]
    got = _grading_or_raise(near, excluded, directories=dirs)
    check("lw28 THE ALLOW CASE: folded, a sibling whose name runs on past a "
          "left-out one, a suite named after a module, and a bare selector "
          "still grade nothing: %r" % (got,),
          got == [])

    dropped = [("file", "cat docs/audit/audit-pl\\an.json"),
               ("dir", "ls docs/audit/evi\\dence/x.jsonl"),
               ("script", "python3 vali\\date-manifest.py")]
    got = _grading_or_raise(dropped, excluded, directories=dirs)
    check("lw29 a backslash a shell drops before a letter hides no name: the "
          "plan, a left-out directory and a script each grade: %r" % (got,),
          got == [("file", plan), ("dir", "docs/audit/evidence"),
                  ("script", "%s through validate-manifest.py" % (plan,))])
    glued = [("near", "cat docs/audit/audit-pl\\an.json.bak"),
             ("sibling", "printf 'a\\b' evi\\dence-old/x"),
             ("win", "type C:\\repo\\tests\\test__evidence_io.py")]
    got = _grading_or_raise(glued, excluded, directories=dirs)
    check("lw30 THE ALLOW CASE: with its backslashes dropped, a backup, a "
          "sibling directory and a Windows suite path still grade nothing: %r"
          % (got,),
          got == [])

    shards = [("dir", "ls docs/audit/phases"),
              ("slash", "ls docs/audit/phases/"),
              ("glob", "cat docs/audit/phases/P1*.json"),
              ("win", "dir docs\\audit\\phases")]
    got = _grading_or_raise(shards, excluded, directories=dirs)
    check("lw31 the directory holding the shards is a left-out directory: "
          "named bare, with a trailing separator, under a glob or with "
          "Windows separators, it grades: %r" % (got,),
          got == [(tag, "docs/audit/phases") for tag, _c in shards])
    apart = [("k", "pytest -k phases tests/"),
             ("near", "ls docs/audit/phases-old/ src/phases.py")]
    beside = [("plugin", "ruff check plugins/audit tools"),
              ("ls", "ls docs/audit/")]
    got = (_grading_or_raise(apart, excluded, directories=dirs),
           _grading_or_raise(beside, ["docs/audit/audit-plan.json",
                                      "docs/audit/P1.json"]))
    check("lw32 THE ALLOW CASE: a bare selector and a sibling of the shards' "
          "directory grade nothing, and a shard kept beside the plan makes no "
          "left-out directory of the plan's own - `plugins/audit` would "
          "otherwise grade on every repository: %r" % (got,),
          got == ([], []))


def _spaced_word_cases(check, root, excluded):
    """A path holding a space names its record however a shell would quote it.

    CI's spaced leg went red on `lw8`: the case quoted an absolute path under a
    temp directory whose name held a space, and the entry was read as naming
    nothing - so a step grading the evidence would have been repeated from a
    stored verdict, the unsafe direction. These build the space themselves,
    under the fixture root, so they go red on every leg rather than only on the
    one that happens to put a space in TMPDIR. Nothing is created on disk: what
    is asked is whether an entry's text holds the path.
    """
    spaced = os.path.join(root, "s p")
    row = os.path.join(spaced, "docs", "audit", "evidence", "x.jsonl")
    plan = os.path.join(spaced, "docs", "audit", "audit-plan.json")
    absolute = [("dq", "python3 v.py \"%s\"" % plan),
                ("sq", "cat %s" % shlex.quote(row)),
                ("esc", "cat %s" % row.replace(" ", "\\ ")),
                ("body", "sh -c 'cat \"%s\" | wc -l'" % row)]
    got = M.grades_left_out(absolute, excluded)
    check("lw10 under a project whose path holds a space, an absolute path in "
          "double quotes, in single quotes, with its space escaped, and inside "
          "a quoted shell body each name the left-out record it resolves to: "
          "%r" % (got,),
          got == [("dq", "docs/audit/audit-plan.json"),
                  ("sq", "docs/audit/evidence"),
                  ("esc", "docs/audit/evidence"),
                  ("body", "docs/audit/evidence")])

    # THE OVER-FIRE DIRECTION. Treating every quoted or spaced word as left out
    # passes lw10 and turns the repeat off for any project under such a path.
    plain = [("src", "python3 v.py \"%s\"" % os.path.join(spaced, "src", "a b.py")),
             ("suite", "python3 tools/sweep-selftests.py %s"
              % shlex.quote(os.path.join(spaced, "tests",
                                         "test__evidence_io.py")))]
    got = M.grades_left_out(plain, excluded)
    check("lw11 ...and a quoted absolute path under that project naming a "
          "source file or a suite named after the evidence names nothing: %r"
          % (got,),
          got == [])

    # A RELATIVE PATH WITH A SPACE: the project keeps its plan in a directory
    # whose own name holds one, so the left-out paths do too.
    rel = ["my plan/audit-plan.json", "my plan/evidence"]
    dirs = ["my plan/evidence"]
    named = [("dq", "python3 v.py \"my plan/audit-plan.json\""),
             ("esc", "cat my\\ plan/evidence/x.jsonl"),
             ("sq", "ls 'my plan/evidence'"),
             ("body", "sh -c 'python3 v.py \"my plan/evidence/x.jsonl\"'")]
    got = M.grades_left_out(named, rel, directories=dirs)
    check("lw12 a relative path with a space, double-quoted, escaped, "
          "single-quoted or quoted inside a shell body, names the left-out "
          "record: %r" % (got,),
          got == [("dq", "my plan/audit-plan.json"),
                  ("esc", "my plan/evidence"),
                  ("sq", "my plan/evidence"),
                  ("body", "my plan/evidence")])
    # Unquoted, a shell reads `my` and `plan/evidence/x.jsonl` - two paths, and
    # neither is under the left-out directory. The reading names it anyway: it
    # reads the text, not a shell's words, and reading MORE than a shell is the
    # direction that costs a run rather than a stale verdict. A directory is
    # read by its last component beside a separator, so a sibling whose own
    # name only begins with it is still not it.
    apart = [("two", "cat my plan/evidence/x.jsonl")]
    near = [("near", "cat \"my plan/evidence-old/x.jsonl\" my\\ plan/evidenced")]
    got = (M.grades_left_out(apart, rel, directories=dirs),
           M.grades_left_out(near, rel, directories=dirs))
    check("lw13 ...the same path unquoted still names it - read more than a "
          "shell would, never less - while a sibling whose name runs on past "
          "the directory's is not it: %r" % (got,),
          got == ([("two", "my plan/evidence")], []))

    unsplit = [("open", "cat \"%s" % row), ("tail", "cat %s\\" % row)]
    got = M.grades_left_out(unsplit, excluded)
    lines = [M.left_out_line(name, why) for name, why in got]
    check("lw14 an entry holding a spaced path that a shell cannot split - a "
          "quote left open, an escape with nothing after it - still names the "
          "record written in it, and its line says it NAMES it: %r" % (lines,),
          got == [("open", "docs/audit/evidence"), ("tail", "docs/audit/evidence")]
          and all("names docs/audit/evidence" in ln
                  and "MEASURED and not repeated" in ln for ln in lines))

    # A BACKSLASH BEFORE A NEWLINE joins two lines into one, for a shell. Once a
    # backslash is read as an escape, an entry wrapped that way must still be
    # read: split line by line, the first half has an escape with nothing after
    # it and the whole entry is measured on every run; lexed whole with the pair
    # kept, the path broken across the lines names nothing, a stored verdict over
    # the ledger repeated.
    wrapped = [("wrap", "python3 v.py \\\n  %s" % shlex.quote(row)),
               ("cut", "cat docs/audit/\\\nevidence/x.jsonl"),
               ("lines", "true\ncat \"%s\"" % row),
               ("quoted", "printf '%%s\\n' \"a\nb\" docs/audit/evidence/x.jsonl")]
    got = M.grades_left_out(wrapped, excluded,
                            directories=["docs/audit/evidence"])
    check("lw15 a multi-line entry is read as a shell reads it - a backslash "
          "before a newline joins the lines, a path broken across them is one "
          "path, and a quote may span them: %r" % (got,),
          got == [("wrap", "docs/audit/evidence"), ("cut", "docs/audit/evidence"),
                  ("lines", "docs/audit/evidence"),
                  ("quoted", "docs/audit/evidence")])


def _reuse_cases(check):
    """A verdict already measured on these bytes, and everything that must stop it.

    THE CASES COME IN PAIRS ON PURPOSE. Every one that shows a repeat firing has
    one beside it showing it refused, because a repeat is the one feature here
    whose failure mode is SILENCE: a gate that quietly does not run looks exactly
    like a gate that ran and passed, which is the fault this whole file exists
    for wearing a new coat. So the over-fires - two trees that differ, two gates
    that differ - are the cases that matter, and the allow cases are the ones a
    guard tightened until it never fires would break.

    A FUNCTION SO THE BLOCK CAN BE NAMED, for `_interrupt_cases`' reason: the
    fixture is a real repository with a real manifest, and an escape while it is
    being built has to arrive as one named failing case rather than as an escape
    that ends the suite.
    """
    # --- an entry whose SUBJECT is a path the identity leaves out ---------------
    # AHEAD OF THE FIXTURE ON PURPOSE. These three ask a pure function and need no
    # repository, and the rest of this block does - so leaving them at the end put
    # them behind a fixture that any widening of the rule breaks, and the allow
    # case then never ran at all. A case that cannot be reached is not a case, and
    # the whole point of this one is to go red when somebody widens the rule.
    #
    # The identity drops the paths this plugin writes itself, because a recorded
    # run rewrites them and no later run could otherwise match. An entry that
    # GRADES one of those files is what that reasoning does not cover, and it was
    # driven before the rule existed: a gate whose one entry validated the plan
    # reported green over a plan that no longer validated, and wrote `passed`
    # into the phase.
    left_out = ["audit-plan.json", "docs/audit/evidence", "docs/audit/journal"]
    check("ru26 an entry whose command NAMES a path the identity leaves out is "
          "reported, with the entry and the path, so a repeat cannot answer for "
          "bytes the identity never read: %r"
          % (M.grades_left_out([("validate", "python3 v.py audit-plan.json")],
                               left_out),),
          M.grades_left_out([("validate", "python3 v.py audit-plan.json")],
                            left_out) == [("validate", "audit-plan.json")])

    # THE ALLOW CASE, AND IT IS THE ONE THAT MATTERS. Every ordinary gate entry
    # names none of these, so widening this rule to "any entry" would turn the
    # repeat off everywhere - which is the cheap way to make the feature look
    # safe while removing the whole of its value.
    check("ru27 ...and an ordinary entry names none of them, so the repeat stays "
          "available for the gates this feature exists for: %r"
          % (M.grades_left_out([("unit", "pytest -q tests/"),
                                ("lint", "ruff check src")], left_out),),
          M.grades_left_out([("unit", "pytest -q tests/"),
                             ("lint", "ruff check src")], left_out) == [])

    check("ru28 the basename is matched too, because an entry names the plan the "
          "way an operator types it and not the way the manifest resolves it",
          M.grades_left_out([("v", "validate ./audit-plan.json")],
                            ["docs/audit/audit-plan.json"])
          == [("v", "docs/audit/audit-plan.json")])

    _left_word_cases(check)
    _symlinked_plan_cases(check)

    root = _harness.fixture_root("run-test-gate-reuse-")
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    os.makedirs(os.path.join(root, ".claude"))
    os.makedirs(os.path.join(root, "src"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    for name, body in (("a.py", "declared = 1\n"), ("b.py", "undeclared = 1\n")):
        with open(os.path.join(root, "src", name), "w") as fh:
            fh.write(body)
    mp = os.path.join(root, "docs", "audit", "audit-plan.json")

    def _plan(gate, build):
        """Rewrite the index and the shard. The manifest is OUTSIDE the identity,
        so a case changing the gate is changing exactly one thing."""
        with open(mp, "w") as fh:
            json.dump({"meta": {"version": 3, "buildCommands": build},
                       "phases": [{"id": "P1", "title": "one",
                                   "shard": "phases/P1.json"}]}, fh)
        with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
                  "w") as fh:
            json.dump({"id": "P1", "title": "one", "status": "in_progress",
                       "testGate": gate, "tasks": [
                           {"id": "P1.1", "title": "t", "status": "in_progress",
                            "files": ["src/a.py"]}]}, fh)

    _plan(["ok"], {"ok": "true", "other": "true", "red": "false"})
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "docs", ".claude", "src"],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    evdir = os.path.join(root, "docs", "audit", "evidence")

    def _run(*extra):
        lines = []
        code = M.main([mp, "P1", "--project-dir", root, "--record"]
                      + list(extra), out=lines.append)
        return code, "\n".join(lines)

    # --- what the identity is made of, asked directly -----------------------
    # `reuse_identity` reads `meta.buildCommands` out of whatever manifest it is
    # handed and the ENTRY NAMES out of the commands, so these four cases change
    # one thing each and watch the key. Built inline rather than through files:
    # what is being separated is the declaration from the executed string, and a
    # fixture would put a manifest read between the two.
    declared = {"meta": {"buildCommands": {"ok": "true"}}}
    prefixed = {"meta": {"buildCommands": {"ok": "true"},
                         "nodePreamble": "source ~/.nvm/nvm.sh && nvm use"}}
    plain_key = M.reuse_identity(root, mp, declared, [("ok", "true")],
                                 ["src/a.py"])
    # ONE MANIFEST ON BOTH SIDES: the plan's meta is in the key, so a pair whose
    # manifests differed in `nodePreamble` would differ there and this case
    # would stop asking about the executed string at all.
    plain_pre = M.reuse_identity(root, mp, prefixed, [("ok", "true")],
                                 ["src/a.py"])
    pre_key = M.reuse_identity(
        root, mp, prefixed,
        [("ok", "source ~/.nvm/nvm.sh && nvm use && true")], ["src/a.py"])
    check("ru1 THE COMPARISON IS OVER THE GATE THE MANIFEST DECLARES, NOT OVER "
          "THE EXECUTED STRING. These two runs execute different strings - one "
          "carries `meta.nodePreamble` in front - and they are the same gate, so "
          "they share an identity. Comparing what was executed would make two "
          "operators whose shell preludes differ unable to ever agree: %r"
          % (plain_pre["key"] == pre_key["key"],),
          plain_pre["key"] is not None
          and plain_pre["key"] == pre_key["key"])

    # THE PLAN'S META IS IN THE KEY. A step can read the plan without naming
    # it - this repository's own sweep holds suites that read the live plan's
    # meta - so an edit to any meta block must measure. The one meta key a
    # recorded run writes itself, the evidence boundary, is not an edit.
    def _meta(extra):
        body = {"buildCommands": {"ok": "true"}}
        body.update(extra)
        return M.reuse_identity(root, mp, {"meta": body}, [("ok", "true")],
                                ["src/a.py"])["key"]
    meta_a = _meta({"defaultSkills": ["writing-python"]})
    meta_b = _meta({"defaultSkills": ["no-silent-pass"]})
    meta_since = _meta({"defaultSkills": ["writing-python"],
                        _ev_io.SINCE_KEY: {"at": "2026-01-01T00:00:00Z"}})
    check("ru50 an edit to a meta block the gate does not declare moves the "
          "key, while the evidence boundary a recorded run writes into meta "
          "does not: edit moves=%r boundary moves=%r"
          % (meta_a != meta_b, meta_a != meta_since),
          meta_a is not None and meta_a != meta_b and meta_a == meta_since)

    remapped = M.reuse_identity(root, mp, {"meta": {"buildCommands":
                                                    {"ok": "pytest -q"}}},
                                [("ok", "pytest -q")], ["src/a.py"])
    check("ru2 OVER-FIRE, AND IT IS THE ONE COMPARING ENTRY NAMES ALONE FAILS: "
          "the same entry `ok` remapped to a different command is a DIFFERENT "
          "gate. An entry is a label, and a key made of labels would repeat a "
          "verdict measured by a command nobody runs any more: %r"
          % (remapped["key"] != plain_key["key"],),
          remapped["key"] is not None
          and remapped["key"] != plain_key["key"])

    two_entries = M.reuse_identity(
        root, mp, {"meta": {"buildCommands": {"ok": "true", "other": "true"}}},
        [("ok", "true"), ("other", "true")], ["src/a.py"])
    check("ru3 OVER-FIRE: a gate with a SECOND entry in it is not the gate with "
          "one, even where both entries resolve to the same command. Two "
          "commands can fail independently and a verdict over one of them says "
          "nothing about the other: %r"
          % (two_entries["key"] != plain_key["key"],),
          two_entries["key"] != plain_key["key"])

    other_scope = M.reuse_identity(root, mp, declared, [("ok", "true")],
                                   ["src/a.py", "src/b.py"])
    check("ru4 OVER-FIRE: the FILES the work declares are in the identity too. "
          "The ownership split, the coverage answer and the excused red are all "
          "read against that list, so one tree and one gate with two different "
          "declarations reach two different verdicts: %r"
          % (other_scope["key"] != plain_key["key"],),
          other_scope["key"] != plain_key["key"])

    # A STEP IS ASKED BY THE COMMAND THAT RUNS, NOT BY ITS NAME. A step the
    # change widened onto the phase gate is named `affected/phase-gate: <key>`,
    # and that name is no build key - so a reading of names alone looked the
    # name up, got the name back, and found no path in it, while the command
    # under the key validates the plan. This repository's own `validate`,
    # `gate` and `report` keys read the plan.
    arm = "%s%s: validate" % (_ev_io.DERIVED_STEP_PREFIX,
                              _ev_io.DERIVED_PHASE_GATE_ARM)
    reads_plan = {"meta": {"buildCommands": {
        "validate": "python3 v.py docs/audit/audit-plan.json"}}}
    # THE RUNNING COMMAND HOLDS NO PLAN, so only the declared reading - the
    # key's command - can grade this step, and a reading that dropped it fails
    # the first conjunct below.
    by_key = M.reuse_identity(root, mp, reads_plan, [(arm, "true")],
                              ["src/a.py"])
    run_only = M.reuse_identity(
        root, mp, declared,
        [("%ssuites: tests/test_a.py" % _ev_io.DERIVED_STEP_PREFIX,
          "python3 tools/sweep.py tests/test_a.py docs/audit/audit-plan.json")],
        ["src/a.py"])
    names_nothing = M.reuse_identity(root, mp, {"meta": {"buildCommands": {
        "validate": "pytest -q tests/"}}}, [(arm, "pytest -q tests/")],
        ["src/a.py"])
    check("ru46 a phase-gate arm step whose build key validates the plan while "
          "its running command names nothing, and a derived step whose "
          "running command names it, each grade the "
          "plan; an arm step whose key names nothing left out grades nothing: "
          "%r" % ((by_key["grading"], run_only["grading"],
                   names_nothing["grading"]),),
          by_key["grading"] == [(arm, "docs/audit/audit-plan.json")]
          and run_only["grading"] == [
              ("%ssuites: tests/test_a.py" % _ev_io.DERIVED_STEP_PREFIX,
               "docs/audit/audit-plan.json")]
          and names_nothing["grading"] == [])
    other_key = M.reuse_identity(root, mp, {"meta": {"buildCommands": {
        "validate": "python3 v2.py docs/audit/audit-plan.json"}}},
        [(arm, "python3 v2.py docs/audit/audit-plan.json")], ["src/a.py"])
    check("ru47 ...and the arm step's declaration is its key's command, so the "
          "same arm over a remapped key is a different gate: %r"
          % ((M.declared_gate([arm], reads_plan["meta"]["buildCommands"]),
              other_key["key"] != by_key["key"]),),
          M.declared_gate([arm], reads_plan["meta"]["buildCommands"])
          == [(arm, "python3 v.py docs/audit/audit-plan.json")]
          and by_key["key"] is not None
          and other_key["key"] != by_key["key"])

    excluded, _no_drops = _ev_io.recorded_paths(root, mp)
    check("ru5 the paths this recorder writes are DERIVED and include the "
          "SHARD, which is the one the assembled manifest cannot name: assembly "
          "replaces every `shard` stub with the phase it points at, so a reader "
          "of the assembled dict leaves the shard inside the identity and no "
          "second run ever matches: %r" % (excluded,),
          "docs/audit/evidence/returns" in excluded
          and "docs/audit/evidence" not in excluded
          and "docs/audit/journal" in excluded
          and "docs/audit/audit-plan.json" in excluded
          and "docs/audit/phases/P1.json" in excluded)

    # --- the exclusion, and the identity built on it, must not depend on
    # whether a project's path is spelled through a symlink -----------------
    # A repo is routinely reached through one - /tmp -> /private/tmp on macOS,
    # and every checkout somebody symlinked into place - and `recorded_paths`
    # used to compare a write it built by joining onto `project` against
    # `project` itself with neither side resolved: fine while both spellings
    # agreed, and silently wrong the moment they did not, because a relative
    # path computed from two different spellings of one directory climbs back
    # OUT of it. Guarded the way `test__config.py`'s r7/r8 already are: a
    # platform that will not make a symlink here skips rather than fails.
    _sym_link = root + "-link"
    try:
        os.symlink(root, _sym_link)
        _symlinked = True
    except (OSError, NotImplementedError, AttributeError):
        _symlinked = False
    if not _symlinked:
        print("SKIP ru5a-ru5c (this platform will not create a symlink here)")
    else:
        _link_mp = os.path.join(_sym_link, "docs", "audit", "audit-plan.json")
        _ex_a, _drop_a = _ev_io.recorded_paths(_sym_link, mp)
        _ex_b, _drop_b = _ev_io.recorded_paths(root, _link_mp)
        check("ru5a THE FAULT, FIXED: the project spelled through a symlink "
              "with the manifest spelled plainly, or the other way round, "
              "excludes exactly what ru5 excluded reaching both plainly, with "
              "nothing reported dropped. Before the fix the manifest fell out "
              "of the exclusion on both sides: %r"
              % ((_ex_a, _ex_b, _drop_a, _drop_b),),
              _ex_a == excluded and _ex_b == excluded
              and _drop_a == [] and _drop_b == [])

        _id_link_project = M.reuse_identity(_sym_link, mp, declared,
                                            [("ok", "true")], ["src/a.py"])
        _id_link_manifest = M.reuse_identity(root, _link_mp, declared,
                                             [("ok", "true")], ["src/a.py"])
        check("ru5b ...and the IDENTITY built on that exclusion agrees "
              "whichever side of the pair is spelled through the link, which "
              "is the property a caller actually reads rather than the "
              "exclusion list alone: %r"
              % ((plain_key["key"], _id_link_project["key"],
                  _id_link_manifest["key"]),),
              plain_key["key"] is not None
              and plain_key["key"] == _id_link_project["key"]
              and plain_key["key"] == _id_link_manifest["key"])

        # OVER-FIRE GUARD: resolving both sides must not make two genuinely
        # different repositories - each reached only through its OWN symlink -
        # read as one tree. What must not move (the brief's own words) is that
        # a reused verdict is still refused for a tree that genuinely differs.
        _other_root = _harness.fixture_root("run-test-gate-reuse-other-")
        _harness.git(None, "init", "-q", _other_root, prefix=_PLAIN_GIT)
        os.makedirs(os.path.join(_other_root, "src"))
        with open(os.path.join(_other_root, "src", "a.py"), "w") as fh:
            fh.write("declared = 999\n")
        for arg in (["add", "--", "src"],
                    ["-c", "user.email=fixture@example.com",
                     "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                     "commit", "-qm", "fixture"]):
            _harness.git(_other_root, *arg, prefix=_PLAIN_GIT)
        _other_link = _other_root + "-link"
        os.symlink(_other_root, _other_link)
        _other_mp = os.path.join(_other_link, "audit-plan.json")
        _id_other = M.reuse_identity(_other_link, _other_mp, declared,
                                     [("ok", "true")], ["src/a.py"])
        check("ru5c OVER-FIRE GUARD: resolving both sides of the comparison "
              "must not widen what counts as the same tree - a genuinely "
              "DIFFERENT repository, reached only through its own symlink, "
              "still measures a different identity from the fixture's: %r"
              % ((plain_key["key"], _id_other["key"]),),
              _id_other["key"] is not None
              and _id_other["key"] != plain_key["key"])

        # THE SYMLINKS ARE SIBLINGS OF THEIR TARGETS, not children of them, so
        # `_harness.fixture_root`'s own atexit cleanup - registered on `root`
        # and `_other_root` - never reaches them. Removed explicitly, or the
        # sweep's own isolation check (this suite's cwd is a watched
        # directory) names them as debris this suite left behind.
        os.unlink(_other_link)
        os.unlink(_sym_link)

    # --- a write genuinely outside the project (not a symlink of the same
    # file) is REPORTED, not silently dropped from the exclusion -----------
    _outside_mp = os.path.join(os.path.dirname(root), "elsewhere-plan.json")
    _ex_outside, _dropped_outside = _ev_io.recorded_paths(root, _outside_mp)
    check("ru5d a manifest path that is genuinely outside the project still "
          "cannot be excluded, and the miss is NAMED rather than left for a "
          "shrunk count in a basis line to imply: %r" % (_dropped_outside,),
          "docs/audit/audit-plan.json" not in _ex_outside
          and len(_dropped_outside) == 1
          and _dropped_outside[0][0] == os.path.abspath(_outside_mp))

    _sibling_root = _harness.fixture_root("run-test-gate-sibling-")
    _harness.git(None, "init", "-q", _sibling_root, prefix=_PLAIN_GIT)
    _sibling_lines = []
    M.main([mp, "P1", "--project-dir", _sibling_root], out=_sibling_lines.append)
    _sibling_text = "\n".join(_sibling_lines)
    check("ru5e ...and `main` PRINTS that sentence rather than letting the "
          "identity's basis count shrink where nobody is watching: %r"
          % (_sibling_text[:200],),
          "is a path this plugin writes" in _sibling_text
          and "stays inside the content identity" in _sibling_text)

    # --- through `main`, which is where the wiring lives --------------------
    with open(mp) as fh:
        meta_before = json.load(fh).get("meta") or {}
    code_one, text_one = _run()
    with open(mp) as fh:
        meta_after = json.load(fh).get("meta") or {}
    code_two, text_two = _run()
    check("ru51 THE REPEAT THE PHASE EXISTS FOR SURVIVES THE META HALF: the "
          "first recorded run on this plan wrote the evidence boundary into "
          "meta and changed nothing else there, and the ask straight after it "
          "repeated: added=%r rest same=%r repeated=%r"
          % (sorted(set(meta_after) - set(meta_before)),
             dict((k, v) for k, v in meta_after.items()
                  if k != _ev_io.SINCE_KEY) == meta_before,
             "GATE VERDICT REUSED" in text_two),
          sorted(set(meta_after) - set(meta_before)) == [_ev_io.SINCE_KEY]
          and dict((k, v) for k, v in meta_after.items()
                   if k != _ev_io.SINCE_KEY) == meta_before
          and "GATE VERDICT REUSED" in text_two)
    rows = _recorded_rows(evdir)
    first, second = rows[0], rows[1]
    check("ru6 THE REQUIREMENT: a second run over an unchanged tree REPEATS the "
          "first run's verdict instead of taking it again, and the summary says "
          "so before it says anything else. The first run measured; this one did "
          "not: exit=%r %r"
          % (code_two, text_two.splitlines()[1:2]),
          code_one == M.E_OK and code_two == M.E_OK
          and "GATE VERDICT REUSED" not in text_one
          and "GATE VERDICT REUSED" in text_two
          # The step table is the discriminator a banner cannot fake: it is
          # printed per command that ran, so a repeat has none of it.
          and "exit 0" in text_one and "exit " not in text_two)

    check("ru7 ...and it NAMES THE RUN IT CAME FROM and the IDENTITY that "
          "matched, both of them, because a repeated verdict with neither is a "
          "claim with no basis - and the way back to a measurement is printed "
          "beside it: %r" % (text_two.splitlines()[2:3],),
          first["runId"] in text_two
          and second[_ev_io.REUSE_KEY] in text_two
          and "--no-reuse" in text_two
          and M.REUSE_LIMIT in text_two)

    check("ru8 ...and the ROW says it too, naming the same run. A summary a "
          "terminal scrolls away is not a record: the ledger is what a later "
          "reader opens, and a repeated verdict that reached it looking like a "
          "measurement is a run this plugin never made: %r"
          % ({"verdictSource": second.get("verdictSource"),
              "reusedFrom": second.get("reusedFrom")},),
          second.get(_ev_io.VERDICT_SOURCE) == _ev_io.REUSED
          and (second.get("reusedFrom") or {}).get("runId") == first["runId"]
          and first.get(_ev_io.VERDICT_SOURCE) is None
          and second.get("status") == first.get("status"))

    check("ru9 ...and it carries NO observation it did not make. Nothing ran, so "
          "every step its record carries names the run that measured it and "
          "none carries a duration of its own, there is no tree comparison and "
          "no check count - and each of those is null with the sentence that "
          "says why rather than the empty list that would mean KNOWN CLEAN: %r"
          % ({"steps": second.get("steps"),
              "treeMutated": second.get("treeMutated")},),
          all((s.get("reusedFrom") or {}).get("runId") == first["runId"]
              and "durationMs" not in s
              for s in second.get("steps") or [])
          and second.get("treeMutated") is None
          and second["observations"]["ranTotal"] is None
          and "no command ran" in (second["observations"]["treeBasis"] or ""))

    json_lines = []
    code_json = M.main([mp, "P1", "--project-dir", root, "--json"],
                       out=json_lines.append)
    payload = json.loads("\n".join(json_lines))
    check("ru10 ...and the MACHINE half says it as well, which is the third "
          "surface and the one a CI job reads. A consumer switching on `status` "
          "alone would sign this off as a measurement: exit=%r %r"
          % (code_json, payload.get("verdictSource")),
          code_json == M.E_OK and payload.get("status") == "passed"
          and payload.get(_ev_io.VERDICT_SOURCE) == _ev_io.REUSED
          and (payload.get("reusedFrom") or {}).get("runId") == first["runId"]
          and payload.get("steps") == [])

    forced_code, forced_text = _run("--no-reuse")
    forced = _recorded_rows(evdir)[-1]
    check("ru11 THE OPERATOR'S WAY BACK, and it is why a repeat may be the "
          "default at all: `--no-reuse` measures. A cache with no override is a "
          "cache somebody deletes by hand: exit=%r %r"
          % (forced_code, "GATE GREEN" in forced_text),
          forced_code == M.E_OK
          and "GATE VERDICT REUSED" not in forced_text
          and "exit 0" in forced_text
          and forced.get(_ev_io.VERDICT_SOURCE) is None)

    check("ru12 ...and the forced run still RECORDS an identity, which is the "
          "half an override is free to lose: a measurement that recorded none "
          "would leave the next run nothing to match, and one operator's "
          "override would become everybody's: %r"
          % (forced.get(_ev_io.REUSE_KEY) == first.get(_ev_io.REUSE_KEY),),
          forced.get(_ev_io.REUSE_KEY) is not None
          and forced.get(_ev_io.REUSE_KEY) == first.get(_ev_io.REUSE_KEY))

    # THE NEWEST ROW ON THIS IDENTITY HAS TO BE A REPEAT for the next case to be
    # a measurement: with a MEASURED row newest, a version that skipped nothing
    # would land on the right run by accident and the case would assert nothing.
    _run()
    chained = _recorded_rows(evdir)[-1]
    again_code, _again_text = _run()
    again = _recorded_rows(evdir)[-1]
    check("ru13 A REPEAT IS NEVER REPEATED FROM. The newest row carrying this "
          "identity is itself a repeat, and this run reaches PAST it to the run "
          "that MEASURED - a chain of copies would make a reader walk it to find "
          "out whether anything was ever measured at all: newest repeat=%r "
          "named=%r"
          % (chained.get("runId"),
             (again.get("reusedFrom") or {}).get("runId")),
          again_code == M.E_OK
          and chained.get(_ev_io.VERDICT_SOURCE) == _ev_io.REUSED
          and chained.get("runId") != forced["runId"]
          and (again.get("reusedFrom") or {}).get("runId") == forced["runId"])

    # --- OVER-FIRE ONE: two trees that are not the same tree ----------------
    # THE FILE IS UNDECLARED AND ALREADY DIRTY, which is the exact configuration
    # the recorded `testedState` cannot tell apart: its dirty digest records
    # WHICH paths were dirty and never their contents, and `src/b.py` is dirty on
    # both sides. A repeat keyed on that block would skip this run.
    with open(os.path.join(root, "src", "b.py"), "w") as fh:
        fh.write("undeclared = 2\n")
    _run()
    dirty_once = _recorded_rows(evdir)[-1]
    with open(os.path.join(root, "src", "b.py"), "w") as fh:
        fh.write("undeclared = 3\n")
    edited_code, edited_text = _run()
    dirty_twice = _recorded_rows(evdir)[-1]
    check("ru14 OVER-FIRE, AND IT IS THE ONE THE OBVIOUS IDENTITY FAILS: "
          "rewriting an ALREADY-DIRTY file the work does not declare MEASURES "
          "again. Asserted as a pair - the two runs' `testedState` agrees, so "
          "the block a reader would reach for first says these are one run, and "
          "the content identity says they are two: testedState same=%r key "
          "differs=%r"
          % (dirty_once["testedState"] == dirty_twice["testedState"],
             dirty_once.get(_ev_io.REUSE_KEY)
             != dirty_twice.get(_ev_io.REUSE_KEY)),
          edited_code == M.E_OK
          and "GATE VERDICT REUSED" not in edited_text
          and dirty_once["testedState"] == dirty_twice["testedState"]
          and dirty_once.get(_ev_io.REUSE_KEY) is not None
          and dirty_once.get(_ev_io.REUSE_KEY)
          != dirty_twice.get(_ev_io.REUSE_KEY))

    # --- OVER-FIRE TWO: two gates that are not the same gate ----------------
    _plan(["other"], {"ok": "true", "other": "true", "red": "false"})
    gate_code, gate_text = _run()
    check("ru15 OVER-FIRE: the SAME tree with a DIFFERENT gate entry measures. "
          "The manifest is outside the identity's tree half on purpose - this "
          "recorder rewrites it on every run - so the gate half is the only "
          "thing that can catch an edit to it, and a key without it would repeat "
          "a verdict for a gate nobody has run: exit=%r %r"
          % (gate_code, "GATE VERDICT REUSED" in gate_text),
          gate_code == M.E_OK and "GATE VERDICT REUSED" not in gate_text)

    repeat_code, repeat_text = _run()
    check("ru16 ...and the ALLOW case one line later: the new gate's SECOND run "
          "does repeat. A guard tightened until it never fires passes every "
          "case above this one: exit=%r %r"
          % (repeat_code, "GATE VERDICT REUSED" in repeat_text),
          repeat_code == M.E_OK and "GATE VERDICT REUSED" in repeat_text)

    # --- a red verdict is repeated as a red one -----------------------------
    _plan(["red"], {"ok": "true", "other": "true", "red": "false"})
    red_one_code, _red_one = _run()
    red_two_code, red_two_text = _run()
    red_row = _recorded_rows(evdir)[-1]
    check("ru17 A FAILING VERDICT IS REPEATED AS ONE, banner and exit code both. "
          "`reference/orchestrator.md` keys its arms on those literals, so a "
          "repeat printed under a banner of its own would be a line that "
          "document has never heard of - the reader meets `REUSED` first and the "
          "machine still meets the word it switches on: exit=%r/%r %r"
          % (red_one_code, red_two_code, "GATE RED" in red_two_text),
          red_one_code == M.E_FAIL and red_two_code == M.E_FAIL
          and "GATE VERDICT REUSED" in red_two_text
          and "GATE RED: red" in red_two_text
          and red_row.get("status") == "failed"
          and red_row.get("failed") == ["red"])

    # --- which verdicts may be repeated at all ------------------------------
    with open(os.path.join(_output.PLUGIN_ROOT, "schema",
                           "audit-plan.schema.json"), encoding="utf-8") as fh:
        published = set(((((json.load(fh).get("$defs") or {})
                           .get("testEvidence") or {}).get("properties") or {})
                         .get("status") or {}).get("enum") or [])
    sorted_out = M.REUSABLE_STATUS | M.NOT_REUSABLE_STATUS
    check("ru18 EVERY VERDICT THE RUNNER CAN PRODUCE IS SORTED INTO ONE OF THE "
          "TWO SETS, asked of the PUBLISHED enum rather than of a list retyped "
          "here. `empty-gate` is the one word outside it because `main` returns "
          "before a gate runs at all; a word added to the runner and to neither "
          "set lands here rather than in whichever half an arithmetic default "
          "would have handed it: %r"
          % (sorted(published - sorted_out),),
          published - sorted_out == set(("empty-gate",))
          and not (M.REUSABLE_STATUS & M.NOT_REUSABLE_STATUS)
          and M.REUSABLE_STATUS == frozenset(("passed", "failed")))

    identity = M.reuse_identity(root, mp, declared, [("ok", "true")],
                                ["src/a.py"])
    ids = M.subject_ids("P1", None, "phase")

    def _row(status, extra=None):
        row = {"runId": "R-%s" % (status,), "ts": "2026-01-01T00:00:00Z",
               "scope": "phase", "phaseId": "P1", "status": status,
               _ev_io.REUSE_KEY: identity["key"]}
        row.update(extra or {})
        return row

    refused = [w for w in sorted(M.NOT_REUSABLE_STATUS)
               if _ev_io.reusable_run([_row(w)], "phase", ids, identity["key"],
                                      M.REUSABLE_STATUS) is not None]
    check("ru19 ...and not one of the refused words is repeated, each asserted "
          "on its own row. Three of them are facts about the MACHINE or the "
          "operator, which the tree does not hold and a repeat would cache; the "
          "other two are true of the tree and would still be false of THIS run, "
          "which rewrote nothing and counted nothing: %r" % (refused,),
          refused == [])

    check("ru20 THE PAIRED POSITIVE, and it is the one that makes the case above "
          "a measurement rather than a function that always answers None: the "
          "same row with a repeatable word IS found",
          _ev_io.reusable_run([_row("passed")], "phase", ids, identity["key"],
                              M.REUSABLE_STATUS) is not None,
          repr(identity["key"]))

    # THREE ROWS, ONE DIFFERENCE EACH, so the two narrowings are separable: a
    # row that differs in BOTH would be refused by either one on its own and the
    # case would pass with one of them gone.
    other_phase = _row("passed", {"phaseId": "P9"})
    other_scope = _row("passed", {"scope": "task"})
    task_row = _row("passed", {"scope": "task", "taskId": "P1.1"})
    check("ru21 AN IDENTITY IS NOT A SUBJECT. Two tasks can declare the same "
          "files and the same gate, so their runs share a key - and a repeat "
          "has to NAME the run it came from, which makes somebody else's phase, "
          "and the same ids under a different pointer scope, two wrong runs to "
          "name: %r"
          % ([_ev_io.reusable_run([r], "phase", ids, identity["key"],
                                  M.REUSABLE_STATUS)
              for r in (other_phase, other_scope)],),
          _ev_io.reusable_run([other_phase], "phase", ids, identity["key"],
                              M.REUSABLE_STATUS) is None
          and _ev_io.reusable_run([other_scope], "phase", ids, identity["key"],
                                  M.REUSABLE_STATUS) is None
          and _ev_io.reusable_run([task_row], "task",
                                  M.subject_ids("P1", "P1.1", "task"),
                                  identity["key"], M.REUSABLE_STATUS)
          is not None)

    check("ru22 a key that could not be established matches NOTHING, and that is "
          "the same refusal `field_state` makes one module over: `None == None` "
          "is True in Python and false in English, and a tree git would not "
          "describe must never repeat a verdict taken on a tree it could",
          _ev_io.reusable_run([_row("passed", {_ev_io.REUSE_KEY: None})],
                              "phase", ids, None, M.REUSABLE_STATUS) is None)

    # THE NEWEST MEASURED ROW FOR THE IDENTITY DECIDES, never an older red that
    # a filter left standing. Each case differs from its twin in one thing.
    _old_red = _row("failed", {"runId": "R-old-red",
                               "ts": "2026-01-01T00:00:00Z"})
    _new_green = _row("passed", {"runId": "R-new-green",
                                 "ts": "2026-01-02T00:00:00Z"})
    _take = lambda rows: _ev_io.reusable_run(  # noqa: E731
        rows, "phase", ids, identity["key"], M.REUSABLE_STATUS)
    check("ru40 an older red and a newer recorded green: the green is what a "
          "repeat names, whichever order the ledger lists them in: %r"
          % ([(_take(r) or {}).get("runId")
              for r in ([_old_red, _new_green], [_new_green, _old_red])],),
          all((_take(r) or {}).get("runId") == "R-new-green"
              for r in ([_old_red, _new_green], [_new_green, _old_red])))
    _new_muted = _row("passed", {"runId": "R-new-muted",
                                 "ts": "2026-01-02T00:00:00Z",
                                 "muted": [{"test": "t", "bugId": "B1",
                                            "until": "2026-12-01"}]})
    _new_timeout = _row("timed-out", {"runId": "R-new-timeout",
                                      "ts": "2026-01-02T00:00:00Z"})
    check("ru41 a NEWER verdict a mute excused is not stepped over to reach "
          "the older red: the answer is no repeat at all, so the gate "
          "measures: %r" % (_take([_old_red, _new_muted]),),
          _take([_old_red, _new_muted]) is None
          and _take([_new_muted, _old_red]) is None)
    check("ru45 ALLOW: a newer row whose word is no verdict about the bytes (a "
          "run that timed out) IS passed over, as the infrastructure case "
          "below it requires, so the older verdict is still found: %r"
          % ((_take([_old_red, _new_timeout]) or {}).get("runId"),),
          (_take([_old_red, _new_timeout]) or {}).get("runId") == "R-old-red")
    check("ru42 THE TWIN: with only the old red, it IS repeated - the rule "
          "narrows what is stepped over and does not stop repeating a red",
          (_take([_old_red]) or {}).get("runId") == "R-old-red")
    _later = _row("passed", {"runId": "R-copy", "ts": "2026-01-03T00:00:00Z",
                             _ev_io.VERDICT_SOURCE: _ev_io.REUSED})
    check("ru43 a newer row that is itself a repeat is not a measurement and "
          "does not displace the red it copied, but it IS reported as the "
          "newer row for the identity: %r"
          % ((_take([_old_red, _later]) or {}).get("runId"),),
          (_take([_old_red, _later]) or {}).get("runId") == "R-old-red"
          and (_ev_io.newer_for_identity(
              [_old_red, _later], identity["key"], _old_red) or {}).get(
                  "runId") == "R-copy"
          and _ev_io.newer_for_identity(
              [_old_red], identity["key"], _old_red) is None)

    # THE BANNER, END TO END: run one measures the red, run two repeats it
    # (and appends a repeat row), run three repeats it again - and says which
    # row it repeats and that a newer row exists and why it was not taken.
    _plan(["red"], {"ok": "true", "other": "true", "red": "false"})
    _run("--no-reuse")
    _run()
    _r3_code, _r3_text = _run()
    _r3_rows = _recorded_rows(evdir)
    _r3_measured = [r for r in _r3_rows
                    if r.get(_ev_io.VERDICT_SOURCE) != _ev_io.REUSED][-1]
    check("ru44 the repeat banner NAMES the row it repeats and, because a "
          "newer row for the identity exists, says why that one was not "
          "taken: %r" % (_r3_text,),
          "GATE VERDICT REUSED" in _r3_text
          and _r3_measured["runId"] in _r3_text
          and "newer row" in _r3_text and "repeat" in _r3_text.split(
              "newer row", 1)[1])

    # A TREE GIT WILL NOT LIST, DRIVEN THROUGH `main`. A fresh directory with no
    # repository in it: the gate still runs, the verdict is still real, and the
    # one thing that cannot happen is a repeat - in either direction.
    nogit = _harness.fixture_root("run-test-gate-reuse-nogit-")
    os.makedirs(os.path.join(nogit, "docs", "audit"))
    nomp = os.path.join(nogit, "docs", "audit", "audit-plan.json")
    with open(nomp, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": {"ok": "true"}},
                   "phases": [{"id": "P1", "title": "one",
                               "status": "in_progress", "testGate": ["ok"],
                               "tasks": []}]}, fh)
    nogit_lines = []
    nogit_code = M.main([nomp, "P1", "--project-dir", nogit],
                        out=nogit_lines.append)
    nogit_text = "\n".join(nogit_lines)
    check("ru25 WHERE THE IDENTITY CANNOT BE ESTABLISHED, THAT IS WHAT IS SAID. "
          "A missing basis is the thing to report, not a silence a reader has to "
          "diagnose: the gate still ran and still answered, and the one fact "
          "added is that no verdict here can be repeated in either direction: "
          "exit=%r %r" % (nogit_code, nogit_text.splitlines()[1:2]),
          nogit_code == M.E_OK
          and "identity: NOT established" in nogit_text
          and "git would not list this tree" in nogit_text
          and "GATE GREEN" in nogit_text
          and "GATE VERDICT REUSED" not in nogit_text)

    unrenderable = []
    unrenderable_code = M.render_reuse(
        {"status": "no-checks", "failed": [], "reusedFrom": {"runId": "R9"},
         _ev_io.REUSE_KEY: "1:sha256:aa", "reuseBasis": "b"},
        out=unrenderable.append)
    check("ru23 ...and `render_reuse` REFUSES a word it cannot state rather than "
          "falling through to the green line. `main` never hands it one, which "
          "is exactly why this arm has to exist: a word added to one of the two "
          "sets and forgotten here would otherwise print as a pass: exit=%r %r"
          % (unrenderable_code, "\n".join(unrenderable).splitlines()[-1:],),
          unrenderable_code == M.E_FAIL
          and "GATE COULD NOT RUN" in "\n".join(unrenderable)
          and "GATE GREEN" not in "\n".join(unrenderable))

    # THE REFUSAL, END TO END. The pure cases above prove `reusable_run` sorts
    # the words; this proves `main` hands it the set at all. The run is planted
    # rather than produced, because manufacturing a real infrastructure failure
    # would test the OS rather than this decision - and a planted record is
    # exactly what a machine that failed yesterday leaves behind: the phase's
    # record, replacing the green seed, on the seed's own identity. Planted in
    # the shard, which the identity leaves out; a row appended to a ledger
    # would move the identity itself, since no recorder writes there.
    _plan(["ok"], {"ok": "true", "other": "true", "red": "false"})
    seed_code, _seed_text = _run("--no-reuse")
    seeded = _recorded_rows(evdir)[-1]
    shard_path = os.path.join(root, "docs", "audit", "phases", "P1.json")
    with open(shard_path, "r") as fh:
        shard_body = json.load(fh)
    # The seed's own run with its id, moment and status replaced, so nothing
    # but the status separates it from a run the next one may repeat (ru24b).
    shard_body[_ev_io.RECORD_KEY] = _ev_io.run_record(dict(
        seeded, runId="planted-could-not-run", ts="2099-01-01T00:00:00Z",
        status=M.CANNOT_RUN))
    with open(shard_path, "w") as fh:
        json.dump(shard_body, fh)
    planted = [r for r in _recorded_rows(evdir)
               if r.get("runId") == "planted-could-not-run"]
    after_code, after_text = _run()
    landed = _recorded_rows(evdir)[-1]
    check("ru24 AN INFRASTRUCTURE FAILURE IS NEVER REPEATED, through `main` and "
          "not only through the helper. The newest run on this identity - the "
          "phase's record, read back as planted - says `could-not-run`, and the "
          "repair for that word is to fix the runner and re-run: the next run "
          "measures and repeats nothing, where a repeat would cache the broken "
          "machine and hand it back to the operator who has just fixed it: "
          "exit=%r/%r %r %r"
          % (seed_code, after_code, "GATE VERDICT REUSED" in after_text,
             [(p.get("status"), p.get(_ev_io.REUSE_KEY)) for p in planted]),
          seed_code == M.E_OK and after_code == M.E_OK
          and [p.get("status") for p in planted] == [M.CANNOT_RUN]
          and planted[0].get(_ev_io.REUSE_KEY) == seeded.get(_ev_io.REUSE_KEY)
          and "GATE VERDICT REUSED" not in after_text
          and "repeats:" not in after_text
          and "GATE GREEN" in after_text
          and landed.get("runId") not in ("planted-could-not-run",
                                          seeded.get("runId")))
    # THE ALLOW TWIN: the same planting with a `passed` status IS repeated, so
    # ru24's measurement is the status filter at work and not an identity the
    # planting moved.
    with open(shard_path, "r") as fh:
        shard_body = json.load(fh)
    shard_body[_ev_io.RECORD_KEY] = _ev_io.run_record(dict(
        seeded, runId="planted-passed", ts="2099-01-02T00:00:00Z",
        status="passed"))
    with open(shard_path, "w") as fh:
        json.dump(shard_body, fh)
    allow_code, allow_text = _run()
    check("ru24b ...and the same planting saying `passed` IS repeated, so the "
          "measurement above is the status filter and not a planting that "
          "moved the identity: exit=%r %r"
          % (allow_code, [ln for ln in allow_text.splitlines()
                          if "repeats:" in ln]),
          allow_code == M.E_OK and "GATE VERDICT REUSED" in allow_text
          and "repeats:  run planted-passed (passed" in allow_text)


def _symlinked_plan_cases(check):
    """A plan reached through a symlink is graded under both of its names.

    The recorder leaves the plan out under its RESOLVED name, so an entry
    naming the plan the way the project configures it - the link - was read as
    naming nothing left out, and its green was repeated over a plan nobody had
    validated. The link is built here, relative, the way a repository that
    moved its plan keeps the old path working; a platform that will not make
    one skips by name.
    """
    root = os.path.realpath(_harness.fixture_root("run-test-gate-symplan-"))
    for rel in ("plans", os.path.join("docs", "audit"), ".claude"):
        os.makedirs(os.path.join(root, rel))
    with open(os.path.join(root, "plans", "main.json"), "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": {}}, "phases": []}, fh)
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    link = os.path.join(root, "docs", "audit", "audit-plan.json")
    try:
        os.symlink(os.path.join("..", "..", "plans", "main.json"), link)
    except (OSError, NotImplementedError, AttributeError):
        print("SKIP ru48-ru49 (this platform will not create a symlink here)")
        return
    gate = [("configured", "python3 v.py docs/audit/audit-plan.json"),
            ("target", "python3 v.py plans/main.json"),
            ("plain", "pytest -q tests/")]
    got = M.reuse_identity(root, link, {"meta": {}}, gate,
                           ["src/a.py"])["grading"]
    check("ru48 a symlinked plan is graded by an entry naming its configured "
          "path and by one naming its target: %r" % (got,),
          got == [("configured", "docs/audit/audit-plan.json"),
                  ("target", "plans/main.json")])
    near = [("bak", "cat docs/audit/audit-plan.json.bak plans/main.json.orig"),
            ("dir", "ls plans/ docs/audit/")]
    got = M.reuse_identity(root, link, {"meta": {}}, near,
                           ["src/a.py"])["grading"]
    check("ru49 THE ALLOW CASE: a backup of either name, and the directories "
          "the two names sit in, grade nothing - the target's directory is not "
          "a shards' directory: %r" % (got,),
          got == [])


def _part_reuse_cases(check):
    """A gate holding a step that grades the TREE and a step that grades the
    PLAN repeats the first and measures the second.

    The plan is among the paths the content identity leaves out, so an entry
    naming it cannot be repeated - but the step beside it can, and measuring it
    again only because a sibling names the plan is the cost these cases pin
    down. Each step appends its name to an ignored log file, so how often each
    one RAN is counted from the commands themselves rather than read off the
    row the runner writes about them; the tree step sleeps, so a duration
    copied from the run it repeats is visible in the row's own figure.

    The word `part-reused` is spelled here as the ledger holds it: a row on disk
    is the contract, so the fixture does not borrow the module's constant.
    """
    root = _harness.fixture_root("run-test-gate-part-reuse-")
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    os.makedirs(os.path.join(root, ".claude"))
    os.makedirs(os.path.join(root, "src"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    sources = {
        ".gitignore": "runs.log\n",
        "src/a.py": "declared = 1\n",
        "tree.py": ("import sys\nimport time\n"
                    "with open('runs.log', 'a') as fh:\n"
                    "    fh.write('tree\\n')\n"
                    "time.sleep(1.0)\n"
                    "with open('src/a.py') as fh:\n"
                    "    sys.exit(1 if 'BROKEN' in fh.read() else 0)\n"),
        "plan.py": ("import json\nimport sys\n"
                    "with open('runs.log', 'a') as fh:\n"
                    "    fh.write('plan\\n')\n"
                    "with open(sys.argv[1]) as fh:\n"
                    "    title = json.load(fh)['phases'][0]['title']\n"
                    "sys.exit(1 if title == 'red' else 0)\n"),
    }
    for rel, body in sources.items():
        with open(os.path.join(root, rel), "w") as fh:
            fh.write(body)
    mp = os.path.join(root, "docs", "audit", "audit-plan.json")
    build = {"tree": "python3 tree.py",
             "plan": "python3 plan.py docs/audit/audit-plan.json"}

    def _plan(gate, title="one", meta=None):
        """The index and the shard; the manifest is outside the identity
        but for its meta, so a title change moves nothing a repeat is keyed
        on, and `meta` - more keys for the meta block - does.

        An edit the way a person makes one: the keys the recorder wrote - the
        phase's record and pointer, the boundary's stamp - are kept, since
        the record is the only copy of the run a repeat is found from."""
        shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
        kept_phase, kept_meta = {}, {}
        if os.path.exists(shard):
            with open(shard) as fh:
                old = json.load(fh)
            kept_phase = dict((k, old[k]) for k in ("lastRun", "testEvidence")
                              if k in old)
            with open(mp) as fh:
                kept_meta = dict((k, v) for k, v in json.load(fh)["meta"].items()
                                 if k == "evidenceSince")
        body = {"version": 3, "buildCommands": build}
        body.update(meta or {})
        body.update(kept_meta)
        with open(mp, "w") as fh:
            json.dump({"meta": body,
                       "phases": [{"id": "P1", "title": title,
                                   "shard": "phases/P1.json"}]}, fh)
        phase = {"id": "P1", "title": title, "status": "in_progress",
                 "testGate": gate, "tasks": [
                     {"id": "P1.1", "title": "t", "status": "in_progress",
                      "files": ["src/a.py"]}]}
        phase.update(kept_phase)
        with open(shard, "w") as fh:
            json.dump(phase, fh)

    _plan(["tree", "plan"])
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", ".gitignore", "docs", ".claude", "src", "tree.py",
                 "plan.py"],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    evdir = os.path.join(root, "docs", "audit", "evidence")

    def _runs():
        """`(tree, plan)`: how many times each step's command really ran."""
        path = os.path.join(root, "runs.log")
        if not os.path.exists(path):
            return 0, 0
        with open(path) as fh:
            said = fh.read().split()
        return said.count("tree"), said.count("plan")

    def _run(*extra):
        lines = []
        code = M.main([mp, "P1", "--project-dir", root, "--record"]
                      + list(extra), out=lines.append)
        return code, "\n".join(lines), _printed_run(evdir, "\n".join(lines))

    def _step(row, name):
        return next((s for s in row.get("steps") or []
                     if s.get("name") == name), {})

    def _source(row, name):
        return (_step(row, name).get("reusedFrom") or {}).get("runId")

    code_a, _text_a, row_a = _run()
    code_b, text_b, row_b = _run()
    after_b = _runs()
    check("pr1 THE REQUIREMENT: asked twice over an unchanged tree, the step "
          "grading the tree runs ONCE and the step naming the plan runs TWICE; "
          "the second row is `part-reused`, keeps both steps in declared order, "
          "and names the first run as the source of the repeated step and of "
          "nothing else: runs=%r exit=%r/%r source=%r row=%r"
          % (after_b, code_a, code_b, row_b.get("verdictSource"),
             [(s.get("name"), s.get("reusedFrom")) for s in row_b["steps"]]),
          code_a == M.E_OK and code_b == M.E_OK
          and after_b == (1, 2)
          and row_a.get("verdictSource") is None
          and row_b.get("verdictSource") == "part-reused"
          and [s.get("name") for s in row_b["steps"]] == ["tree", "plan"]
          and _source(row_b, "tree") == row_a["runId"]
          and "reusedFrom" not in _step(row_b, "plan")
          and (row_b.get("reusedFrom") or {}).get("runId") == row_a["runId"]
          and row_b.get("status") == "passed")
    check("pr2 ...and the run SAYS so on a line of its own - not the whole-run "
          "repeat banner, which would claim nothing ran - naming the source run, "
          "the repeated step and the measured one, and still ends on the green "
          "banner an orchestrator keys on: %r" % (text_b[-900:],),
          "GATE VERDICT REUSED" not in text_b
          and ("repeated from run %s" % (row_a["runId"],)) in text_b
          and "measured here: plan" in text_b
          and "GATE GREEN" in text_b)
    tree_took = _step(row_a, "tree").get("durationMs")
    check("pr3 A REPEATED STEP'S DURATION IS NOT TIME THIS RUN SPENT: the row's "
          "durationMs is below what the repeated step took when it was "
          "measured, and the repeated step carries no durationMs of its own: "
          "measured tree=%r row=%r repeated step=%r"
          % (tree_took, row_b.get("durationMs"), _step(row_b, "tree")),
          isinstance(tree_took, int) and tree_took >= 1000
          and isinstance(row_b.get("durationMs"), int)
          and row_b["durationMs"] < tree_took
          and "durationMs" not in _step(row_b, "tree"))

    # THE PLAN ALONE TURNS RED: the identity cannot see it, the plan step can.
    _plan(["tree", "plan"], title="red")
    code_c, text_c, row_c = _run()
    check("pr4 a manifest change that turns the plan step red records a RED "
          "verdict, with the tree step still repeated from the first run: "
          "runs=%r exit=%r status=%r failed=%r source=%r"
          % (_runs(), code_c, row_c.get("status"), row_c.get("failed"),
             _source(row_c, "tree")),
          _runs() == (1, 3) and code_c == M.E_FAIL
          and row_c.get("status") == "failed"
          and row_c.get("failed") == ["plan"]
          and row_c.get("verdictSource") == "part-reused"
          and _source(row_c, "tree") == row_a["runId"]
          and "GATE RED: plan" in text_c)

    # A DECLARED FILE CHANGES: the identity moves and nothing may be repeated.
    _plan(["tree", "plan"])
    with open(os.path.join(root, "src", "a.py"), "w") as fh:
        fh.write("declared = 'BROKEN'\n")
    code_d, _text_d, row_d = _run()
    check("pr5 an edit to a declared file MEASURES BOTH STEPS - the tree step "
          "runs again and nothing on the row is repeated: runs=%r exit=%r "
          "source=%r failed=%r"
          % (_runs(), code_d, row_d.get("verdictSource"), row_d.get("failed")),
          _runs() == (2, 4) and code_d == M.E_FAIL
          and row_d.get("verdictSource") is None
          and not any("reusedFrom" in s for s in row_d.get("steps") or [])
          and row_d.get("failed") == ["tree"])

    code_e, text_e, row_e = _run()
    check("pr6 A RED IS REPEATED AS RED: asked again with no change, the tree "
          "step that failed is not measured a second time - so a second reading "
          "cannot come back green and replace a red nobody was shown - and the "
          "row stays failed, naming the run that measured the red: runs=%r "
          "exit=%r failed=%r source=%r"
          % (_runs(), code_e, row_e.get("failed"), _source(row_e, "tree")),
          _runs() == (2, 5) and code_e == M.E_FAIL
          and row_e.get("status") == "failed"
          and row_e.get("failed") == ["tree"]
          and _source(row_e, "tree") == row_d["runId"]
          and "GATE RED: tree" in text_e)

    code_f, _text_f, row_f = _run("--no-reuse")
    check("pr7 `--no-reuse` MEASURES EVERY STEP, the tree step included, and "
          "its row repeats nothing: runs=%r exit=%r source=%r"
          % (_runs(), code_f, row_f.get("verdictSource")),
          _runs() == (3, 6) and code_f == M.E_FAIL
          and row_f.get("verdictSource") is None
          and not any("reusedFrom" in s for s in row_f.get("steps") or []))

    # THE ALLOW CASE: a gate with no plan-grading step is untouched.
    _plan(["tree"])
    _run()
    code_h, text_h, row_h = _run()
    check("pr8 a gate with NO plan-grading step repeats as a whole, as before: "
          "the tree step runs once for two asks, the record is `reused` with "
          "no step measured by this run (each it carries names the run it "
          "repeated), and the summary opens with the whole-run banner: "
          "runs=%r exit=%r source=%r"
          % (_runs(), code_h, row_h.get("verdictSource")),
          _runs() == (4, 6) and code_h == M.E_FAIL
          and row_h.get("verdictSource") == _ev_io.REUSED
          and all("reusedFrom" in s for s in row_h.get("steps") or [])
          and "GATE VERDICT REUSED" in text_h
          and "measured here:" not in text_h)

    # AN EDIT TO THE PLAN'S META MEASURES, whole run and per step. The tree
    # step names no plan and reads none here, and that is the point: a step
    # can read the plan's meta without naming it, so nothing the command
    # says may decide this.
    _plan(["tree"], meta={"defaultSkills": ["writing-python"]})
    code_i, text_i, row_i = _run()
    runs_i = _runs()
    code_j, text_j, row_j = _run()
    check("pr9 an edit to a meta block MEASURES a gate that would repeat as a "
          "whole - the tree step runs again - and the ask straight after it "
          "repeats again: runs=%r/%r source=%r/%r"
          % (runs_i, _runs(), row_i.get("verdictSource"),
             row_j.get("verdictSource")),
          runs_i == (5, 6) and _runs() == (5, 6)
          and row_i.get("verdictSource") is None
          and "GATE VERDICT REUSED" not in text_i
          and row_j.get("verdictSource") == _ev_io.REUSED
          and "GATE VERDICT REUSED" in text_j)

    _plan(["tree", "plan"], meta={"defaultSkills": ["writing-python"]})
    _run()
    code_k, _text_k, row_k = _run()
    runs_k = _runs()
    _plan(["tree", "plan"], meta={"defaultSkills": ["no-silent-pass"]})
    code_l, text_l, row_l = _run()
    check("pr10 ...and per step: with the tree step repeated on the ask before "
          "it, an edit to a meta block measures EVERY step and the row repeats "
          "nothing: runs=%r/%r before=%r after=%r"
          % (runs_k, _runs(), _source(row_k, "tree"),
             row_l.get("verdictSource")),
          _source(row_k, "tree") is not None
          and _runs() == (runs_k[0] + 1, runs_k[1] + 1)
          and row_l.get("verdictSource") is None
          and not any("reusedFrom" in s for s in row_l.get("steps") or [])
          and "GATE VERDICT REUSED" not in text_l)


def _pgo_fixture(setting, phase_gate, task_gate):
    """`(root, mp, evdir, runs)` - a committed project whose phase gate and
    whose one task's own gate are `phase_gate` and `task_gate`, over two
    build keys: `sweep`, and `browser`, which stands for a slow browser check.
    Each step appends its name to an ignored log, so what RAN is counted off
    the commands themselves, never off the row the runner writes about them.
    `setting` is `executor.phaseGateOnly` as the config holds it, or None for
    a config that does not name the key."""
    root = _harness.fixture_root("run-test-gate-pgo-")
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    os.makedirs(os.path.join(root, ".claude"))
    os.makedirs(os.path.join(root, "src"))
    config = {"manifestPath": "docs/audit/audit-plan.json"}
    if setting is not None:
        config["executor"] = {"phaseGateOnly": setting}
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump(config, fh)
    for name in ("sweep", "browser"):
        with open(os.path.join(root, "%s.py" % (name,)), "w") as fh:
            fh.write("with open('runs.log', 'a') as fh:\n"
                     "    fh.write('%s\\n')\n" % (name,))
    with open(os.path.join(root, ".gitignore"), "w") as fh:
        fh.write("runs.log\n")
    with open(os.path.join(root, "src", "a.py"), "w") as fh:
        fh.write("declared = 1\n")
    mp = os.path.join(root, "docs", "audit", "audit-plan.json")
    with open(mp, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": _PGO_BUILD},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"}]}, fh)
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump({"id": "P1", "title": "one", "status": "in_progress",
                   "testGate": list(phase_gate), "tasks": [
                       {"id": "P1.1", "title": "t", "status": "in_progress",
                        "files": ["src/a.py"],
                        "tests": {"gate": list(task_gate)}}]}, fh)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", ".gitignore", "docs", ".claude", "src",
                 "sweep.py", "browser.py"],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)

    def runs():
        path = os.path.join(root, "runs.log")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return fh.read().split()
    return root, mp, os.path.join(root, "docs", "audit", "evidence"), runs


_PGO_BUILD = {"sweep": "python3 sweep.py", "browser": "python3 browser.py"}


def _pgo_run(root, mp, evdir, *extra):
    """`(code, text, newest row)` of one recorded run of the gate."""
    lines = []
    code = M.main([mp, "P1", "--project-dir", root, "--record"] + list(extra),
                  out=lines.append)
    return code, "\n".join(lines), _printed_run(evdir, "\n".join(lines))


def _pgo_masked(root, text):
    """`text` with what differs between two fixtures of one shape - the
    fixture's path, run ids, stamps and durations - masked, so two runs of the
    same gate compare byte for byte on everything else."""
    text = text.replace(root, "<root>")
    # A run id is a stamp followed by random characters, and a stamp alone
    # dates the boundary: both are masked whole, as one token.
    text = re.sub(r"\b\d{4}-\d\d-\d\dT\S+", "<stamp>", text)
    text = re.sub(r"\b[0-9a-f]{12,}\b", "<id>", text)
    # A step's duration is right-aligned in a fixed-width column, so the time a
    # step took moves the PADDING before it as well as its digits: masking the
    # digits alone leaves `73 ms` and `111 ms` one space apart, and a step near
    # a power of ten on a loaded runner turned this comparison red. The unit
    # moves too (`_fmt.human_duration`: ms, then seconds, then minutes). So the
    # field - the spaces before it, the number and the unit - is one token.
    text = re.sub(r" *\b(?:\d+ m \d\d s|\d+\.\d s|\d+ ms)\b", " <duration>",
                  text)
    return re.sub(r"\d+", "N", text)


def _first_line_difference(left, right, width=160):
    """None when `left` and `right` print the same lines; otherwise one line
    naming the first pair that differs, by its line number, each side cut to
    `width` characters, and both line counts when they differ. A comparison of
    two runs' printed text that fails without this names no cause, and the next
    red is the only chance to learn one."""
    a, b = left.splitlines(), right.splitlines()
    if a == b:
        return None
    at = next((i for i, pair in enumerate(zip(a, b)) if pair[0] != pair[1]),
              min(len(a), len(b)))

    def _side(lines):
        if at >= len(lines):
            return "(no such line)"
        line = lines[at]
        return repr(line if len(line) <= width else line[:width] + "...")
    return ("line %d differs: %s / %s%s"
            % (at + 1, _side(a), _side(b),
               "" if len(a) == len(b)
               else " (%d line(s) against %d)" % (len(a), len(b))))


def _phase_gate_only_cases(check):
    """(pgo) `executor.phaseGateOnly` names commands the project leaves to the
    phase gate. A task's recorded gate leaves out an entry it names when the
    phase's own gate holds that entry, lists it on the row with the setting as
    its basis, and says so; an entry it names that the phase gate lacks is run,
    with the line saying why. A task gate of nothing but such entries is
    `no-checks`, never `passed`. The phase gate runs every entry whatever the
    setting says, and an absent or empty setting changes no byte."""
    both = ["sweep", "browser"]
    root, mp, evdir, runs = _pgo_fixture(["browser.py"], both, both)
    code, text, row = _pgo_run(root, mp, evdir, "--task", "P1.1")
    left = row.get("leftToPhaseGate")
    check("pgo1 a task gate of a sweep and a browser check, the browser check "
          "named by the setting and held by the phase gate, RUNS THE SWEEP "
          "ALONE: its row records one step and lists the browser check as left "
          "to the phase gate with the setting as its basis, and the run says "
          "so: exit=%r runs=%r steps=%r left=%r status=%r"
          % (code, runs(), [s.get("name") for s in row.get("steps") or []],
             left, row.get("status")),
          code == M.E_OK and runs() == ["sweep"]
          and [s.get("name") for s in row.get("steps") or []] == ["sweep"]
          and row.get("status") == "passed"
          and left == [{"name": "browser", "arm": "declared",
                        "basis": "executor.phaseGateOnly",
                        "matched": "browser.py"}]
          and "browser is left to the phase gate" in text
          and "executor.phaseGateOnly" in text)
    manifest = M._mio.load_manifest(mp)
    owns = M.owned_files(manifest, "P1", "P1.1")[0]
    ran_only = M.reuse_identity(root, mp, manifest,
                                [("sweep", _PGO_BUILD["sweep"])], owns)["key"]
    check("pgo2 the row's gate digest is the DECLARED gate's, both entries, so "
          "the binding still compares it with the plan; its reuse identity is "
          "taken over the entry that RAN: digest=%r identity matches=%r"
          % (row.get("gateDigest"), row.get("reuseKey") == ran_only),
          row.get("gateDigest") == _ev_io.gate_digest(both, _PGO_BUILD)
          and row.get("reuseKey") == ran_only and ran_only is not None)
    code_r, text_r, row_r = _pgo_run(root, mp, evdir, "--task", "P1.1")
    check("pgo3 asked again over the unchanged tree, the verdict is repeated "
          "and the browser check still never runs: exit=%r runs=%r source=%r"
          % (code_r, runs(), row_r.get("verdictSource")),
          code_r == M.E_OK and runs() == ["sweep"]
          and row_r.get("verdictSource") == _ev_io.REUSED)

    root, mp, evdir, runs = _pgo_fixture(["browser.py"], ["sweep"], both)
    code, text, row = _pgo_run(root, mp, evdir, "--task", "P1.1")
    check("pgo4 the same task gate with the browser check ABSENT from the phase "
          "gate runs BOTH, lists nothing as left out, and says the named entry "
          "runs here because it would otherwise run nowhere: exit=%r runs=%r "
          "left=%r said=%r"
          % (code, runs(), row.get("leftToPhaseGate"),
             [ln for ln in text.splitlines() if "browser" in ln][:2]),
          code == M.E_OK and sorted(runs()) == ["browser", "sweep"]
          and "leftToPhaseGate" not in row
          and "would otherwise run nowhere" in text
          and "browser is left to the phase gate" not in text)

    root, mp, evdir, runs = _pgo_fixture(["browser.py"], both, ["browser"])
    code, text, row = _pgo_run(root, mp, evdir, "--task", "P1.1")
    check("pgo5 a task gate holding ONLY left-out entries records `no-checks` "
          "with the reason - never `passed`, never the empty gate - runs "
          "nothing, lists the entry on the row, and exits red: exit=%r runs=%r "
          "status=%r left=%r basis=%r"
          % (code, runs(), row.get("status"), row.get("leftToPhaseGate"),
             (row.get("observations") or {}).get("countsBasis")),
          code == M.E_FAIL and runs() == []
          and row.get("status") == "no-checks"
          and [e.get("name") for e in row.get("leftToPhaseGate") or []]
          == ["browser"]
          and "executor.phaseGateOnly" in str(
              (row.get("observations") or {}).get("countsBasis"))
          and "GATE GREEN" not in text)

    root, mp, evdir, runs = _pgo_fixture(["browser.py"], both, both)
    code, text, row = _pgo_run(root, mp, evdir)
    check("pgo6 the PHASE gate ignores the setting: it runs every entry and "
          "lists none as left out: exit=%r runs=%r left=%r"
          % (code, runs(), row.get("leftToPhaseGate")),
          code == M.E_OK and sorted(runs()) == ["browser", "sweep"]
          and "leftToPhaseGate" not in row
          and "left to the phase gate" not in text)

    # ABSENT AND EMPTY ARE THE OLD BEHAVIOUR, BYTE FOR BYTE. The two fixtures
    # differ only in the config; every printed line and every row field but the
    # ids, stamps and durations must agree, and nothing may be left out. The
    # fixture names `browser.py` in neither, so an always-firing split shows.
    said = {}
    for setting in (None, []):
        root, mp, evdir, runs = _pgo_fixture(setting, both, both)
        code, text, row = _pgo_run(root, mp, evdir, "--task", "P1.1")
        said[repr(setting)] = (code, sorted(runs()), _pgo_masked(root, text),
                               sorted(row))
    check("pgo7 with the setting ABSENT or EMPTY a task's run is the run it was "
          "before: both entries run, no row key lists anything as left out, "
          "and the two print the same lines once ids and times are masked: %r; "
          "printed lines, absent / empty: %s"
          % (dict((k, v[:2] + (v[3],)) for k, v in said.items()),
             _first_line_difference(said["None"][2], said["[]"][2])
             or "the same"),
          said["None"][:2] == (M.E_OK, ["browser", "sweep"])
          and said["None"] == said["[]"]
          and "leftToPhaseGate" not in said["None"][3]
          and "phase gate" not in said["None"][2].replace(
              "the phase's gate", ""))

    # THE OTHER ARM: a step the affected selection's widening proposes is a
    # command too, so one the setting names is left to the phase gate as well,
    # and its record says which arm proposed it.
    plan = getattr(M, "phase_gate_only_plan", None)
    widened = ("%s%s: browser" % (_ev_io.DERIVED_STEP_PREFIX,
                                  _ev_io.DERIVED_PHASE_GATE_ARM),
               _PGO_BUILD["browser"])
    got = (plan([("sweep", _PGO_BUILD["sweep"]), widened],
                [("sweep", _PGO_BUILD["sweep"]),
                 ("browser", _PGO_BUILD["browser"])], ("browser.py",))
           if plan is not None else None)
    check("pgo8 a widened phase-gate step the setting names is left out too, "
          "and its record names the arm that proposed it: %r" % (got,),
          got is not None
          and got["run"] == [("sweep", _PGO_BUILD["sweep"])]
          and got["left"] == [{"name": widened[0],
                               "arm": _ev_io.DERIVED_PHASE_GATE_ARM,
                               "basis": "executor.phaseGateOnly",
                               "matched": "browser.py"}]
          and got["unheld"] == [])


_KILLERS = ("kill", "killpg", "terminate", "send_signal", "tear_down",
            "_tear_down", "_kill")
# The two functions that ARE the wait: they hold the one permitted signal-0 read.
_LIVENESS_HOMES = (("_harness.py", "_pid_present"), ("_harness.py", "_group_present"))


def _is_signal_zero_read(node):
    """`os.kill(x, 0)` / `os.killpg(x, 0)`: the liveness probe, not a kill."""
    return (isinstance(node.func, ast.Attribute)
            and node.func.attr in ("kill", "killpg") and len(node.args) == 2
            and isinstance(node.args[1], ast.Constant)
            and type(node.args[1].value) is int and node.args[1].value == 0)


def _own_calls(scope):
    """The calls of `scope` itself, not of a function defined inside it."""
    calls, todo = [], list(ast.iter_child_nodes(scope))
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if isinstance(node, ast.Call):
            calls.append(node)
        todo.extend(ast.iter_child_nodes(node))
    return calls


def _single_look_reads(source, filename):
    """Lines of `filename` reading a process's liveness with signal 0 AFTER a kill.

    Told apart by the enclosing function: a signal-0 read counts when the same
    function (or the module body) calls a kill-shaped name on an earlier line. A
    read in a function that never kills (a probe of a fixture that is meant to be
    alive) is allowed, and so are the two functions of the wait itself.
    """
    tree = ast.parse(source)
    scopes = [tree] + [n for n in ast.walk(tree)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    found = set()
    for scope in scopes:
        if (os.path.basename(filename), getattr(scope, "name", None)) \
                in _LIVENESS_HOMES:
            continue
        calls = _own_calls(scope)
        kills = [c.lineno for c in calls if not _is_signal_zero_read(c)
                 and isinstance(c.func, ast.Attribute) and c.func.attr in _KILLERS]
        for c in calls:
            if _is_signal_zero_read(c) and any(k < c.lineno for k in kills):
                found.add(c.lineno)
    return sorted(found)


def _liveness_waits(check):
    """`lv1`/`lv2`: a killed process, and a torn-down group, judged gone by the
    one deadline helper on the product's liveness rule.

    Both need the process table's state letter - a zombie is gone only once it
    is SEEN to be one - so where nothing here may read that letter they skip
    with the refusal `_harness` read on its own as their evidence: the single
    pid's letter comes from /proc where it exists and from `ps` elsewhere, the
    group's from `ps` everywhere. Where the table is readable both still assert.
    """
    import _locks
    if not hasattr(os, "killpg"):
        _harness.skip(check, "lv1 a killed process is judged gone by one "
                      "deadline helper", "no `os.killpg` here, so no group to "
                      "wait on", True)
        return
    napper = "import time; time.sleep(0.6)"
    solo_refused = _harness.state_refusal()
    group_refused = _harness.ps_refusal()
    kids = []
    try:
        if solo_refused is not None:
            _harness.skip(check, "lv1 a killed process is judged gone by one "
                          "deadline helper", "the process table is unreadable "
                          "here: %s" % (solo_refused,), True)
        else:
            # exits 0.6 s from now and is NOT reaped here: a zombie by the time
            # it is judged. A single look at once sees it running.
            solo = subprocess.Popen([sys.executable, "-c", napper],
                                    start_new_session=True)
            kids.append(solo)
            first_look = _harness._pid_present(solo.pid)
            solo_gone = _harness.gone_within(solo.pid, 15)
            product_says_alive = _locks.pid_alive(solo.pid)
            self_gone = _harness.gone_within(os.getpid(), 0.2)
            check("lv1 a killed process is judged gone by one deadline helper "
                  "on the product's liveness rule - a zombie counts as gone - "
                  "and this live process is not (first_look=%r solo_gone=%r "
                  "product_pid_alive=%r self_gone=%r)"
                  % (first_look, solo_gone, product_says_alive, self_gone),
                  first_look is True and solo_gone is True
                  and product_says_alive is False and self_gone is False)
        if group_refused is not None:
            _harness.skip(check, "lv2 a torn-down group is judged gone by one "
                          "deadline helper", "ps, the group's only reader, is "
                          "refused here: %s" % (group_refused,), True)
        else:
            grp = subprocess.Popen([sys.executable, "-c", napper],
                                   start_new_session=True)
            kids.append(grp)
            grp_gone = _harness.gone_within(grp.pid, 15, group=True)
            check("lv2 a torn-down group's last member is judged gone by one "
                  "deadline helper once it is a zombie (group_gone=%r)"
                  % (grp_gone,), grp_gone is True)
    finally:
        for kid in kids:
            kid.wait()


def _liveness_cases(check):
    """A killed process is judged gone by the one deadline helper, never by a look."""
    _liveness_waits(check)
    # The waits, run with `ps` refused as a sandbox refuses it: each one whose
    # reader is `ps` skips naming the refusal and none goes red. Where /proc
    # answers for a single pid, lv1 still runs and must pass.
    if hasattr(os, "killpg"):
        proc_reads = os.path.isfile(os.path.join(os.sep, "proc",
                                                 str(os.getpid()), "stat"))
        got = _harness.with_stub_ps(lambda: _harness.recorded(_liveness_waits),
                                    "exit 71")
        skipped = sorted(c[0].split()[0] for c in got if "SKIPPED HERE" in c[0])
        check("lv4 with ps refused (exit 71) the liveness waits skip by the "
              "refusal, each naming ps's exit, and none goes red: %r" % (got,),
              all(c[1] for c in got) and len(got) == 2
              and skipped == (["lv2"] if proc_reads else ["lv1", "lv2"])
              and all("exited 71" in c[0] for c in got if "SKIPPED HERE" in c[0]))
    else:
        _harness.skip(check, "lv4 the liveness waits skip by a refused ps",
                      "no `os.killpg` here, so no group to wait on", True)
    scanned = {}
    for name in sorted(os.listdir(_harness.TESTS_DIR)):
        if name.endswith(".py"):
            with open(os.path.join(_harness.TESTS_DIR, name),
                      encoding="utf-8") as fh:
                scanned[name] = _single_look_reads(fh.read(), name)
    offenders = dict((n, l) for n, l in scanned.items() if l)
    bad = ("import os\ndef f(p):\n    os.kill(p, 9)\n    os.kill(p, 0)\n")
    fine = ("import os\ndef f(p):\n    os.kill(p, 0)\n")
    home = ("import os\ndef _pid_present(p):\n    os.kill(p, 9)\n"
            "    os.kill(p, 0)\n")
    check("lv3 no suite reads a killed process's liveness once after a fixed "
          "sleep (offenders=%r)" % (offenders,),
          not offenders
          and _single_look_reads(bad, "x.py") == [4]
          and _single_look_reads(fine, "x.py") == []
          and _single_look_reads(home, "_harness.py") == []
          and len(scanned) > 10)


def _interrupt_cases(check):
    """The cases that need a real signal delivered to a real child.

    A FUNCTION SO THE BLOCK CAN BE NAMED. It is run through `_harness.stage`,
    which turns an escape while the fixture is being BUILT into one failing case
    carrying this block's label instead of an escape that ends the suite. That is
    not hypothetical here: on the windows leg the gate step was posix shell, the
    run never reached the point of writing an evidence directory, and reading it
    raised - taking every case after this block out of the run and naming none of
    them.
    """
    # --- a REAL signal, through a real process tree -------------------------
    # THE CASE THAT CANNOT BE WRITTEN WITH A FIXTURE. Every case above drives the
    # `runner` seam, which proves the decision and nothing about delivery: whether
    # a signal sent to this program actually reaches `run_gate` as an interrupt,
    # whether the detached group dies with it, and whether the row lands. So this
    # one spawns the script, waits until a step is genuinely running, and signals
    # it.
    sigroot = _harness.fixture_root("run-test-gate-signal-")
    os.makedirs(os.path.join(sigroot, "docs", "audit", "phases"))
    os.makedirs(os.path.join(sigroot, ".claude"))
    with open(os.path.join(sigroot, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    # The marker carries the GRANDCHILD's pid, so the case can wait for the step
    # to be genuinely under way instead of sleeping and hoping, and can then ask
    # whether the interrupt took the whole group with it.
    marker = os.path.join(sigroot, "grandchild.pid")
    slow = "sleep 45 & echo $! > '%s'; wait" % (marker,)
    smpath = os.path.join(sigroot, "docs", "audit", "audit-plan.json")
    with open(smpath, "w") as fh:
        json.dump({"meta": {"version": 3,
                            "buildCommands": {"quick": "true", "slow": slow}},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"}]}, fh)
    with open(os.path.join(sigroot, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump({"id": "P1", "title": "one", "status": "in_progress",
                   "testGate": ["quick", "slow"],
                   "tasks": [{"id": "P1.1", "title": "t",
                              "status": "in_progress", "files": []}]}, fh)
    _harness.git(None, "init", "-q", sigroot, prefix=_PLAIN_GIT)
    _harness.git(sigroot, "add", "--", "docs", ".claude", prefix=_PLAIN_GIT)
    _harness.git(sigroot, "-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-q", "-m", "base", prefix=_PLAIN_GIT)
    head_before = _harness.git(sigroot, "rev-parse", "HEAD",
                               prefix=_PLAIN_GIT).strip()

    child = subprocess.Popen(
        [sys.executable, _loader.script_path("run-test-gate.py"),
         smpath, "P1", "--project-dir", sigroot, "--record"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        start_new_session=True)
    grandchild, waited = None, 0.0
    while waited < 40.0:
        try:
            with open(marker) as fh:
                grandchild = int(fh.read().strip())
            break
        except Exception:
            # Bounded, and the failure is REPORTED rather than skipped: a marker
            # that never arrives leaves `grandchild` None and every case below
            # goes red naming it.
            time.sleep(0.05)
            waited += 0.05
    if grandchild is not None:
        os.kill(child.pid, signal.SIGINT)
    else:
        child.kill()
    child_out = (child.communicate(timeout=90)[0] or b"").decode("utf-8",
                                                                 "replace")
    alive = None
    if grandchild is not None:
        alive = not _harness.gone_within(grandchild, 10)
        if alive:
            _harness.attempt(os.kill, grandchild, 9)
    sig_rows = _recorded_rows(os.path.join(sigroot, "docs", "audit", "evidence"))
    sig_row = sig_rows[-1] if sig_rows else {}

    check("is1 A REAL SIGINT, SENT TO A REAL RUN MID-STEP, LANDS A ROW: the "
          "signal reaches `run_gate` as an interrupt, the run is recorded as "
          "`cancelled`, and before this an interrupted run left no record at all "
          "- which made the /audit:resume sweep a sweep with nothing to sweep: "
          "rows=%r %r" % (len(sig_rows), sig_row.get("status")),
          len(sig_rows) == 1 and sig_row.get("status") == M.CANCELLED
          and sig_row.get("cancelledBy") == "SIGINT")

    check("is2 ...and the row carries the step that FINISHED and not the one the "
          "signal cut off. The list is short because the run was short, which is "
          "the difference between a record and a reconstruction: %r"
          % ([st.get("name") for st in (sig_row.get("steps") or [])],),
          [st.get("name") for st in (sig_row.get("steps") or [])] == ["quick"])

    check("is3 ...with `treeMutated` null and the basis naming the race. A "
          "torn-down group may still have been writing, so `[]` - the one value "
          "that means KNOWN CLEAN - would be a claim nobody measured: %r"
          % ((sig_row.get("treeMutated"),
              (sig_row.get("observations") or {}).get("treeBasis")),),
          sig_row.get("treeMutated") is None
          and "interrupted" in str((sig_row.get("observations")
                                    or {}).get("treeBasis")))

    check("is4 ...and the detached group went with it: the grandchild the step "
          "backgrounded is DEAD. A survivor keeps writing into the tree this "
          "record describes, which is the state in which every answer here is a "
          "guess: pid=%r alive_after=%r" % (grandchild, alive),
          grandchild is not None and alive is False)

    check("is5 ...the process exits the code a stopped gate earns and SAYS it "
          "was cancelled, rather than dying with a traceback and no verdict: "
          "exit=%r %r" % (child.returncode, child_out[-70:]),
          child.returncode == M.E_FAIL and "GATE CANCELLED" in child_out
          and "GATE GREEN" not in child_out)

    head_after = _harness.git(sigroot, "rev-parse", "HEAD",
                              prefix=_PLAIN_GIT).strip()
    porcelain = _harness.git(sigroot, "status", "--porcelain", prefix=_PLAIN_GIT)
    check("is6 AND NOTHING WAS COMMITTED. The interrupt path writes and returns; "
          "HEAD has not moved and the record is sitting in the working tree's "
          "shard - and no evidence row beside it - which is exactly the state "
          "the state commit sweeps at the next /audit:resume. A commit made "
          "while stopping is the half-made one nobody reviews: %r"
          % ((head_after == head_before, porcelain),),
          head_after == head_before and head_before
          and "docs/audit/phases/P1.json" in porcelain
          and "docs/audit/evidence" not in porcelain)

    shard_sig = json.loads(open(os.path.join(sigroot, "docs", "audit",
                                             "phases", "P1.json")).read())
    check("is7 ...while the PLAN did catch up locally: the pointer names the "
          "cancelled run, so `/audit:status` refuses sign-off on it rather than "
          "reading an absent pointer as nothing having happened: %r"
          % (shard_sig.get("testEvidence"),),
          (shard_sig.get("testEvidence") or {}).get("status") == M.CANCELLED
          and (shard_sig.get("testEvidence") or {}).get("runId")
          == sig_row.get("runId"))

    # --- (dc) the coverage answer that needs nothing from the run -------------
    # THE COST WAS ENTIRELY ORDERING. A task declaring no files can be related to
    # no run at all, and that is knowable from the plan - yet the sentence saying
    # so was produced inside `coverage`, which runs after every gate command has
    # finished. So an operator paid for a whole suite to be told this run could
    # tell them nothing.
    _settled = M.declared_coverage_answer([])
    check("dc1 an empty declaration settles the coverage question before "
          "anything runs, and the answer is a PAIR shaped exactly as `coverage` "
          "returns one: %r" % (_settled,),
          _settled is not None and _settled[0] is None
          and "declares no files" in _settled[1])
    for empty in (None, [], ["", "   "], [None, 7]):
        check("dc2 ...and %r is the same empty declaration - a list of blanks "
              "and a list of non-strings name no files either, and the filter "
              "is read ONCE so the answer before the run and the answer after "
              "it are drawn from the same set" % (empty,),
              M.declared_coverage_answer(empty) is not None,
              repr(M.declared_coverage_answer(empty)))
    check("dc3 SECOND-DIRECTION CASE: a task that DOES declare files is not "
          "settled early - None means the run is required, not that coverage is "
          "fine. Every other way the question ends needs the run's own output, "
          "and answering early would be inventing one",
          M.declared_coverage_answer(["src/a.ts"]) is None)
    check("dc4 ...and `coverage` gives the IDENTICAL sentence, because it asks "
          "this first: a second wording for the early answer would be one claim "
          "in two voices, and the day one moved the reader would have two "
          "different reasons for one fact: %r"
          % (M.coverage([], set(["src/a.ts"])),),
          M.coverage([], set(["src/a.ts"])) == _settled)
    check("dc5 ...and the run-required path is untouched: with files declared "
          "and a runner that printed nothing, the answer is still the "
          "not-knowable one the run produces",
          M.coverage(["src/a.ts"], None)[0] is None
          and "not knowable from its output" in M.coverage(["src/a.ts"], None)[1])

    # --- (rc) what the gate set never measures --------------------------------
    # THE BOUNDARY IS REASONABLE AND WAS UNSTATED, which is the whole of this: a
    # reader meeting a green gate with no such sentence beside it reads broader
    # coverage than was taken.
    _claim = M.runtime_claim({"meta": {}})
    check("rt1 a plan with no runtime boot is told, in the gate's own output, "
          "that nothing here opens a browser or starts a server - so a green "
          "verdict is evidence about the commands and about nothing that only "
          "happens at runtime: %r" % (_claim,),
          "opens no browser" in _claim and "starts no server" in _claim
          and "runtimeBoot" in _claim)
    _claim_boot = M.runtime_claim({"meta": {"runtimeBoot": {"appRootPath": "app"}}})
    check("rt2 ...and a plan that DOES declare one is told which step runs it, "
          "rather than being told the same sentence: the two plans are in "
          "different states and a line that could not tell them apart would be "
          "a line nobody reads: %r" % (_claim_boot,),
          "phase sign-off" in _claim_boot and "opens no browser" not in _claim_boot)
    check("rt3 an EMPTY `runtimeBoot` block is the no-boot answer, not the "
          "declared one - a key present and empty is a plan that declared "
          "nothing, and reading it as a declaration would credit the plan with "
          "a check nobody wrote",
          M.runtime_claim({"meta": {"runtimeBoot": {}}}) == _claim
          and M.runtime_claim({"meta": {"runtimeBoot": None}}) == _claim
          and M.runtime_claim({}) == _claim and M.runtime_claim(None) == _claim)
    check("rt4 the claim is DERIVED FROM THE PLAN and never from the command "
          "strings: a gate entry spelled `playwright` does not change it. "
          "Guessing from a command's spelling is the class this plugin keeps "
          "being repaired for, and it would be wrong in both directions on the "
          "first project that wrapped its own runner",
          M.runtime_claim({"meta": {"buildCommands":
                                    {"test": "npx playwright test"}}}) == _claim)


def _group_cases(check):
    """`--also`: one gate run over a GROUP of phases built on one branch owns the
    union of their files, so a rewrite of a file only a non-carrier member declares
    is the gate grading bytes it produced. A real repository and a real command,
    because the ownership answer is read off `git status`."""
    root = _harness.fixture_root("run-test-gate-group-")
    try:
        os.makedirs(os.path.join(root, "src"))
        os.makedirs(os.path.join(root, ".claude"))
        os.makedirs(os.path.join(root, "docs", "audit"))
        with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        for name in ("p1.txt", "p2.txt"):
            with open(os.path.join(root, "src", name), "w") as fh:
                fh.write("0\n")
        mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
        with open(mpath, "w") as fh:
            json.dump({"meta": {"version": 3,
                                "buildCommands": {"rw": "printf 1 > src/p2.txt"}},
                       "phases": [
                           {"id": "P1", "title": "one", "status": "in_progress",
                            "testGate": ["rw"],
                            "tasks": [{"id": "P1.1", "title": "a",
                                       "status": "done", "files": ["src/p1.txt"]}]},
                           {"id": "P2", "title": "two", "status": "in_progress",
                            "testGate": ["rw"],
                            "tasks": [{"id": "P2.1", "title": "b",
                                       "status": "done",
                                       "files": ["src/p2.txt"]}]}]}, fh)

        def reset():
            for arg in (["add", "-A"],
                        ["-c", "user.email=f@e", "-c", "user.name=F",
                         "-c", "commit.gpgsign=false", "commit", "-qm", "fixture",
                         "--allow-empty"]):
                _harness.git(root, *arg, prefix=_PLAIN_GIT)
        _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
        reset()

        def run_json(argv):
            lines = []
            code = M.main(argv, out=lines.append)
            try:
                return code, json.loads("\n".join(lines))
            except ValueError:
                return code, {"raw": "\n".join(lines)}
        code, alone = run_json([mpath, "P1", "--project-dir", root, "--json",
                                "--no-reuse"])
        _harness.git(root, "checkout", "-q", "--", "src", prefix=_PLAIN_GIT)
        code_g, grp = run_json([mpath, "P1", "--also", "P2", "--project-dir", root,
                                "--json", "--no-reuse"])
        check("gg1 a gate run for P1 with --also P2 owns P2's files too, so the "
              "command rewriting src/p2.txt is `gate-mutated`, not a pass: exit %r "
              "status %r" % (code_g, grp.get("status") or grp.get("raw", "")[:200]),
              code_g == M.E_FAIL and grp.get("status") == "gate-mutated")
        check("gg2 SECOND DIRECTION: without --also the same run owns only P1's "
              "files and passes - the union is what widened the refusal: exit %r "
              "status %r" % (code, alone.get("status")),
              code == M.E_OK and alone.get("status") == "passed")
        code_t, _t = run_json([mpath, "P1", "--also", "P2", "--task", "P1.1",
                               "--project-dir", root, "--json"])
        check("gg3 --also is a PHASE-scope group and is refused beside --task, which "
              "narrows to one task: exit %r" % (code_t,), code_t == M.E_ASK)
        code_u, _u = run_json([mpath, "P1", "--also", "P9", "--project-dir", root,
                               "--json"])
        check("gg4 an --also member the plan does not carry is refused, not "
              "skipped: exit %r" % (code_u,), code_u == M.E_ASK)
        _harness.git(root, "checkout", "-q", "--", "src", prefix=_PLAIN_GIT)
        with open(mpath) as fh:
            _gg = json.load(fh)
        _gg["meta"]["buildCommands"]["rw"] = "true"
        with open(mpath, "w") as fh:
            json.dump(_gg, fh)
        reset()
        _ev_dir = os.path.join(root, "docs", "audit", "evidence")
        # Each run is read off its record before the next run of the same
        # phase replaces it: the record is the only copy a run has.
        _gg_rows = []
        for _extra in (["--also", "P2"], []):
            _said = []
            M.main([mpath, "P1"] + _extra + ["--project-dir", root, "--record",
                                             "--no-reuse"], out=_said.append)
            _gg_rows.append(_printed_run(_ev_dir, "\n".join(_said)))
        _gg_with = [r.get("groupWith") for r in _gg_rows]
        check("gg5 a group run's ledger row names the members it owned, and a run "
              "for the carrier alone names none - the row is where a member's "
              "copied pointer is checked against: %r" % (_gg_with,),
              len(_gg_rows) == 2 and _gg_rows[0].get("groupWith") == ["P2"]
              and "groupWith" not in _gg_rows[1])
        _gg_basis = str((_gg_rows[0].get("observations") or {}).get("coverageBasis"))
        check("gg6 the group run's coverage basis names the files it owned for the "
              "OTHER members by member, so a reader of the carrier's row does not take "
              "them for the carrier's declaration: %r" % (_gg_basis,),
              "src/p2.txt declared by P2 (group member)" in _gg_basis
              and "group member" not in str((_gg_rows[1].get("observations") or {})
                                            .get("coverageBasis")))
        # A group whose other member declares only the carrier's own files has the
        # same owned set as the carrier alone, and still never repeats its solo run.
        with open(mpath) as fh:
            _gg = json.load(fh)
        _gg["phases"][1]["tasks"][0]["files"] = ["src/p1.txt"]
        with open(mpath, "w") as fh:
            json.dump(_gg, fh)
        reset()
        _gg7 = []
        for _extra in ([], ["--also", "P2"]):
            _said = []
            M.main([mpath, "P1"] + _extra + ["--project-dir", root, "--record"]
                   + ([] if _extra else ["--no-reuse"]), out=_said.append)
            _gg7.append(_printed_run(_ev_dir, "\n".join(_said)))
        check("gg7 a group run over the same files as a solo run is MEASURED, not a "
              "repeat of it - the members a run owns are part of what it would have "
              "to match: %r" % ([(r.get("groupWith"), r.get(_ev_io.VERDICT_SOURCE))
                                 for r in _gg7],),
              _gg7[0].get("runId") and _gg7[-1].get("runId")
              and _gg7[0]["runId"] != _gg7[-1]["runId"]
              and "groupWith" not in _gg7[0]
              and _gg7[-1].get("groupWith") == ["P2"]
              and _gg7[-1].get(_ev_io.VERDICT_SOURCE) != _ev_io.REUSED)
    finally:
        _harness.remove_tree(root)


def _crowd_cases(check):
    """The machine line reads the ledger's windows: runs recorded one after another
    are not a crowd, a run that genuinely overlapped is, and one whole-second
    stamps cannot place is said to be unknowable rather than shared."""
    root = _harness.fixture_root("run-test-gate-crowd-")
    try:
        os.makedirs(os.path.join(root, ".claude"))
        with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        evidence = _ev_io.evidence_dir(root)
        os.makedirs(evidence)
        prev = {"runId": "A", _ev_io.STARTED_KEY: "2026-09-26T15:48:37Z",
                "ts": "2026-09-26T15:49:37Z", "scope": "task", "status": "passed"}

        def line_for(row, others, one_writer=True):
            """The machine line for `row`, with `others` written before it by the
            same writer (one chain) or by another writer (another file)."""
            for name in os.listdir(evidence):
                os.remove(os.path.join(evidence, name))
            files = ([("2026-09.t.jsonl", others + [row])] if one_writer
                     else [("2026-09.other.jsonl", others),
                           ("2026-09.t.jsonl", [row])])
            for name, part in files:
                with open(os.path.join(evidence, name), "w") as fh:
                    for r in _ev_io.chain_file(part, name):
                        fh.write(json.dumps(r) + "\n")
            lines = []
            M._say_who_else_was_running(root, {"status": "passed"}, row,
                                        _ev_io.plan_file_of(root),
                                        out=lines.append)
            return [ln for ln in lines if "machine:" in ln]
        mine = {"runId": "B", _ev_io.STARTED_KEY: "2026-09-26T15:49:37Z",
                "ts": "2026-09-26T15:50:39Z", "scope": "task", "status": "passed"}
        got = line_for(mine, [prev])
        check("gc1 a run that started in the second the previous run's row was "
              "written had the machine to itself - not a crowd: %r" % (got,),
              len(got) == 1 and "had the machine to itself" in got[0])
        got = line_for(dict(mine, **{_ev_io.STARTED_KEY: "2026-09-26T15:49:30Z"}),
                       [prev])
        check("gc2 SECOND DIRECTION: a run that began seven seconds before the "
              "previous one ended shared the window, and the line names it: %r"
              % (got,),
              len(got) == 1 and "1 other gate run(s) shared this window (A)" in got[0])
        blip = {"runId": "Z", _ev_io.STARTED_KEY: "2026-09-26T15:49:37Z",
                "ts": "2026-09-26T15:49:37Z", "scope": "task", "status": "passed"}
        got = line_for(prev, [blip], one_writer=False)
        check("gc3 a sub-second run stamped in the second this one ended is said to "
              "be unknowable from whole-second stamps, never asserted as sharing "
              "the window: %r" % (got,),
              len(got) == 1 and "whole-second" in got[0] and "Z" in got[0]
              and "shared this window" not in got[0])
        got = line_for(mine, [prev], one_writer=False)
        check("gc4 the same back-to-back pair from TWO writers is said to be "
              "unknowable, never that this run had the machine to itself: %r" % (got,),
              len(got) == 1 and "whole-second" in got[0] and "A" in got[0]
              and "to itself" not in got[0])
        # The gc1 pair again, but the journal records that a ledger merge
        # re-chained the file from the row after R0 through this run.
        first = {"runId": "R0", _ev_io.STARTED_KEY: "2026-09-26T15:40:00Z",
                 "ts": "2026-09-26T15:40:01Z", "scope": "task", "status": "passed"}
        name = "2026-09.t.jsonl"
        for stale in os.listdir(evidence):
            os.remove(os.path.join(evidence, stale))
        chained = _ev_io.chain_file([first, prev, mine], name)
        with open(os.path.join(evidence, name), "w") as fh:
            for r in chained:
                fh.write(json.dumps(r) + "\n")
        _ev_io.record_merge(root, os.path.join(evidence, name),
                            {"relinkedAfter": chained[0]["hash"],
                             "relinkedThrough": chained[-1]["hash"]})
        lines = []
        M._say_who_else_was_running(root, {"status": "passed"}, mine,
                                    _ev_io.plan_file_of(root),
                                    out=lines.append)
        got = [ln for ln in lines if "machine:" in ln]
        check("gc5 the gc1 pair inside a stretch a ledger merge re-chained is "
              "said to be unknowable - the re-chain joined two branches in "
              "timestamp order, which is no writer's order: %r" % (got,),
              len(got) == 1 and "whether A ran alongside" in got[0]
              and "to itself" not in got[0])
        real = M._ev.merge_seams
        M._ev.merge_seams = lambda project, config=None: (None, "SEAMS-UNREAD")
        try:
            got = line_for(mine, [prev])
        finally:
            M._ev.merge_seams = real
        check("gc6 ...and when nothing could say whether the ledger was ever "
              "merged, the gc1 pair is unknowable too and the line says why: %r"
              % (got,),
              len(got) == 1 and "SEAMS-UNREAD" in got[0]
              and "to itself" not in got[0])
    finally:
        _harness.remove_tree(root)


def _full_repo(name, fullgate=("ok",), buildcommands=None, mergedhead=None,
              extra_phases=(), preamble=None):
    """A committed git repository whose plan declares `meta.fullGate`.

    Returns `(root, mpath, head)`, `head` being the full sha of the fixture
    commit just made. `fullgate=None` builds a manifest that names no
    third place at all, for the refusal case. `mergedhead`, when given, is
    written onto phase `P1` so a WHOLE claim can be asked of the SAME commit
    this fixture just made - a commit is its own ancestor. `preamble`, when
    given, is written as `meta.nodePreamble` verbatim.
    """
    root = _harness.fixture_root("run-test-gate-full-")
    os.makedirs(os.path.join(root, "docs", "audit"))
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    meta = {"version": 3,
           "buildCommands": buildcommands or {"ok": "true", "bad": "false"}}
    if fullgate is not None:
        meta["fullGate"] = list(fullgate)
    if preamble is not None:
        meta["nodePreamble"] = preamble
    phases = [{"id": "P1", "title": "one", "status": "in_progress", "tasks": []}]
    if mergedhead is not None:
        phases[0]["mergedHead"] = mergedhead
    phases.extend(extra_phases)
    with open(mpath, "w") as fh:
        json.dump({"meta": meta, "phases": phases}, fh)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "docs", ".claude"],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    head = _harness.git(root, "rev-parse", "HEAD", prefix=_PLAIN_GIT).strip()
    return root, mpath, head


def _layout_project_cases(check):
    """A standalone run over a manifest OUTSIDE the default layout records
    into the project `_panel_write.project_of_manifest` names - the first
    ancestor holding `.claude/` - never three directories up from the file.
    The fixture is nested so a count of directories still lands inside it."""
    base = _harness.fixture_root("run-test-gate-layout-")
    try:
        root = os.path.join(base, "outer", "inner", "proj")
        os.makedirs(os.path.join(root, "plans"))
        os.makedirs(os.path.join(root, ".claude"))
        mpath = os.path.join(root, "plans", "plan.json")
        with open(mpath, "w") as fh:
            json.dump({"meta": {"version": 3, "fullGate": ["ok"],
                                "buildCommands": {"ok": "true"}},
                       "phases": []}, fh)
        env_was = os.environ.pop("CLAUDE_PROJECT_DIR", None)
        try:
            lines = []
            code = M.main([mpath, "--full", "--record"], out=lines.append)
        finally:
            if env_was is not None:
                os.environ["CLAUDE_PROJECT_DIR"] = env_was
        here = [r.get("scope") for r in _ev_io.read_rows(
            root, manifest_path=mpath)["rows"]]
        # Three dirnames up from the manifest is <base>/outer/inner.
        stray = [top for top, _dirs, _files in os.walk(base)
                 if os.path.basename(top) in ("evidence", "journal")
                 and not top.startswith(root + os.sep)]
        check("lp1 RED-FIRST: `run-test-gate.py <root>/plans/plan.json --full "
              "--record`, <root> holding .claude/, records the run in the plan "
              "it was handed, read back through <root> - the helper's answer "
              "- and nothing lands three directories up: %r"
              % ((code, here, stray, [ln for ln in lines if "evidence" in ln]),),
              here == ["full"] and stray == [])
    finally:
        _harness.remove_tree(base)


def _full_review_only_cases(check):
    """A review-only entry in `meta.fullGate` is said and never run - a shell
    handed its prose would exit non-zero and record a red full run."""
    review = {"ok": "true",
              "claimsMatchCode": "review-only: the sign-off reviewer refuses "
                                 "diff prose that claims more than the code"}
    root, mpath, _head = _full_repo("review-only",
                                    fullgate=("claimsMatchCode",),
                                    buildcommands=review)
    try:
        lines = []
        code = M.main([mpath, "--full", "--project-dir", root, "--record"],
                      out=lines.append)
        rows = _ev_io.read_rows(root, manifest_path=_ev_io.plan_file_of(root))["rows"]
        said = [ln for ln in lines if "not a command" in ln]
        check("fo1 RED-FIRST: a meta.fullGate holding only a `review-only:` "
              "entry runs no step, prints the not-a-command line naming it, "
              "says no runnable full gate is declared, exits 0 - nothing to "
              "run is not a red - and records no full run at all: %r"
              % ((code, said, len(rows), lines),),
              code == M.E_OK and len(said) == 1
              and "claimsMatchCode" in said[0] and rows == []
              and any("no runnable" in ln for ln in lines))
    finally:
        _harness.remove_tree(root)

    root_m, mpath_m, _head_m = _full_repo("review-only-mixed",
                                          fullgate=("ok", "claimsMatchCode"),
                                          buildcommands=review)
    try:
        lines = []
        code = M.main([mpath_m, "--full", "--project-dir", root_m, "--record"],
                      out=lines.append)
        full_rows = [r for r in _ev_io.read_rows(
            root_m, manifest_path=_ev_io.plan_file_of(root_m))["rows"]
                     if r.get("scope") == "full"]
        said = [ln for ln in lines if "not a command" in ln]
        steps = full_rows[0]["steps"] if len(full_rows) == 1 else []
        check("fo2 RED-FIRST: a fullGate mixing one real command with one "
              "`review-only:` entry runs only the real one - one step, "
              "`true`, a green run, and the review-only entry said once: %r"
              % ((code, [s.get("command") for s in steps], said),),
              code == M.E_OK and [s.get("command") for s in steps] == ["true"]
              and "FULL GATE GREEN" in "\n".join(lines)
              and len(said) == 1 and "claimsMatchCode" in said[0])
    finally:
        _harness.remove_tree(root_m)

    # --- the row such a run records is whole-bearing for every reader --------
    # Its own fixture: fo2's `true` counts nothing, and a row that counted
    # nothing is disqualified for that before the entry count is ever read.
    counted = dict(review, ok="echo 1 passed")
    root_c, mpath_c, _head_c = _full_repo("review-only-counted",
                                          fullgate=("ok", "claimsMatchCode"),
                                          buildcommands=counted)
    try:
        code = M.main([mpath_c, "--full", "--project-dir", root_c, "--record"],
                      out=(lambda _l: None))
        full_rows = [r for r in _ev_io.read_rows(
            root_c, manifest_path=_ev_io.plan_file_of(root_c))["rows"]
                     if r.get("scope") == "full"]
        with open(mpath_c) as fh:
            plan_c = json.load(fh)
        full_gate = getattr(_ev_io, "full_gate", None)
        declared = ([c for _n, c in full_gate(plan_c)["commands"]]
                    if full_gate is not None else
                    [c for _n, c in _ev_io.resolved_commands(
                        plan_c, plan_c["meta"]["fullGate"])])
        why = (_ev_io._full_disqualification(full_rows[0], declared)
               if len(full_rows) == 1 else "no single full row")
        check("fo3 RED-FIRST: the green row a mixed fullGate records is "
              "whole-bearing against the runnable full gate every reader "
              "counts - one step against one runnable entry, never '1 OF 2 "
              "DECLARED ENTRIES': %r" % ((code, why),),
              code == M.E_OK and why is None)
    finally:
        _harness.remove_tree(root_c)

    # --- the review-only rule is read BEFORE the preamble, on the phase path -
    pre = dict(review, ok="true")
    root_p, mpath_p, _head_p = _full_repo("review-only-preamble",
                                          fullgate=("ok",), buildcommands=pre,
                                          preamble="cd .")
    try:
        with open(mpath_p) as fh:
            plan_p = json.load(fh)
        plan_p["phases"][0]["testGate"] = ["ok", "claimsMatchCode"]
        with open(mpath_p, "w") as fh:
            json.dump(plan_p, fh)
        lines = []
        code = M.main([mpath_p, "P1", "--project-dir", root_p, "--no-reuse"],
                      out=lines.append)
        said = [ln for ln in lines if "not a command" in ln]
        check("fo4 RED-FIRST: with a nodePreamble in front, a review-only "
              "phase-gate entry is still said and never run - the rule reads "
              "the raw buildCommands value, not the preamble-led command a "
              "shell would choke on: %r" % ((code, said),),
              code == M.E_OK and len(said) == 1
              and "claimsMatchCode" in said[0])
    finally:
        _harness.remove_tree(root_p)

    # --- the same rule on the FULL path, with a preamble in front ------------
    root_f, mpath_f, _head_f = _full_repo("review-only-full-preamble",
                                          fullgate=("ok", "claimsMatchCode"),
                                          buildcommands=pre, preamble="cd .")
    try:
        lines = []
        code = M.main([mpath_f, "--full", "--project-dir", root_f, "--record"],
                      out=lines.append)
        full_rows = [r for r in _ev_io.read_rows(
            root_f, manifest_path=_ev_io.plan_file_of(root_f))["rows"]
                     if r.get("scope") == "full"]
        said = [ln for ln in lines if "not a command" in ln]
        steps = full_rows[0]["steps"] if len(full_rows) == 1 else []
        check("fo5 RED-FIRST: with a nodePreamble in front, a review-only "
              "meta.fullGate entry is said once and never run - one step, the "
              "real command, a green run: %r"
              % ((code, [s.get("command") for s in steps], said),),
              code == M.E_OK and len(steps) == 1
              and "claimsMatchCode" not in steps[0].get("command", "")
              and "FULL GATE GREEN" in "\n".join(lines)
              and len(said) == 1 and "claimsMatchCode" in said[0])
    finally:
        _harness.remove_tree(root_f)


def _hand_run_project_cases(check):
    """A FRESH repository - `.git` and nothing else, no `.claude/` - gated by
    hand: no `--project-dir`, no `CLAUDE_PROJECT_DIR`, the manifest named
    RELATIVE to the directory the shell stands in. The first run is `--own`,
    which writes a raw log; the second and third record. Every run must site
    itself in the repository: the log under `<root>/.claude`, the rows in
    `<root>/docs/audit/evidence` - and neither a `.claude/` beside the manifest
    nor a doubled `docs/audit/docs/audit` may come into being, because the
    first is what made every later run answer `docs/audit` as the project."""
    root = _mini_repo("run-test-gate-handrun-")
    here = os.getcwd()
    env_was = os.environ.pop("CLAUDE_PROJECT_DIR", None)
    try:
        audit = os.path.join(root, "docs", "audit")
        os.makedirs(audit)
        ok = os.path.join(root, "ok_test.py")
        with open(ok, "w") as fh:
            fh.write("print('1 passed')\n")
        entry = "%s tests/test_ok.py" % (_step(sys.executable, ok),)
        with open(os.path.join(audit, "audit-plan.json"), "w") as fh:
            json.dump({"meta": {"version": 3, "buildCommands": {"ok": "true"}},
                       "phases": [{"id": "P1", "title": "p",
                                   "status": "in_progress", "testGate": ["ok"],
                                   "tasks": [{"id": "P1.1", "title": "t",
                                              "status": "in_progress",
                                              "tests": {
                                                  "gateBasis": "declared",
                                                  "gate": [entry],
                                                  "add": ["tests/test_ok.py: "
                                                          "covers ok"]}}]}]},
                      fh)
        rel = os.path.join("docs", "audit", "audit-plan.json")
        os.chdir(root)
        said = []
        codes = [M.main([rel, "P1", "--own", "--task", "P1.1", "--quiet"],
                        out=said.append),
                 M.main([rel, "P1", "--record"], out=said.append)]
        # The same plan named absolutely from somewhere else entirely: the
        # project still comes from the manifest, never from the shell's cwd.
        os.chdir(here)
        codes.append(M.main([os.path.join(root, rel), "P1", "--record"],
                            out=said.append))
        rows = _ev_io.read_rows(root, manifest_path=_ev_io.plan_file_of(root))["rows"]
        strays = [p for p in (os.path.join(audit, ".claude"),
                              os.path.join(audit, "docs"))
                  if os.path.exists(p)]
        logs = [ln.split("raw log:", 1)[1].strip() for ln in said
                if "raw log:" in ln]
        check("hr1 RED-FIRST: a fresh repo gated by hand - relative manifest, "
              "no --project-dir, no CLAUDE_PROJECT_DIR - records both runs in "
              "<root>/docs/audit/evidence and its raw log under <root>/.claude, "
              "and creates no <manifest dir>/.claude and no docs/audit/docs "
              "(mutation: site the log by the manifest's own directory -> "
              "red): %r" % ((codes, len(rows), strays, logs),),
              codes == [M.E_OK, M.E_OK, M.E_OK] and len(rows) == 2
              and strays == [] and len(logs) == 1
              and os.path.realpath(logs[0]).startswith(
                  os.path.realpath(os.path.join(root, ".claude")) + os.sep))
    finally:
        os.chdir(here)
        if env_was is not None:
            os.environ["CLAUDE_PROJECT_DIR"] = env_was
        _harness.remove_tree(root)


def _full_scope_cases(check):
    # --- the third arm's own refusals: no git, no manifest needed at all ----
    lines = []
    code = M.main(["nowhere.json", "P1", "--full"], out=lines.append)
    check("fg1 RED-FIRST: --full and a phase positional are refused together - "
          "the whole product is never one phase's claim: %r" % (lines,),
          code == M.E_ASK and any("--full" in ln for ln in lines))

    lines = []
    code = M.main(["nowhere.json", "--full", "--task", "P1.1"], out=lines.append)
    check("fg2 RED-FIRST: --full and --task are refused together for the same "
          "reason: %r" % (lines,),
          code == M.E_ASK and any("--task" in ln for ln in lines))

    lines = []
    code = M.main(["nowhere.json", "--project-dir", "/nowhere"], out=lines.append)
    check("fg3 a phase is required unless --full is given - dropping BOTH is "
          "refused rather than reading as one of them: %r" % (lines,),
          code == M.E_ASK)

    # --- no meta.fullGate: exit 2, the sentence this plan names no third place -
    root_none, mpath_none, _head_none = _full_repo("no-fullgate", fullgate=None)
    try:
        lines = []
        code = M.main([mpath_none, "--full", "--project-dir", root_none],
                      out=lines.append)
        check("fg4 RED-FIRST: --full over a plan with no meta.fullGate exits 2 "
              "with the sentence naming what is missing, rather than running "
              "anyway: %r" % (lines,),
              code == M.E_ASK
              and any("no meta.fullGate declared" in ln for ln in lines))
    finally:
        _harness.remove_tree(root_none)

    # --- the ordinary run: scope full, ids {}, no pointer, no boundary ------
    root, mpath, _head = _full_repo("ok")
    try:
        lines = []
        code = M.main([mpath, "--full", "--project-dir", root, "--record"],
                      out=lines.append)
        text = "\n".join(lines)
        rows = _ev_io.read_rows(root, manifest_path=_ev_io.plan_file_of(root))["rows"]
        full_rows = [r for r in rows if r.get("scope") == "full"]
        check("fg5 RED-FIRST: a declared fullGate records a scope-full run "
              "with the head it measured and a clean dirtyOutside, prints "
              "FULL GATE GREEN, and writes no pointer at all: %r"
              % (full_rows and full_rows[0],),
              code == M.E_OK and "FULL GATE GREEN at" in text
              and len(full_rows) == 1)
        row = full_rows[0]
        check("fg5b ...and the row itself carries no taskId/phaseId (ids={}), "
              "an empty dirtyOutside, and the ONE resolution both places use "
              "for its published commands: %r"
              % ({k: row.get(k) for k in ("taskId", "phaseId")},),
              "taskId" not in row and "phaseId" not in row
              and row["observations"]["dirtyOutside"] == []
              and row["steps"][0]["command"] == "true")
        manifest_after = json.loads(open(mpath).read())
        since = manifest_after["meta"].get("evidenceSince") or {}
        check("fg6 ...NO pointer (write_pointer is never called for scope "
              "full), and the plan's first recorded run dates the evidence "
              "boundary in the same write as its record - the record is the "
              "run's only copy, so no ledger row is left to date it: %r"
              % ((manifest_after["phases"][0].get("testEvidence"), since,
                  row.get("runId")),),
              "testEvidence" not in manifest_after["phases"][0]
              and since.get("runId") == row.get("runId")
              and since.get("at") == row.get("ts"))

        # --- ordering: the row is written before the summary is printed ----
        recorded_at = next(i for i, ln in enumerate(lines)
                           if ln.startswith("  evidence: recorded"))
        banner_at = next(i for i, ln in enumerate(lines)
                         if ln.startswith("FULL GATE"))
        check("fg7 the evidence line is printed BEFORE the FULL GATE banner - "
              "the row must survive an operator's own tool timeout landing "
              "between the run finishing and this process finishing its "
              "summary: recorded@%d banner@%d" % (recorded_at, banner_at),
              recorded_at < banner_at)
    finally:
        _harness.remove_tree(root)

    # --- a dirty tree certifies nothing, but the run still happens ---------
    root_d, mpath_d, _head_d = _full_repo("dirty")
    try:
        with open(os.path.join(root_d, "untracked.txt"), "w") as fh:
            fh.write("uncommitted\n")
        lines = []
        code = M.main([mpath_d, "--full", "--project-dir", root_d, "--record"],
                      out=lines.append)
        text = "\n".join(lines)
        rows = _ev_io.read_rows(root_d, manifest_path=_ev_io.plan_file_of(root_d))["rows"]
        row = [r for r in rows if r.get("scope") == "full"][0]
        check("fg8 RED-FIRST: a dirty tree outside the recorder's own paths "
              "prints FULL RUN ON A DIRTY TREE and is carried onto the row - "
              "the run still happens and is still recorded: %r"
              % (row["observations"]["dirtyOutside"],),
              "FULL RUN ON A DIRTY TREE" in text
              and code == M.E_OK
              and any("untracked.txt" in p
                     for p in row["observations"]["dirtyOutside"]))
    finally:
        _harness.remove_tree(root_d)

    # --- --writer is gone: a full run writes no ledger file to name ----------
    root_w, mpath_w, _head_w = _full_repo("writer")
    try:
        before = _fr_meta(mpath_w)
        code = M.main([mpath_w, "--full", "--project-dir", root_w, "--record",
                      "--writer", "ci-42"], out=(lambda _l: None))
        check("fg9 RED-FIRST: --writer is refused as a usage error (exit 2) and "
              "nothing is run or written - a full run's record is in the plan, "
              "so there is no ledger file left for a writer to name: %r"
              % ((code, _tree_bytes(_ev_io.evidence_dir(root_w))),),
              code == M.E_ASK
              and _tree_bytes(_ev_io.evidence_dir(root_w)) is None
              and _fr_meta(mpath_w) == before)
    finally:
        _harness.remove_tree(root_w)

    # --- a full run recorded by --full is judged WHOLE by full_status ------
    # A COUNTABLE COMMAND, unlike the bare `true` the other fixtures use:
    # `_full_disqualification` refuses a row whose `ranTotal` is not knowable
    # ("the full run counted nothing"), so a whole-bearing row needs a summary
    # this gate's own reader can count.
    root_w2, mpath_w2, head_full = _full_repo(
        "whole", buildcommands={"ok": "echo '1 passed in 0.01s'"})
    try:
        code = M.main([mpath_w2, "--full", "--project-dir", root_w2, "--record"],
                      out=(lambda _l: None))
        manifest_now = json.loads(open(mpath_w2).read())
        phase = dict(manifest_now["phases"][0], mergedHead=head_full)
        rows = _ev_io.read_rows(root_w2, manifest_path=_ev_io.plan_file_of(root_w2))["rows"]
        # `full_commands` IS THE BARE COMMAND HALF of `resolved_commands` -
        # see `_evidence_io.full_status`'s own docstring for why that, and
        # not the (name, command) pairs, is the contract.
        full_commands = [c for _n, c in M._ev.resolved_commands(
            manifest_now, manifest_now["meta"]["fullGate"])]
        status = M._ev.full_status(rows, phase, root_w2, full_commands)
        check("fg10 a full run recorded by --full, measured at this repo's own "
              "HEAD, is judged WHOLE by full_status once the phase's own "
              "mergedHead is that same commit - the SAME resolution and the "
              "SAME rows a real /audit:phase would read: %r" % (status,),
              code == M.E_OK
              and status["answer"] == _manifest_vocab.FULL_STATUS_WHOLE)
        # The comparison above reads its expected commands from the function
        # it is judging, so a resolution that went wrong on both sides would
        # still agree with itself. The literal below is written by hand: the
        # `buildCommands` value the fixture's `fullGate` names.
        recorded = [s.get("command") for r in rows if r.get("scope") == "full"
                    for s in r.get("steps") or []]
        check("fg10b ...and the command the run recorded is the fixture's "
              "declared gate spelled out by hand, not re-derived by the "
              "resolver under test: %r" % (recorded,),
              recorded == ["echo '1 passed in 0.01s'"])
    finally:
        _harness.remove_tree(root_w2)

    # --- the same run with meta.nodePreamble set ----------------------------
    # Padded with whitespace on purpose: the preamble is stripped before it is
    # joined with `&&`, so a literal that kept the padding, or one that
    # dropped the preamble, would each tell a mis-resolution apart.
    root_p, mpath_p, _head_p = _full_repo(
        "preamble", buildcommands={"ok": "echo '1 passed in 0.01s'"},
        preamble="  export FIXTURE_PREAMBLE=on  ")
    try:
        code = M.main([mpath_p, "--full", "--project-dir", root_p, "--record"],
                      out=(lambda _l: None))
        rows = _ev_io.read_rows(root_p, manifest_path=_ev_io.plan_file_of(root_p))["rows"]
        recorded = [s.get("command") for r in rows if r.get("scope") == "full"
                    for s in r.get("steps") or []]
        check("fg10c ...and with meta.nodePreamble set, the recorded command "
              "is the preamble, stripped, joined to the declared gate by `&&` "
              "- written here by hand, so a resolver that dropped or "
              "mis-joined the preamble cannot agree with itself: %r"
              % (recorded,),
              code == M.E_OK
              and recorded == [
                  "export FIXTURE_PREAMBLE=on && echo '1 passed in 0.01s'"])
    finally:
        _harness.remove_tree(root_p)


# --- the --full post-pass: a failing suite no derived gate selected ------------
# The gate script lives OUTSIDE the fixture repository, so a green run before
# the red one measures a clean tree and can bear whole. The mode file beside it
# picks which output the one declared `fullGate` command prints this time: the
# earlier row and the later one must run the SAME command, or the earlier one
# would not be a measured full run against the plan's own declaration. The
# suite the gate names is a TRACKED file of the fixture, as a real runner's is:
# the post-pass pins each named suite to one tracked path before asking whether
# a derived gate listed it.
_SM_SUITE = "e2e/cart.spec.ts"
# Two packages carrying one suite name: a runner started with `--root pkg1`
# prints `tests/x.test.js` for the first, which a suffix reading would also
# find at the end of the second.
_SM_SIBLING_A = "pkg1/tests/x.test.js"
_SM_SIBLING_B = "pkg2/tests/x.test.js"


def _sm_track_suite(root, suite=_SM_SUITE):
    path = os.path.join(root, suite)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("// %s\n" % (suite,))
    return suite.split("/", 1)[0]
# The fake runner writes UTF-8 BYTES, as jest does whatever its parent's stream
# is. A text-stream `print` encodes through the child's own stdout codec, so on a
# legacy code page the bullet raises instead of printing and the runner under
# test reads a traceback where a named suite should be.
_SM_GATE = """\
import sys
def say(line):
    sys.stdout.buffer.write((line + "\\n").encode("utf-8"))
mode = open(sys.argv[1]).read().strip()
if mode == "green":
    say("PASS e2e/cart.spec.ts")
    say("Tests:       4 passed, 4 total")
    sys.exit(0)
if mode == "named":
    say("FAIL e2e/cart.spec.ts")
    say("  \\u25cf cart > adds an item")
    say("")
    say("Tests:       1 failed, 3 passed, 4 total")
    sys.exit(1)
say("boom")
say("at e2e/cart.spec.ts:3")
sys.exit(1)
"""

_SM_GIT = ("git",) + _harness.NO_AUTO_MAINTENANCE + (
    "-c", "user.email=fixture@example.com", "-c", "user.name=Fixture",
    "-c", "commit.gpgsign=false")


def _sm_git(root, *args):
    return _harness.git(root, *args, prefix=_SM_GIT).strip()


def _sm_fixture():
    """`{root, mpath, gate_dir, mode, first}` - a committed repository whose
    plan declares one `fullGate` command, and the file choosing its output.

    `first` is the sha of the fixture's first commit; `_sm_commit` makes the
    later ones, so a merged phase's `mergedHead` is a REAL ancestor of the
    run's head and the ancestry question is really asked of git.
    """
    root = _harness.fixture_root("run-test-gate-miss-")
    gate_dir = _harness.fixture_root("run-test-gate-miss-gate-")
    script = os.path.join(gate_dir, "gate.py")
    mode = os.path.join(gate_dir, "mode")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write(_SM_GATE)
    os.makedirs(os.path.join(root, "docs", "audit"))
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    fx = {"root": root, "mpath": mpath, "gate_dir": gate_dir, "mode": mode,
          "command": _step(sys.executable, script, mode)}
    _sm_plan(fx, [])
    top = _sm_track_suite(root)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    _sm_git(root, "add", "--", "docs", ".claude", top)
    _sm_git(root, "commit", "-qm", "fixture")
    fx["first"] = _sm_git(root, "rev-parse", "HEAD")
    return fx


def _sm_plan(fx, phases):
    """Write the fixture's plan with `phases` after P1. The full runs the plan
    already keeps in its meta (the newest, and the newest measured) are kept,
    as any edit of a plan keeps its meta: they are the earlier runs a later
    run's post-pass is bounded by, and rewriting them away would be a fixture
    deleting the history the case asks about."""
    kept = {}
    if os.path.exists(fx["mpath"]):
        with open(fx["mpath"]) as fh:
            was = json.load(fh).get("meta") or {}
        kept = dict((k, was[k]) for k in ("lastFullRun", "lastMeasuredFullRun")
                    if k in was)
    with open(fx["mpath"], "w") as fh:
        json.dump({"meta": dict({"version": 3, "fullGate": ["e2e"],
                                 "buildCommands": {"e2e": fx["command"]}},
                                **kept),
                   "phases": [{"id": "P1", "title": "one",
                               "status": "in_progress", "tasks": []}]
                  + list(phases)}, fh)


def _sm_commit(fx, name):
    path = os.path.join(fx["root"], "src", name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("%s\n" % (name,))
    _sm_git(fx["root"], "add", "--", "src")
    _sm_git(fx["root"], "commit", "-qm", name)
    return _sm_git(fx["root"], "rev-parse", "HEAD")


def _sm_phase(pid, merged_head, tests, files):
    return {"id": pid, "title": pid, "status": "done",
            "mergedAt": "2026-09-01T00:00:00Z", "mergedHead": merged_head,
            "testGateDerived": {"tests": list(tests)},
            "tasks": [{"id": "%s.1" % (pid,), "title": "t", "status": "done",
                       "files": list(files)}]}


def _sm_run(fx, mode):
    with open(fx["mode"], "w") as fh:
        fh.write(mode)
    lines = []
    code = M.main([fx["mpath"], "--full", "--project-dir", fx["root"],
                   "--record"], out=lines.append)
    full_rows = [r for r in _ev_io.read_rows(
        fx["root"], manifest_path=_ev_io.plan_file_of(fx["root"]))["rows"]
                 if r.get("scope") == "full"]
    # THE RUN THIS CALL MADE, by the id the runner printed: the plan's full
    # runs are read back beside the summaries the phases hold, in no order a
    # position in the list could name.
    said = re.findall(r"evidence: recorded (\S+)", "\n".join(lines))
    mine = [r for r in full_rows if said and r.get("runId") == said[-1]]
    return code, lines, mine[0] if mine else {}


def _sm_remove(fx):
    _harness.remove_tree(fx["root"])
    _harness.remove_tree(fx["gate_dir"])


def _sm_commands(line):
    """The `audit-task.py` commands a SELECTION MISS line's remedy carries,
    each as the argv its parser would be handed - whatever explanation the
    remedy holds sits before the colon and never among the commands."""
    tail = _sm_remedy_text(line)
    parts = tail.split("; python3 ")
    texts = [parts[0]] + ["python3 " + p for p in parts[1:]]
    return [shlex.split(t) for t in texts]


def _sm_remedy_text(line):
    """Everything after a remedy's colon - the commands alone."""
    tail = line.split("remedy", 1)[1]
    return tail.split("): ", 1)[1] if tail.startswith(" (") else tail[2:]


def _sm_parses(argvs):
    """`[(verb, args-or-None)]` - each argv through audit-task's own parser,
    exactly as its `main` parses (`parse_intermixed_args`). Each argv is
    `python3 <audit-task.py> <verb> ...`, so the verb is its third word and
    the script its second, which must be the one `_loader` resolves."""
    parser = _AT.build_parser()
    script = _loader.script_path("audit-task.py")
    parsed = []
    for argv in argvs:
        if argv[:2] != ["python3", script]:
            parsed.append((None, None))
            continue
        try:
            with _ctx.redirect_stderr(_io.StringIO()):
                parsed.append((argv[2], parser.parse_intermixed_args(argv[2:])))
        except SystemExit:
            parsed.append((argv[2] if len(argv) > 2 else None, None))
    return parsed


def _sm_since_row(run_id, head, commands):
    """A whole-bearing scope-full row at `head`: passed, measured, counted
    with a basis, every step timed, a clean tree, the declared commands."""
    return {"v": _ev_io.ROW_VERSION, "runId": run_id,
            "ts": "2026-09-01T00:00:00Z", "scope": _ev_io.FULL_SCOPE,
            "status": "passed",
            "steps": [{"name": "gate", "command": c, "exit": 0,
                       "durationMs": 10} for c in commands],
            "testedState": {"head": head},
            "observations": {"ranTotal": 4, "countsBasis": "4 checks",
                             "dirtyOutside": []}}


_SM_NAMED = ("the 1 suite file(s) jest named as failing, read from jest's "
             "FAIL <path> header(s)")
_SM_STEP = {"name": "e2e", "exit": 1, "failingSuites": ["e2e/cart.spec.ts"],
            "failingSuitesBasis": _SM_NAMED,
            "failingBasis": "the 1 check(s) jest named as failing"}


def _sm_pair():
    """`(root, first, second)` - a real repository with two commits, `first`
    a real ancestor of `second`, so both ancestry questions go to git."""
    root = _harness.fixture_root("run-test-gate-miss-pair-")
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    shas = []
    for suite in (_SM_SUITE, _SM_SIBLING_A, _SM_SIBLING_B):
        _sm_git(root, "add", "--", _sm_track_suite(root, suite))
    for name in ("a.txt", "b.txt"):
        with open(os.path.join(root, name), "w") as fh:
            fh.write(name)
        _sm_git(root, "add", "--", name)
        _sm_git(root, "commit", "-qm", name)
        shas.append(_sm_git(root, "rev-parse", "HEAD"))
    return root, shas[0], shas[1]


# --- a full run's record in the plan, whatever its verdict --------------------
# The plan's own key names, written out rather than read off the module under
# test: they are the published spelling a plan file carries, and a reader of
# a plan written by another build of the plugin looks them up by these words.
_FR_KEY = "lastFullRun"
_FR_MEASURED_KEY = "lastMeasuredFullRun"


def _fr_meta(mpath):
    with open(mpath, encoding="utf-8") as fh:
        return json.load(fh).get("meta") or {}


def _fr_validates(mpath):
    """`(exit code, output tail)` of `validate-manifest.py --strict` over the
    plan at `mpath`: a schema warning is a finding under --strict, so exit 0
    means the published schema took every key the run wrote."""
    proc = subprocess.run(
        [sys.executable, _loader.script_path("validate-manifest.py"), mpath,
         "--strict"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        universal_newlines=True)
    return proc.returncode, proc.stdout[-600:]


def _fr_run(name, buildcommands, dirty=False):
    """`(root, mpath, code, lines, printed run ids)` of one recorded full run
    over a fresh `_full_repo` whose one declared entry runs `buildcommands`'
    `ok`, with an untracked file planted first when `dirty`."""
    root, mpath, _head = _full_repo(name, buildcommands=buildcommands)
    if dirty:
        with open(os.path.join(root, "untracked.txt"), "w") as fh:
            fh.write("uncommitted\n")
    lines = []
    code = M.main([mpath, "--full", "--project-dir", root, "--record"],
                  out=lines.append)
    said = re.findall(r"evidence: recorded (\S+)", "\n".join(lines))
    return root, mpath, code, lines, said


def _fr_read(root, mpath, run_id):
    """`(row, source)` of run `run_id` among every recorded run the one reader
    gives (`read_rows`), or `(None, None)`."""
    read = _ev_io.read_rows(root, manifest_path=mpath)
    for row, source in zip(read["rows"], read["rowSources"]):
        if row.get("runId") == run_id:
            return row, source
    return None, None


def _full_record_cases(check):
    """(frr) A recorded full run is kept in the plan as ITS record - the
    newest full run of any verdict, under `meta.lastFullRun`, with its steps,
    its observations and its selection miss - and appends no evidence row.
    The runs a phase can certify are still held as summaries; these are the
    runs no phase holds: red, dirty, and one that counted nothing."""
    red_root, red_mp, red_code, red_lines, red_said = _fr_run(
        "fr-red", {"ok": "echo '1 failed in 0.01s'; false"})
    try:
        meta = _fr_meta(red_mp)
        record = meta.get(_FR_KEY) or {}
        steps = record.get("steps") or []
        row, source = _fr_read(red_root, red_mp, red_said and red_said[0])
        valid = _fr_validates(red_mp)
        check("frr1 RED-FIRST: a RED full run recorded with --record exits 1 "
              "and is kept in the plan as meta.%s - its id the one the runner "
              "printed, its status failed, its failing step with its exit - "
              "while no evidence directory comes into being; the one reader "
              "gives it back from the record, and the plan still validates "
              "under --strict: %r"
              % (_FR_KEY, (red_code, red_said, record.get("runId"),
                           record.get("status"),
                           [(s.get("name"), s.get("exit")) for s in steps],
                           _tree_bytes(_ev_io.evidence_dir(red_root)),
                           source, valid),),
              red_code == M.E_FAIL and len(red_said) == 1
              and record.get("runId") == red_said[0]
              and record.get("status") == "failed"
              and [(s.get("name"), s.get("exit")) for s in steps]
              == [("ok", 1)]
              and _tree_bytes(_ev_io.evidence_dir(red_root)) is None
              and row is not None and row.get("scope") == "full"
              and source == _ev_io.ROW_FROM_RECORD
              and valid[0] == 0)
        check("frr1b ...and a red run is no MEASURED full run, so the plan "
              "names none as the newest measured one: %r"
              % (meta.get(_FR_MEASURED_KEY),),
              _FR_MEASURED_KEY not in meta)
    finally:
        _harness.remove_tree(red_root)

    dirty_root, dirty_mp, dirty_code, _dl, dirty_said = _fr_run(
        "fr-dirty", {"ok": "echo '1 passed in 0.01s'"}, dirty=True)
    try:
        meta = _fr_meta(dirty_mp)
        record = meta.get(_FR_KEY) or {}
        dirty = (record.get("observations") or {}).get("dirtyOutside") or []
        with open(dirty_mp, encoding="utf-8") as fh:
            held = (json.load(fh)["phases"][0]).get("fullGateRuns")
        check("frr2 RED-FIRST: a full run on a DIRTY tree, which no phase may "
              "hold, is kept in the plan with the observation that says so - "
              "its dirtyOutside names the untracked file - and appends no "
              "row: %r" % ((dirty_code, dirty_said, record.get("runId"),
                            dirty, held, meta.get(_FR_MEASURED_KEY)),),
              dirty_code == M.E_OK and len(dirty_said) == 1
              and record.get("runId") == dirty_said[0]
              and any("untracked.txt" in p for p in dirty)
              and not held and _FR_MEASURED_KEY not in meta
              and _tree_bytes(_ev_io.evidence_dir(dirty_root)) is None)
    finally:
        _harness.remove_tree(dirty_root)

    bare_root, bare_mp, bare_code, _bl, bare_said = _fr_run(
        "fr-uncounted", {"ok": "true"})
    try:
        meta = _fr_meta(bare_mp)
        record = meta.get(_FR_KEY) or {}
        obs = record.get("observations") or {}
        check("frr3 RED-FIRST: a green full run that COUNTED NOTHING, which no "
              "phase may hold, is kept in the plan with its observations "
              "saying it counted nothing, and appends no row: %r"
              % ((bare_code, bare_said, record.get("runId"),
                  record.get("status"), obs.get("ranTotal"),
                  meta.get(_FR_MEASURED_KEY)),),
              bare_code == M.E_OK and len(bare_said) == 1
              and record.get("runId") == bare_said[0]
              and record.get("status") == "passed"
              and not obs.get("ranTotal") and _FR_MEASURED_KEY not in meta
              and _tree_bytes(_ev_io.evidence_dir(bare_root)) is None)
    finally:
        _harness.remove_tree(bare_root)

    fx = _sm_fixture()
    try:
        code_green, _lines, green = _sm_run(fx, "green")
        measured = dict(_fr_meta(fx["mpath"]).get(_FR_MEASURED_KEY) or {})
        second = _sm_commit(fx, "cart.ts")
        _sm_plan(fx, [_sm_phase("P2", second, ["e2e/other.spec.ts"],
                                ["src/cart.ts", "src/pay.ts"])])
        code, lines, _row = _sm_run(fx, "named")
        red_id = (re.findall(r"evidence: recorded (\S+)", "\n".join(lines))
                  or [None])[0]
        meta = _fr_meta(fx["mpath"])
        record = meta.get(_FR_KEY) or {}
        check("frr4 RED-FIRST: a red full run with a SELECTION MISS keeps the "
              "miss on its record in the plan - the suite, the phase and the "
              "sources a couple --basis-run would name - and no evidence row "
              "is written for it or for the green run before it: %r"
              % ((code_green, code, red_id, record.get("runId"),
                  record.get("selectionMiss")),),
              code_green == M.E_OK and code == M.E_FAIL
              and record.get("runId") == red_id
              and record.get("selectionMiss") == [
                  {"test": "e2e/cart.spec.ts", "phases": ["P2"],
                   "sources": ["src/cart.ts", "src/pay.ts"]}]
              and _tree_bytes(_ev_io.evidence_dir(fx["root"])) is None)
        check("frr4b ...and the green run that bounded it is still named as "
              "the newest MEASURED full run, as a phase holds a run - so the "
              "next red run's work since is bounded by it, not by whatever "
              "older run a phase happens to hold: %r"
              % ((green.get("runId"), measured, meta.get(_FR_MEASURED_KEY)),),
              measured.get("runId") == green.get("runId")
              and measured.get("status") == "passed"
              and measured.get("entries") == 1
              and meta.get(_FR_MEASURED_KEY) == measured)
        size = _ev_io.record_bytes(record)
        check("frr4c ...and the record is within the bound every run record "
              "is held to, and the plan validates under --strict: %r"
              % ((size, _ev_io.RECORD_MAX_BYTES, _fr_validates(fx["mpath"])),),
              record.get("runId") == red_id and red_id is not None
              and 0 < size <= _ev_io.RECORD_MAX_BYTES
              and _fr_validates(fx["mpath"])[0] == 0)
        again, _again_lines, _again_row = _sm_run(fx, "green")
        meta = _fr_meta(fx["mpath"])
        red_row, _src = _fr_read(fx["root"], fx["mpath"], red_id)
        check("frr5 the NEWEST full run of any verdict is the one record: a "
              "green run after the red replaces it, the red run is no longer "
              "among the recorded runs, and the green one is now the newest "
              "measured: %r"
              % ((again, (meta.get(_FR_KEY) or {}).get("runId"),
                  (meta.get(_FR_MEASURED_KEY) or {}).get("runId"),
                  red_row and red_row.get("runId")),),
              again == M.E_OK
              and (meta.get(_FR_KEY) or {}).get("runId") not in (None, red_id)
              and (meta.get(_FR_MEASURED_KEY) or {}).get("runId")
              == (meta.get(_FR_KEY) or {}).get("runId")
              and red_row is None)
    finally:
        _sm_remove(fx)


def _selection_miss_cases(check):
    # --- a named failure no merged phase's derived gate listed -------------
    fx = _sm_fixture()
    try:
        code_green, _lines, green = _sm_run(fx, "green")
        second = _sm_commit(fx, "cart.ts")
        _sm_plan(fx, [_sm_phase("P2", second, ["e2e/other.spec.ts"],
                                ["src/cart.ts", "src/pay.ts"])])
        code, lines, row = _on_legacy_codec(lambda: _sm_run(fx, "named"))
        run_id = row.get("runId")
        # The row records the head abbreviated; it must still be the commit
        # the phase merged at, or ancestry was never asked.
        head = (row.get("testedState") or {}).get("head") or ""
        at = "python3 %s" % (shlex.quote(_loader.script_path("audit-task.py")),)
        want = ("SELECTION MISS: e2e/cart.spec.ts failed at the third place "
                "and no derived sign-off gate in P2 listed it. remedy: "
                "%s couple --test e2e/cart.spec.ts --sources "
                "src/cart.ts,src/pay.ts --basis-run %s --basis-head %s "
                "--phases P2 %s --project-dir %s; %s bug-add "
                % (at, shlex.quote(str(run_id)), shlex.quote(head),
                   shlex.quote(os.path.abspath(fx["mpath"])),
                   shlex.quote(os.path.abspath(fx["root"])), at))
        misses = [ln for ln in lines if ln.startswith("SELECTION MISS:")]
        check("sm1 RED-FIRST: a full run failing on a suite the runner NAMED, "
              "with one phase merged since the earlier green run (%s) whose "
              "derived gate does not list it, prints exactly one SELECTION "
              "MISS whose remedy is the couple and bug-add spelling "
              "audit-task accepts - with the runner's stream pinned to cp1252, "
              "so a fake runner that cannot write jest's bullet as bytes loses "
              "the suite name on every run: %r" % (green.get("runId"), misses),
              code_green == M.E_OK and code == M.E_FAIL and len(misses) == 1
              and len(head) >= 7 and second.startswith(head)
              and misses[0].startswith(want))
        check("sm1b ...and the row records it as `selectionMiss`, naming the "
              "suite, the phase whose derived gate missed it, and that "
              "phase's tasks' files as the sources: %r"
              % (row.get("selectionMiss"),),
              row.get("selectionMiss") == [
                  {"test": "e2e/cart.spec.ts", "phases": ["P2"],
                   "sources": ["src/cart.ts", "src/pay.ts"]}])
        check("sm1c ...and no not-learned or not-asked line beside it - the "
              "runner named the suite and the work since is bounded: %r"
              % (lines,),
              not any(ln.startswith("not learned:")
                      or ln.startswith("SELECTION MISS not asked")
                      for ln in lines))
        parsed = _sm_parses(_sm_commands(misses[0]) if misses else [])
        check("sm1d ...and both remedy commands shlex-split and parse through "
              "audit-task's own parser, carrying the values the miss names: "
              "%r" % ([(v, a and vars(a)) for v, a in parsed],),
              [v for v, _a in parsed] == ["couple", "bug-add"]
              and all(a is not None for _v, a in parsed)
              and parsed[0][1].test == "e2e/cart.spec.ts"
              and ",".join(parsed[0][1].sources).split(",")
              == ["src/cart.ts", "src/pay.ts"]
              and parsed[0][1].basis_run == run_id
              and parsed[0][1].phases == ["P2"]
              and parsed[1][1].files == ["e2e/cart.spec.ts"])

        # THE PRINTED REMEDY IS RUN AS A SHELL WOULD RUN IT, from a directory
        # that is not the project: a bare `audit-task.py` is 'command not
        # found' there, and a plan the command does not name is not found.
        # The shell is the one the plan's own commands run under, so this
        # case runs wherever the product does - Windows with Git's `sh`
        # included - and skips only where the product itself refuses. It runs
        # BEFORE any later full run: the plan keeps the newest full run alone,
        # so the run a remedy names is resolvable until another replaces it.
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)
        sm_argv, env, sm_why = _pg.shell_invocation(
            _sm_remedy_text(misses[0]) if misses else "false", env)
        if sm_argv is None:
            _harness.skip(check, "sm16", "no POSIX shell here to run the "
                          "printed remedy through: %s" % (sm_why,), True)
        else:
            away = _harness.fixture_root("run-test-gate-miss-away-")
            try:
                proc = subprocess.run(
                    sm_argv, cwd=away, env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    universal_newlines=True)
            finally:
                _harness.remove_tree(away)
            with open(fx["mpath"]) as fh:
                ran_plan = json.load(fh)
            coupled = [e.get("test") for e in
                       (ran_plan.get("meta") or {}).get("coupling") or []]
            bugs = [(b.get("title"), b.get("files"))
                    for b in ran_plan.get("bugs") or []]
            check("sm16 RED-FIRST: the SELECTION MISS remedy runs as printed "
                  "under the resolved POSIX sh from another directory, exit 0, and "
                  "leaves the coupling and the bug it spells in the plan: "
                  "%r" % ((proc.returncode, proc.stdout[-400:], coupled,
                           bugs),),
                  proc.returncode == 0 and coupled == [_SM_SUITE]
                  and bugs == [("SELECTION MISS: %s" % (_SM_SUITE,),
                                [_SM_SUITE])])

        # --- the same failure, but the runner named nothing --------------
        code, lines, row = _sm_run(fx, "tail")
        basis = [s.get("failingBasis") for s in row.get("steps") or []]
        unlearned = [ln for ln in lines if ln.startswith("not learned:")]
        check("sm2 RED-FIRST: the same failure read only off the output's "
              "TAIL records no selectionMiss and prints the not-learned line "
              "with the basis the step carries - a tail is not a list of "
              "failing suites: %r" % ((row.get("selectionMiss"), unlearned),),
              code == M.E_FAIL and "selectionMiss" not in row
              and not any(ln.startswith("SELECTION MISS") for ln in lines)
              and unlearned == [
                  "not learned: the runner did not name the failing suites "
                  "(basis: %s)" % (basis[0],)])

        # --- --json carries the whole post-pass under one key ------------
        with open(fx["mode"], "w") as fh:
            fh.write("named")
        jlines = []
        # A dump that raises is this case's failure, never the suite's: a
        # step carrying a set once made every `--json` path raise here.
        try:
            M.main([fx["mpath"], "--full", "--project-dir", fx["root"],
                    "--json"], out=jlines.append)
        except TypeError as exc:
            jlines = ["{\"raised\": %s}" % (json.dumps(str(exc)),)]
        blob = json.loads([ln for ln in jlines if ln.startswith("{")][0])
        spass = blob.get("selectionPass") or {}
        check("sm6 --json carries the WHOLE post-pass under `selectionPass` - "
              "misses, unnamed, unasked, reasons and the bounding run - while "
              "the row keeps only the allow-listed misses: %r" % (spass,),
              [m["test"] for m in spass.get("misses") or []]
              == ["e2e/cart.spec.ts"]
              and spass.get("since", {}).get("runId") == green.get("runId")
              and all(k in spass for k in ("unnamed", "unasked", "reasons"))
              and "selectionPass" not in row)

        # --- ALLOW: a suite a derived gate listed is not a miss ----------
        _sm_plan(fx, [_sm_phase("P2", second,
                                ["e2e/other.spec.ts", "e2e/cart.spec.ts"],
                                ["src/cart.ts"])])
        code, lines, row = _sm_run(fx, "named")
        check("sm3 ALLOW: a failing suite a merged phase's derived gate "
              "LISTED is not a miss - the selection was right and the suite "
              "caught something: %r" % ((row.get("selectionMiss"), lines),),
              code == M.E_FAIL and "selectionMiss" not in row
              and not any(ln.startswith("SELECTION MISS") for ln in lines))
    finally:
        _sm_remove(fx)

    # --- ALLOW: a phase merged before the newest earlier green full row ----
    fx = _sm_fixture()
    try:
        code_green, _lines, green = _sm_run(fx, "green")
        second = _sm_commit(fx, "pay.ts")
        _sm_plan(fx, [_sm_phase("P2", fx["first"], ["e2e/other.spec.ts"],
                                ["src/old.ts"]),
                      _sm_phase("P3", second, ["e2e/other.spec.ts"],
                                ["src/pay.ts"])])
        code, lines, row = _sm_run(fx, "named")
        check("sm4 ALLOW: a phase whose mergedHead the newest earlier "
              "measured green full run (%s) already contained is not "
              "counted - only P3, merged since, is named, and only its files "
              "are the sources: %r"
              % (green.get("runId"), (row.get("selectionMiss"), lines)),
              code_green == M.E_OK and code == M.E_FAIL
              and row.get("selectionMiss") == [
                  {"test": "e2e/cart.spec.ts", "phases": ["P3"],
                   "sources": ["src/pay.ts"]}])
    finally:
        _sm_remove(fx)

    # --- no earlier measured full run: nothing bounds the work, no learn ---
    fx = _sm_fixture()
    try:
        second = _sm_commit(fx, "cart.ts")
        _sm_plan(fx, [_sm_phase("P2", second, ["e2e/other.spec.ts"],
                                ["src/cart.ts"])])
        code, lines, row = _sm_run(fx, "named")
        check("sm7 with NO earlier measured full run, nothing is learned "
              "- 'the work since' would be the whole history - and the "
              "post-pass says so rather than falling silent: %r"
              % ((row.get("selectionMiss"), lines),),
              code == M.E_FAIL and "selectionMiss" not in row
              and not any(ln.startswith("SELECTION MISS:") for ln in lines)
              and "SELECTION MISS not asked: no earlier measured full "
                  "run bounds the work since" in lines)
    finally:
        _sm_remove(fx)

    # --- a ledger line lost: `--full` asks no miss, and names the file -----
    fx = _sm_fixture()
    try:
        code_green, _lines, green = _sm_run(fx, "green")
        second = _sm_commit(fx, "cart.ts")
        _sm_plan(fx, [_sm_phase("P2", second, ["e2e/other.spec.ts"],
                                ["src/cart.ts"])])
        # A ledger a previous release left, one line of it torn: no run writes
        # a row now, so the file is planted as that release left it.
        os.makedirs(_ev_io.evidence_dir(fx["root"]), exist_ok=True)
        ledger_file = os.path.join(_ev_io.evidence_dir(fx["root"]),
                                   "2026-09.previous-release.jsonl")
        with open(ledger_file, "a", encoding="utf-8") as fh:
            fh.write("{\"v\": 1, \"runId\": \"LOST\", this line is torn}\n")
        lost_name = _output.posix_rel(ledger_file, fx["root"])
        code, lines, row = _sm_run(fx, "named")
        said = [ln for ln in lines if ln.startswith("SELECTION MISS")]
        check("sm20 RED-FIRST: `--full` over a ledger with an unreadable line "
              "asks no selection miss - the bounding run may be the lost "
              "one - and prints one not-asked line naming the file: %r"
              % ((code_green, code, said, row.get("selectionMiss")),),
              code_green == M.E_OK and code == M.E_FAIL
              and "selectionMiss" not in row and len(said) == 1
              and said[0].startswith("SELECTION MISS not asked: the evidence "
                                     "ledger could not be read in full (")
              and lost_name in said[0])
    finally:
        _sm_remove(fx)

    # --- the pure post-pass over a real two-commit repository --------------
    # The bounding run sits at `first`; a phase merged at `second` is merged
    # since it. Each case changes ONE thing about that phase or that run.
    root, first, second = _sm_pair()
    try:
        since = [_sm_since_row("R-since", first, ["x"])]

        def post(phases, steps=None, rows=None):
            return M._ev.selection_miss(steps or [_SM_STEP], phases, second,
                                        root, since if rows is None else rows,
                                        ["x"])

        derived = _sm_phase("P2", second, ["e2e/other.spec.ts"], ["src/a.ts"])
        plain = post([derived])
        muted = post([derived], steps=[dict(
            _SM_STEP, muted=[{"test": "e2e/cart.spec.ts", "bugId": "B1",
                              "until": "2099-01-01"}])])
        check("sm5 ALLOW: a muted step's suite is never a miss and never a "
              "not-learned line - the quarantine is known, and the same step "
              "unmuted IS a miss, so the fixture can tell the two apart: %r"
              % ((plain, muted),),
              [m["test"] for m in plain["misses"]] == ["e2e/cart.spec.ts"]
              and muted["misses"] == [] and muted["unnamed"] == [])

        underived = dict(derived)
        del underived["testGateDerived"]
        res = post([underived])
        check("sm8 ALLOW: a phase merged since that signed off on a gate that "
              "was NOT derived made no selection, so it is no miss - and one "
              "line names it rather than the post-pass going silent: %r"
              % (res,),
              res["misses"] == [] and res["underived"] == ["P2"]
              and res["phases"] == []
              and any("(P2) signed off on a gate that was not derived" in r
                      for r in res["reasons"]))

        with_cancelled = dict(derived, tasks=derived["tasks"] + [
            {"id": "P2.2", "title": "t", "status": "cancelled",
             "files": ["src/never.ts"]}])
        res = post([with_cancelled])
        check("sm9 ALLOW: a cancelled task's files are not sources - that "
              "work never landed, so a coupling to it would be to nothing: %r"
              % ([m["sources"] for m in res["misses"]],),
              [m["sources"] for m in res["misses"]] == [["src/a.ts"]])

        headless = dict(derived)
        del headless["mergedHead"]
        res = post([headless])
        check("sm10 a merged phase with NO mergedHead is reported unasked with "
              "its basis, never skipped in silence: %r" % (res["unasked"],),
              res["misses"] == []
              and len(res["unasked"]) == 1
              and res["unasked"][0][0] == "phase P2"
              and "records no mergedHead" in res["unasked"][0][1])

        no_head_since = [dict(since[0], testedState={})]
        res = post([derived], rows=no_head_since)
        check("sm11 a bounding run that recorded NO head learns nothing and "
              "is reported unasked, naming the run: %r"
              % ((res["misses"], res["unasked"]),),
              res["misses"] == [] and len(res["unasked"]) == 1
              and res["unasked"][0][0] == "run R-since"
              and "records no testedState.head" in res["unasked"][0][1])

        backfilled = dict(derived, mergedHeadAt="2026-09-02T00:00:00Z")
        res = post([backfilled])
        before = post([dict(backfilled, mergedHead=first)])
        check("sm12 a BACKFILLED mergedHead (mergedHeadAt set) the bounding "
              "run does not contain cannot say whether the merge came before "
              "it, so it is unasked and never counted; the same backfill the "
              "bounding run DOES contain is settled, and stays quiet: %r"
              % ((res["unasked"], before["unasked"]),),
              res["misses"] == [] and len(res["unasked"]) == 1
              and "recorded after the fact" in res["unasked"][0][1]
              and before["unasked"] == [] and before["misses"] == [])

        # --- a runner's spelling is pinned to ONE tracked path first --------
        # The runner ran with `--root pkg1`, so it printed its failing suite
        # as `tests/x.test.js`; the derived gate listed the OTHER package's
        # suite, which a suffix reading also finds that spelling at the end
        # of. Both packages are tracked in `root`, so git's own listing is
        # what the post-pass pins against.
        sib_step = dict(_SM_STEP, failingSuites=["tests/x.test.js"])
        sib_phase = _sm_phase("P2", second, [_SM_SIBLING_B], ["src/a.ts"])
        sib = post([sib_phase], steps=[sib_step])
        sib_lines = M.selection_lines(sib, "R-1", second, "/plan/m.json",
                                      root)
        check("sm17 RED-FIRST: a runner spelling that two tracked sibling "
              "suites end in is NOT counted as listed because one of them "
              "was - it is asked of nothing, and the line says so naming "
              "both candidates: %r" % ((sib["misses"], sib_lines),),
              sib["misses"] == []
              and sib_lines == [
                  "SELECTION MISS not asked of tests/x.test.js: "
                  "tests/x.test.js names each of %s, %s - one name, several "
                  "suites, so it names none of them"
                  % (_SM_SIBLING_A, _SM_SIBLING_B)])

        # The same spelling where only pkg1 is tracked pins to pkg1: a real
        # miss, filed under the tracked path and never under the spelling.
        one_pkg = {"project": root, "listingFailed": None,
                   "tracked": [_SM_SUITE, _SM_SIBLING_A]}
        pinned = M._ev.selection_miss(
            [sib_step], [sib_phase], second, root, since, ["x"],
            listing=one_pkg)
        listed = M._ev.selection_miss(
            [sib_step], [_sm_phase("P2", second, [_SM_SIBLING_A],
                                   ["src/a.ts"])],
            second, root, since, ["x"], listing=one_pkg)
        check("sm18 a spelling that pins to one tracked suite is a miss under "
              "THAT path when the derived gate listed another package's, and "
              "no miss at all when it listed this one: %r"
              % ((pinned["misses"], pinned["unasked"], listed["misses"],
                  listed["unasked"]),),
              [m["test"] for m in pinned["misses"]] == [_SM_SIBLING_A]
              and pinned["unasked"] == []
              and listed["misses"] == [] and listed["unasked"] == [])

        # --- a ledger read with losses bounds nothing -----------------------
        lost = post([derived], rows=since)
        lost_now = M._ev.selection_miss(
            [_SM_STEP], [derived], second, root, since, ["x"],
            unreadable=["docs/audit/evidence/2026-09.ci-1.jsonl"])
        check("sm19 RED-FIRST: when a ledger file could not be read in full, "
              "no miss is asked and the reason names the file - the newest "
              "measured run may be on the lost line; the same ledger read "
              "whole still finds the miss: %r"
              % ((lost_now["misses"], lost_now["reasons"],
                  [m["test"] for m in lost["misses"]]),),
              lost_now["misses"] == [] and lost_now["since"] is None
              and len(lost_now["reasons"]) == 1
              and "docs/audit/evidence/2026-09.ci-1.jsonl"
              in lost_now["reasons"][0]
              and [m["test"] for m in lost["misses"]] == [_SM_SUITE])
    finally:
        _harness.remove_tree(root)

    # --- a phase --json run whose gate output names a path ------------------
    # `files_named` answers with a set; a step that carried it raw made every
    # `--json` dump raise before printing anything.
    fx = _sm_fixture()
    try:
        with open(fx["mpath"]) as fh:
            plan = json.load(fh)
        plan["phases"][0]["testGate"] = ["e2e"]
        with open(fx["mpath"], "w") as fh:
            json.dump(plan, fh)
        with open(fx["mode"], "w") as fh:
            fh.write("green")
        jlines = []
        try:
            code = M.main([fx["mpath"], "P1", "--project-dir", fx["root"],
                           "--json"], out=jlines.append)
            raised = None
        except TypeError as exc:
            code, raised = None, str(exc)
        blobs = [ln for ln in jlines if ln.startswith("{")]
        try:
            payload = json.loads(blobs[0]) if len(blobs) == 1 else {}
        except ValueError:
            payload = {}
        named = [st.get("named") for st in payload.get("steps") or []]
        check("sm15 RED-FIRST: `<manifest> <phase> --json` over a gate whose "
              "output names a path exits normally with valid JSON, the step's "
              "`named` a sorted list rather than a set JSON cannot spell: %r"
              % ((code, raised, named),),
              raised is None and code == M.E_OK
              and named == [["e2e/cart.spec.ts"]])
    finally:
        _sm_remove(fx)

    # --- the printed remedy: bounded, and explanation before the command ---
    many = ["src/f%d.ts" % i for i in range(M._ev.MAX_PATHS + 3)]
    wide = M._miss_remedy({"test": "e2e/cart.spec.ts", "phases": ["P2"],
                           "sources": many}, "R-1", "abc1234",
                          "/plan/docs/audit/audit-plan.json", "/plan")
    check("sm13 --sources past MAX_PATHS is never printed: the remedy points "
          "at the row and the plan instead, and what it does print parses: "
          "%r" % (wide,),
          "--sources" not in wide and "sourcesDropped" in wide
          and [v for v, a in _sm_parses(_sm_commands("x " + wide))
               if a is not None] == ["bug-add"])
    bare = M._miss_remedy({"test": "e2e/cart.spec.ts", "phases": ["P2"],
                           "sources": []}, "R-1", "abc1234",
                          "/plan/docs/audit/audit-plan.json", "/plan")
    check("sm14 a remedy with no couple puts its explanation BEFORE the "
          "colon, so everything after it is a command that parses: %r"
          % (bare,),
          bare.startswith("remedy (no couple: ")
          and [v for v, a in _sm_parses(_sm_commands("x " + bare))
               if a is not None] == ["bug-add"])


def _cli(argv):
    """`(exit, stdout)` of this command run as the main loop runs it: a process,
    with the session's own variables dropped."""
    env = dict((k, v) for k, v in os.environ.items()
               if not k.startswith("CLAUDE") and k != "AUDIT_LOCK_TOKENS")
    done = subprocess.run(
        [sys.executable, _loader.script_path("run-test-gate.py")] + argv,
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, encoding="utf-8")
    return done.returncode, done.stdout


def _success_line_cases(check):
    """A green gate, said in one line naming the verdict and the row it
    recorded; a red one, a refusal and `--verbose`, in full."""
    # The task's one declared file is the script its gate runs, so the gate
    # reaches it and no reach line stands beside a plain green.
    def project(name, command):
        root = _mini_repo("run-test-gate-sl-%s-" % (name,))
        mp = os.path.join(root, "audit-plan.json")
        with open(os.path.join(root, "check.sh"), "w") as fh:
            fh.write("%s\n" % (command,))
        with open(mp, "w") as fh:
            json.dump({"meta": {"version": 2,
                                "buildCommands": {"test": "sh check.sh"}},
                       "phases": [{"id": "P1", "title": "p",
                                   "status": "in_progress",
                                   "testGate": ["test"],
                                   "tasks": [{"id": "P1.1", "title": "t",
                                              "status": "in_progress",
                                              "files": ["check.sh"],
                                              "tests": {"gate": [
                                                  "sh check.sh"]}}]}]},
                      fh)
        return root, mp

    def pointer(mp):
        task = json.load(open(mp))["phases"][0]["tasks"][0]
        return (task.get("testEvidence") or {}).get("runId")

    root, mp = project("green", "true")
    code, short = _cli([mp, "P1", "--task", "P1.1", "--project-dir", root,
                        "--record"])
    lines = short.splitlines()
    run_id = pointer(mp)
    check("sl1 a green gate prints ONE line within the byte bound, naming the "
          "verdict and the evidence row it recorded - the id the plan's "
          "pointer now holds: %r" % (short,),
          code == M.E_OK and len(lines) == 1
          and len(lines[0].encode("utf-8")) <= 200
          and lines[0].startswith("[run-test-gate] GATE GREEN")
          and run_id and ("evidence: recorded %s" % (run_id,)) in lines[0])
    vroot, vmp = project("verbose", "true")
    vcode, verbose = _cli([vmp, "P1", "--task", "P1.1", "--project-dir", vroot,
                           "--record", "--verbose"])
    check("sl2 ...and `--verbose` prints the text the gate always printed: the "
          "evidence block, the per-step inventory, the verdict: %r"
          % (verbose[:200],),
          vcode == M.E_OK and len(verbose.splitlines()) > 3
          and "  evidence: recorded %s" % (pointer(vmp),) in verbose.splitlines()
          and any(ln.startswith("GATE GREEN") for ln in verbose.splitlines()))
    rroot, rmp = project("red", "false")
    rcode, red = _cli([rmp, "P1", "--task", "P1.1", "--project-dir", rroot,
                       "--record"])
    check("sl3 a RED gate prints in full - the deny twin of sl1: %r"
          % (red[-200:],),
          rcode != M.E_OK and len(red.splitlines()) > 3
          and any(ln.startswith("GATE RED") for ln in red.splitlines()))
    green = ["  evidence: recorded R-1", "  machine:  this run had the machine "
             "to itself", "  pointer:  P1.1 now names it", "GATE GREEN: test, "
             "tree unchanged"]
    crowded = list(green)
    crowded[1] = ("  machine:  1 other gate run(s) shared this window (R-0). A "
                  "full suite measured beside another is not this run's alone")
    check("sl5 a green that did NOT have the host to itself is told in full - "
          "the `machine:` line is read beside the verdict - while the same "
          "green alone on the host is one line: %r"
          % ((M.success_line(green), M.success_line(crowded)),),
          M.success_line(crowded) is None
          and M.success_line(green).startswith("[run-test-gate] GATE GREEN")
          and "evidence: recorded R-1" in M.success_line(green))
    refused = _cli([mp, "P1", "--task", "P1.1", "--project-dir", root,
                    "--own", "--record"])
    check("sl4 a refusal is what it always was, `--verbose` or not: %r"
          % (refused,),
          refused[0] != M.E_OK and "refuses --record" in refused[1]
          and refused == _cli([mp, "P1", "--task", "P1.1", "--project-dir",
                               root, "--own", "--record", "--verbose"]))


def _affected_cases(check):
    """A task's recorded run: its own gate, and the suites its change can break.

    THE TESTBED'S REGRESSION, END TO END. A task moves `app/page.tsx` under
    `app/[locale]/`; another task's smoke test still opens the old path. The
    task's own gate is green on its own, so the run is red only if the
    related listing's answer reaches the runner as a step - and the row is
    only readable for WHICH arm put it there if the step's recorded name says.
    """
    root = _harness.fixture_root("run-test-gate-affected-")
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    os.makedirs(os.path.join(root, ".claude"))
    os.makedirs(os.path.join(root, "app"))
    os.makedirs(os.path.join(root, "tests"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    related = "printf '%s\\n' tests/smoke_test.sh # {paths}"
    with open(mpath, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": {"wide": "true"},
                            "phaseGate": {"derived": {
                                "listing": {"related": related},
                                "verifiedOn": {"command": "echo v1",
                                               "answer": "v1"}}}},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"}]}, fh)
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump({"id": "P1", "title": "one", "status": "in_progress",
                   "testGate": ["wide"], "tasks": [
                       {"id": "P1.2", "title": "move the page",
                        "status": "in_progress",
                        "files": ["app/page.tsx", "app/[locale]/page.tsx",
                                  "tests/i18n_test.sh"],
                        "tests": {"mode": "regression",
                                  "gate": ["sh tests/i18n_test.sh"]}},
                       {"id": "P1.3", "title": "already wide",
                        "status": "in_progress", "files": ["app/page.tsx"],
                        "tests": {"mode": "regression", "gate": ["wide"]}}]},
                  fh)
    for rel, body in (("app/page.tsx", "export default function Page() {}\n"),
                      ("tests/smoke_test.sh", "test -f app/page.tsx\n"),
                      ("tests/i18n_test.sh", "exit 0\n")):
        with open(os.path.join(root, rel), "w") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    os.makedirs(os.path.join(root, "app", "[locale]"))
    os.rename(os.path.join(root, "app", "page.tsx"),
              os.path.join(root, "app", "[locale]", "page.tsx"))

    lines = []
    code = M.main([mpath, "P1", "--task", "P1.2", "--project-dir", root,
                   "--record"], out=lines.append)
    row = _task_run(os.path.join(root, "docs", "audit", "evidence"), "P1.2")
    names = [s.get("name") for s in row.get("steps") or []]
    affected = [s for s in row.get("steps") or []
                if s.get("name") == "affected/related: tests/smoke_test.sh"]
    check("ag1 a task's recorded run includes the affected suite BESIDE its own "
          "gate, and the row attributes the suite to the arm that selected it - "
          "the move broke the smoke test, so the task's gate is red: exit=%r "
          "steps=%r" % (code, [(s.get("name"), s.get("exit"))
                               for s in row.get("steps") or []]),
          code == M.E_FAIL and row.get("taskId") == "P1.2"
          and names == ["sh tests/i18n_test.sh",
                        "affected/related: tests/smoke_test.sh"]
          and len(affected) == 1 and affected[0].get("exit") not in (0, None))
    check("ag2 ...and the output names what joined the gate and why: %r"
          % (lines[:6],),
          any("affected" in ln and "tests/smoke_test.sh" in ln
              and "related" in ln for ln in lines))
    check("ag3 ...and the gate digest a commit is bound to is still the task's "
          "OWN declared gate - the affected steps are measured, not declared: "
          "%r" % (row.get("gateDigest"),),
          row.get("gateDigest") == M._ev.gate_digest(
              ["sh tests/i18n_test.sh"], {"wide": "true"}))

    wide_lines = []
    M.main([mpath, "P1", "--task", "P1.3", "--project-dir", root, "--record"],
           out=wide_lines.append)
    rows = [_task_run(os.path.join(root, "docs", "audit", "evidence"), "P1.3")]
    check("ag4 a task whose gate already IS the phase's wide gate adds nothing - "
          "the wide gate runs anyway: %r"
          % ([s.get("name") for s in rows[-1].get("steps") or []],),
          [s.get("name") for s in rows[-1].get("steps") or []] == ["wide"])

    with open(mpath) as fh:
        plan = json.load(fh)
    plan["meta"]["phaseGate"]["derived"]["listing"]["related"] = "exit 3 # {paths}"
    with open(mpath, "w") as fh:
        json.dump(plan, fh)
    failed_lines = []
    M.main([mpath, "P1", "--task", "P1.2", "--project-dir", root, "--record"],
           out=failed_lines.append)
    rows = [_task_run(os.path.join(root, "docs", "audit", "evidence"), "P1.2")]
    check("ag5 a related listing that cannot answer WIDENS the task's run to the "
          "phase gate, recorded under its own arm, and the reason is printed - "
          "never an empty selection: %r"
          % (([s.get("name") for s in rows[-1].get("steps") or []],
              [ln for ln in failed_lines if "exited 3" in ln]),),
          [s.get("name") for s in rows[-1].get("steps") or []]
          == ["sh tests/i18n_test.sh", "affected/phase-gate: wide"]
          and any("exited 3" in ln and "phase gate" in ln
                  for ln in failed_lines))

    # The selection is made slow on purpose - the related listing sleeps before
    # it answers - so a selection figure starting at the first step reads near
    # zero, and a durationMs that swallowed the selection reads past the sleep.
    sleep_ms = 600
    plan["meta"]["phaseGate"]["derived"]["listing"]["related"] = (
        "sleep %s; printf '%%s\\n' tests/smoke_test.sh # {paths}"
        % (sleep_ms / 1000.0,))
    with open(mpath, "w") as fh:
        json.dump(plan, fh)
    M.main([mpath, "P1", "--task", "P1.2", "--project-dir", root, "--no-reuse",
            "--record"], out=[].append)
    timed = _task_run(os.path.join(root, "docs", "audit", "evidence"), "P1.2")
    steps = timed.get("steps") or []
    step_sum = sum(s.get("durationMs") or 0 for s in steps)
    took, chose = timed.get("durationMs"), timed.get("selectionMs")
    check("ag6 a recorded task gate with a derived part carries selectionMs - "
          "the time from the start of choosing what to run to the first step, "
          "which here holds the listing's %d ms sleep - while durationMs is "
          "still the steps alone, no part of that sleep: selectionMs=%r "
          "durationMs=%r steps=%r"
          % (sleep_ms, chose, took, [(s.get("name"), s.get("durationMs"))
                                     for s in steps]),
          [s.get("name") for s in steps]
          == ["sh tests/i18n_test.sh", "affected/related: tests/smoke_test.sh"]
          and isinstance(chose, int) and not isinstance(chose, bool)
          and chose >= sleep_ms
          and isinstance(took, int) and 0 <= took - step_sum < sleep_ms)

    # THE REPEAT OF THAT RUN: the same gate over the same tree, the reuse lookup
    # allowed. Its selection is no longer measured - the run above kept it under
    # the tree's identity and this one reads it - so what its selection window
    # holds is the taking of that key, made slow here; and its identity is made
    # to take a second sleep of its own, so the two windows are each long and
    # told apart: a duration that also lies inside the selection makes their
    # sum exceed the wall time the whole call took.
    identity_ms = 600
    held_identity = M.reuse_identity
    held_key = M.selection_key

    def slow_identity(*args, **kwargs):
        time.sleep(identity_ms / 1000.0)
        return held_identity(*args, **kwargs)

    def slow_key(*args, **kwargs):
        time.sleep(sleep_ms / 1000.0)
        return held_key(*args, **kwargs)
    M.reuse_identity = slow_identity
    M.selection_key = slow_key
    try:
        began = time.monotonic()
        M.main([mpath, "P1", "--task", "P1.2", "--project-dir", root, "--record"],
               out=[].append)
        wall_ms = int((time.monotonic() - began) * 1000)
    finally:
        M.reuse_identity = held_identity
        M.selection_key = held_key
    again = _task_run(os.path.join(root, "docs", "audit", "evidence"), "P1.2")
    took, chose = again.get("durationMs"), again.get("selectionMs")
    check("ag7 a REPEATED run's selectionMs and durationMs do not overlap: the "
          "selection holds the kept selection's key's %d ms sleep, the duration "
          "the identity's %d ms, and the two add up to no more than the %r ms the "
          "whole call took: repeat=%r selectionMs=%r durationMs=%r"
          % (sleep_ms, identity_ms, wall_ms,
             again.get(M._ev.VERDICT_SOURCE), chose, took),
          again.get(M._ev.VERDICT_SOURCE) == M._ev.REUSED
          and isinstance(chose, int) and isinstance(took, int)
          and chose >= sleep_ms and took >= identity_ms
          and chose + took <= wall_ms)


def _affected_scope_cases(check):
    """The affected selection as a task's gate, end to end, over one tree.

    A full-sweep key already runs every suite the selection's spelling runs,
    so nothing joins it; a narrow gate gets the suites its change reaches and
    nothing on an unchanged tree; a path no arm reads widens to the phase gate
    and says so; and the green row a narrow gate records binds the commit with
    no override.
    """
    import _verdict_binding as _vb
    root = _harness.fixture_root("run-test-gate-scope-")
    for sub in (("docs", "audit", "phases"), (".claude",), ("tools",),
                ("tests",), ("pkg",), ("assets",)):
        os.makedirs(os.path.join(root, *sub))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    sweep = "python3 tools/sweep.py"
    own = sweep + " tests/test_own.py"
    build = {"selftests": sweep, "lint": "true"}
    plan = {"meta": {"version": 3, "buildCommands": build,
                     "phaseGate": {"derived": {
                         "spelling": sweep + " {paths}",
                         "listing": {"related": "printf '%s\\n' "
                                                "tests/test_other.py # {paths}"},
                         "verifiedOn": {"command": "echo v1", "answer": "v1"}}}},
            "phases": [{"id": "P1", "title": "one", "shard": "phases/P1.json"}]}
    with open(mpath, "w") as fh:
        json.dump(plan, fh)
    phase = {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": ["selftests", "lint"], "tasks": [
                 {"id": "P1.1", "title": "full sweep", "status": "in_progress",
                  "files": ["pkg/core.py"],
                  "tests": {"mode": "regression", "gate": ["selftests"]}},
                 {"id": "P1.2", "title": "narrow", "status": "in_progress",
                  "files": ["pkg/core.py", "tests/test_own.py"],
                  "tests": {"mode": "regression", "gate": [own]}},
                 {"id": "P1.3", "title": "odd path", "status": "in_progress",
                  "files": ["assets/logo.svg"],
                  "tests": {"mode": "regression", "gate": [own]}},
                 {"id": "P1.4", "title": "support, swept", "status": "in_progress",
                  "files": ["tests/_harness.py"],
                  "tests": {"mode": "regression", "gate": ["selftests"]}},
                 {"id": "P1.5", "title": "support, narrow",
                  "status": "in_progress", "files": ["tests/_harness.py"],
                  "tests": {"mode": "regression", "gate": [own]}}]}
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump(phase, fh)
    # The fake sweep runs the suites it is handed, or every one when handed
    # none - the unscoped call the full-sweep key makes.
    reach = "import os, sys\nsys.path.insert(0, os.getcwd())\n"
    for rel, body in (
            ("tools/sweep.py",
             "import glob, subprocess, sys\n"
             "paths = sys.argv[1:] or sorted(glob.glob('tests/test_*.py'))\n"
             "bad = [p for p in paths\n"
             "       if subprocess.call([sys.executable, p]) != 0]\n"
             "sys.exit(1 if bad else 0)\n"),
            ("pkg/__init__.py", ""), ("pkg/core.py", "X = 1\n"),
            ("tests/test_core.py", reach + "import pkg.core\n"),
            ("tests/test_other.py", "pass\n"), ("tests/test_own.py", "pass\n"),
            ("assets/logo.svg", "<svg/>\n"), ("tests/_harness.py", "X = 1\n")):
        with open(os.path.join(root, rel), "w") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    evidence = os.path.join(root, "docs", "audit", "evidence")

    def run(task_id):
        lines = []
        code = M.main([mpath, "P1", "--task", task_id, "--project-dir", root,
                       "--record"], out=lines.append)
        rows = [r for r in _recorded_rows(evidence) if r.get("taskId") == task_id]
        row = rows[-1] if rows else {}
        return code, lines, row, [s.get("name") for s in row.get("steps") or []]

    def binds(task_id):
        task = [t for t in phase["tasks"] if t["id"] == task_id][0]
        entries, source = M._mio.gate_entries(phase, task)
        return _vb.binding(root, {"taskId": task_id, "phaseId": "P1"}, entries,
                           source, task["files"], mpath, "record it", "no gate",
                           config=_journal_io.load_config(root),
                           build=build)["state"]

    code, lines, row, names = run("P1.2")
    check("as1 a narrow declared gate on an UNCHANGED tree adds no affected "
          "suite and says the task changed nothing: exit=%r steps=%r lines=%r"
          % (code, names, lines[:4]),
          code == M.E_OK and names == [own]
          and any("changed no path" in ln for ln in lines))

    with open(os.path.join(root, "pkg", "core.py"), "w") as fh:
        fh.write("X = 2\n")
    code, lines, row, names = run("P1.1")
    check("as2 a task gate holding the full-sweep key adds NO affected/python "
          "or affected/related step - the key already runs those suites - "
          "and the output names the key that does: exit=%r steps=%r lines=%r"
          % (code, names, [ln for ln in lines if "selftests" in ln]),
          code == M.E_OK and names == ["selftests"]
          and any("tests/test_other.py" in ln and "selftests" in ln
                  for ln in lines)
          and any("tests/test_core.py" in ln and "selftests" in ln
                  for ln in lines))

    code, lines, row, names = run("P1.2")
    check("as3 a narrow declared gate records the affected suites for its "
          "changed path, each under the arm that selected it, and not the "
          "suite its own gate names - joined to the declared entry as one "
          "step, since both are the recorded spelling: exit=%r steps=%r"
          % (code, names),
          code == M.E_OK and row.get("status") == "passed"
          and names == [own + " + affected/related: tests/test_other.py"
                              " + affected/python: tests/test_core.py"])
    states = (binds("P1.2"), binds("P1.1"))
    check("as4 ...and the green rows bind the commit with NO override - the "
          "derived steps beside the declared gate do not read as a changed "
          "gate: %r" % (states,), states == ("bound", "bound"))

    del plan["meta"]["phaseGate"]["derived"]["listing"]
    with open(mpath, "w") as fh:
        json.dump(plan, fh)
    with open(os.path.join(root, "assets", "logo.svg"), "w") as fh:
        fh.write("<svg></svg>\n")
    code, lines, row, names = run("P1.3")
    check("as5 a changed path no arm reads widens the task's run to the phase "
          "gate, recorded under its own arm, and the line saying so names the "
          "path: exit=%r steps=%r lines=%r"
          % (code, names, [ln for ln in lines if "phase gate" in ln]),
          names == [own, "affected/phase-gate: selftests",
                    "affected/phase-gate: lint"]
          and any("assets/logo.svg" in ln and "phase gate" in ln
                  for ln in lines))

    # A test-support change no arm selects widens - unless the task's gate
    # already holds the unscoped sweep, which runs every suite leaning on it.
    with open(os.path.join(root, "tests", "_harness.py"), "w") as fh:
        fh.write("X = 2\n")
    code, lines, row, names = run("P1.4")
    check("as6 a gate of [selftests] with only tests/_harness.py changed adds "
          "NO phase-gate step, and the line says which declared key covers "
          "it: exit=%r steps=%r lines=%r"
          % (code, names, [ln for ln in lines if "_harness" in ln]),
          code == M.E_OK and names == ["selftests"]
          and any("tests/_harness.py" in ln and "selftests" in ln
                  for ln in lines))
    code, lines, row, names = run("P1.5")
    check("as7 ...while a narrow path-scoped gate with the same change still "
          "widens to the phase gate: exit=%r steps=%r" % (code, names),
          names == [own, "affected/phase-gate: selftests",
                    "affected/phase-gate: lint"]
          and any("tests/_harness.py" in ln and "phase gate" in ln
                  for ln in lines))

    # The fake sweep globs tests/ for its suites, so it walks the directory a
    # suite is edited in. With the plan's all-runners listing naming it, a task
    # editing the suite its own gate runs measures the sweep's cases beside it -
    # though that gate names the sweep, as the program it hands the suite to.
    plan["meta"]["phaseGate"]["derived"]["listing"] = {
        "all": "printf '%s\\n' tools/sweep.py tests/test_core.py "
               "tests/test_other.py tests/test_own.py"}
    with open(mpath, "w") as fh:
        json.dump(plan, fh)
    with open(os.path.join(root, "tests", "test_own.py"), "w") as fh:
        fh.write("pass  # edited\n")
    code, lines, row, names = run("P1.2")
    check("as8 a task editing the suite its own gate runs gets the runner whose "
          "walk covers that suite, read off the plan's all-runners listing and "
          "the runner's own code, recorded under the walk arm: exit=%r steps=%r "
          "lines=%r" % (code, names, [ln for ln in lines if "walk" in ln]),
          code == M.E_OK
          and names == [own + " + affected/python: tests/test_core.py"
                              " + affected/walk: tools/sweep.py"]
          and any("tools/sweep.py" in ln and "tests/test_own.py" in ln
                  for ln in lines))


def _deferred_cases(check):
    """A task declaring `tests.add` runs its own gate; the affected suites are
    named and left to the phase gate.

    The change to `pkg/core.py` breaks `tests/test_core.py` (the python arm
    selects it) while the related listing names `tests/test_other.py`. So a
    task gate that still ran the affected arms is RED, and one that defers them
    is green with the two suites named - the fixture is what tells the two
    readings apart. A task with no `tests.add` keeps its arm and goes red; the
    phase gate's sign-off run still runs the broken suite and goes red too.
    """
    import _verdict_binding as _vb
    root = _harness.fixture_root("run-test-gate-own-only-")
    for sub in (("docs", "audit", "phases"), (".claude",), ("tools",),
                ("tests",), ("pkg",), ("assets",)):
        os.makedirs(os.path.join(root, *sub))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
    sweep = "python3 tools/sweep.py"
    own = sweep + " tests/test_own.py"
    joined = (own + " + affected/related: tests/test_other.py"
              " + affected/python: tests/test_core.py")
    build = {"selftests": sweep, "lint": "true"}
    plan = {"meta": {"version": 3, "buildCommands": build,
                     "phaseGate": {"derived": {
                         "spelling": sweep + " {paths}",
                         "listing": {"related": "printf '%s\\n' "
                                                "tests/test_other.py # {paths}"},
                         "verifiedOn": {"command": "echo v1", "answer": "v1"}}}},
            "phases": [{"id": "P1", "title": "one", "shard": "phases/P1.json"}]}
    with open(mpath, "w") as fh:
        json.dump(plan, fh)
    tdd = {"mode": "tdd", "add": ["tests/test_own.py: the task's own case"],
           "gate": [own]}
    phase = {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": ["selftests", "lint"], "tasks": [
                 {"id": "P1.1", "title": "tdd", "status": "in_progress",
                  "files": ["pkg/core.py", "tests/test_own.py"],
                  "tests": dict(tdd)},
                 {"id": "P1.2", "title": "regression", "status": "in_progress",
                  "files": ["pkg/core.py", "tests/test_own.py"],
                  "tests": {"mode": "regression", "gate": [own]}},
                 {"id": "P1.3", "title": "tdd, odd path",
                  "status": "in_progress",
                  "files": ["assets/logo.svg", "tests/test_own.py"],
                  "tests": dict(tdd)}]}

    def write_phase():
        with open(shard, "w") as fh:
            json.dump(phase, fh)
    write_phase()
    reach = "import os, sys\nsys.path.insert(0, os.getcwd())\n"
    for rel, body in (
            ("tools/sweep.py",
             "import glob, subprocess, sys\n"
             "paths = sys.argv[1:] or sorted(glob.glob('tests/test_*.py'))\n"
             "bad = [p for p in paths\n"
             "       if subprocess.call([sys.executable, p]) != 0]\n"
             "sys.exit(1 if bad else 0)\n"),
            ("pkg/__init__.py", ""), ("pkg/core.py", "X = 1\n"),
            ("tests/test_core.py",
             reach + "import pkg.core\nassert pkg.core.X != 3\n"),
            ("tests/test_other.py", "pass\n"), ("tests/test_own.py", "pass\n"),
            ("assets/logo.svg", "<svg/>\n")):
        with open(os.path.join(root, rel), "w") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    evidence = os.path.join(root, "docs", "audit", "evidence")

    def run(task_id=None):
        lines = []
        argv = [mpath, "P1", "--project-dir", root, "--record"]
        code = M.main(argv + (["--task", task_id] if task_id else []),
                      out=lines.append)
        rows = [r for r in _recorded_rows(evidence)
                if r.get("taskId") == task_id
                and (task_id or r.get("scope") != "full")]
        row = rows[-1] if rows else {}
        return code, lines, row, [s.get("name") for s in row.get("steps") or []]

    def deferred_line(lines, path, arm):
        return [ln for ln in lines if path in ln and arm in ln
                and "deferred" in ln and "phase gate" in ln]

    def binds(task_id):
        task = [t for t in phase["tasks"] if t["id"] == task_id][0]
        entries, source = M._mio.gate_entries(phase, task)
        return _vb.binding(root, {"taskId": task_id, "phaseId": "P1"}, entries,
                           source, task["files"], mpath, "record it", "no gate",
                           config=_journal_io.load_config(root),
                           build=build)["state"]

    with open(os.path.join(root, "pkg", "core.py"), "w") as fh:
        fh.write("X = 3\n")
    code, lines, row, names = run("P1.1")
    check("dfr1 a task declaring tests.add whose change another suite imports "
          "runs ONLY its own gate - green, though the suite its change breaks "
          "is red - and names each suite an arm would have added, with the "
          "arm, as deferred to the phase gate: exit=%r steps=%r lines=%r"
          % (code, names, [ln for ln in lines if "affected" in ln]),
          code == M.E_OK and names == [own]
          and len(deferred_line(lines, "tests/test_other.py", "related")) == 1
          and len(deferred_line(lines, "tests/test_core.py", "python")) == 1)

    code, lines, row, names = run("P1.2")
    check("dfr2 ...while a task with NO tests.add over the same change keeps "
          "the affected arms in its run, and goes red on the suite they "
          "select, with no deferral said: exit=%r steps=%r said=%r"
          % (code, names, [ln for ln in lines if "deferred" in ln]),
          code == M.E_FAIL and names == [joined]
          and not any("deferred" in ln for ln in lines))

    code, lines, row, names = run(None)
    check("dfr3 ...and the phase gate's run still runs the deferred suite, and "
          "is red on it: exit=%r steps=%r status=%r"
          % (code, names, row.get("status")),
          code == M.E_FAIL and names == ["selftests", "lint"]
          and row.get("status") == "failed")

    states = binds("P1.1")
    check("dfr4 the own-gate green row of the tests.add task binds the commit "
          "with no override: %r" % (states,), states == "bound")

    # THE KEY MOVES WITH THE SELECTION. The same task over the same tree, once
    # without tests.add (the arms join, green) and once with it (its own gate
    # alone): the two runs are two selections, so neither repeats the other.
    # A LENGTH OF ITS OWN, not `X = 2`: a .pyc is trusted while the source's
    # mtime second and size match, so a same-length rewrite inside the second
    # the red value was written in would still import `X = 3`.
    with open(os.path.join(root, "pkg", "core.py"), "w") as fh:
        fh.write("X = 20\n")
    phase["tasks"][0]["tests"] = {"mode": "regression", "gate": [own]}
    write_phase()
    code, lines, wide_row, names = run("P1.1")
    wide_ok = (code == M.E_OK and names == [joined]
               and wide_row.get(M._ev.VERDICT_SOURCE) != M._ev.REUSED)
    phase["tasks"][0]["tests"] = dict(tdd)
    write_phase()
    code, lines, row, names = run("P1.1")
    check("dfr5 a green that ran the affected arms is NOT repeated for the same "
          "task once it declares tests.add - the run is measured over its own "
          "gate alone: first=%r exit=%r source=%r steps=%r"
          % (wide_ok, code, row.get(M._ev.VERDICT_SOURCE), names),
          wide_ok and code == M.E_OK and names == [own]
          and row.get(M._ev.VERDICT_SOURCE) != M._ev.REUSED)
    own_id = row.get("runId")
    phase["tasks"][0]["tests"] = {"mode": "regression", "gate": [own]}
    write_phase()
    code, lines, row, names = run("P1.1")
    source = (row.get("reusedFrom") or {}).get("runId")
    check("dfr6 ...and the own-gate green is NOT repeated once the task drops "
          "tests.add: the verdict is one that ran the arms (measured, or the "
          "earlier arms run %r repeated), never the own-gate run %r: exit=%r "
          "source=%r from=%r steps=%r"
          % (wide_row.get("runId"), own_id, code,
             row.get(M._ev.VERDICT_SOURCE), source, names),
          code == M.E_OK and source != own_id
          and (names == [joined]
               or (row.get(M._ev.VERDICT_SOURCE) == M._ev.REUSED
                   and source == wide_row.get("runId"))))

    # A change no arm reads widens a task without tests.add to the phase gate;
    # with tests.add, the widening is deferred and said with the path.
    del plan["meta"]["phaseGate"]["derived"]["listing"]
    with open(mpath, "w") as fh:
        json.dump(plan, fh)
    with open(os.path.join(root, "assets", "logo.svg"), "w") as fh:
        fh.write("<svg></svg>\n")
    code, lines, row, names = run("P1.3")
    check("dfr7 a tests.add task whose change no arm reads does NOT widen its "
          "run to the phase gate - it runs its own gate and says the widening "
          "is deferred there, naming the path: exit=%r steps=%r lines=%r"
          % (code, names, [ln for ln in lines if "logo" in ln]),
          code == M.E_OK and names == [own]
          and any("assets/logo.svg" in ln and "deferred" in ln
                  and "phase gate" in ln for ln in lines))

    # ONLY WHAT THE PHASE GATE RUNS IS DEFERRED. A phase gate narrowed to the
    # task's own suite - the shape a derived (enforced) sign-off gate takes -
    # runs neither the import arm's suite nor every suite, so the suite still
    # joins the task's run and the widening still widens. `X = 3` is a length
    # `X = 20` is not, so the import reads it (see dfr5).
    with open(os.path.join(root, "pkg", "core.py"), "w") as fh:
        fh.write("X = 3\n")
    phase["tasks"][0]["tests"] = dict(tdd)
    phase["testGate"] = [own, "lint"]
    write_phase()
    code, lines, row, names = run("P1.1")
    check("dfr8 under a phase gate that does not run the suite an arm selected "
          "(narrowed to the task's own file, as a derived gate is), the tests.add "
          "task's run still carries that suite and is red on it - nothing is "
          "said deferred: exit=%r steps=%r said=%r"
          % (code, names, [ln for ln in lines if "deferred" in ln]),
          code == M.E_FAIL
          and names == [own + " + affected/python: tests/test_core.py"]
          and not any("deferred" in ln for ln in lines))
    code, lines, row, names = run("P1.3")
    check("dfr9 ...and a change no arm reads still widens that task's run to "
          "the phase gate, since the phase gate does not run every suite: "
          "exit=%r steps=%r" % (code, names),
          names == [own, "affected/phase-gate: lint"]
          and not any("deferred" in ln for ln in lines))
    phase["testGate"] = []
    write_phase()
    code, lines, row, names = run("P1.1")
    check("dfr10 a phase declaring no gate entry defers nothing: the suite joins "
          "the tests.add task's run, red: exit=%r steps=%r"
          % (code, names),
          code == M.E_FAIL
          and names == [own + " + affected/python: tests/test_core.py"]
          and not any("deferred" in ln for ln in lines))


# The fake sweep a derived step runs: base or task by what `pkg/core.py` holds,
# the planted red text only when it is handed the suite the related arm
# selects, and the planted green text otherwise.
_DERIVED_SWEEP = r'''
import sys
with open("pkg/core.py", encoding="utf-8") as fh:
    which = "base" if fh.read() == "X = 1\n" else "task"
with open("gate-out/green.txt", encoding="utf-8") as fh:
    green = fh.read()
text = green
if "tests/test_other.py" in sys.argv[1:]:
    with open("gate-out/%s.txt" % (which,), encoding="utf-8") as fh:
        text = fh.read()
sys.stdout.write(text)
raise SystemExit(0 if text == green else 1)
'''


# A declared entry that is not the plan's recorded spelling: a step the
# affected selection adds beside it stays a step of its own.
_LONE_GATE = "python3 tests/test_own.py"


def _derived_base_repo(prefix, base_text, task_text, gate=None):
    """A one-task plan whose narrow gate gains `affected/related:
    tests/test_other.py` for a change to `pkg/core.py`, that step printing
    `task_text` over the change and `base_text` at HEAD: `(root, mpath, plan,
    row)` - `row` the recorded task run, taken with the change in place.

    `gate` is the task's one declared entry: by default the plan's recorded
    spelling over `tests/test_own.py`, which the affected step is joined to
    as one call; `_LONE_GATE` is another runner, beside which the affected
    step stays a step of its own."""
    root = _harness.fixture_root(prefix)
    for sub in (("docs", "audit", "phases"), (".claude",), ("tools",),
                ("tests",), ("pkg",), ("gate-out",)):
        os.makedirs(os.path.join(root, *sub))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    sweep = "python3 tools/sweep.py"
    plan = {"meta": {"version": 3, "buildCommands": {"selftests": sweep},
                     "phaseGate": {"derived": {
                         "spelling": sweep + " {paths}",
                         "listing": {"related": "printf '%s\\n' "
                                                "tests/test_other.py # {paths}"},
                         "verifiedOn": {"command": "echo v1", "answer": "v1"}}}},
            "phases": [{"id": "P1", "title": "one", "shard": "phases/P1.json"}]}
    with open(mpath, "w") as fh:
        json.dump(plan, fh)
    phase = {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": ["selftests"], "tasks": [
                 {"id": "P1.1", "title": "narrow", "status": "in_progress",
                  "files": ["pkg/core.py", "tests/test_own.py"],
                  "tests": {"mode": "regression",
                            "gate": [gate or sweep + " tests/test_own.py"]}}]}
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump(phase, fh)
    for rel, body in (("tools/sweep.py", _DERIVED_SWEEP),
                      ("pkg/__init__.py", ""), ("pkg/core.py", "X = 1\n"),
                      ("tests/test_other.py", "pass\n"),
                      ("tests/test_own.py", "pass\n"),
                      ("gate-out/green.txt", sweep_red({})),
                      ("gate-out/base.txt", base_text),
                      ("gate-out/task.txt", task_text)):
        with open(os.path.join(root, rel), "w", newline="\n") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    with open(os.path.join(root, "pkg", "core.py"), "w", newline="\n") as fh:
        fh.write("X = 2\n")
    M.main([mpath, "P1", "--task", "P1.1", "--project-dir", root, "--record"],
           out=lambda _line: None)
    rows = [r for r in _recorded_rows(os.path.join(root, "docs", "audit",
                                                    "evidence"))
            if r.get("taskId") == "P1.1"]
    return root, mpath, plan, (rows[-1] if rows else {})


def _base_of_answer(root, mpath, run_id):
    """`(exit, answer, lines)` of `--base-of run_id --record --json`, run in a
    detached tree at the fixture's HEAD - the base commit."""
    holder = _harness.fixture_root("rtg-derived-base-tree-")
    tree = os.path.join(holder, "tree")
    _harness.git(root, "worktree", "add", "--detach", "--quiet", tree, "HEAD",
                 prefix=_PLAIN_GIT)
    lines = []
    code = M.main([mpath, "P1", "--base-of", run_id, "--record", "--json",
                   "--project-dir", root, "--tree", tree], out=lines.append)
    try:
        answer = json.loads(lines[-1]) if lines else None
    except ValueError:
        answer = None
    return code, answer if isinstance(answer, dict) else {}, lines


def _kept_base_gate_cases(check):
    """`--base-of` measures a commit and step set once: the run is kept on the
    red task's record in the plan, and a second `--base-of` of the same red at
    the same commit is answered from it - nothing run, nothing recorded - with
    the same verdict, the ledger gone between the two so the plan is all it
    can read."""
    fails = {"tests/test_other.py": ("FAIL c1 a case the base fails too",)}
    red = sweep_red(fails)
    root, mpath, _plan, row = _derived_base_repo("rtg-kept-base-", red, red,
                                                 gate=_LONE_GATE)
    evidence = os.path.join(root, "docs", "audit", "evidence")
    try:
        code1, first, _l1 = _base_of_answer(root, mpath, row.get("runId"))
        shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
        with open(shard, encoding="utf-8") as fh:
            task = json.load(fh)["tasks"][0]
        kept = ((task.get("lastRun") or {}).get(_ev_io.BASE_RED_KEY) or {}).get(
            getattr(_ev_io, "BASE_RUNS_KEY", "baseRuns")) or []
        _harness.remove_tree(evidence)
        code2, second, lines2 = _base_of_answer(root, mpath, row.get("runId"))
        after = [r for r in (_recorded_rows(evidence)
                             if os.path.isdir(evidence) else [])
                 if r.get("scope") == _ev_io.BASE_SCOPE]
    finally:
        _harness.remove_tree(root)
    one, two = (first.get(_ev_io.BASE_RED_KEY) or {},
                second.get(_ev_io.BASE_RED_KEY) or {})
    same = dict((k, one.get(k)) for k in ("run", "verdict", "atBase",
                                          "introduced", "unknown"))
    check("kbg1 THE BASE OF A COMMIT AND STEP SET IS MEASURED ONCE: the first "
          "--base-of runs the red step and keeps the run on the red task's "
          "record; the second, with no ledger left, runs nothing and records "
          "nothing, answers from the kept run, and its verdict is the first's: "
          "first %r / kept %r / second %r / base rows after %r / %r"
          % ((code1, first.get("runId"), first.get("steps")),
             [r.get("runId") for r in kept],
             (code2, second.get("runId"), second.get("kept"),
              second.get("steps"), second.get("recorded")),
             len(after), lines2[-1:]),
          code1 == M.E_OK and first.get("recorded") is True
          and len(first.get("steps") or []) == 1
          and [r.get("runId") for r in kept] == [first.get("runId")]
          and code2 == M.E_OK and second.get("steps") == []
          and second.get("recorded") is False
          and second.get("kept") == first.get("runId")
          and second.get("notRun") == [] and after == []
          and one.get("verdict") == "base-only"
          and dict((k, two.get(k)) for k in same) == same)


# How a fake sweep records one call: the paths it was handed, one line, in a
# file of its own under the log directory `@LOG@`, the files numbered in the
# order they were taken. NOT ONE FILE APPENDED BY EVERY CALL: a red-first stage
# runs beside the gate step, so two calls record at once, and on Windows an
# append is a seek to the end and then a write - two of them land at the same
# offset and the shorter record overwrites the head of the longer (a run there
# recorded `ests/test_v.py`). Taking the next free number with O_EXCL is one
# step on every platform, so no two calls share a file.
_CALL_RECORD = r'''
os.makedirs(@LOG@, exist_ok=True)
_seq = 0
while True:
    try:
        _fd = os.open(os.path.join(@LOG@, "%06d" % (_seq,)),
                      os.O_WRONLY | os.O_CREAT | os.O_EXCL
                      | getattr(os, "O_BINARY", 0))
        break
    except FileExistsError:
        _seq += 1
os.write(_fd, (" ".join(sys.argv[1:]) + "\n").encode("utf-8"))
os.close(_fd)
'''


def _with_call_record(sweep, log):
    """The fake `sweep` source with its `@RECORD@` line the call recorder
    over the log directory `log`."""
    return sweep.replace("@RECORD@", _CALL_RECORD.strip("\n")).replace(
        "@LOG@", repr(log))


# The fake sweep a per-suite base is measured with: it runs the suites it is
# handed, or every `tests/test_*.py` when handed none, prints each failing
# suite's output under the selftest sweep's `--- <path>: exited 1 ---` header
# and its own `FAIL` line, then its summary - and records the paths it was
# handed in a log OUTSIDE the tree (`_CALL_RECORD`), one line per call, so what
# RAN is read off the runner itself. A suite prints
# `gate-out/<stem>.<side>.txt`, the side `base` while `pkg/core.py` holds the
# committed text, and fails on a FAIL line; `gate-out/die.<side>` makes the
# runner die before it names a suite.
_PER_SUITE_SWEEP = r'''
import glob, os, subprocess, sys
with open("pkg/core.py", encoding="utf-8") as fh:
    side = "base" if fh.read() == "X = 1\n" else "task"
@RECORD@
if os.path.exists("gate-out/die.%s" % (side,)):
    sys.stdout.write("the runner died before it named a suite\n")
    raise SystemExit(1)
paths = sys.argv[1:] or sorted(glob.glob("tests/test_*.py"))
blocks, tail, cases = [], [], 0
for path in paths:
    out = subprocess.run([sys.executable, path], stdout=subprocess.PIPE,
                         universal_newlines=True).stdout
    cases += out.count("PASS ") + out.count("FAIL ")
    if "FAIL " in out:
        blocks.append("--- %s: exited 1 ---\n%s" % (path, out))
        tail.append("FAIL  %s: exited 1\n" % (path,))
sys.stdout.write("".join(blocks) + "\n" + "".join(tail)
                 + "%d/%d files ok, 0 migrated to tests/, %d cases\n"
                 % (len(paths) - len(tail), len(paths), cases))
raise SystemExit(1 if tail else 0)
'''

# A suite of the per-suite fixture: it prints its side's output file.
_PER_SUITE_SUITE = r'''
import sys
with open("pkg/core.py", encoding="utf-8") as fh:
    side = "base" if fh.read() == "X = 1\n" else "task"
with open("gate-out/@STEM@.%s.txt" % (side,), encoding="utf-8") as fh:
    text = fh.read()
sys.stdout.write(text)
raise SystemExit(1 if "FAIL " in text else 0)
'''

_PS_SUITES = ("tests/test_t.py", "tests/test_u.py", "tests/test_v.py")


def _ps_output(fails):
    """A suite's output failing each case of `fails`, or passing one."""
    lines = ["PASS ok1 a case that passes"] + [
        "FAIL %s a case that fails" % (case,) for case in fails]
    return "%s\n%s\n" % ("\n".join(lines), (
        "SELFTEST FAILED: 1/%d cases passed" % (len(lines),)) if fails
        else "1/1 cases passed")


def _ps_repo(prefix, base_fails=None, die_at_task=False, plan_entry=False,
             joined=False):
    """`(root, mpath, log)` - a committed one-task plan whose task gate is the
    build key `selftests`, the bare form of the plan's recorded spelling
    `python3 tools/sweep.py {paths}`, over three suites. `base_fails` maps a
    suite to the cases it fails at the committed base; every suite passes in
    the task's tree until `_ps_task_red` says otherwise. `log` is the sweep's
    call log, outside the tree. `die_at_task` makes the runner name no suite
    in the task's tree. `plan_entry` adds the build key `plan`, a check that
    reads the plan file, to the task's gate after `selftests` - an entry
    naming a path the reuse identity leaves out. `joined` makes the task's
    gate the recorded spelling over `tests/test_t.py` alone, with a related
    listing naming the other two suites, so the run is one step joining the
    declared entry and the affected suites over all three paths."""
    log = os.path.join(_harness.fixture_root("rtg-per-suite-log-"), "calls")
    root = _harness.fixture_root(prefix)
    for sub in (("docs", "audit", "phases"), (".claude",), ("tools",),
                ("tests",), ("pkg",), ("gate-out",)):
        os.makedirs(os.path.join(root, *sub))
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    sweep = "python3 tools/sweep.py"
    build = {"selftests": sweep}
    gate = ["selftests"]
    if plan_entry:
        build["plan"] = "python3 tools/plan.py docs/audit/audit-plan.json"
        gate.append("plan")
    derived = {"spelling": sweep + " {paths}",
               "verifiedOn": {"command": "echo v1", "answer": "v1"}}
    if joined:
        gate = [sweep + " tests/test_t.py"]
        derived["listing"] = {"related": "printf '%s\\n' tests/test_u.py "
                                         "tests/test_v.py # {paths}"}
    files = [
        (".claude/audit.config.json",
         json.dumps({"manifestPath": "docs/audit/audit-plan.json"})),
        ("tools/plan.py", "import json, sys\nwith open(sys.argv[1]) as fh:\n"
                          "    json.load(fh)\n"),
        ("docs/audit/audit-plan.json", json.dumps(
            {"meta": {"version": 3, "buildCommands": build,
                      "phaseGate": {"derived": derived}},
             "phases": [{"id": "P1", "title": "one",
                         "shard": "phases/P1.json"}]})),
        ("docs/audit/phases/P1.json", json.dumps(
            {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": ["selftests"], "tasks": [
                 {"id": "P1.1", "title": "the work", "status": "in_progress",
                  "files": ["pkg/core.py"],
                  "tests": {"mode": "regression", "gate": gate}}]})),
        ("tools/sweep.py", _with_call_record(_PER_SUITE_SWEEP, log)),
        ("pkg/__init__.py", ""), ("pkg/core.py", "X = 1\n"),
        (".gitignore", "__pycache__/\n")]
    for suite in _PS_SUITES:
        stem = suite.split("/")[-1][:-3]
        files.append((suite, _PER_SUITE_SUITE.replace("@STEM@", stem)))
        files.append(("gate-out/%s.base.txt" % (stem,),
                      _ps_output((base_fails or {}).get(suite, ()))))
        files.append(("gate-out/%s.task.txt" % (stem,), _ps_output(())))
    if die_at_task:
        files.append(("gate-out/die.task", ""))
    for rel, body in files:
        with open(os.path.join(root, *rel.split("/")), "w",
                  newline="\n") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    with open(os.path.join(root, "pkg", "core.py"), "w", newline="\n") as fh:
        fh.write("X = 2\n")
    return root, mpath, log


def _ps_task_red(root, mpath, task_fails):
    """Record P1.1's gate, run afresh, with each suite of `task_fails` failing
    its cases in the task's tree (every other suite passing): the newest task
    row."""
    for suite in _PS_SUITES:
        stem = suite.split("/")[-1][:-3]
        with open(os.path.join(root, "gate-out", "%s.task.txt" % (stem,)),
                  "w", newline="\n") as fh:
            fh.write(_ps_output(task_fails.get(suite, ())))
    # A red of the same tree as an earlier one would repeat its verdict with
    # nothing run, and a repeat is no red a base is asked of.
    M.main([mpath, "P1", "--task", "P1.1", "--project-dir", root, "--record",
            "--no-reuse"], out=lambda _line: None)
    rows = [r for r in _ev_io.read_rows(root, manifest_path=mpath)["rows"]
            if r.get("taskId") == "P1.1"
            and r.get("scope") != _ev_io.BASE_SCOPE]
    return _ev_io.newest_row(rows) or {}


def _ps_lines(path):
    """The lines of one record file, their ends stripped."""
    with open(path, encoding="utf-8") as fh:
        return [ln.rstrip("\r\n") for ln in fh]


def _ps_record_files(log):
    """The files the sweep's call log is kept in, in the order written."""
    if os.path.isdir(log):
        return [os.path.join(log, name) for name in sorted(os.listdir(log))]
    return [log] if os.path.exists(log) else []


def _ps_calls(log):
    """The sweep's calls so far, one string of handed paths each."""
    return [ln for path in _ps_record_files(log) for ln in _ps_lines(path)]


def _ps_answered(root, mpath, log, row):
    """`(calls, exit, answer)` of `--base-of` the run `row`: the calls the
    sweep took during it alone."""
    before = len(_ps_calls(log))
    code, answer, _lines = _base_of_answer(root, mpath, row.get("runId"))
    return _ps_calls(log)[before:], code, answer


def _ps_said(answered):
    """`(calls, exit, kept, verdict, atBase)` of one `_ps_answered`."""
    calls, code, answer = answered
    reading = answer.get(_ev_io.BASE_RED_KEY) or {}
    return (calls, code, answer.get("kept"), reading.get("verdict"),
            reading.get("atBase"))


def _ps_remove(root, log):
    """Remove a per-suite fixture and the directory of its call log."""
    _harness.remove_tree(root)
    _harness.remove_tree(os.path.dirname(log))


def _base_per_suite_cases(check):
    """`--base-of` a red DECLARED step in the bare form of the plan's
    recorded spelling measures only the suites the red named: the spelling
    over those suites, recorded under the per-suite base step's name, read
    against the red case by case, and kept on the plan so a later red at the
    same commit naming one of them runs nothing - while a suite no kept base
    ran is measured on its own. A red naming no suite runs the whole step."""
    step = "selftests"
    t_only = _ev_io.base_suites_step_name(step, ["tests/test_t.py"])
    sweep = "python3 tools/sweep.py"

    # One suite red in the task's tree, green at base: introduced, and only
    # that suite run.
    root, mpath, log = _ps_repo("rtg-ps-one-")
    try:
        red = _ps_task_red(root, mpath, {"tests/test_t.py": ("c1",)})
        red_step = ([s for s in red.get("steps") or []
                     if s.get("name") == step] or [{}])[0]
        calls, code, answer = _ps_answered(root, mpath, log, red)
        commands, _pub, left = M.base_commands(red, _mio_load(mpath), "P1",
                                               root)
    finally:
        _ps_remove(root, log)
    reading = answer.get(_ev_io.BASE_RED_KEY) or {}
    check("bps1 RED-FIRST: A RED DECLARED STEP NAMING ONE SUITE IS MEASURED AT "
          "ITS BASE OVER THAT SUITE ALONE: `--base-of` hands the runner "
          "tests/test_t.py and nothing else, the step it records is the "
          "per-suite base step running the spelling over that suite, and the "
          "suite green at base is read introduced: red step %r / calls %r / "
          "exit %r / answer %r / commands %r / left %r"
          % (red_step.get("failingSuites"), calls, code,
             (answer.get("steps"), answer.get("notRun"), reading),
             commands, left),
          red_step.get("failingSuites") == ["tests/test_t.py"]
          and calls == ["tests/test_t.py"] and code == M.E_OK
          and [s.get("name") for s in answer.get("steps") or []] == [t_only]
          and commands == [(t_only, sweep + " tests/test_t.py")]
          and left == [] and answer.get("notRun") == []
          and reading.get("verdict") == "introduced"
          and reading.get("introduced") == ["tests/test_t.py"]
          and reading.get("atBase") == [] and reading.get("unknown") == [])

    # Two suites red; at base one fails the SAME case, the other a DIFFERENT
    # one: read case by case, one at base and one introduced.
    root, mpath, log = _ps_repo("rtg-ps-cases-", base_fails={
        "tests/test_t.py": ("c1",), "tests/test_u.py": ("c9",)})
    try:
        red = _ps_task_red(root, mpath, {"tests/test_t.py": ("c1",),
                                         "tests/test_u.py": ("c1",)})
        calls, code, answer = _ps_answered(root, mpath, log, red)
    finally:
        _ps_remove(root, log)
    reading = answer.get(_ev_io.BASE_RED_KEY) or {}
    both = _ev_io.base_suites_step_name(step, ["tests/test_t.py",
                                               "tests/test_u.py"])
    check("bps2 READ CASE BY CASE: a red naming two suites runs those two at "
          "its base in one call, and the suite failing the same case there is "
          "at base while the one failing only another case is introduced: "
          "calls %r / exit %r / steps %r / reading %r"
          % (calls, code, [s.get("name") for s in answer.get("steps") or []],
             reading),
          calls == ["tests/test_t.py tests/test_u.py"] and code == M.E_OK
          and [s.get("name") for s in answer.get("steps") or []] == [both]
          and reading.get("verdict") == "introduced"
          and reading.get("atBase") == ["tests/test_t.py"]
          and reading.get("introduced") == ["tests/test_u.py"])

    # The runner named no suite: the whole step runs at base.
    root, mpath, log = _ps_repo("rtg-ps-unnamed-", die_at_task=True)
    try:
        red = _ps_task_red(root, mpath, {})
        calls, code, answer = _ps_answered(root, mpath, log, red)
    finally:
        _ps_remove(root, log)
    check("bps3 THE FALLBACK: a red declared step whose runner named no "
          "failing suite is measured whole at its base - the runner handed no "
          "path, the step recorded under its own name: red %r / calls %r / "
          "exit %r / steps %r"
          % ((red.get("status"), [s.get("failingSuites")
                                  for s in red.get("steps") or []]),
             calls, code, [s.get("name") for s in answer.get("steps") or []]),
          red.get("status") == "failed" and calls == [""]
          and [s.get("name") for s in answer.get("steps") or []] == [step])

    # Kept on the plan: the same red answered from the kept base with the
    # ledger gone; a red naming another suite measures that suite alone; a
    # third suite's base evicts the oldest, which a later red measures again.
    # Every red is red at base too: a base measured for another red charges
    # nothing to the task when the red's tree held the recorder's writes
    # (`uncarried`), so only a red at base is answered from a kept base.
    root, mpath, log = _ps_repo("rtg-ps-kept-", base_fails=dict(
        (suite, ("c1",)) for suite in _PS_SUITES))
    evidence = os.path.join(root, "docs", "audit", "evidence")
    seen = {}
    try:
        for key, suite, gone in (("t", "tests/test_t.py", True),
                                 ("t2", "tests/test_t.py", False),
                                 ("u", "tests/test_u.py", False),
                                 ("v", "tests/test_v.py", True),
                                 ("u2", "tests/test_u.py", False),
                                 ("t3", "tests/test_t.py", False)):
            red = _ps_task_red(root, mpath, {suite: ("c1",)})
            seen[key] = _ps_answered(root, mpath, log, red)
            if gone:
                _harness.remove_tree(evidence)
    finally:
        _ps_remove(root, log)
    said = dict((k, _ps_said(v)) for k, v in seen.items())
    first_run = seen["t"][2].get("runId")
    check("bps4 A KEPT PER-SUITE BASE ANSWERS THE SAME RED, AND ONLY ITS OWN "
          "SUITES: the same red at the same commit, the ledger gone, runs "
          "nothing and is answered from the base kept for the first, with the "
          "first's verdict; a red naming another suite runs that suite alone: "
          "t %r / again %r / u %r" % (said["t"], said["t2"], said["u"]),
          said["t"][:2] == (["tests/test_t.py"], M.E_OK)
          and said["t"][3:] == ("base-only", ["tests/test_t.py"])
          and said["t2"] == ([], M.E_OK, first_run, "base-only",
                             ["tests/test_t.py"]) and first_run is not None
          and said["u"][:3] == (["tests/test_u.py"], M.E_OK, None)
          and said["u"][3:] == ("base-only", ["tests/test_u.py"]))
    check("bps5 EVICTION KEEPS THE NEWEST RUNS, AND AN EVICTED SUITE COSTS ONE "
          "SUITE: with a third suite's base kept, the oldest per-suite base is "
          "gone from the plan, so a red naming its suite is measured again - "
          "that suite alone - while the suite a kept base still ran is "
          "answered with nothing run: v %r / u again %r / t again %r"
          % (said["v"], said["u2"], said["t3"]),
          said["v"][:3] == (["tests/test_v.py"], M.E_OK, None)
          and said["u2"][0] == []
          and said["u2"][2] == seen["u"][2].get("runId") is not None
          and said["u2"][3:] == ("base-only", ["tests/test_u.py"])
          and said["t3"][:3] == (["tests/test_t.py"], M.E_OK, None)
          and said["t3"][3:] == ("base-only", ["tests/test_t.py"]))

    # Unit readings of the fallbacks, over a red row nothing runs: a cut
    # suite list, and a suite naming no file of the base tree.
    root, mpath, log = _ps_repo("rtg-ps-fallback-")
    try:
        plan = _mio_load(mpath)
        named_basis = "the runner %s these suites" % (_ev_io.NAMED_FAILING,)
        red_step = {"name": step, "exit": 1, "command": sweep,
                    "failingSuites": ["tests/test_t.py"],
                    "failingSuitesBasis": named_basis}

        def spelled(**changes):
            red = {"steps": [dict(red_step, **changes)]}
            return M.base_commands(red, plan, "P1", root)[0]
        cut = spelled(failingSuitesBasis="%s; %s" % (named_basis,
                                                     _ev_io.LIST_CUT))
        relative = spelled(failingSuites=["test_t.py"])
        missing = spelled(failingSuites=["tests/test_gone.py"])
        named = spelled()
        other = spelled(name="lint", command=sweep + " -x")
    finally:
        _ps_remove(root, log)
    whole = [(step, sweep)]
    check("bps6 THE FALLBACKS ARE THE WHOLE STEP: a red whose suite list was "
          "cut, or naming a suite that is no file of the base tree, is spelled "
          "as the step itself; the allow twin, a named suite that is one, is "
          "spelled over it; and a declared step not in the bare form of the "
          "recorded spelling runs as recorded: cut %r / relative %r / "
          "missing %r / named %r / other %r"
          % (cut, relative, missing, named, other),
          cut == whole and relative == whole and missing == whole
          and named == [(t_only, sweep + " tests/test_t.py")]
          and other == [("lint", sweep + " -x")])


def _per_suite_reading_cases(check):
    """The reading half, over rows built in memory: a red declared step is read
    suite by suite against the per-suite base steps of its commit - each suite
    by the base step that ran it, two runs together answering a red naming the
    suites of both - and a suite no per-suite base step ran is compared with
    nothing. A reading that took several runs names them all, and a suite is
    charged to the task only when every one of them carried the recorder's
    writes the red's tree held."""
    repo = _mini_repo("rtg-ps-reading-")
    head, sweep = "c0ffee12", "python3 tools/sweep.py"
    clean_digest, clean_basis = _tree_stamp.dirty_digest([])
    s_t, s_u, s_v = _PS_SUITES
    fail = ("FAIL c1 a case that fails",)
    runs_key = getattr(M, "BASE_RUNS_READ_KEY", "runs")

    def _res(name, command, fails):
        return M.run_gate(repo, [(name, command)], runner=lambda _p, _c, _t=None: (
            1 if fails else 0, sweep_red(fails), {}))

    def _base(run_id, ts, suites, fails, base_of):
        name = _ev_io.base_suites_step_name("selftests", suites)
        command = "%s %s" % (sweep, " ".join(suites))
        row = _ev_io.row_for(repo, _res(name, command, fails), _ev_io.BASE_SCOPE,
                             {}, {"runId": run_id, "ts": ts},
                             published=[command])
        row["testedState"] = dict(row.get("testedState") or {}, head=head,
                                  dirtyDigest=clean_digest,
                                  dirtyBasis=clean_basis)
        row[_ev_io.BASE_OF_KEY] = base_of
        return row

    def _reading(suites, bases, held=True):
        red = dict(_res("selftests", sweep, dict((s, fail) for s in suites)),
                   testedState={"head": head}, runId="r-red")
        red[M.RECORDER_HELD_KEY] = held
        return M.base_reading(red, "P1.1", lambda: list(bases)) or {}

    try:
        at_t = _base("r-a", "2026-11-26T10:00:00Z", [s_t], {s_t: fail}, "r-red")
        green_u = _base("r-b", "2026-11-26T11:00:00Z", [s_u], {}, "r-red")
        both = _reading([s_t, s_u], [at_t, green_u])
        lone = _reading([s_t, s_v], [at_t])
        # The run measured for another red is the OLDER one, so a reading
        # that asked only the run it names - the newest - would charge it.
        other_u = _base("r-c", "2026-11-26T09:00:00Z", [s_u], {}, "r-other")
        moved = _reading([s_t, s_u], [at_t, other_u])
        bare = _reading([s_t, s_u], [at_t, other_u], held=False)
    finally:
        _harness.remove_tree(repo)
    check("bps7 RED-FIRST: TWO PER-SUITE BASES AT ONE COMMIT ANSWER A RED NAMING "
          "THE SUITES OF BOTH, EACH SUITE BY THE STEP THAT RAN IT, AND NEVER "
          "ONE IT DID NOT RUN: the suite red at base in the one run is at base, "
          "the suite green in the other is introduced, the reading names both "
          "runs, the newest as its run; a suite no per-suite step ran is "
          "compared with nothing: %r / %r" % (both, lone),
          both.get("atBase") == [s_t] and both.get("introduced") == [s_u]
          and both.get("unknown") == [] and both.get("verdict") == "introduced"
          and both.get(runs_key) == ["r-a", "r-b"]
          and both.get("run") == "r-b"
          and lone.get("atBase") == [s_t] and lone.get("introduced") == []
          and len(lone.get("unknown") or []) == 1
          and s_v in lone["unknown"][0]
          and lone.get("verdict") == "not-knowable")
    check("bps8 EVERY RUN A READING TOOK IS ASKED WHETHER IT CARRIED THE "
          "RECORDER'S WRITES: the older of two per-suite bases, measured for "
          "another red, charges nothing to a red whose tree held them, naming "
          "that run, while the reading still names the newest as its run; the "
          "twin, a red whose tree held none, is charged as before: %r / %r"
          % (moved, bare),
          moved.get("run") == "r-a"
          and moved.get(runs_key) == ["r-c", "r-a"]
          and moved.get("introduced") == [] and moved.get("atBase") == [s_t]
          and moved.get("verdict") == "not-knowable"
          and moved.get(M.UNCARRIED_KEY) == [s_u]
          and any("r-c" in u and "r-other" in u
                  for u in moved.get("unknown") or [])
          and bare.get("introduced") == [s_u]
          and bare.get("verdict") == "introduced")


def _base_of_derived_cases(check):
    """`--base-of` measures a red DERIVED step at its base: the step's row
    keeps only a digest of its command, so the command is spelled again for
    the suites the step's runner named failing, the way the gate derived it
    (`_affected_tests.entries_for`), and run in the base tree. Where it cannot
    be spelled - the runner named no failing suite, or the plan has no
    path-scoped spelling - the answer names the step in `notRun` with the
    reason."""
    derived = "%srelated: tests/test_other.py" % (_ev_io.DERIVED_STEP_PREFIX,)
    fails = {"tests/test_other.py": ("FAIL c1 a case the base fails too",)}
    red = sweep_red(fails)
    root, mpath, plan, row = _derived_base_repo("rtg-derived-red-", red, red,
                                                gate=_LONE_GATE)
    task_step = ([st for st in row.get("steps") or []
                  if st.get("name") == derived] or [{}])[0]
    code, answer, lines = _base_of_answer(root, mpath, row.get("runId"))
    reading = answer.get(_ev_io.BASE_RED_KEY) or {}
    base_rows = [r for r in _recorded_rows(os.path.join(
        root, "docs", "audit", "evidence")) if r.get("scope") == _ev_io.BASE_SCOPE]
    check("bod1 a red derived step whose failing suite fails the same case at "
          "the base is re-run there through its suites, recorded as a base run, "
          "and read base-only, with nothing left unrun: task step %r / exit %r "
          "/ answer %r / base rows %r"
          % ((task_step.get("exit"), "command" in task_step,
              task_step.get("failingSuites")), code, answer,
             [[st.get("name") for st in r.get("steps") or []]
              for r in base_rows]),
          task_step.get("exit") == 1 and "command" not in task_step
          and code == M.E_OK and answer.get("notRun") == []
          and [st.get("name") for st in answer.get("steps") or []] == [derived]
          and reading.get("verdict") == "base-only"
          and reading.get("atBase") == ["tests/test_other.py"]
          and reading.get("run") == answer.get("runId") is not None
          and len(base_rows) == 1)

    g_root, g_mpath, _gp, g_row = _derived_base_repo(
        "rtg-derived-green-", sweep_red({}), red, gate=_LONE_GATE)
    g_code, g_answer, _gl = _base_of_answer(g_root, g_mpath, g_row.get("runId"))
    g_reading = g_answer.get(_ev_io.BASE_RED_KEY) or {}
    check("bod2 THE TWIN: the same derived step green at the base is re-run "
          "there and read as the task's own red: exit %r / answer %r"
          % (g_code, g_answer),
          g_code == M.E_OK and g_answer.get("notRun") == []
          and g_reading.get("verdict") == "introduced"
          and g_reading.get("introduced") == ["tests/test_other.py"])

    u_root, u_mpath, _up, u_row = _derived_base_repo(
        "rtg-derived-unnamed-", red,
        "the runner died before it named a suite\n", gate=_LONE_GATE)
    u_code, u_answer, u_lines = _base_of_answer(u_root, u_mpath,
                                                u_row.get("runId"))
    not_run = u_answer.get("notRun") or []
    u_base = [r for r in _recorded_rows(os.path.join(
        u_root, "docs", "audit", "evidence")) if r.get("scope") == _ev_io.BASE_SCOPE]
    check("bod3 a red derived step whose runner named no failing suite cannot "
          "be re-run at the base: the JSON answer names it in notRun with that "
          "reason, runs nothing and records no base run: exit %r / answer %r / "
          "lines %r" % (u_code, u_answer, u_lines),
          u_code == M.E_ASK and u_answer.get("steps") == []
          and u_answer.get("runId") is None and u_base == []
          and [n.get("name") for n in not_run] == [derived]
          and "named no failing suite" in str(not_run[0].get("reason")))

    bare = {"meta": {"version": 3,
                     "buildCommands": plan["meta"]["buildCommands"]},
            "phases": [{"id": "P1", "title": "one", "tasks": []}]}
    digest_only = {"name": "selftests", "exit": 1}
    commands, published, left = M.base_commands(
        dict(row, steps=list(row.get("steps") or []) + [digest_only]),
        bare, "P1", root)
    reasons = dict((n.get("name"), str(n.get("reason"))) for n in left)
    check("bod4 a plan with no path-scoped spelling cannot spell a derived "
          "step's suites again, and a declared step whose row keeps a digest "
          "cannot be run either - each is in notRun with its own reason: "
          "%r / %r / %r" % (commands, published, left),
          commands == [] and published == []
          and sorted(reasons) == sorted([derived, "selftests"])
          and "no path-scoped spelling" in reasons.get(derived, "")
          and "digest" in reasons.get("selftests", ""))

    # A runner printing the failing suite relative to its own directory: the
    # step's name spells it from the repository root, and the base run must
    # spell the name's path, the one the derivation at HEAD spelled.
    red_step = dict(task_step, failingSuites=["test_other.py"])
    relative = dict(row, steps=[red_step if st.get("name") == derived else st
                                for st in row.get("steps") or []])
    r_commands, _rp, r_left = M.base_commands(relative, plan, "P1", root)
    spelled = " ".join(cmd for _n, cmd in r_commands)
    check("bod5 a derived step whose runner printed its failing suite relative "
          "to its own directory is spelled at the base from the path the "
          "step's name lists, under the step's own name, with nothing left "
          "unrun: %r / %r" % (r_commands, r_left),
          [n for n, _c in r_commands] == [derived] and r_left == []
          and "tests/test_other.py" in spelled.split())

    stray = dict(task_step, failingSuites=["test_elsewhere.py"])
    unlisted = dict(row, steps=[stray if st.get("name") == derived else st
                                for st in row.get("steps") or []])
    s_commands, _sp, s_left = M.base_commands(unlisted, plan, "P1", root)
    check("bod6 THE TWIN: a failing suite the step's name lists nowhere spells "
          "nothing at the base - the step is in notRun, the reason naming the "
          "suite: %r / %r" % (s_commands, s_left),
          s_commands == [] and [n.get("name") for n in s_left] == [derived]
          and "test_elsewhere.py" in str(s_left[0].get("reason")))


# The fake sweep a joined run is counted with: it runs the suites it is handed,
# or every one when handed none, and records the paths it was handed
# (`_CALL_RECORD`), one line per call - so what RAN is read off the runner
# itself, never off the row the gate writes about it. The log is OUTSIDE the
# tree: a file the runs grow inside it would change the content every identity
# is taken over.
_CALL_LOG_SWEEP = (
    "import glob, os, subprocess, sys\n"
    "paths = sys.argv[1:] or sorted(glob.glob('tests/test_*.py'))\n"
    "@RECORD@\n"
    "bad = [p for p in paths\n"
    "       if subprocess.call([sys.executable, p]) != 0]\n"
    "sys.exit(1 if bad else 0)\n")


def _joined_repo():
    """`(root, mpath, phase, build, own, log)` - a committed one-phase plan
    whose recorded spelling is `python3 tools/sweep.py {paths}`, with a related
    listing naming `tests/test_other.py` and `tests/test_core.py` importing
    `pkg/core.py`. `P1.1`'s one entry is that spelling over
    `tests/test_own.py` (`own`); `P1.2`'s is another runner (`_LONE_GATE`).
    `log` is the sweep's call log, outside the tree."""
    log = os.path.join(_harness.fixture_root("run-test-gate-joined-log-"),
                       "calls")
    root = _harness.fixture_root("run-test-gate-joined-")
    for sub in (("docs", "audit", "phases"), (".claude",), ("tools",),
                ("tests",), ("pkg",)):
        os.makedirs(os.path.join(root, *sub))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    sweep = "python3 tools/sweep.py"
    own = sweep + " tests/test_own.py"
    build = {"selftests": sweep, "lint": "true"}
    with open(mpath, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": build,
                            "phaseGate": {"derived": {
                                "spelling": sweep + " {paths}",
                                "listing": {"related": "printf '%s\\n' "
                                            "tests/test_other.py # {paths}"},
                                "verifiedOn": {"command": "echo v1",
                                               "answer": "v1"}}}},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"}]}, fh)
    files = ["pkg/core.py", "tests/test_own.py"]
    phase = {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": ["selftests", "lint"], "tasks": [
                 {"id": "P1.1", "title": "joined", "status": "in_progress",
                  "files": files,
                  "tests": {"mode": "regression", "gate": [own]}},
                 {"id": "P1.2", "title": "another runner",
                  "status": "in_progress", "files": files,
                  "tests": {"mode": "regression", "gate": [_LONE_GATE]}}]}
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump(phase, fh)
    reach = "import os, sys\nsys.path.insert(0, os.getcwd())\n"
    for rel, body in (("tools/sweep.py", _with_call_record(_CALL_LOG_SWEEP, log)),
                      ("pkg/__init__.py", ""), ("pkg/core.py", "X = 1\n"),
                      ("tests/test_core.py", reach + "import pkg.core\n"),
                      ("tests/test_other.py", "pass\n"),
                      ("tests/test_own.py", "pass\n"),
                      # `tests/test_core.py` imports `pkg.core`, and a bytecode
                      # cache written beside it is content git would report.
                      (".gitignore", "__pycache__/\n")):
        with open(os.path.join(root, rel), "w", newline="\n") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    return root, mpath, phase, build, own, log


def _rf_round(root, mpath, log, task_fails, write=True):
    """`(exit, printed, row, calls)` of one recorded task run of P1.1 in a
    `_ps_repo` fixture, each suite of `task_fails` failing its cases in the
    task's tree and every other passing - a writer round's re-gate. Asked
    with no `--no-reuse`, the way the drive asks a re-gate: each round's
    outputs differ from the last, so no round repeats an earlier verdict.
    `write` False leaves the outputs as the last round left them."""
    for suite in (_PS_SUITES if write else ()):
        stem = suite.split("/")[-1][:-3]
        with open(os.path.join(root, "gate-out", "%s.task.txt" % (stem,)),
                  "w", newline="\n") as fh:
            fh.write(_ps_output(task_fails.get(suite, ())))
    before = len(_ps_calls(log))
    said = []
    code = M.main([mpath, "P1", "--task", "P1.1", "--project-dir", root,
                   "--record"], out=said.append)
    rows = [r for r in _ev_io.read_rows(root, manifest_path=mpath)["rows"]
            if r.get("taskId") == "P1.1"
            and r.get("scope") != _ev_io.BASE_SCOPE]
    return (code, "\n".join(str(s) for s in said),
            _ev_io.newest_row(rows) or {}, _ps_calls(log)[before:])


def _rf_play(prefix, rounds, **fixture):
    """The `_rf_round` of each `task_fails` in `rounds`, in order, over one
    fresh `_ps_repo` - and the plan, read before the fixture goes."""
    root, mpath, log = _ps_repo(prefix, **fixture)
    try:
        played = [_rf_round(root, mpath, log, fails) for fails in rounds]
        return played, _mio_load(mpath), root
    finally:
        _ps_remove(root, log)


def _rf_stage_calls(calls, suite):
    """Whether a stopped re-gate's runner `calls` are the red-first stage's
    one call over `suite` and, at most, the gate's whole step started beside
    it - torn down or set aside, which its row says, never run twice. Where
    the stage runs ahead the gate's step is never started; `rfa1` holds that
    to exactly the one call."""
    return (calls.count(suite) == 1 and len(calls) <= 2
            and all(call in (suite, "") for call in calls))


def _red_first_cases(check):
    """A re-gate after a writer round runs the previous round's red suites
    as a stage of their own, in the same run: red there stops the gate -
    recorded red, every gate step named as not run - and green there leaves
    the gate's verdict, measured, its own. A stopped run never vouches for
    more than it ran."""
    prefix = getattr(M, "RED_FIRST_PREFIX", None)
    step = "selftests"
    sweep = "python3 tools/sweep.py"
    t_only = _ev_io.base_suites_step_name(step, ["tests/test_t.py"])
    staged = None if prefix is None else prefix + t_only

    # Round one red on t; the writer's round leaves t red (another case).
    played, plan, _root = _rf_play("rtg-rf-stop-", (
        {"tests/test_t.py": ("c1",)}, {"tests/test_t.py": ("c2",)}))
    (c1, _t1, r1, k1), (c2, t2, r2, k2) = played
    steps = r2.get("steps") or []
    names = [s.get("name") for s in steps]
    unrun = steps[1] if len(steps) > 1 else {}
    check("rf1 RED-FIRST: A RE-GATE AFTER A RED RUNS LAST ROUND'S RED SUITE "
          "AS ITS OWN STAGE, AND ITS RED STOPS THE GATE: the runner is handed "
          "tests/test_t.py alone once, and never the whole step twice - the "
          "bare step cannot be spelled without it; the row is red, its "
          "first step the red-first step over that suite, and the gate's own "
          "step is recorded by name as not run - no exit, could-not-run, a "
          "basis saying the red-first stage stopped it: first %r / exit %r / "
          "status %r / calls %r / steps %r"
          % ((c1, r1.get("status"), k1), c2, r2.get("status"), k2, steps),
          staged is not None and c1 == M.E_FAIL and k1 == [""]
          and c2 == M.E_FAIL and r2.get("status") == "failed"
          and _rf_stage_calls(k2, "tests/test_t.py")
          and names == [staged, step]
          and steps[0].get("exit") == 1
          and steps[0].get("failingSuites") == ["tests/test_t.py"]
          and unrun.get("exit") is None
          and unrun.get("outcome") == M.CANNOT_RUN
          and "not run" in str(unrun.get("outcomeBasis"))
          and "red-first" in str(unrun.get("outcomeBasis")))
    check("rf2 ...AND A STOPPED RUN VOUCHES FOR NO MORE THAN IT RAN: the only "
          "failed step is the red-first one, the row is a measurement rather "
          "than a repeat, the red-first command is kept verbatim so its base "
          "runs it again as it ran, and the printed run names the step it did "
          "not run: failed %r / source %r / command %r / base %r / printed %r"
          % (r2.get("failed"), r2.get(_ev_io.VERDICT_SOURCE),
             steps[0].get("command") if steps else None,
             M.base_commands(r2, plan, "P1", _root)[0] if staged else None,
             [ln for ln in t2.splitlines() if "not run" in ln]),
          staged is not None and r2.get("failed") == [staged]
          and r2.get(_ev_io.VERDICT_SOURCE) is None
          and (steps[0].get("command") if steps else None)
          == sweep + " tests/test_t.py"
          and M.base_commands(r2, plan, "P1", _root)[0]
          == [(staged, sweep + " tests/test_t.py")]
          and any("not run" in ln and step in ln for ln in t2.splitlines()))
    stopped_names = [s.get("name") for s in steps]
    pre = _ev_io.PRE_GATE_STEP
    check("rf2b ...AND ITS DECLARED GATE IS THE PLAN'S: a stopped row's "
          "red-first step is no entry of the gate the task declares, so "
          "`declared_steps` skips it as it skips the pre-gate, with and "
          "without one: stopped %r / with pre-gate %r / two stage steps %r"
          % (_ev_io.declared_steps(stopped_names),
             _ev_io.declared_steps([pre] + stopped_names),
             _ev_io.declared_steps([pre, staged, staged + "2", step])),
          staged is not None and stopped_names == [staged, step]
          and _ev_io.declared_steps(stopped_names) == ([step], 0)
          and _ev_io.declared_steps([pre] + stopped_names) == ([step], 0)
          and _ev_io.declared_steps([pre, staged, staged + "2", step])
          == ([step], 0))
    # ALLOW, the over-fire direction: only a name spelled with the reserved
    # prefix is the stage's, and only at the head - a declared entry that
    # merely mentions red-first, or one that follows a gate step, is still
    # the gate's.
    check("rf2c ALLOW: a declared entry that only mentions red-first, and a "
          "red-first-spelled name AFTER a gate step, are not skipped: %r / %r"
          % (_ev_io.declared_steps(["red-first-lint", step]),
             _ev_io.declared_steps([step, "red-first/x"])),
          _ev_io.declared_steps(["red-first-lint", step])
          == (["red-first-lint", step], 0)
          and _ev_io.declared_steps([step, "red-first/x"])
          == ([step, "red-first/x"], 0))

    # Round one red on t; the writer's round turns it green.
    played, _plan, _root = _rf_play("rtg-rf-green-", (
        {"tests/test_t.py": ("c1",)}, {}))
    (_c1, _t1, _r1, _k1), (c2, t2, r2, k2) = played
    steps = r2.get("steps") or []
    names = [s.get("name") for s in steps]
    check("rf3 GREEN RED-FIRST RUNS THE WHOLE GATE, MEASURED: last round's red "
          "suite runs first and alone, then the whole step; the row is green, "
          "its steps the declared gate's and nothing else - so the declared "
          "gate it binds is the plan's - and it is no repeat: exit %r / "
          "status %r / calls %r / steps %r / source %r / declared %r"
          % (c2, r2.get("status"), k2, names, r2.get(_ev_io.VERDICT_SOURCE),
             _ev_io.declared_steps(names)[0]),
          staged is not None and c2 == M.E_OK
          and r2.get("status") == "passed"
          and sorted(k2) == ["", "tests/test_t.py"] and names == [step]
          and steps[0].get("exit") == 0
          and r2.get(_ev_io.VERDICT_SOURCE) is None
          and _ev_io.declared_steps(names)[0] == [step]
          and "red-first" in t2)

    # No red before: nothing runs first; a green before: nothing runs first.
    played, _plan, _root = _rf_play("rtg-rf-none-", ({}, {"tests/test_u.py":
                                                         ("c1",)}))
    (c1, t1, r1, k1), (c2, _t2, r2, k2) = played
    check("rf4 ALLOW: WITH NO RED BEFORE IT, A RUN TAKES NO RED-FIRST STAGE - "
          "the first run and the run after a green each hand the runner the "
          "whole step once, nothing named red-first: first %r / after green "
          "%r" % ((c1, k1, [s.get("name") for s in r1.get("steps") or []]),
                  (c2, k2, [s.get("name") for s in r2.get("steps") or []])),
          c1 == M.E_OK and k1 == [""] and "red-first" not in t1
          and [s.get("name") for s in r1.get("steps") or []] == [step]
          and c2 == M.E_FAIL and k2 == [""]
          and [s.get("name") for s in r2.get("steps") or []] == [step])

    # A red whose runner named no suite: nothing to run first.
    root, mpath, log = _ps_repo("rtg-rf-unnamed-", die_at_task=True)
    try:
        _c, _t, unnamed, _k = _rf_round(root, mpath, log, {})
        os.remove(os.path.join(root, "gate-out", "die.task"))
        c2, _t2, r2, k2 = _rf_round(root, mpath, log,
                                    {"tests/test_u.py": ("c1",)})
    finally:
        _ps_remove(root, log)
    check("rf5 ALLOW: A RED NAMING NO SUITE HAS NO SUITE TO RUN FIRST, so the "
          "next run is the whole gate once: red %r / then %r"
          % (unnamed.get("status"), (c2, k2, [s.get("name") for s in
                                              r2.get("steps") or []])),
          unnamed.get("status") == "failed" and c2 == M.E_FAIL
          and k2 == [""]
          and [s.get("name") for s in r2.get("steps") or []] == [step])

    # Three rounds: the second stopped on t, the third runs the same step
    # first again, under the same name.
    played, _plan, _root = _rf_play("rtg-rf-third-", (
        {"tests/test_t.py": ("c1",)}, {"tests/test_t.py": ("c2",)},
        {"tests/test_t.py": ("c3",)}))
    (_c1, _t1, _r1, _k1), (_c2, _t2, r2, _k2), (c3, _t3, r3, k3) = played
    check("rf6 A STOPPED RUN'S RED IS LAST ROUND'S RED: the round after it "
          "runs the same red-first step first, under the same name - never "
          "the prefix twice - and stops on it again: %r / %r"
          % ([s.get("name") for s in r2.get("steps") or []],
             (c3, k3, [s.get("name") for s in r3.get("steps") or []])),
          staged is not None and c3 == M.E_FAIL
          and _rf_stage_calls(k3, "tests/test_t.py")
          and [s.get("name") for s in r3.get("steps") or []]
          == [staged, step])

    # The same tree again but for the plan, which the first round's record
    # rewrote and the identity leaves out: an entry reading it makes the
    # rest of the gate a part repeat - unless last round was red.
    root, mpath, log = _ps_repo("rtg-rf-part-", plan_entry=True)
    try:
        g1 = _rf_round(root, mpath, log, {})
        g2 = _rf_round(root, mpath, log, {}, write=False)
        _rf_round(root, mpath, log, {"tests/test_t.py": ("c1",)})
        c4, t4, r4, k4 = _rf_round(root, mpath, log, {}, write=False)
    finally:
        _ps_remove(root, log)
    check("rf7 A RUN AFTER A RED REPEATS NO PART OF AN EARLIER RUN: the allow "
          "twin first - after a green, the plan alone changed, the gate's "
          "`selftests` is repeated and only the plan check runs - then after "
          "a red on the same bytes, last round's red suite runs first and "
          "stops the gate, measured, nothing repeated, and the run says it "
          "measured rather than repeated: twin %r / after red %r"
          % ((g1[3], g2[3], g2[2].get(_ev_io.VERDICT_SOURCE)),
             (c4, k4, r4.get(_ev_io.VERDICT_SOURCE),
              [s.get("name") for s in r4.get("steps") or []])),
          staged is not None and g1[3] == [""] and g2[3] == []
          and g2[2].get(_ev_io.VERDICT_SOURCE) == _ev_io.PART_REUSED
          and c4 == M.E_FAIL and _rf_stage_calls(k4, "tests/test_t.py")
          and r4.get(_ev_io.VERDICT_SOURCE) is None
          and [s.get("name") for s in r4.get("steps") or []]
          == [staged, step, "plan"]
          and "measured again rather than repeated" in t4)

    # Unit readings over red rows nothing runs: which red steps the stage
    # takes, and which it leaves in their place in the gate.
    root, mpath, log = _ps_repo("rtg-rf-which-")
    try:
        plan = _mio_load(mpath)
        named_basis = "the runner %s these suites" % (_ev_io.NAMED_FAILING,)
        bare = {"name": step, "exit": 1, "command": sweep,
                "failingSuites": ["tests/test_t.py"],
                "failingSuitesBasis": named_basis}

        def stage_of(*steps, **row):
            red = dict({"runId": "r-red", "taskId": "P1.1", "phaseId": "P1",
                        "scope": "task", "status": "failed",
                        "ts": "2026-11-27T10:00:00Z",
                        "steps": list(steps)}, **row)
            return M.red_first_stage([red], plan, "P1", "P1.1", root)
        taken = stage_of(bare)
        whole = stage_of(dict(bare, name="lint", command=sweep + " -x"))
        pre = stage_of(dict(bare, name=_ev_io.PRE_GATE_STEP,
                            command="python3 pre.py"))
        other = stage_of(bare, taskId="P1.2")
        green = stage_of(dict(bare, exit=0), status="passed")
    finally:
        _ps_remove(root, log)
    check("rf8 WHICH REDS RUN FIRST: a red step in the bare form of the "
          "recorded spelling is taken over its named suites; one only the "
          "whole step can run stays in its place in the gate and is said; a "
          "red pre-gate, another task's red and a green run take no stage: "
          "taken %r / whole %r / pre %r / other %r / green %r"
          % (taken, whole, pre, other, green),
          staged is not None
          and taken[0] == [(staged, sweep + " tests/test_t.py")]
          and whole[0] == [] and any("lint runs in its place" in ln
                                     for ln in whole[1])
          and pre == ([], []) and other == ([], []) and green == ([], []))


def _red_first_unit_cases(check):
    """`run_gate`'s red-first stage over a scripted runner: run after the
    pre-gate - ahead of the gate unless told it may run beside it; a red
    there records every gate step as not run; green there leaves `steps` the
    gate's own, the stage on `redFirstStage`. The calls are compared as a
    multiset, so these cases hold in either order; `rfa6` pins the order."""
    prefix = getattr(M, "RED_FIRST_PREFIX", None)
    if prefix is None:
        check("rfu1 the runner names a red-first prefix", False,
              "RED_FIRST_PREFIX is missing")
        return
    tmp = _mini_repo("rtg-rf-unit-")
    stage = [(prefix + "unit", "run-first")]
    try:
        calls = []
        red = M.run_gate(tmp, [("unit", "run-unit"), ("lint", "run-lint")],
                         runner=_scripted({"run-first": (1, "FAIL x\n"),
                                           "run-unit": (0, "ok\n"),
                                           "run-lint": (0, "ok\n")}, calls),
                         red_first=stage)
        green_calls = []
        green = M.run_gate(tmp, [("unit", "run-unit")],
                           runner=_scripted({"run-first": (0, "ok\n"),
                                             "run-unit": (0, "ok\n"),
                                             "run-pre": (0, "ok\n")},
                                            green_calls),
                           red_first=stage,
                           pre_gate=(_ev_io.PRE_GATE_STEP, "run-pre", None))
        pre_calls = []
        pre_red = M.run_gate(tmp, [("unit", "run-unit")],
                             runner=_scripted({"run-first": (0, "ok\n"),
                                               "run-unit": (0, "ok\n"),
                                               "run-pre": (1, "bad\n")},
                                              pre_calls),
                             red_first=stage,
                             pre_gate=(_ev_io.PRE_GATE_STEP, "run-pre", None))
    finally:
        _harness.remove_tree(tmp)
    steps = red.get("steps") or []
    check("rfu1 A RED RED-FIRST STEP STOPS THE GATE: the runner is handed the "
          "red-first command once - a gate step it raced, where it runs "
          "beside, is set aside, its answer not counted - the run is failed "
          "on it and on nothing "
          "else, and each gate step is recorded under its own name as not "
          "run, its `stoppedBy` the red-first step: calls %r / status %r / "
          "failed %r / steps %r"
          % (calls, red.get("status"), red.get("failed"), steps),
          calls.count("run-first") == 1
          and set(calls) <= set(["run-first", "run-unit", "run-lint"])
          and red.get("status") == "failed"
          and red.get("failed") == [prefix + "unit"]
          and [s.get("name") for s in steps] == [prefix + "unit", "unit",
                                                 "lint"]
          and all(s.get("exit") is None and s.get("outcome") == M.CANNOT_RUN
                  and s.get("stoppedBy") == prefix + "unit"
                  for s in steps[1:])
          and red.get("redFirstStage") == [])
    check("rfu2 GREEN RED-FIRST IS NO STEP OF THE GATE: run after the pre-gate "
          "and with the gate, it leaves `steps` the pre-gate and the gate's "
          "own, and is carried on `redFirstStage` as it ran: calls %r / steps %r / "
          "redFirstStage %r / status %r"
          % (green_calls, [s.get("name") for s in green.get("steps") or []],
             [(s.get("name"), s.get("exit"))
              for s in green.get("redFirstStage") or []], green.get("status")),
          green_calls[:1] == ["run-pre"]
          and sorted(green_calls[1:]) == ["run-first", "run-unit"]
          and [s.get("name") for s in green.get("steps") or []]
          == [_ev_io.PRE_GATE_STEP, "unit"]
          and [(s.get("name"), s.get("exit"))
               for s in green.get("redFirstStage") or []]
          == [(prefix + "unit", 0)]
          and green.get("status") == "passed")
    check("rfu3 A RED PRE-GATE STOPS THE RED-FIRST STAGE TOO: nothing after "
          "the pre-gate is started, and the red-first step is named as not "
          "run beside the gate's: calls %r / steps %r"
          % (pre_calls, [(s.get("name"), s.get("exit"))
                         for s in pre_red.get("steps") or []]),
          pre_calls == ["run-pre"]
          and [(s.get("name"), s.get("exit"))
               for s in pre_red.get("steps") or []]
          == [(_ev_io.PRE_GATE_STEP, 1), (prefix + "unit", None),
              ("unit", None)]
          and pre_red.get("status") == "failed")

    # --- what a green stage leaves behind is the stage's, not the gate's -----
    # The stage prints the task's declared `docs/plan.json`; the gate step
    # names only a suite that is none of the task's files. Declared files the
    # GATE reached: none.
    follower = ('FOLLOWER-OWED {"path": "docs/x.html", "recipe": "regen", '
                '"owner": "tools/x.py"}\n')
    stage_out = "checked docs/plan.json\n" + follower + \
        "Tests:       1 passed, 1 total\n"
    gate_out = ("\u2713 tools/ui-tests/panel.test.js (5 tests)\n"
                "Test Files  1 passed (1)\n")
    tmp2 = _mini_repo("rtg-rf-unit-cov-")
    try:
        green_cov = M.run_gate(
            tmp2, [("unit", "run-unit")],
            runner=_scripted({"run-first": (0, stage_out),
                              "run-unit": (0, gate_out)}),
            red_first=stage, owns=["docs/plan.json"])
        red_cov = M.run_gate(
            tmp2, [("unit", "run-unit")],
            runner=_scripted({"run-first": (1, stage_out),
                              "run-unit": (0, gate_out)}),
            red_first=stage, owns=["docs/plan.json"])
    finally:
        _harness.remove_tree(tmp2)
    check("rfu4 A GREEN STAGE VOUCHES FOR NOTHING THE GATE DID NOT RUN: the "
          "stage names a declared file the gate step does not, so the row's "
          "overlap is [] - the gate's own output, not the stage's - and the "
          "coverage basis does not say the run named every declared file: "
          "overlap %r / basis %r"
          % (green_cov.get("overlap"), green_cov.get("coverageBasis")),
          green_cov.get("overlap") == []
          and "every declared file" not in str(green_cov.get("coverageBasis")))
    check("rfu5 ...AND THE FOLLOWER IT PRINTED IS THE STAGE'S TOO: a follower "
          "line only the dropped stage printed is owed by no step of the "
          "row: %r" % (green_cov.get("followersOwed"),),
          green_cov.get("followersOwed") == []
          and green_cov.get("followersUnread") == 0)
    # ALLOW, the mutation that drops the stage's text whatever its verdict: a
    # RED stage is a step of the row, so what it printed still counts.
    check("rfu6 ALLOW: a RED stage stays a step of the row, so what it named "
          "and the follower it printed are still the row's: overlap %r / "
          "followers %r"
          % (red_cov.get("overlap"), red_cov.get("followersOwed")),
          red_cov.get("overlap") == ["docs/plan.json"]
          and [f.get("path") for f in red_cov.get("followersOwed") or []]
          == ["docs/x.html"])
    check("rfu7 THE RESULT'S STAGE KEY IS NOT THE TDD BLOCK'S NAME: the green "
          "stage rides on `redFirstStage`, and `redFirst` - the name the "
          "filed return's red-first block carries - is not a key of the "
          "gate's result: keys %r"
          % (sorted(k for k in green_cov if "ed" in k.lower()
                    and "first" in k.lower()),),
          [s.get("name") for s in green_cov.get("redFirstStage") or []]
          == [prefix + "unit"] and "redFirst" not in green_cov)


def _red_first_beside_cases(check):
    """Where nothing can be shared (`_red_first_alongside_cases` says when),
    the red-first stage runs BESIDE the gate, not ahead of it, and the
    suites it runs are taken out of every gate step whose path list can be
    spelled without them: a re-gate after a one-suite red runs that suite
    once. A red there tears the gate down; a step that cannot be spelled
    without the suite keeps it, said once."""
    import threading
    prefix = getattr(M, "RED_FIRST_PREFIX", None)
    sweep = "python3 tools/sweep.py"
    joined = (sweep + " tests/test_t.py + affected/related: tests/test_u.py, "
              "tests/test_v.py")

    # Round one red on u in the joined step over all three suites; the
    # writer's round turns it green.
    played, _plan, _root = _rf_play("rtg-rfb-once-", (
        {"tests/test_u.py": ("c1",)}, {}), joined=True)
    (c1, _t1, r1, k1), (c2, t2, r2, k2) = played
    names = [s.get("name") for s in r2.get("steps") or []]
    u_runs = sum(call.split().count("tests/test_u.py") for call in k2)
    rest = [call for call in k2 if call != "tests/test_u.py"]
    taken = [ln for ln in t2.splitlines() if "taken out" in ln]
    check("rfb1 A RE-GATE AFTER A ONE-SUITE RED RUNS THAT SUITE ONCE, BESIDE "
          "THE REST: round one runs the joined step over the three suites; "
          "the re-gate hands the runner u alone, as the red-first stage, and "
          "the joined step over t and v - u nowhere else - so the gate is "
          "green, its declared gate the plan's, the stage a step of the row "
          "because the gate leaned on it, and the run says u was taken out: "
          "first %r / exit %r / status %r / calls %r / steps %r / said %r"
          % ((c1, r1.get("status"), k1), c2, r2.get("status"), k2, names,
             taken),
          prefix is not None and c1 == M.E_FAIL
          and k1 == ["tests/test_t.py tests/test_u.py tests/test_v.py"]
          and c2 == M.E_OK and r2.get("status") == "passed"
          and u_runs == 1
          and sorted(k2) == ["tests/test_t.py tests/test_v.py",
                             "tests/test_u.py"]
          and rest == ["tests/test_t.py tests/test_v.py"]
          and names[1:] == [joined] and str(names[0]).startswith(prefix)
          and _ev_io.declared_steps(names)[0] == [sweep + " tests/test_t.py"]
          and len(taken) == 1 and "tests/test_u.py" in taken[0])

    # Beside, not before: the stage's command waits for the gate's step to
    # start, and the gate's step for the stage to start - run in order, the
    # first of them never sees the second.
    if prefix is None:
        check("rfb2 the runner names a red-first prefix", False,
              "RED_FIRST_PREFIX is missing")
        return
    gate_started, stage_started, seen = (threading.Event(),
                                         threading.Event(), [])

    def beside_runner(_project, command, _timeout=None):
        if command == "run-first":
            stage_started.set()
            seen.append(("stage saw gate", gate_started.wait(4)))
        else:
            gate_started.set()
            seen.append(("gate saw stage", stage_started.wait(4)))
        return 0, "ok\n", {}
    tmp = _mini_repo("rtg-rfb-unit-")
    try:
        green = M.run_gate(tmp, [("unit", "run-unit")], runner=beside_runner,
                           red_first=[(prefix + "unit", "run-first")],
                           red_first_alongside=True)
    finally:
        _harness.remove_tree(tmp)
    check("rfb2 THE STAGE RUNS BESIDE THE GATE'S STEPS, NOT BEFORE THEM: each "
          "of the two commands saw the other started while it ran, and the "
          "run is green, its steps the gate's own: seen %r / status %r / "
          "steps %r"
          % (sorted(seen), green.get("status"),
             [s.get("name") for s in green.get("steps") or []]),
          sorted(seen) == [("gate saw stage", True), ("stage saw gate", True)]
          and green.get("status") == "passed"
          and [s.get("name") for s in green.get("steps") or []] == ["unit"])

    # A red stage tears down the gate step in flight: the stage exits red only
    # once the gate's step has started, so the gate step was running.
    tmp = _mini_repo("rtg-rfb-tear-")
    slow = ("import time\nopen('gate.started', 'w').close()\n"
            "time.sleep(60)\nopen('gate.done', 'w').close()\n")
    red = ("import os, sys, time\nend = time.time() + 10\n"
           "while not os.path.exists('gate.started') and time.time() < end:\n"
           "    time.sleep(0.05)\nsys.exit(1)\n")
    try:
        for rel, body in (("slow.py", slow), ("red.py", red)):
            with open(os.path.join(tmp, rel), "w", newline="\n") as fh:
                fh.write(body)
        began = time.monotonic()
        torn = M.run_gate(tmp, [("unit", "python3 slow.py")],
                          red_first=[(prefix + "unit", "python3 red.py")],
                          red_first_alongside=True)
        took = time.monotonic() - began
        marks = (os.path.exists(os.path.join(tmp, "gate.started")),
                 os.path.exists(os.path.join(tmp, "gate.done")))
    finally:
        _harness.remove_tree(tmp)
    steps = torn.get("steps") or []
    unit = steps[1] if len(steps) > 1 else {}
    check("rfb3 A RED STAGE TEARS DOWN THE GATE STEP RUNNING BESIDE IT: the "
          "gate's step had started and never finished, the run came back long "
          "before that step's own sleep, and the step is recorded as not run, "
          "stopped by the red-first step - its basis saying so: marks %r / "
          "took %.1fs / status %r / steps %r"
          % (marks, took, torn.get("status"),
             [(s.get("name"), s.get("exit"), s.get("stoppedBy"))
              for s in steps]),
          marks == (True, False) and took < 40
          and torn.get("status") == "failed"
          and torn.get("failed") == [prefix + "unit"]
          and [s.get("name") for s in steps] == [prefix + "unit", "unit"]
          and unit.get("exit") is None and unit.get("outcome") == M.CANNOT_RUN
          and unit.get("stoppedBy") == prefix + "unit"
          and "red-first" in str(unit.get("outcomeBasis")))

    # A gate step a caller's runner cannot stop answers before the stage's red
    # comes back: the stage's command waits for the gate's answer, then fails.
    answered = threading.Event()

    def late_red(_project, command, _timeout=None):
        if command == "run-first":
            answered.wait(4)
            return 1, "FAIL x\n", {}
        answered.set()
        return 0, "ok\n", {}
    tmp = _mini_repo("rtg-rfb-aside-")
    try:
        aside = M.run_gate(tmp, [("unit", "run-unit")], runner=late_red,
                           red_first=[(prefix + "unit", "run-first")],
                           red_first_alongside=True)
    finally:
        _harness.remove_tree(tmp)
    a_steps = aside.get("steps") or []
    a_unit = a_steps[1] if len(a_steps) > 1 else {}
    check("rfb6 A GATE STEP THAT ANSWERED BEFORE THE STAGE'S RED IS SET ASIDE, "
          "NOT COUNTED: the run is failed on the stage alone, and the step is "
          "recorded as not run, stopped by the stage, its basis naming the "
          "stage and the exit it answered with: status %r / failed %r / step %r"
          % (aside.get("status"), aside.get("failed"), a_unit),
          answered.is_set() and aside.get("status") == "failed"
          and aside.get("failed") == [prefix + "unit"]
          and a_unit.get("name") == "unit" and a_unit.get("exit") is None
          and a_unit.get("stoppedBy") == prefix + "unit"
          and "set aside" in str(a_unit.get("outcomeBasis"))
          and "exit 0" in str(a_unit.get("outcomeBasis"))
          and str(a_unit.get("outcomeBasis")).startswith(
              "not run: red-first (%sunit)" % (prefix,)))

    # Which gate steps the stage's suites are taken out of: a spelled step
    # over more than them runs without them; a step over them alone, and the
    # bare step that runs every suite, keep them - each said once; a step
    # over none of them is untouched and unsaid.
    root, mpath, log = _ps_repo("rtg-rfb-which-")
    try:
        plan = _mio_load(mpath)
    finally:
        _ps_remove(root, log)
    stage = [(prefix + "selftests[u]", sweep + " tests/test_u.py")]
    gate = [("wide", sweep + " tests/test_t.py tests/test_u.py"),
            ("only", sweep + " tests/test_u.py"),
            ("selftests", sweep),
            ("other", sweep + " tests/test_v.py")]
    beside = getattr(M, "red_first_beside", None)
    got = (None, None, None) if beside is None else beside(stage, gate, plan,
                                                           "P1")
    commands, held, lines = got
    check("rfb4 ALLOW: A STEP THAT CANNOT BE SPELLED WITHOUT THE SUITE KEEPS "
          "IT, SAID ONCE: the wide step runs t alone, the stage is held on the "
          "row for it; the step over u alone and the bare step keep u, one "
          "line each; the step over v is untouched and named by no line: "
          "commands %r / held %r / lines %r" % (commands, held, lines),
          commands == [("wide", sweep + " tests/test_t.py"),
                       ("only", sweep + " tests/test_u.py"),
                       ("selftests", sweep),
                       ("other", sweep + " tests/test_v.py")]
          and held == [prefix + "selftests[u]"]
          and len([ln for ln in lines if "only" in ln.split()]) == 1
          and len([ln for ln in lines if "selftests" in ln.split()]) == 1
          and not any("other" in ln.split() for ln in lines)
          and all("keeps" in ln for ln in lines if "wide" not in ln.split()))
    # ALLOW, the over-fire direction: a stage whose suites no step lists takes
    # nothing out and holds nothing, and the gate is handed back as it came.
    untouched = (None, None, None) if beside is None else beside(
        [(prefix + "x", sweep + " tests/test_x.py")], gate[3:], plan, "P1")
    check("rfb5 ALLOW: a stage whose suite no gate step lists takes nothing "
          "out and holds nothing on the row: %r" % (untouched,),
          untouched[0] == gate[3:] and untouched[1] == [])

    # Windows-shaped spellings: the interpreter CI resolves, quoted, with a
    # forward-slash and a backslash path. The narrowing reads shell words on
    # both sides, so every remaining path comes back whole.
    win = []
    for interp in ('"C:/hostedtoolcache/windows/Python/3.12.10/x64/python3.exe"',
                   '"C:\\hostedtoolcache\\windows\\Python\\3.12.10\\x64\\'
                   'python3.exe"'):
        spelling = interp + " tools/sweep.py {paths}"
        w_plan = {"meta": {"buildCommands": {"selftests": interp
                                             + " tools/sweep.py"},
                           "phaseGate": {"derived": {"spelling": spelling}}},
                  "phases": [{"id": "P1", "testGate": ["selftests"],
                              "tasks": []}]}

        def over(paths, spelling=spelling):
            return spelling.replace("{paths}", " ".join(paths))
        got = (None, None, None) if beside is None else beside(
            [(prefix + "u", over(["tests/test_u.py"]))],
            [("joined", over(list(_PS_SUITES)))], w_plan, "P1")
        win.append((got, over(["tests/test_t.py", "tests/test_v.py"])))
    check("rfb7 UNDER A WINDOWS-SHAPED COMMAND THE NARROWED STEP KEEPS EVERY "
          "REMAINING PATH WHOLE: the quoted interpreter path, forward or back "
          "slashes, comes back byte for byte and t and v follow it uncut: %r"
          % (win,),
          len(win) == 2
          and all(got[0] == [("joined", want)] and got[1] == [prefix + "u"]
                  for got, want in win))

    # The rig's own record of what ran. The stage and the gate step it runs
    # beside are two processes recording at once; on Windows an append is a
    # seek to the end and a write, not one step, so two calls appending to one
    # file land at the same offset and the shorter overwrites the head of the
    # longer - the run that recorded `ests/test_v.py`. Each call is therefore
    # recorded in a file no other call writes.
    root, _mpath, log = _ps_repo("rtg-rfb-record-")
    try:
        before = len(_ps_calls(log))
        kids = [subprocess.Popen([sys.executable, "tools/sweep.py"] + argv,
                                 cwd=root, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
                for argv in (["tests/test_u.py"],
                             ["tests/test_t.py", "tests/test_v.py"])]
        for kid in kids:
            kid.wait(60)
        recorded = _ps_calls(log)[before:]
        per_file = [_ps_lines(path) for path in _ps_record_files(log)]
    finally:
        _ps_remove(root, log)
    check("rfb8 TWO CALLS RECORDED AT ONCE ARE EACH WHOLE, EACH IN A FILE OF "
          "ITS OWN: the rig hands back exactly the two path lists, and no "
          "record file holds more than one call - one file appended by two "
          "processes is what a Windows append cuts: calls %r / per file %r"
          % (recorded, per_file),
          sorted(recorded) == ["tests/test_t.py tests/test_v.py",
                               "tests/test_u.py"]
          and len(per_file) == 2 and all(len(lines) == 1 for lines in per_file))


def _red_first_alongside_cases(check):
    """The red-first stage runs beside the gate only where the two cannot
    share state: no gate step left keeps the stage's suites, and the runner
    that ran them is the selftest sweep, which the ledger says by the summary
    it recorded. Anywhere else it runs ahead of the gate, and a red there
    starts none of the gate's steps."""
    import threading
    prefix = getattr(M, "RED_FIRST_PREFIX", None) or "red-first/"
    sweep = "python3 tools/sweep.py"
    step = "selftests"
    decide = getattr(M, "stage_alongside", None)
    reading_of = getattr(M, "red_first_reading", None)

    # The bare step keeps every suite: last round's red stays red. Ahead of
    # the gate, the runner is handed the stage's suite and NOTHING ELSE - the
    # gate's whole step is never started, where beside it the same suite ran
    # twice at once.
    played, _plan, _root = _rf_play("rtg-rfa-red-", (
        {"tests/test_t.py": ("c1",)}, {"tests/test_t.py": ("c2",)}))
    (_c1, _t1, _r1, _k1), (c2, t2, r2, k2) = played
    steps = r2.get("steps") or []
    unrun = steps[1] if len(steps) > 1 else {}
    # The decision's own line, not the not-run step's basis that repeats it.
    said = [ln for ln in t2.splitlines() if "ahead of the gate, not beside" in ln]
    # The printed step line carries the basis whole; the row's copy is cut at
    # its bound, which a long stage name reaches before the sentence's end.
    unrun_said = [ln for ln in t2.splitlines() if ln.split()[:1] == [step]
                  and "(not run)" in ln]
    check("rfa1 A RE-GATE WHOSE REMAINING STEP KEEPS THE STAGE'S SUITE RUNS THE "
          "STAGE FIRST, NOT BESIDE: the bare step runs every suite, so a red "
          "re-gate hands the runner tests/test_t.py alone and never starts "
          "the gate's step; that step is recorded as not run, its basis "
          "saying the stage ran ahead of the gate, and the run says why the "
          "stage went first, naming the step that keeps the suite: exit %r / "
          "calls %r / steps %r / said %r / step line %r"
          % (c2, k2, [(s.get("name"), s.get("exit"), s.get("outcomeBasis"))
                      for s in steps], said, unrun_said),
          c2 == M.E_FAIL and k2 == ["tests/test_t.py"]
          and [s.get("name") for s in steps][1:] == [step]
          and unrun.get("exit") is None
          and unrun.get("outcome") == M.CANNOT_RUN
          and "red-first" in str(unrun.get("outcomeBasis"))
          and len(unrun_said) == 1 and "ahead of the gate" in unrun_said[0]
          and len(said) == 1 and step in said[0].split()
          and "keeps" in said[0])

    # ...and the green re-gate after it: the stage, then the whole step, in
    # that order - never the two at once.
    played, _plan, _root = _rf_play("rtg-rfa-green-", (
        {"tests/test_t.py": ("c1",)}, {}))
    (_c1, _t1, _r1, _k1), (c2, _t2, r2, k2) = played
    check("rfa2 ...AND GREEN THERE, THE GATE'S STEP STARTS AFTER THE STAGE "
          "ENDED: the runner is handed the suite and then the whole step, in "
          "that order, and the verdict is the gate's: exit %r / calls %r / "
          "steps %r" % (c2, k2, [s.get("name") for s in r2.get("steps") or []]),
          c2 == M.E_OK and k2 == ["tests/test_t.py", ""]
          and [s.get("name") for s in r2.get("steps") or []] == [step])

    # ALLOW, the over-fire direction: the joined step can be spelled without
    # the stage's suite, and the runner printed the sweep's summary - beside
    # is safe, and the run says it runs there.
    played, _plan, _root = _rf_play("rtg-rfa-beside-", (
        {"tests/test_u.py": ("c1",)}, {}), joined=True)
    (_c1, _t1, _r1, _k1), (c2, t2, r2, k2) = played
    beside_said = [ln for ln in t2.splitlines()
                   if "the stage runs beside the gate" in ln]
    ahead_said = [ln for ln in t2.splitlines()
                  if "ahead of the gate, not beside" in ln]
    check("rfa3 ALLOW: WHERE NO STEP KEEPS THE SUITE AND THE SWEEP RAN IT, THE "
          "STAGE STAYS BESIDE THE GATE: green, u run once, one line saying it "
          "runs beside and none saying ahead: exit %r / calls %r / said %r / "
          "ahead %r" % (c2, k2, beside_said, ahead_said),
          c2 == M.E_OK
          and sorted(k2) == ["tests/test_t.py tests/test_v.py",
                             "tests/test_u.py"]
          and len(beside_said) == 1 and ahead_said == [])

    # ...and the run does what that line says: red there, the gate step that
    # ran beside the stage is recorded under the beside sentence - the one a
    # run that sent the stage first never writes - whatever the scheduler did.
    played, _plan, _root = _rf_play("rtg-rfa-beside-red-", (
        {"tests/test_u.py": ("c1",)}, {"tests/test_u.py": ("c2",)}),
        joined=True)
    (_c1, _t1, _r1, _k1), (c2, t2, r2, k2) = played
    unrun_lines = [ln for ln in t2.splitlines() if "(not run)" in ln
                   and "red-first (" in ln]
    check("rfa3b ...AND RUNS IT THERE: a red stage beside the joined step "
          "records that step as stopped beside it, never as not started "
          "ahead of it: exit %r / calls %r / not-run lines %r"
          % (c2, k2, unrun_lines),
          c2 == M.E_FAIL and len(unrun_lines) == 1
          and "beside" in unrun_lines[0]
          and "ahead of the gate" not in unrun_lines[0])

    # The decision itself, over values: each reason to go first, and the one
    # shape that may go beside.
    root, mpath, log = _ps_repo("rtg-rfa-which-")
    try:
        plan = _mio_load(mpath)
    finally:
        _ps_remove(root, log)
    stage = [(prefix + "selftests[u]", sweep + " tests/test_u.py")]
    rest = [("joined", sweep + " tests/test_t.py tests/test_v.py"),
            ("plan", "python3 tools/plan.py docs/audit/audit-plan.json")]

    def decided(stage_, commands, isolated):
        if decide is None:
            return None, None
        return decide(stage_, commands, isolated, plan, "P1")
    safe = decided(stage, rest, True)
    alone = decided(stage, rest + [("only", sweep + " tests/test_u.py")], True)
    bare = decided(stage, rest + [("selftests", sweep)], True)
    shared = decided(stage, rest, False)
    unspelled = decided([(prefix + "lint", "ruff check .")], rest, True)
    none = decided([], rest, True)
    check("rfa4 THE DECISION: beside only when no step keeps the stage's "
          "suites and the runner isolates its children; a step over the "
          "suite alone, the bare step, a runner not known to isolate, and a "
          "stage no spelling of the plan's each send the stage first, each "
          "with its sentence; no stage, nothing to say: safe %r / alone %r / "
          "bare %r / shared %r / unspelled %r / none %r"
          % (safe, alone, bare, shared, unspelled, none),
          safe[0] is True and "beside" in str(safe[1])
          and alone[0] is False and "only" in str(alone[1]).split()
          and bare[0] is False and "selftests" in str(bare[1]).split()
          and shared[0] is False and "sweep" in str(shared[1])
          and unspelled[0] is False and "spelling" in str(unspelled[1])
          and all("ahead of the gate" in str(got[1])
                  for got in (alone, bare, shared, unspelled))
          and none == (False, None))

    # Whether the runner isolates is read off the ledger's red step: the
    # sweep's summary recorded on it (`sweepCases`), never the command's path.
    root, mpath, log = _ps_repo("rtg-rfa-iso-")
    try:
        plan = _mio_load(mpath)
        named_basis = "the runner %s these suites" % (_ev_io.NAMED_FAILING,)
        bare_red = {"name": step, "exit": 1, "command": sweep,
                    "failingSuites": ["tests/test_t.py"],
                    "failingSuitesBasis": named_basis}

        def read_of(*red_steps):
            red = {"runId": "r-red", "taskId": "P1.1", "phaseId": "P1",
                   "scope": "task", "status": "failed",
                   "ts": "2026-11-27T10:00:00Z", "steps": list(red_steps)}
            if reading_of is None:
                return {}
            return reading_of([red], plan, "P1", "P1.1", root)
        swept = read_of(dict(bare_red, **{_ev_io.SWEEP_CASES_KEY: {
            "total": 2, "files": [{"path": "tests/test_t.py", "cases": 2}]}}))
        unswept = read_of(bare_red)
        mixed = read_of(
            dict(bare_red, **{_ev_io.SWEEP_CASES_KEY: {"total": 2,
                                                        "files": []}}),
            # A red-first step of a stopped run, run again as it ran.
            dict(bare_red, name=prefix + "selftests[u]",
                 command=sweep + " tests/test_u.py",
                 failingSuites=["tests/test_u.py"]))
    finally:
        _ps_remove(root, log)
    check("rfa5 THE RUNNER'S ISOLATION IS READ OFF THE LEDGER: a red step that "
          "recorded the sweep's summary is isolated, one that recorded none is "
          "not, and one stage step whose source recorded none makes the whole "
          "stage not isolated - each reading carrying the stage it read: "
          "swept %r / unswept %r / mixed %r" % (swept, unswept, mixed),
          swept.get("isolated") is True and len(swept.get("stage") or []) == 1
          and unswept.get("isolated") is False
          and len(unswept.get("stage") or []) == 1
          and len(mixed.get("stage") or []) == 2
          and mixed.get("isolated") is False)

    # run_gate with no word on where the stage runs runs it ahead: a red
    # there hands the runner nothing of the gate, and green there the gate
    # starts only once the stage has answered.
    tmp = _mini_repo("rtg-rfa-unit-")

    def ordered(first_exit, calls, overlap):
        gate_started = threading.Event()

        def run(_project, command, _timeout=None):
            calls.append(command)
            if command == "run-first":
                overlap.append(gate_started.wait(0.5))
                return first_exit, "FAIL x\n" if first_exit else "ok\n", {}
            gate_started.set()
            return 0, "ok\n", {}
        return run
    try:
        red_calls, red_seen = [], []
        red = M.run_gate(tmp, [("unit", "run-unit"), ("lint", "run-lint")],
                         runner=ordered(1, red_calls, red_seen),
                         red_first=[(prefix + "unit", "run-first")])
        green_calls, green_seen = [], []
        green = M.run_gate(tmp, [("unit", "run-unit")],
                           runner=ordered(0, green_calls, green_seen),
                           red_first=[(prefix + "unit", "run-first")])
    finally:
        _harness.remove_tree(tmp)
    r_steps = red.get("steps") or []
    check("rfa6 BY DEFAULT THE STAGE RUNS AHEAD: red, the runner is handed the "
          "stage's command alone and every gate step is recorded as not "
          "started, stopped by the stage; green, the gate's step starts only "
          "after the stage answered, and the verdict is the gate's: red "
          "calls %r seen %r steps %r / green calls %r seen %r status %r"
          % (red_calls, red_seen,
             [(s.get("name"), s.get("stoppedBy"), s.get("outcomeBasis"))
              for s in r_steps], green_calls, green_seen, green.get("status")),
          red_calls == ["run-first"] and red_seen == [False]
          and red.get("failed") == [prefix + "unit"]
          and [s.get("name") for s in r_steps] == [prefix + "unit", "unit",
                                                   "lint"]
          and all(s.get("stoppedBy") == prefix + "unit"
                  and "ahead of the gate" in str(s.get("outcomeBasis"))
                  for s in r_steps[1:])
          and green_calls == ["run-first", "run-unit"]
          and green_seen == [False] and green.get("status") == "passed"
          and [s.get("name") for s in green.get("steps") or []] == ["unit"])


def _selection_code_cases(check):
    """`scd`: the kept selection's key reads the bytes of every module the
    selection is computed from, so an upgrade that changes only one of them is
    asked again rather than served the answer the old code made."""
    needed = ("_affected_tests.py", "_gate_derive.py", "_manifest_phases.py",
              "run-test-gate.py", "_runner_collects.py", "_manifest_vocab.py",
              "_evidence_io.py", "_config.py")
    real_hash = _journal_io.file_hash
    real_digest = M._tree_stamp.content_digest
    real_recorded = M._ev.recorded_paths
    hooks_dir = os.path.realpath(_output.HOOKS_DIR)

    def keyed(bump):
        def hashed(path):
            got = real_hash(path)
            return got + "!" if got and os.path.basename(path) == bump else got
        _journal_io.file_hash = hashed
        try:
            return M.selection_key("p", "m", "t", {}, ["a.py"], ["unit"])
        finally:
            _journal_io.file_hash = real_hash
    M._tree_stamp.content_digest = lambda tree, excluded=None: ("c0", "basis")
    M._ev.recorded_paths = lambda project, manifest_path: ([], [])
    try:
        base = keyed(None)
        moved = dict((name, keyed(name)) for name in needed)
    finally:
        M._tree_stamp.content_digest = real_digest
        M._ev.recorded_paths = real_recorded
    unread = [n for n in needed if moved[n] == base]
    check("scd1 THE SELECTION'S KEY MOVES WITH EVERY MODULE THE SELECTION IS "
          "COMPUTED FROM: a change to the bytes of any one of them gives a "
          "different key, and the key is taken at all (an unreadable module "
          "would disable the keeping without a word): base %r / modules whose "
          "change the key did not see: %r" % (base, unread),
          base is not None and None not in moved.values() and unread == [])
    listed = [n for n in M.SELECTION_CODE] \
        + list(getattr(M, "SELECTION_HOOK_CODE", ()))
    check("scd2 ...and every name the code lists is a file the plugin holds, "
          "found where the key looks for it: %r"
          % ([n for n in listed
              if not os.path.isfile(os.path.join(hooks_dir, n))
              and not _module_in_scripts(n)],),
          all(os.path.isfile(os.path.join(hooks_dir, n))
              or _module_in_scripts(n) for n in listed))


def _module_in_scripts(name):
    try:
        return os.path.isfile(M._loader.script_path(name))
    except ImportError:
        return False


def _joined_run_cases(check):
    """A declared entry in the plan's recorded spelling and the affected suites
    its change can break run as ONE call over the union of their paths, the
    declared ones first, recorded as one step whose name carries both lists.
    A declared entry in any other spelling stays its own step, and a run with
    no affected suite is what it always was. The joined run is still the
    task's narrowed gate, binds, keeps the identity the two calls would have
    had, and leaves to the phase gate what the setting names before anything
    is joined."""
    import _verdict_binding as _vb
    import _usage_economics as _ue
    root, mpath, phase, build, own, log = _joined_repo()
    evidence = os.path.join(root, "docs", "audit", "evidence")
    rel = "affected/related: tests/test_other.py"
    py = "affected/python: tests/test_core.py"
    joined = own + " + " + rel + " + " + py

    def calls():
        return _ps_calls(log)

    def run(task_id, *extra):
        before = len(calls())
        lines = []
        code = M.main([mpath, "P1", "--task", task_id, "--project-dir", root,
                       "--record"] + list(extra), out=lines.append)
        rows = [r for r in _recorded_rows(evidence)
                if r.get("taskId") == task_id]
        row = rows[-1] if rows else {}
        return (code, lines, row, [s.get("name") for s in row.get("steps") or []],
                calls()[before:])

    code, lines, row, names, ran = run("P1.1")
    check("jn3 with no affected suite the task's run is its declared entry "
          "alone - one step, one call handing the runner the declared path "
          "and nothing else: exit=%r steps=%r calls=%r" % (code, names, ran),
          code == M.E_OK and names == [own] and ran == ["tests/test_own.py"])

    with open(os.path.join(root, "pkg", "core.py"), "w", newline="\n") as fh:
        fh.write("X = 2\n")
    code, lines, row, names, ran = run("P1.1")
    shown = [ln for ln in lines if own in ln and rel in ln and py in ln]
    check("jn1 a declared entry in the recorded spelling and the affected "
          "suites run as ONE step: one call over the union, the declared path "
          "first and each suite once, recorded under one name carrying the "
          "declared entry and each affected step, and the printed step line "
          "shows both lists: exit=%r steps=%r calls=%r shown=%r"
          % (code, names, ran, shown),
          code == M.E_OK and row.get("status") == "passed"
          and names == [joined]
          and ran == ["tests/test_own.py tests/test_other.py tests/test_core.py"]
          and len(shown) >= 1)

    task = phase["tasks"][0]
    entries, source = M._mio.gate_entries(phase, task)
    state = _vb.binding(root, {"taskId": "P1.1", "phaseId": "P1"}, entries,
                        source, task["files"], mpath, "record it", "no gate",
                        config=_journal_io.load_config(root),
                        build=build)["state"]
    compared = _ue.gate_scope_comparison(
        [row, {"taskId": "P1.1", "gateSource": "phase",
               "durationMs": (row.get("durationMs") or 0) + 1000}])
    check("jn4 the joined run is still the task's own narrowed gate: "
          "gateSource task, the digest the declared entry's alone, the row "
          "binds the commit with no override, and the usage comparison counts "
          "it as the narrowed run: %r"
          % ((row.get("gateSource"), row.get("gateDigest"), state,
              compared),),
          row.get("gateSource") == "task"
          and row.get("gateDigest") == M._ev.gate_digest([own], build)
          and state == "bound" and compared.get("verdict") == "compared"
          and [t.get("narrowedRuns") for t in compared.get("tasks") or []]
          == [1])

    # The same two lists run as two calls: the join switched off for one run.
    held = getattr(M._affected, "joined_steps", None)
    M._affected.joined_steps = lambda commands, *_a, **_k: (list(commands), [])
    try:
        _c, _l, split_row, split_names, split_ran = run("P1.1", "--no-reuse")
    finally:
        if held is None:
            del M._affected.joined_steps
        else:
            M._affected.joined_steps = held
    check("jn5 the reuse identity is the same for the same two lists whichever "
          "way they ran - one joined step, or the declared entry and each "
          "affected step one after another: %r"
          % ((row.get("reuseKey"), split_row.get("reuseKey"), split_names,
              split_ran),),
          split_names == [own, rel, py] and len(split_ran) == 3
          and bool(row.get("reuseKey"))
          and split_row.get("reuseKey") == row.get("reuseKey"))

    code, lines, row, names, ran = run("P1.2")
    check("jn2 a declared entry in another spelling stays its own step, and the "
          "affected suites run beside it, each under its own arm: exit=%r "
          "steps=%r calls=%r" % (code, names, ran),
          code == M.E_OK and names == [_LONE_GATE, rel, py]
          and ran == ["tests/test_other.py", "tests/test_core.py"])

    # What `executor.phaseGateOnly` leaves out is decided before anything is
    # joined: the python suite is left to a phase gate that holds it, and only
    # the related suite joins the declared entry.
    phase["testGate"] = ["selftests", "lint",
                         "python3 tools/sweep.py tests/test_core.py"]
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump(phase, fh)
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json",
                   "executor": {"phaseGateOnly": ["tests/test_core.py"]}}, fh)
    code, lines, row, names, ran = run("P1.1", "--no-reuse")
    left = [e.get("name") for e in row.get("leftToPhaseGate") or []]
    check("jn7 a suite the project leaves to the phase gate is left out BEFORE "
          "the join, by its own command: the joined step carries the declared "
          "entry and the related suite only, and the row lists the python "
          "step as left: exit=%r steps=%r left=%r calls=%r"
          % (code, names, left, ran),
          names == [own + " + " + rel] and left == [py]
          and ran == ["tests/test_own.py tests/test_other.py"])


def _joined_repeat_cases(check):
    """A joined step under the per-step repeat: measured when its declared
    entry or an affected step it carries grades a path the identity leaves
    out, and, when copied, naming the run it was copied from."""
    own = "python3 tools/sweep.py tests/test_own.py"
    rel = "affected/related: tests/test_other.py"
    joined = own + " + " + rel
    union = "python3 tools/sweep.py tests/test_own.py tests/test_other.py"
    repeated, measured = M.repeat_plan(
        [(joined, union), ("lint", "true")],
        [(own, "docs/audit/audit-plan.json")])
    source = {"runId": "r-source", "ts": "2026-11-18T00:00:00Z",
              "steps": [{"name": joined, "exit": 0}, {"name": "lint", "exit": 0}]}
    copied = M.part_reused_result({"steps": [], "failed": []}, source, [joined],
                                  [(joined, union)])
    step = (copied.get("steps") or [{}])[0]
    check("jn6 a joined step whose declared entry grades a left-out path is "
          "measured and not repeated, the step beside it is repeated, and a "
          "joined step that is repeated names the run it was copied from: "
          "%r / %r / %r" % (repeated, measured, step),
          repeated == ["lint"] and measured == [(joined, union)]
          and step.get("name") == joined
          and (step.get(M._ev.STEP_REUSED_KEY) or {}).get("runId")
          == "r-source")


def _joined_base_cases(check):
    """`--base-of` over a red JOINED step: each failing suite is read for the
    part of the step that ran it - an affected suite is spelled again under
    its arm, as the lone affected step would be, and a declared suite is run
    under the declared entry - and read against the base by that part."""
    own = "python3 tools/sweep.py tests/test_own.py"
    derived = "affected/related: tests/test_other.py"
    red = sweep_red({"tests/test_other.py": ("FAIL c1 a case the base fails "
                                             "too",)})
    root, mpath, plan, row = _derived_base_repo("rtg-joined-red-", red, red)
    names = [st.get("name") for st in row.get("steps") or []]
    code, answer, _lines = _base_of_answer(root, mpath, row.get("runId"))
    reading = answer.get(_ev_io.BASE_RED_KEY) or {}
    check("jn8 a red joined step whose failing suite is an affected one is run "
          "again at the base under that suite's arm and read base-only, with "
          "nothing left unrun: steps %r / exit %r / answer %r"
          % (names, code, answer),
          names == [own + " + " + derived] and code == M.E_OK
          and answer.get("notRun") == []
          and [st.get("name") for st in answer.get("steps") or []] == [derived]
          and reading.get("verdict") == "base-only"
          and reading.get("atBase") == ["tests/test_other.py"])

    g_root, g_mpath, _gp, g_row = _derived_base_repo(
        "rtg-joined-green-", sweep_red({}), red)
    g_code, g_answer, _gl = _base_of_answer(g_root, g_mpath, g_row.get("runId"))
    g_reading = g_answer.get(_ev_io.BASE_RED_KEY) or {}
    check("jn9 THE TWIN: the same joined step green at the base is read as the "
          "task's own red: exit %r / answer %r" % (g_code, g_answer),
          g_code == M.E_OK and g_answer.get("notRun") == []
          and g_reading.get("verdict") == "introduced"
          and g_reading.get("introduced") == ["tests/test_other.py"])

    # A red the declared entry's own suite carries, end to end: the fake sweep
    # prints the planted text naming `tests/test_own.py` only when it is handed
    # `tests/test_other.py` too, so the joined call is red and the declared
    # entry alone at the base is green.
    o_root, o_mpath, _op, o_row = _derived_base_repo(
        "rtg-joined-own-", sweep_red({}),
        sweep_red({"tests/test_own.py": ("FAIL c1 a case of the task's own",)}))
    o_code, o_answer, _ol = _base_of_answer(o_root, o_mpath, o_row.get("runId"))
    o_reading = o_answer.get(_ev_io.BASE_RED_KEY) or {}
    check("jn11 a red joined step whose failing suite is the declared entry's own "
          "is run at the base under the entry's name, found there by that name, "
          "and read as the task's own red: exit %r / answer %r"
          % (o_code, o_answer),
          o_code == M.E_OK and o_answer.get("notRun") == []
          and [st.get("name") for st in o_answer.get("steps") or []] == [own]
          and o_reading.get("run") == o_answer.get("runId") is not None
          and o_reading.get("verdict") == "introduced"
          and o_reading.get("introduced") == ["tests/test_own.py"])

    task_step = (row.get("steps") or [{}])[0]
    mine = dict(task_step, failingSuites=["tests/test_own.py"])
    commands, _published, left = M.base_commands(dict(row, steps=[mine]),
                                                 plan, "P1", root)
    at, introduced, unknown = M._charge_step(mine, [{"name": own, "exit": 0}])
    check("jn10 a failing suite in the joined step's DECLARED part is run at "
          "the base under the declared entry, spelled by the plan, and read "
          "against the base step of that entry - green there, so the task's "
          "own: %r / %r / %r" % (commands, left, (at, introduced, unknown)),
          commands == [(own, own)] and left == []
          and (at, introduced, unknown) == ([], ["tests/test_own.py"], []))


def _member_records_cases(check):
    """A wave member's tree holds the phase tree's records once the drive has
    refreshed them, and those bytes are the plan's, not the task's change: the
    affected selection must not read them as work the task did."""
    root = _mini_repo("run-test-gate-records-")
    try:
        for rel in ("docs/audit/audit-plan.json", "docs/audit/journal/a.jsonl",
                    "src/a.py"):
            os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
            with open(os.path.join(root, rel), "w") as fh:
                fh.write("v0\n")
        for arg in (["add", "--", "."],
                    ["-c", "user.email=fixture@example.com",
                     "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                     "commit", "-qm", "fixture"]):
            _harness.git(root, *arg, prefix=_PLAIN_GIT)
        for rel in ("docs/audit/audit-plan.json", "docs/audit/journal/a.jsonl",
                    "src/a.py"):
            with open(os.path.join(root, rel), "w") as fh:
                fh.write("v1\n")
        with open(os.path.join(root, "docs", "audit", "journal", "b.jsonl"),
                  "w") as fh:
            fh.write("new\n")
        records = ["docs/audit/audit-plan.json", "docs/audit/journal"]
        own, own_why = M.task_changed_paths(root, ["src/a.py"], True,
                                            records=records)
        bare, _w = M.task_changed_paths(root, ["src/a.py"], True)
        check("rp1 a member tree's changed paths leave out every path at or "
              "under a record path - modified and untracked alike - and keep "
              "the work: %r" % ((own, own_why),),
              own == ["src/a.py"] and own_why is None)
        # The second direction: with no record paths named nothing is left out,
        # so an exclusion that dropped everything outside `src/` reads red here.
        check("rp2 ...and with no record paths named, the records are listed "
              "like any change: %r" % (sorted(bare),),
              sorted(bare) == ["docs/audit/audit-plan.json",
                               "docs/audit/journal/a.jsonl",
                               "docs/audit/journal/b.jsonl", "src/a.py"])
    finally:
        _harness.remove_tree(root)


def _silent_base_step_cases(check):
    """A base step that reached no verdict - it timed out, was killed by a
    signal, or left no exit - measured nothing, so it answers for nothing: a
    declared red step whose base step of that name is one is not knowable, in
    words saying so rather than that the base has no such step, and a derived
    step's suite is never read as run by such a step. Each with the twin a
    base step that answered still decides."""
    named = "the 1 suite file(s) the sweep %s" % (_ev_io.NAMED_FAILING,)
    red = {"name": "sweep", "exit": 1, "failingSuites": ["tests/test_a.py"],
           "failingSuitesBasis": named,
           "failing": ["tests/test_a.py: FAIL a1 the case"]}
    silent = [{"name": "sweep", "exit": None, "outcome": "timeout"},
              {"name": "sweep", "exit": -9}, {"name": "sweep", "exit": None}]
    quiet = [M._charge_step(red, [step]) for step in silent]
    absent = M._charge_step(red, [{"name": "lint", "exit": 0}])
    answered = M._charge_step(red, [{"name": "sweep", "exit": 0}])
    check("sv1 A DECLARED STEP'S BASE STEP THAT REACHED NO VERDICT is said as "
          "that - timed out, killed by a signal, no exit - never as a step the "
          "base run lacks, and charges the red to neither side; the base step "
          "missing is still said as missing, and one that answered green "
          "charges the red to the task: %r" % ((quiet, absent, answered),),
          all(q == ([], [], ["sweep (the base run's step of that name reached "
                             "no verdict)"]) for q in quiet)
          and absent == ([], [], ["sweep (the base run has no such step)"])
          and answered == ([], ["tests/test_a.py"], []))

    derived = dict(red, name="%srelated: tests/test_a.py"
                   % (_ev_io.DERIVED_STEP_PREFIX,))
    ran = dict(red, name="the declared sweep")
    no_verdict = M._charge_step(derived, [dict(ran, exit=None,
                                                outcome="timeout")])
    with_verdict = M._charge_step(derived, [ran])
    check("sv2 A DERIVED STEP'S SUITE IS NEVER READ AS RUN BY A BASE STEP THAT "
          "REACHED NO VERDICT, though that step named the suite: no step of the "
          "base run ran it; THE TWIN, the same base step with its exit read "
          "the suite: %r" % ((no_verdict, with_verdict),),
          no_verdict == ([], [], ["tests/test_a.py (no step of the base run "
                                  "ran it)"])
          and "no step of the base run ran it" not in repr(with_verdict))


def _shared_records_cases(check):
    """The records a member tree's run leaves out of its changed paths are the
    ones `_invariants.record_rels` names - git-root-relative - and not a list of
    this runner's own. The fixture nests the project one directory under the
    git root and runs over the git root as the tree, the way the drive hands a
    member its worktree: a project-relative record list then names no changed
    path at all, so a filter reading one keeps the plan's bytes as the task's
    work."""
    root = _harness.fixture_root("run-test-gate-shared-records-")
    project = os.path.join(root, "app")
    audit = os.path.join(project, "docs", "audit")
    try:
        for sub in ("phases", "journal"):
            os.makedirs(os.path.join(audit, sub))
        os.makedirs(os.path.join(project, ".claude"))
        os.makedirs(os.path.join(project, "src"))
        os.makedirs(os.path.join(root, "tests"))
        with open(os.path.join(project, ".claude", "audit.config.json"),
                  "w") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        mpath = os.path.join(audit, "audit-plan.json")
        with open(mpath, "w") as fh:
            json.dump({"meta": {"version": 3, "gitRoot": "..",
                                "buildCommands": {"wide": "true"}},
                       "phases": [{"id": "P1", "title": "one",
                                   "shard": "phases/P1.json"},
                                  {"id": "P2", "title": "two",
                                   "shard": "phases/P2.json"}]}, fh)
        with open(os.path.join(audit, "phases", "P1.json"), "w") as fh:
            json.dump({"id": "P1", "title": "one", "status": "in_progress",
                       "testGate": ["wide"], "tasks": [
                           {"id": "P1.1", "title": "edit the source",
                            "status": "in_progress", "files": ["src/a.txt"],
                            "tests": {"mode": "regression",
                                      "gate": ["sh tests/own_test.sh"]}}]},
                      fh)
        with open(os.path.join(audit, "phases", "P2.json"), "w") as fh:
            json.dump({"id": "P2", "title": "two", "status": "pending",
                       "tasks": []}, fh)
        for rel, body in (("app/src/a.txt", "v0\n"),
                          ("tests/own_test.sh", "exit 0\n")):
            with open(os.path.join(root, rel), "w") as fh:
                fh.write(body)
        _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
        for arg in (["add", "--", "."],
                    ["-c", "user.email=fixture@example.com",
                     "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                     "commit", "-qm", "fixture"]):
            _harness.git(root, *arg, prefix=_PLAIN_GIT)
        # What a refresh brings into a member tree: a sibling phase's shard
        # rewritten, and a journal file the tree did not have.
        with open(os.path.join(audit, "phases", "P2.json"), "w") as fh:
            json.dump({"id": "P2", "title": "two", "status": "in_progress",
                       "tasks": []}, fh)
        with open(os.path.join(audit, "journal", "2026-10.x.jsonl"), "w") as fh:
            fh.write("{}\n")
        shared = _invariants.record_rels(mpath, {"id": "P1"}, project, root)
        refreshed = ["app/docs/audit/phases/P2.json",
                     "app/docs/audit/journal/2026-10.x.jsonl"]
        nothing = "the task changed no path, so nothing joins its gate"
        # Printed only when the selection read a non-empty change: this plan
        # records no related listing, so that arm says so.
        selected = "related: no meta.phaseGate.derived.listing.related"

        def run():
            lines = []
            M.main([mpath, "P1", "--task", "P1.1", "--project-dir", project,
                    "--tree", root], out=lines.append)
            return lines

        def said(lines):
            return [ln for ln in lines if ln.startswith("[run-test-gate]")]

        only_records = run()
        # The title is the task's declared clause verbatim, so no id leads it.
        check("run-test-gate's record filter answers from the one shared "
              "record-path definition, so a sibling shard or a path under the "
              "journal is a record to it exactly as it is to integrate-task "
              "(rs1: a member tree holding only a refreshed sibling shard and a "
              "new journal file changed nothing of the task's: shared=%r "
              "lines=%r)"
              % (shared, said(only_records)),
              all(_invariants.is_record_path(p, shared) for p in refreshed)
              and sum(nothing in ln for ln in only_records) == 1
              and not any(selected in ln for ln in only_records))
        # The deny twin: a filter that read every path as a record would print
        # the same line here, so a source edit beside the records must be the
        # task's change.
        with open(os.path.join(project, "src", "a.txt"), "w") as fh:
            fh.write("v1\n")
        with_source = run()
        check("rs2 ...and a source path beside them is not a record - the task "
              "changed it: shared=%r lines=%r"
              % (shared, said(with_source)),
              not _invariants.is_record_path("app/src/a.txt", shared)
              and not any(nothing in ln for ln in with_source)
              and sum(selected in ln for ln in with_source) == 1)
    finally:
        _harness.remove_tree(root)


def _tree_cases(check):
    """`--tree DIR`: the commands, the tree bracket and the digests are taken over
    DIR, while the row, the pointer and the boundary land in the project the
    manifest names. The fixture gives the project and the tree DIFFERENT bytes
    for the one declared file, and the gate step passes only over the tree's.
    """
    project = _mini_repo("run-test-gate-tree-p-")
    tree = _mini_repo("run-test-gate-tree-t-")
    aux = _harness.fixture_root("run-test-gate-tree-x-")
    # The declared file IS the program the gate step runs, so the one step
    # passes over the tree's bytes and fails over the project's.
    for root, code in ((project, 1), (tree, 0)):
        os.makedirs(os.path.join(root, "tests"), exist_ok=True)
        with open(os.path.join(root, "tests", "test_a.py"), "w") as fh:
            fh.write("import sys\nprint('tests/test_a.py')\nsys.exit(%d)\n"
                     % (code,))
    mp = os.path.join(project, "audit-plan.json")
    with open(mp, "w") as fh:
        json.dump({"meta": {"version": 2, "buildCommands": {
            "chk": "true"}},
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "testGate": ["chk"],
                        "tasks": [{"id": "P1.1", "title": "t",
                                   "status": "in_progress",
                                   "files": ["tests/test_a.py"],
                                   "tests": {
                                       "gateBasis": "declared",
                                       "gate": ['"%s" tests/test_a.py'
                                                % (sys.executable,)],
                                       "add": ["tests/test_a.py: covers a"]}}]}]},
                  fh)
    base = [mp, "P1", "--task", "P1.1", "--project-dir", project]

    def run(*extra):
        lines = []
        return M.main(base + list(extra), out=lines.append), lines

    code, lines = run("--record", "--tree", tree)
    # The plan the run was handed, which is not the one the config names: the
    # record is the run's only copy, and it is in this plan.
    rows = _ev_io.read_rows(project, manifest_path=mp)["rows"]
    row = rows[-1] if rows else {}
    state = row.get("testedState") or {}
    tree_digest = _tree_stamp.scope_digest(tree, ["tests/test_a.py"])[0]
    project_digest = _tree_stamp.scope_digest(project, ["tests/test_a.py"])[0]
    check("tr1 RED-FIRST: a gate measured with `--tree` ran in the tree - it "
          "passes only over the tree's bytes, which the project's differ from: "
          "%r" % (lines[-3:],),
          code == M.E_OK and len(rows) == 1)
    check("tr2 ...and the row's scopeDigest is the TREE's, never the project's "
          "(the fixture's two digests differ, so each reading is told apart): "
          "%r" % ((state.get("scopeDigest"), tree_digest, project_digest),),
          tree_digest != project_digest
          and state.get("scopeDigest") == tree_digest)
    check("tr3 ...the row lands in the PROJECT's ledger and the tree has no "
          "evidence directory of its own: %r"
          % (os.path.isdir(_ev_io.evidence_dir(tree)),),
          len(rows) == 1 and not os.path.isdir(_ev_io.evidence_dir(tree))
          and not os.path.exists(os.path.join(tree, "audit-plan.json")))
    plan = json.load(open(mp))
    pointer = (plan["phases"][0]["tasks"][0].get("testEvidence") or {})
    check("tr4 ...and the project's manifest pointer moves to that row: %r"
          % (pointer,),
          row.get("runId") and pointer.get("runId") == row.get("runId"))
    key = (state.get("tree") or {}).get("key")
    check("tr5 the row names the measured tree by a key and never by its path "
          "(the row is committed): %r" % (key,),
          bool(key) and tree not in json.dumps(row)
          and os.path.realpath(tree) not in json.dumps(row))

    own_code, own_said = run("--own", "--quiet", "--tree", tree)
    plain_code, plain_said = run("--own", "--quiet")
    check("tr6 `--own --tree` runs in the tree (green), and the SAME `--own` "
          "without it runs in the project and is red - the second direction, "
          "which fails if the flag is ignored: %r"
          % ((own_code, plain_code, own_said[:14], plain_said[-2:]),),
          own_code == M.E_OK and plain_code == M.E_FAIL)

    miss_code, miss = run("--tree", os.path.join(aux, "absent"))
    check("tr7 ALLOW: a `--tree` that is not a directory is refused by name, "
          "not measured as an empty cwd: %r" % (miss,),
          miss_code == M.E_ASK and any("is not a directory" in ln for ln in miss))
    full_lines = []
    full_code = M.main([mp, "--full", "--project-dir", project, "--tree", tree],
                       out=full_lines.append)
    check("tr8 ALLOW: `--tree` is refused with `--full`, which has no single "
          "tree: %r" % (full_lines,),
          full_code == M.E_ASK and any("--full" in ln for ln in full_lines))


def _wave_tree_cases(check):
    """A task with a wave tree of its own, gated by hand with `--record` and no
    `--tree`. The project's copy of the declared file FAILS and the wave tree's
    PASSES, so a run that measured the project cannot be mistaken for one that
    measured the task's work: it is red, and a row it wrote would be GATE RED
    evidence for the wrong bytes - or, with the bytes swapped, GREEN ones.

    The tree is a real linked worktree of the project carrying the marker
    `manage-worktrees.py task-add` writes, since the gate reads the task's tree
    the way `integrate-task.py` does: through git's worktree list.
    """
    import _worktrees
    project = _mini_repo("run-test-gate-wave-p-")
    aux = _harness.fixture_root("run-test-gate-wave-x-")
    tree = os.path.join(aux, "wave")
    os.makedirs(os.path.join(project, "tests"))

    def declared(root, code):
        with open(os.path.join(root, "tests", "test_a.py"), "w") as fh:
            fh.write("import sys\nprint('tests/test_a.py')\nsys.exit(%d)\n"
                     % (code,))

    def task(tid):
        return {"id": tid, "title": "t", "status": "in_progress",
                "files": ["tests/test_a.py"],
                "tests": {"gateBasis": "declared",
                          "gate": ['"%s" tests/test_a.py' % (sys.executable,)],
                          "add": ["tests/test_a.py: covers a"]}}
    declared(project, 1)
    mp = os.path.join(project, "audit-plan.json")
    with open(mp, "w") as fh:
        json.dump({"meta": {"version": 2, "buildCommands": {"chk": "true"}},
                   "phases": [{"id": "P1", "title": "p",
                               "status": "in_progress", "testGate": ["chk"],
                               "tasks": [task("P1.1"), task("P1.2")]}]}, fh)
    git = lambda *a: _harness.git(project, *a, prefix=_PLAIN_GIT)  # noqa: E731
    git("add", "-A")
    git("-c", "user.email=f@example.com", "-c", "user.name=F", "commit", "-q",
        "-m", "base")
    head = git("rev-parse", "HEAD").strip()
    git("worktree", "add", "-q", "--detach", tree, head)
    declared(tree, 0)
    admin = _worktrees.admin_dir(tree)
    with open(os.path.join(admin, "audit-worktree.json"), "w") as fh:
        json.dump({"createdBy": "audit", "taskId": "P1.1",
                   "phaseTree": project, "base": head}, fh)
    base = [mp, "P1", "--project-dir", project, "--record"]

    lines = []
    code = M.main(base + ["--task", "P1.1"], out=lines.append)
    rows = _ev_io.read_rows(project, manifest_path=mp)["rows"]
    state = (rows[-1].get("testedState") or {}) if rows else {}
    key = (state.get("tree") or {}).get("key")
    tree_digest = _tree_stamp.scope_digest(tree, ["tests/test_a.py"])[0]
    refused = code == M.E_ASK and not rows
    measured = (code == M.E_OK and len(rows) == 1 and bool(key)
                and key == M.tree_key(tree)
                and state.get("scopeDigest") == tree_digest)
    check("wt1 RED-FIRST: a task gate recorded without --tree, for a task with "
          "a registered wave tree, is refused or measured in that tree, and "
          "testedState names the tree it measured: %r"
          % ((code, len(rows), key, lines[-3:]),),
          refused or measured)
    check("wt2 ...a refusal names the way out (`--tree`) in its message: %r"
          % (lines[-3:],),
          measured or any("--tree" in ln for ln in lines))

    other = []
    ocode = M.main(base + ["--task", "P1.2"], out=other.append)
    check("wt3 ALLOW: a task with no wave tree of its own is still measured in "
          "the project, so the refusal reads the task's registration and not "
          "the project's worktrees (the project's copy fails here, so a "
          "project measurement is red, never refused): %r"
          % ((ocode, other[-2:]),),
          ocode == M.E_FAIL)

    again = []
    acode = M.main(base + ["--task", "P1.1", "--tree", tree], out=again.append)
    arows = [r for r in _ev_io.read_rows(project, manifest_path=mp)["rows"]
             if r.get("taskId") == "P1.1"]
    astate = (arows[-1].get("testedState") or {}) if arows else {}
    check("wt4 ALLOW: the same task WITH --tree is measured in it and records "
          "its key: %r" % ((acode, (astate.get("tree") or {}).get("key")),),
          acode == M.E_OK
          and (astate.get("tree") or {}).get("key") == M.tree_key(tree))

    own = []
    owncode = M.main([mp, "P1", "--project-dir", project, "--own", "--quiet",
                      "--task", "P1.1"], out=own.append)
    check("wt5 ALLOW: `--own` writes no row, so it is not held to the refusal: "
          "%r" % ((owncode, own[-2:]),), owncode == M.E_FAIL)

    sfile = os.path.join(project, ".git", M.INTEGRATION_STATE_NAME)
    with open(sfile, "w") as fh:
        json.dump({"version": 1, "tasks": {"P1.1": {
            "status": "done", "base": "0" * 40}}}, fh)
    stale = []
    scode = M.main(base + ["--task", "P1.1"], out=stale.append)
    check("wt6 an integration record for ANOTHER base does not lift the "
          "refusal - the tree is a later attempt at the task: %r"
          % ((scode, stale[-2:]),), scode == M.E_ASK)
    with open(sfile, "w") as fh:
        json.dump({"version": 1, "tasks": {"P1.1": {
            "status": "done", "base": head}}}, fh)
    done = []
    dcode = M.main(base + ["--task", "P1.1"], out=done.append)
    check("wt7 ALLOW: once `integrate-task.py` has carried the task in for this "
          "tree's base, the drive's re-gate on the phase tree is measured "
          "there (the project's copy fails, so it is red and not refused): %r"
          % ((dcode, done[-2:]),), dcode == M.E_FAIL)
    writer = _loader.load_script("integrate-task.py", "rtg_integrate")
    check("wt8 the state file name the gate reads is the one integrate-task "
          "writes - two copies of a name, pinned by comparison: %r"
          % ((M.INTEGRATION_STATE_NAME, writer.STATE_NAME),),
          M.INTEGRATION_STATE_NAME == writer.STATE_NAME)
    git("worktree", "remove", "--force", tree)


def _shared_facts_cases(check):
    """One tree, one set of changed paths: both gatherers must hand back the
    same version answer and the same related listing, and must get them from
    `_gate_derive`'s helpers (a sentinel patched into the helper reaches both).
    """
    dpg = _loader.load_script("derive-phase-gate.py", "rtg_dpg")
    gd = M._affected._gate_derive
    tree = tempfile.mkdtemp()
    try:
        derived = {"listing": {"all": "printf 'a.t\\nb.t\\n'",
                               "related": "printf 'a.t\\n#%s\\n' {paths}"},
                   "verifiedOn": {"command": "echo v9", "answer": "v9"}}
        meta = {"phaseGate": {"derived": derived}}
        changed = ["src/x y.py", "src/z.py"]
        phase = {"id": "P1", "tasks": [{"id": "P1.1", "files": changed}]}
        a = M._affected_facts(tree, meta, changed)
        b, _lines = dpg._gather_facts({"meta": meta, "phases": [phase]}, phase,
                                      tree, lambda _l: None)
        real_v, real_f = gd.version_facts, gd.listing_fact
        gd.version_facts = lambda _d, _r: {"versionAnswer": "SENTINEL"}
        gd.listing_fact = lambda _r: {"exit": 0, "paths": ["SENTINEL"]}
        try:
            sa = M._affected_facts(tree, meta, changed)
            sb, _l = dpg._gather_facts({"meta": meta, "phases": [phase]}, phase,
                                       tree, lambda _l: None)
        finally:
            gd.version_facts, gd.listing_fact = real_v, real_f
    finally:
        shutil.rmtree(tree, ignore_errors=True)
    pick = lambda f: (f.get("versionAnswer"), f["related"]["paths"]
                      if "related" in f else f["listing"]["paths"])
    check("run-test-gate's affected facts and derive-phase-gate's gathered "
          "facts come from the one _gate_derive helper and agree over the "
          "same tree and changed paths: %r %r / %r %r"
          % (pick(a), pick(b), pick(sa), pick(sb)),
          pick(a) == pick(b)
          and pick(a) == ("v9", ["a.t", "#src/x y.py", "a.t", "#src/z.py"])
          and pick(sa) == pick(sb) == ("SENTINEL", ["SENTINEL"]))


def _shared_runner_cases(check):
    """`shf`: the facts a task's affected steps read are gathered by
    `_affected_tests`, the helper this run's gate-reach reading asks too - a
    recorder put in place of its runner hears every listing and the version
    command, each under the shared bound for its kind."""
    tree = tempfile.mkdtemp()
    heard = []
    real = M._affected.run_listing

    def recorded(project, meta, command, timeout):
        heard.append((project, command, timeout))
        if command == "echo v9":
            return {"exit": 0, "output": "v9\n"}
        return {"exit": 0, "output": "tests/test_heard.py\n"}
    try:
        meta = {"phaseGate": {"derived": {
            "listing": {"related": "printf 'never run\\n' # {paths}"},
            "verifiedOn": {"command": "echo v9", "answer": "v9"}}}}
        M._affected.run_listing = recorded
        try:
            facts = M._affected_facts(tree, meta, ["src/a.md"])
        finally:
            M._affected.run_listing = real
    finally:
        shutil.rmtree(tree, ignore_errors=True)
    bounds = dict((command, timeout) for _p, command, timeout in heard)
    check("shf1 run-test-gate's affected facts are `_affected_tests`' "
          "gathering: its runner hears the version command and the related "
          "listing, in the gate's tree, and the listing's answer is the fact "
          "read: %r" % ((heard, facts.get("related")),),
          [c for _p, c, _t in heard][:1] == ["echo v9"]
          and any("src/a.md" in c for _p, c, _t in heard)
          and all(p == tree for p, _c, _t in heard)
          and (facts.get("related") or {}).get("paths")
          == ["tests/test_heard.py"])
    check("shf2 ...each under the one bound the shared module holds for its "
          "kind, and run-test-gate keeps no second copy of either: %r"
          % ((bounds, [n for n in ("AFFECTED_LISTING_TIMEOUT_SECONDS",
                                   "AFFECTED_GIT_TIMEOUT_SECONDS")
                       if hasattr(M, n)]),),
          bounds.get("echo v9") == M._affected.GIT_TIMEOUT_SECONDS
          and [t for c, t in bounds.items() if "src/a.md" in c]
          == [M._affected.LISTING_TIMEOUT_SECONDS]
          and not [n for n in ("AFFECTED_LISTING_TIMEOUT_SECONDS",
                               "AFFECTED_GIT_TIMEOUT_SECONDS")
                   if hasattr(M, n)])


def _selection_fixture(root):
    """A committed project whose plan carries a related listing, one task
    declaring two files, and two untracked files in `app/`: the changed set of a
    task asked about its own files. Returns `(mpath, manifest, commands)`."""
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    os.makedirs(os.path.join(root, ".claude"))
    os.makedirs(os.path.join(root, "app"))
    os.makedirs(os.path.join(root, "tests"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    related = "printf '%s\\n' tests/smoke_test.sh # {paths}"
    task = {"id": "P1.2", "title": "move", "status": "in_progress",
            "files": ["app/new.tsx", "app/more.tsx"],
            "tests": {"mode": "regression", "gate": ["sh tests/i18n_test.sh"]}}
    phase = {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": ["wide"], "tasks": [task]}
    meta = {"version": 3, "buildCommands": {"wide": "true"},
            "phaseGate": {"derived": {
                "listing": {"related": related},
                "verifiedOn": {"command": "echo v1", "answer": "v1"}}}}
    with open(mpath, "w") as fh:
        json.dump({"meta": meta, "phases": [
            {"id": "P1", "title": "one", "shard": "phases/P1.json"}]}, fh)
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump(phase, fh)
    for rel in ("tests/smoke_test.sh", "tests/i18n_test.sh"):
        with open(os.path.join(root, rel), "w") as fh:
            fh.write("exit 0\n")
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    for rel in ("app/new.tsx", "app/more.tsx"):
        with open(os.path.join(root, rel), "w") as fh:
            fh.write("export {}\n")
    return mpath, {"meta": meta, "phases": [phase]}, [
        ("sh tests/i18n_test.sh", "sh tests/i18n_test.sh")]


def _selection_cache_cases(check):
    """`sel`: the affected selection is gathered once per tree identity. A
    second ask over the same identity reads the answer kept the first time;
    each input the answer depends on - the plan's meta, the task's declared
    files, a file outside the recorder paths - is part of the identity, so
    moving it asks again; a write the recorder itself makes is not, so it does
    not. Each of those is a case that goes red when its input is left out of
    the key, and the last is the one that goes red when the key is widened."""
    root = _harness.fixture_root("run-test-gate-selection-")
    mpath, manifest, commands = _selection_fixture(root)
    gathered = []
    real = M._affected.gather_facts

    def counting(project, meta, changed, seen=None, sources=True):
        gathered.append(list(changed))
        return real(project, meta, changed, seen=seen, sources=sources)

    def ask(plan=None, **over):
        args = dict(records=(), seen={}, project=root, manifest_path=mpath)
        args.update(over)
        return M.affected_steps(root, False, plan or manifest, "P1", "P1.2",
                                commands, **args)

    M._affected.gather_facts = counting
    try:
        first = ask()
        count_first = len(gathered)
        second = ask()
        check("sel1 A SECOND ASK OVER THE SAME IDENTITY DOES NOT GATHER: the "
              "first ask gathered the facts once, the second read the kept "
              "answer and gathered none, and its steps, published commands "
              "and info are the first's: %r / %r"
              % (gathered, (first, second)),
              count_first == 1 and len(gathered) == 1 and second == first
              and first[2].get("suites") is not None)

        moved = json.loads(json.dumps(manifest))
        moved["meta"]["phaseGate"]["derived"]["listing"]["related"] = \
            "printf '%s\\n' tests/smoke_test.sh tests/i18n_test.sh # {paths}"
        third = ask(plan=moved)
        check("sel2 A CHANGE TO meta.phaseGate ASKS AGAIN: the same tree, the "
              "same task and a different recorded listing is a different "
              "selection, and its answer is the new listing's, not the kept "
              "one: %r / %r" % (len(gathered), third[2].get("suites")),
              len(gathered) == 2 and third != first
              and third[2].get("suites") != first[2].get("suites"))

        wider = json.loads(json.dumps(manifest))
        wider["phases"][0]["tasks"][0]["files"] = ["app/new.tsx"]
        ask(plan=wider)
        check("sel3 A CHANGE TO THE TASK'S FILES ASKS AGAIN: the tree and the "
              "plan's meta are the first ask's, the declared files are not, "
              "so the changed set the selection is asked about is not either: "
              "%r" % (gathered,),
              len(gathered) == 3 and gathered[2] == ["app/new.tsx"]
              and sorted(gathered[0]) == ["app/more.tsx", "app/new.tsx"])

        with open(os.path.join(root, "app", "new.tsx"), "w") as fh:
            fh.write("export const moved = 1\n")
        ask()
        check("sel4 A FILE OUTSIDE THE RECORDER PATHS ASKS AGAIN: the same "
              "paths changed, one of them with other bytes - the path set "
              "alone would read it as the same tree: %r" % (len(gathered),),
              len(gathered) == 4)

        ask()
        with open(os.path.join(root, "docs", "audit", "phases", "P1.json")) as fh:
            shard = json.load(fh)
        shard["tasks"][0]["notes"] = ["written by a recorded run"]
        with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
                  "w") as fh:
            json.dump(shard, fh)
        os.makedirs(os.path.join(root, "docs", "audit", "journal"), exist_ok=True)
        with open(os.path.join(root, "docs", "audit", "journal", "2026-11.x.jsonl"),
                  "w") as fh:
            fh.write("{}\n")
        ask()
        check("sel5 ALLOW: A WRITE THE RECORDER ITSELF MAKES IS NOT A MOVE OF "
              "THE TREE - a shard and a journal row written between two asks "
              "leave the identity where it was, so the ask after them still "
              "reads the answer kept: %r" % (len(gathered),),
              len(gathered) == 4)

        before = _tree_stamp.content_digest(
            root, excluded=_ev_io.recorded_paths(root, mpath)[0])
        porcelain = _harness.git(root, "status", "--porcelain", "-uall",
                                 prefix=_PLAIN_GIT)
        ask(plan=moved)
        after = _tree_stamp.content_digest(
            root, excluded=_ev_io.recorded_paths(root, mpath)[0])
        stored = M._affected.selection_store(root)
        check("sel6 THE KEPT ANSWER IS NOT IN THE TREE IT JUDGES: it lives "
              "under git's own directory, so writing one moves neither the "
              "content identity nor what git reports: %r / %r"
              % (stored, (before == after)),
              stored is not None and os.path.isdir(stored)
              and os.path.realpath(stored).startswith(
                  os.path.realpath(os.path.join(root, ".git")) + os.sep)
              and before == after
              and _harness.git(root, "status", "--porcelain", "-uall",
                               prefix=_PLAIN_GIT) == porcelain)

        mark = len(gathered)
        ask(project=None, manifest_path=None)
        ask(project=None, manifest_path=None)
        check("sel7 A CALLER THAT NAMES NO PROJECT AND NO PLAN IS NEVER "
              "SERVED A KEPT ANSWER: with nothing to take the identity over "
              "there is no key, and each ask gathers: %r"
              % (len(gathered) - mark,),
              len(gathered) - mark == 2)

        for name in os.listdir(stored):
            with open(os.path.join(stored, name), "w") as fh:
                fh.write("{not json")
        mark = len(gathered)
        broken = ask()
        check("sel8 A KEPT ANSWER THAT CANNOT BE READ IS NOT AN ANSWER: the "
              "ask gathers and returns a selection, and says nothing is wrong "
              "with the run: %r" % (len(gathered) - mark,),
              len(gathered) - mark == 1 and broken[2].get("suites") is not None)

        more = os.path.join(root, "app", "more.tsx")
        with open(more) as fh:
            resting = fh.read()

        def moving(project, meta, changed, seen=None, sources=True):
            with open(more, "a") as fh:
                fh.write("// moved while measured\n")
            return counting(project, meta, changed, seen=seen, sources=sources)
        M._affected.gather_facts = moving
        ask(plan=wider)
        M._affected.gather_facts = counting
        # THE TREE IS PUT BACK to what it was when the identity was first
        # read, so an answer kept under that identity would be served now.
        with open(more, "w") as fh:
            fh.write(resting)
        mark = len(gathered)
        ask(plan=wider)
        check("sel9 AN ANSWER MEASURED WHILE THE TREE MOVED IS NOT KEPT: the "
              "identity read after the gathering is not the one read before, "
              "so the tree put back to the first one is asked again rather "
              "than served an answer about what it was becoming: %r"
              % (len(gathered) - mark,),
              len(gathered) - mark == 1)

        # THE PLUGIN'S OWN CODE IS PART OF THE IDENTITY: one of the modules that
        # make the selection reads as other bytes, and the same tree, plan and
        # task are asked again.
        ask(plan=wider)
        held_path = M._loader.script_path
        # Outside the project: a file in it would move the tree's identity.
        elsewhere = tempfile.mkdtemp(prefix="rtg-selection-code-")
        other = os.path.join(elsewhere, "other-gate-derive.py")
        with open(other, "w") as fh:
            fh.write("# a selection written by other code\n")
        M._loader.script_path = lambda name, *a, **k: (
            other if name == "_gate_derive.py" else held_path(name, *a, **k))
        mark = len(gathered)
        try:
            ask(plan=wider)
        finally:
            M._loader.script_path = held_path
            shutil.rmtree(elsewhere, ignore_errors=True)
        check("sel10 THE CODE THAT MADE A SELECTION IS PART OF ITS KEY: the "
              "same tree, plan and task, with one module of the selection read "
              "as other bytes, is asked again: %r" % (len(gathered) - mark,),
              len(gathered) - mark == 1)
    finally:
        M._affected.gather_facts = real


def _gate_reach_cases(check):
    """`grh`: a task's measured run says which declared files no suite it runs
    reaches, beside the verdict and on the row it records.

    A passed gate is evidence only for what its suites read. The reading is the
    run's own: the task's gate plus the affected suites that joined it, over the
    facts the affected selection gathers.

    THE FIXTURE TELLS THE READINGS APART. `src/m.py` is reached only through
    `tests/test_m.py`'s import, so a reading of file names alone would name it;
    `CHANGELOG.md` is reached only once the recorded related listing names a
    suite for it and that suite joins the run, so a reading that ignored the
    joined suites would still name it there.
    """
    root = _harness.fixture_root("run-test-gate-reach-")
    for sub in (("docs", "audit", "phases"), (".claude",), ("src",),
                ("tests",)):
        os.makedirs(os.path.join(root, *sub))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    evidence = os.path.join(root, "docs", "audit", "evidence")
    own = "python3 tests/test_m.py"
    plan = {"meta": {"version": 3, "buildCommands": {"wide": "true"}},
            "phases": [{"id": "P1", "title": "one",
                        "shard": "phases/P1.json"}]}

    def write_plan():
        with open(mpath, "w") as fh:
            json.dump(plan, fh)
    write_plan()
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump({"id": "P1", "title": "one", "status": "in_progress",
                   "testGate": ["wide"], "tasks": [
                       {"id": "P1.1", "title": "a gap",
                        "status": "in_progress",
                        "files": ["CHANGELOG.md", "src/m.py",
                                  "tests/test_m.py"],
                        "tests": {"mode": "regression", "gate": [own]}},
                       {"id": "P1.2", "title": "reached",
                        "status": "in_progress",
                        "files": ["src/m.py", "tests/test_m.py"],
                        "tests": {"mode": "regression", "gate": [own]}}]},
                  fh)
    tally = "%d/%d cases passed" % (1, 1)
    suite = ("import os, sys\n"
             "sys.path.insert(0, os.path.join(os.getcwd(), 'src'))\n"
             "import m\nprint('PASS t1 src/m.py imports')\nprint(%r)\n"
             % (tally,))
    for rel, body in (("src/m.py", "X = 1\n"), ("CHANGELOG.md", "# log\n"),
                      ("tests/test_m.py", suite),
                      ("tests/test_docs.py",
                       "print('PASS d1 reads')\nprint(%r)\n" % (tally,))):
        with open(os.path.join(root, *rel.split("/")), "w") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    for rel, body in (("src/m.py", "X = 2\n"), ("CHANGELOG.md", "# log 2\n")):
        with open(os.path.join(root, *rel.split("/")), "w") as fh:
            fh.write(body)
    lead = "gate reach: "

    def reach_lines(lines):
        return [ln.strip() for ln in lines if ln.strip().startswith(lead)]

    def run(task_id, extra=()):
        lines = []
        code = M.main([mpath, "P1", "--task", task_id, "--project-dir", root,
                       "--record"] + list(extra), out=lines.append)
        return code, lines, _task_run(evidence, task_id)

    def gap_paths(reach):
        return [g.get("path") for g in (reach or {}).get("gaps") or []
                if isinstance(g, dict)]

    try:
        code, lines, row = run("P1.1")
        said = reach_lines(lines)
        check("grh1 a task gate whose suites reach no suite of a declared file "
              "names that file, once, in the run's output - the document no "
              "suite reads, not the module the gate's suite imports nor the "
              "suite the gate runs: %r" % ((code, said),),
              len(said) == 1 and "CHANGELOG.md" in said[0]
              and "src/m.py" not in said[0]
              and "tests/test_m.py" not in said[0].split(" -- ")[0])
        check("grh2 ...and the evidence row it records keeps the same "
              "observation as data, one gap with its reason: %r"
              % (row.get("gateReach"),),
              gap_paths(row.get("gateReach")) == ["CHANGELOG.md"]
              and all(g.get("why") for g in
                      (row.get("gateReach") or {}).get("gaps") or []))

        jlines = []
        M.main([mpath, "P1", "--task", "P1.1", "--project-dir", root,
                "--json", "--no-reuse"], out=jlines.append)
        try:
            body = json.loads("\n".join(jlines))
        except ValueError:
            body = {}
        check("grh3 ...and `--json` carries it as `gateReach`: %r"
              % ((body.get("gateReach") if isinstance(body, dict) else body),),
              isinstance(body, dict)
              and gap_paths(body.get("gateReach")) == ["CHANGELOG.md"])

        code, lines, row = run("P1.2")
        check("grh4 SECOND-DIRECTION CASE: a gate whose suites reach every "
              "declared file prints no reach line and records an empty gap "
              "list - a reading that named every file would fail here: %r"
              % ((code, reach_lines(lines), row.get("gateReach")),),
              reach_lines(lines) == []
              and isinstance(row.get("gateReach"), dict)
              and gap_paths(row.get("gateReach")) == [])

        tcode, ttxt = _cli([mpath, "P1", "--task", "P1.1", "--project-dir",
                            root, "--no-reuse"])
        qcode, qtxt = _cli([mpath, "P1", "--task", "P1.2", "--project-dir",
                            root, "--no-reuse"])
        check("grh5 the short output keeps the reach line: a green run with a "
              "gap is told in full, never clipped to its one success line - "
              "while the same green run with no gap still is: %r"
              % ((tcode, ttxt[-600:], qcode, qtxt[-300:]),),
              tcode == 0 and len(reach_lines(ttxt.splitlines())) == 1
              and "CHANGELOG.md" in reach_lines(ttxt.splitlines())[0]
              and qcode == 0 and len(qtxt.strip().splitlines()) == 1
              and qtxt.startswith("[run-test-gate] GATE GREEN"))

        plan["meta"]["phaseGate"] = {"derived": {
            "listing": {"related": "printf '%s\\n' tests/test_docs.py "
                                   "# {paths}"},
            "verifiedOn": {"command": "echo v1", "answer": "v1"}}}
        write_plan()
        code, lines, row = run("P1.1", ("--no-reuse",))
        names = [s.get("name") for s in row.get("steps") or []]
        check("grh6 THE SUITES THAT JOINED THE RUN COUNT: once the recorded "
              "related listing names a suite for the document and that suite "
              "joins as an affected step, the document is reached and nothing "
              "is said: %r" % ((names, reach_lines(lines),
                                row.get("gateReach")),),
              "affected/related: tests/test_docs.py" in names
              and reach_lines(lines) == []
              and isinstance(row.get("gateReach"), dict)
              and gap_paths(row.get("gateReach")) == [])

        # The arming is read from inside the gathering itself: the shared
        # runner's recorder looks at the handler the stop signal has.
        heard = []
        real = M._affected.run_listing
        before = signal.getsignal(signal.SIGTERM)

        def recorded(project, meta, command, timeout):
            heard.append(signal.getsignal(signal.SIGTERM))
            return real(project, meta, command, timeout)
        M._affected.run_listing = recorded
        try:
            run("P1.1", ("--no-reuse",))
        finally:
            M._affected.run_listing = real
        check("grh7 the listings the reading runs run with the stop signals "
              "armed, so a SIGTERM tears their groups down rather than "
              "leaving them running; the handler is given back after: %r"
              % ((sorted(set(repr(h) for h in heard)), before,
                  signal.getsignal(signal.SIGTERM)),),
              heard and all(h not in (signal.SIG_DFL, None, before)
                            for h in heard)
              and signal.getsignal(signal.SIGTERM) == before)

        code, _lines, _row = run("P1.2", ("--no-reuse",))
        real_reach = M.gate_reach

        def broken(*_a, **_k):
            raise RuntimeError("the reach reading broke")
        M.gate_reach = broken
        try:
            code_b, lines_b, row_b = run("P1.2", ("--no-reuse",))
        finally:
            M.gate_reach = real_reach
        not_asked = [ln.strip() for ln in lines_b
                     if ln.strip().startswith("gate reach not asked: ")]
        check("grh8 the reading is advisory and fails open: an exception in "
              "it leaves the gate's exit as it was, prints one line saying "
              "the reach was not asked and why, and the row says so: %r"
              % ((code_b, not_asked, row_b.get("gateReachNotAsked")),),
              code_b == code and len(not_asked) == 1
              and "the reach reading broke" in not_asked[0]
              and "the reach reading broke"
              in str(row_b.get("gateReachNotAsked")))

        # A READING THE SIZE A WIDE PHASE PRODUCES: one gap whose derivation
        # selects far more suites than a line can name, a reason far past a
        # value's bound, and more gaps than a row keeps. The reading is faked so
        # the size is the fixture's; the bound is the printer's and the row's.
        cap = M._ev.MAX_PATHS
        limit = M._ev._journal_io.MAX_VALUE_CHARS
        wide = ["tests/test_s%03d.py" % (i,) for i in range(cap + 160)]

        def huge(*_a, **_k):
            return {"gaps": [{"path": "CHANGELOG.md", "why": "selects " * 600,
                              "suites": wide}]
                    + [{"path": "docs/g%d.md" % (i,), "why": "no suite",
                        "suites": []} for i in range(cap + 5)]}
        M.gate_reach = huge
        try:
            code_h, lines_h, row_h = run("P1.1", ("--no-reuse",))
        finally:
            M.gate_reach = real_reach
        said_h = reach_lines(lines_h)
        cut_h = [ln.strip() for ln in lines_h
                 if ln.strip().startswith("gate reach cut: ")]
        kept_h = row_h.get("gateReach") or {}
        first_h = (kept_h.get("gaps") or [{}])[0]
        # Counted, not found: the suites the first line names, and the tail
        # that must account for every one it did not - the whole selection,
        # not the part a row keeps.
        shown_h = said_h[0].count("tests/test_s") if said_h else 0
        check("grh9 EVERY REACH FIELD IS BOUNDED: the printed gap lines stop at "
              "MAX_PATHS and one line counts the rest, the first line names "
              "only the suites a sample's budget holds and says how many it "
              "left out, and the row keeps a capped suite list and a bounded "
              "reason - where the unbounded reading joined every suite: %r"
              % ((len(said_h), cut_h, len(said_h[0]) if said_h else None,
                  len(first_h.get("suites") or []),
                  first_h.get("suitesDropped"), len(first_h.get("why") or "")),),
              len(said_h) == cap and len(cut_h) == 1
              and " 6 more " in cut_h[0]
              and said_h and "CHANGELOG.md" in said_h[0]
              and len(said_h[0]) < (len(lead) + len("CHANGELOG.md") + limit
                                    + M.SAMPLE_BUDGET + 200)
              and 0 < shown_h < len(wide)
              and ("and %d more" % (len(wide) - shown_h,)) in said_h[0]
              and len(first_h.get("suites") or []) == cap
              and first_h.get("suitesDropped") == len(wide) - cap
              and 0 < len(first_h.get("why") or "") <= limit
              and "gate" not in kept_h)

        # A REPEAT RUNS NOTHING, SO IT READS NO REACH: the reading's listings
        # are a measured run's cost alone. Counted through the function the
        # run calls, so a reading moved anywhere before the reuse lookup is
        # seen here.
        calls = []

        def counted(*a, **k):
            calls.append(1)
            return real_reach(*a, **k)
        M.gate_reach = counted
        try:
            run("P1.2", ("--no-reuse",))
            measured_calls = len(calls)
            code_r, lines_r, row_r = run("P1.2")
        finally:
            M.gate_reach = real_reach
        repeated = any("GATE VERDICT REUSED" in ln for ln in lines_r)
        check("grh10 a repeated verdict starts no reach reading of its own, "
              "while the measured run before it read it once - a reading that "
              "ran whatever the verdict would be counted twice here: %r"
              % ((measured_calls, len(calls), repeated),),
              measured_calls == 1 and len(calls) == 1 and repeated)

        # A STOP DURING EITHER ARMED WINDOW BEFORE THE MEASUREMENT: the
        # affected gathering, then the reach reading. The armed handler raises
        # the interrupt naming its signal (`_proc_group.raiser`); raised here
        # directly after checking it is armed, so no real signal can kill the
        # suite on a platform whose SIGTERM is a termination.
        def stopped(*_a, **_k):
            if signal.getsignal(signal.SIGTERM) in (signal.SIG_DFL, None,
                                                    before):
                raise RuntimeError("the stop signal was not armed here")
            raise KeyboardInterrupt("SIGTERM")
        outcomes = []
        for owner, name in ((M, "affected_steps"), (M, "gate_reach")):
            real_fn = getattr(owner, name)
            setattr(owner, name, stopped)
            # A run recorded would REPLACE P1.1's record, so what moved is
            # whether the record still names the run it named before.
            rows_before = _task_run(evidence, "P1.1").get("runId")
            got = []
            try:
                code_s = M.main([mpath, "P1", "--task", "P1.1",
                                 "--project-dir", root, "--record",
                                 "--no-reuse"], out=got.append)
            except BaseException as exc:
                code_s = "raised %s(%s)" % (type(exc).__name__, exc)
            finally:
                setattr(owner, name, real_fn)
            told = [ln for ln in got if "SIGTERM" in ln]
            outcomes.append((name, code_s, told,
                             int(_task_run(evidence, "P1.1").get("runId")
                                 != rows_before),
                             signal.getsignal(signal.SIGTERM) == before))
        check("grh11 a stop during the gathering or the reach reading ends the "
              "run as a stop does - exit 1, one line naming the signal and "
              "saying nothing was run or recorded, no row, the handler given "
              "back - rather than a traceback: %r" % (outcomes,),
              all(code_s == M.E_FAIL and len(told) == 1
                  and "nothing was run" in told[0]
                  and "nothing was recorded" in told[0]
                  and added == 0 and restored
                  for _n, code_s, told, added, restored in outcomes))

        # A REPEAT CARRIES THE REACH ITS MEASURED RUN READ. The verdict a
        # committer most often sees is a repeat; its reach is still the prior
        # row's answer, because the reuse identity holds the tree and the gate
        # it was read over. The listing that reached the document is dropped
        # so the measured run has a gap to carry.
        del plan["meta"]["phaseGate"]
        write_plan()
        _code_m, _lines_m, row_m = run("P1.1", ("--no-reuse",))
        calls[:] = []
        M.gate_reach = counted
        try:
            code_c, lines_c, row_c = run("P1.1")
            jlines_c = []
            M.main([mpath, "P1", "--task", "P1.1", "--project-dir", root,
                    "--json"], out=jlines_c.append)
        finally:
            M.gate_reach = real_reach
        try:
            body_c = json.loads("\n".join(jlines_c))
        except ValueError:
            body_c = {}
        said_c = reach_lines(lines_c)
        origin = row_m.get("runId") or "<no runId on the measured row>"
        check("grh12 a REPEATED verdict prints the gap its measured run read, "
              "once, naming that run, and its row and `--json` carry the same "
              "gap - with no reading of its own: %r"
              % ((gap_paths(row_m.get("gateReach")), origin, said_c,
                  row_c.get("gateReach"),
                  body_c.get("gateReach") if isinstance(body_c, dict)
                  else body_c, len(calls)),),
              gap_paths(row_m.get("gateReach")) == ["CHANGELOG.md"]
              and any("GATE VERDICT REUSED" in ln for ln in lines_c)
              and len(said_c) == 1 and "CHANGELOG.md" in said_c[0]
              and origin in said_c[0]
              and gap_paths(row_c.get("gateReach")) == ["CHANGELOG.md"]
              and isinstance(body_c, dict)
              and gap_paths(body_c.get("gateReach")) == ["CHANGELOG.md"]
              and calls == [])

        # A WIDEN REASON AS THE DERIVATION WORDS IT, through its own producer:
        # a failed listing's command and exit, then the consequence. The
        # bound is for the part that varies; the fixed lead in front of it
        # must not spend it. The second path's cause is far past any bound,
        # so a reading that stopped bounding would keep all of it.
        real_answers = M._affected.reach_answers
        widen = M._affected._widened(
            "`npx vitest list --json --filesOnly` exited 1", [])["widen"]
        endless = M._affected._widened("`%s` exited 2" % ("y" * 600,),
                                       [])["widen"]

        def widened(_project, _meta, _phase, _entries, _runs, paths, _seen):
            return dict((p, {"suites": [], "settled": False,
                             "widen": widen if p == "CHANGELOG.md"
                             else endless}) for p in paths)
        M._affected.reach_answers = widened
        try:
            _code_w, lines_w, row_w = run("P1.1", ("--no-reuse",))
        finally:
            M._affected.reach_answers = real_answers
        said_w = [ln for ln in reach_lines(lines_w) if "CHANGELOG.md" in ln]
        kept_w = dict((g.get("path"), " ".join(
            str(v) for k, v in sorted(g.items())
            if k != "path" and isinstance(v, str)))
            for g in (row_w.get("gateReach") or {}).get("gaps") or []
            if isinstance(g, dict))
        long_w = kept_w.get("src/m.py") or ""
        check("grh13 a widen reason keeps its EXIT CODE AND CONSEQUENCE on the "
              "row and the printed line - the fixed lead does not spend the "
              "bound - while a cause past the bound is still cut on both: %r"
              % ((widen, said_w, kept_w.get("CHANGELOG.md"), len(long_w),
                  [len(ln) for ln in reach_lines(lines_w)
                   if "src/m.py" in ln]),),
              len(said_w) == 1
              and all(part in said_w[0] and part in (kept_w.get("CHANGELOG.md")
                                                     or "")
                      for part in ("npx vitest list", "exited 1",
                                   "the task's gate widens to the phase gate"))
              and 0 < len(long_w) < 2 * limit + 40
              and "y" * limit not in long_w
              and [ln for ln in reach_lines(lines_w) if "src/m.py" in ln]
              and all("y" * limit not in ln for ln in reach_lines(lines_w)))

        # WHAT A REPEAT SAYS FOR EACH SHAPE ITS SOURCE ROW CAN HOLD. A row
        # with no reading is said as unrecorded, never as every file reached;
        # an empty gap list IS every file reached, and says nothing - the
        # second direction, for a repeat that always printed a line. A row's
        # gaps are capped with the cut counted, and the count is printed.
        def repeated(extra):
            src = dict({"runId": "R-SRC", "ts": "t", "status": "passed",
                        "failed": []}, **extra)
            return M.repeated_reach_lines(
                root, M.reused_result({"key": "k", "basis": "b"}, src, 0))
        bare = repeated({})
        empty = repeated({"gateReach": {"gaps": []}})
        failed_r = repeated({"gateReachNotAsked": "RuntimeError: it broke"})
        capped = repeated({"gateReach": {
            "gaps": [{"path": "docs/a.md", "why": "no suite", "suites": []},
                     {"path": "docs/b.md", "why": "no suite", "suites": []}],
            "gapsDropped": 3}})
        check("grh14 a repeat whose source row holds no reading says, in one "
              "not-asked line naming that run, that the reach was not read; an "
              "empty gap list prints nothing; a recorded failure is repeated "
              "with its run; a capped gap list counts the cut the row kept: %r"
              % ((bare, empty, failed_r, capped),),
              len(bare) == 1
              and bare[0].startswith(M.GATE_REACH_NOT_ASKED_LEAD)
              and "R-SRC" in bare[0] and "--no-reuse" in bare[0]
              and empty == []
              and len(failed_r) == 1 and "it broke" in failed_r[0]
              and "R-SRC" in failed_r[0]
              and len(capped) == 3
              and all("R-SRC" in ln for ln in capped[:2])
              and capped[2].startswith(M.GATE_REACH_CUT_LEAD)
              and " 3 more " in capped[2])
    finally:
        _harness.remove_tree(root)


def _follower_cases(check):
    """A step that owes a follower prints one line; the run records it on the row
    as `followersOwed`, the record the drive regenerates or widens from."""
    repo = _mini_repo("rtg-follow-")
    ids, identity = {"taskId": "P1.1", "phaseId": "P1"}, {"runId": "r-follow"}

    def _row(text, code=1):
        res = M.run_gate(repo, [("selftests", "python3 tools/sweep-selftests.py")],
                         runner=lambda _p, _c, _t=None: (code, text, {}))
        return _ev_io.row_for(repo, res, "task", ids, identity)

    try:
        # A generated file some step owns: the step prints the record, the row
        # keeps it. No module owns it here - the record is what the line carries.
        owed = {"path": "docs/generated.txt", "recipe": "make generated",
                "owner": "generator"}
        row = _row("FAIL g1 the generated file is stale\n"
                   + _ev_io.follower_line(owed["path"], owed["recipe"], owed["owner"])
                   + "\n")
        check("a step that prints a follower line gets an evidence row whose "
              "followersOwed names that path with its recipe and owner: %r"
              % (row.get("followersOwed"),),
              row.get("followersOwed") == [owed] and "followersUnread" not in row)

        cra = _loader.load(os.path.join(_output.REPO_ROOT, "tools",
                                        "check-rendered-artifacts.py"), "cra_follow")
        stale = ["examples/acme-store/acme-store-audit.html", "docs/demo-large.html"]
        lines, code = cra.arm_verdict((cra.FRESH_ARM,), drift=lambda: [
            (rel, "differs from a fresh render") for rel in stale])
        row = _row("\n".join(lines) + "\n", code)
        printed = "\n".join(lines)
        check("a STALE rendered artifact is recorded in followersOwed with the "
              "refresh command check-rendered-artifacts printed: %r"
              % (row.get("followersOwed"),),
              code == 1
              and row.get("followersOwed") == [
                  {"path": rel, "recipe": cra.refresh_for(src),
                   "owner": "check-rendered-artifacts"}
                  for rel, src in ((stale[0], stale[0]), ("docs/index.html", stale[0]),
                                   (stale[1], stale[1]))]
              and all(cra.refresh_for(rel).split("\n")[0] in printed for rel in stale))

        # THE TWIN, for the over-firing direction: a step that names no follower
        # leaves the key off the row, and a marked line that is not a record is
        # counted rather than read as nothing owed.
        quiet = _row("all good\n", 0)
        broken = _row("FOLLOWER-OWED {not json\nFOLLOWER-OWED {\"path\": \"x\"}\n")
        check("fow1 a run whose steps name no follower writes no followersOwed, and "
              "a marked line that is not a follower record is counted as unread: "
              "%r" % ((quiet.get("followersOwed"), broken.get("followersUnread"),
                       broken.get("followersOwed")),),
              "followersOwed" not in quiet and "followersUnread" not in quiet
              and broken.get("followersUnread") == 2
              and "followersOwed" not in broken)
    finally:
        _harness.remove_tree(repo)


# The case lines of a sandbox run whose two suites were red for the host's
# reason, not the task's: each FAIL line verbatim from that run's sweep output,
# under the paths those suites have in this tree. The passing line and every
# tally around them are built here.
K03R_LOCKS = "tests/test__locks.py"
K03R_GATE = "tests/test_run_test_gate.py"
K03R_FAILS = {
    K03R_LOCKS: ("FAIL pz0 the fixture is an unreaped zombie the bare signal "
                 "probe still sees (state '', kill(pid, 0) answered: success)",
                 "FAIL pid_alive reads an unreaped zombie as gone and a live "
                 "process as alive (zombie answered True, live answered True)"),
    K03R_GATE: ("FAIL a torn-down group's grandchild is judged gone by one "
                "deadline helper on the product's liveness rule, a zombie "
                "counts as gone, and no suite reads a killed process's "
                "liveness once after a fixed sleep (first_look=True "
                "solo_gone=False product_pid_alive=True group_gone=False "
                "self_gone=False offenders={})",)}


def sweep_red(fails, passing=3):
    """The selftest sweep's output for a run red on each file `fails` maps to
    its FAIL lines: every file's output reprinted under its `--- <path>: <why>
    ---` header, then the sweep's own FAIL line per file and its summary, which
    counts `passing` more files as ok. Green - the summary alone - for an empty
    `fails`."""
    blocks, tail = [], []
    for path in sorted(fails):
        lines = list(fails[path])
        blocks.append("--- %s: exited 1 ---\nPASS ok1 a case that passes\n%s\n"
                      "SELFTEST FAILED: %d/%d cases passed\n"
                      % (path, "\n".join(lines), 1, 1 + len(lines)))
        tail.append("FAIL  %s: exited 1\n" % (path,))
    files = len(fails) + passing
    return "%s%s%d/%d files ok, %d migrated to tests/, %d cases\n" % (
        "\n".join(blocks) + ("\n" if blocks else ""), "".join(tail),
        passing, files, 0, 7 * files)


def _base_red_case_cases(check):
    """A red read against its base BY THE FAILING CASE, per script: a suite is
    red at base only when the base run's lines name every case the task's run
    names in it, and a derived step - whose name carries its suite list, so a
    base run spells it differently or not at all - is matched to the base run
    by its suites and cases, never by its name."""
    repo = _mini_repo("rtg-basecase-")
    head = "c0ffee12"
    clean_digest, clean_basis = _tree_stamp.dirty_digest([])
    other = "tests/test__output.py"
    derived = "%spython: %s, %s" % (_ev_io.DERIVED_STEP_PREFIX, K03R_GATE, other)
    derived_base = "%spython: %s" % (_ev_io.DERIVED_STEP_PREFIX, K03R_GATE)
    extra_lock = dict(K03R_FAILS, **{K03R_LOCKS: K03R_FAILS[K03R_LOCKS] + (
        "FAIL pz7 a case only the task's change turns red",)})
    swapped = dict(K03R_FAILS, **{K03R_GATE: (
        "FAIL zz9 another case of the same suite that fails at base",)})

    def _res(steps):
        """`run_gate`'s answer for `[(name, text, exit)]`, each step's runner
        answering its own text."""
        outputs = dict(("cmd-%d" % (n,), (code, text))
                       for n, (_name, text, code) in enumerate(steps))
        return M.run_gate(repo, [(name, "cmd-%d" % (n,))
                                 for n, (name, _t, _c) in enumerate(steps)],
                          runner=_scripted(outputs))

    def _row(steps, run_id, task_id=None, scope="task"):
        ids = {"phaseId": "P1"}
        if task_id:
            ids["taskId"] = task_id
        row = _ev_io.row_for(repo, _res(steps), scope, ids,
                             {"runId": run_id, "ts": "2026-11-02T00:10:00Z"})
        row["testedState"] = dict(row.get("testedState") or {}, head=head,
                                  dirtyDigest=clean_digest,
                                  dirtyBasis=clean_basis)
        return row

    def _read(task_steps, base_steps):
        task = _res(task_steps)
        base = _row(base_steps, "r-base", scope="base")
        return M.base_red(task["steps"], head, "P1.1", [base])

    def _locks(fails):
        return {K03R_LOCKS: fails[K03R_LOCKS]}

    def _gate(fails):
        return {K03R_GATE: fails[K03R_GATE]}

    try:
        # The task's run: the declared sweep red on one file, and a derived step
        # over two suites red on the other. The base ran the declared sweep
        # alone, red on both files with the very same cases.
        task_steps = [("selftests", sweep_red(_locks(K03R_FAILS)), 1),
                      (derived, sweep_red(_gate(K03R_FAILS), passing=1), 1)]
        same = _read(task_steps, [("selftests", sweep_red(K03R_FAILS), 1)])
        # The same base, its locks file one case short of the task's, its other
        # file red on a different case than the task's derived step names.
        more = _read([("selftests", sweep_red(_locks(extra_lock)), 1),
                      (derived, sweep_red(_gate(K03R_FAILS), passing=1), 1)],
                     [("selftests", sweep_red(dict(K03R_FAILS, **_gate(swapped))),
                       1)])
        # Only the derived step red, and the base's derived step spelled with a
        # shorter suite list - its name no step of the task's run carries.
        only = [(derived, sweep_red(_gate(K03R_FAILS), passing=1), 1)]
        renamed = _read(only, [(derived_base, sweep_red(_gate(K03R_FAILS),
                                                        passing=0), 1)])
        green = _read(only, [(derived_base, sweep_red({}, passing=1), 0)])
        # A base run of another check entirely: nothing in it ran the suite.
        unrelated = _read(only, [("lint", "All checks passed!\n", 0)])
        task_lines = _res(task_steps)["steps"][1].get("failing")
    finally:
        _harness.remove_tree(repo)
    check("bc1 a derived step's red is matched to the base run by its suite and "
          "its cases: a base that ran the declared sweep alone, red on the same "
          "cases, reads as red at base too for both steps' suites, so the "
          "verdict is base-only: %r / lines %r" % (same, task_lines),
          same is not None and same.get("run") == "r-base"
          and same.get("atBase") == [K03R_LOCKS, K03R_GATE]
          and same.get("introduced") == [] and same.get("unknown") == []
          and same.get("verdict") == "base-only")
    check("bc2 a suite red at base is the task's when the task's run names a "
          "case in it the base run does not - by case, per script, for a "
          "declared and a derived step alike: %r" % (more,),
          more is not None and more.get("run") == "r-base"
          and more.get("introduced") == [K03R_LOCKS, K03R_GATE]
          and more.get("verdict") == "introduced")
    check("bc3 a base run whose derived step carries a name no step of the "
          "task's run carries is still the base run, found by the suite it "
          "ran: red on the same case it is red at base too: %r" % (renamed,),
          renamed is not None and renamed.get("run") == "r-base"
          and renamed.get("atBase") == [K03R_GATE]
          and renamed.get("verdict") == "base-only")
    check("bc4 THE TWIN: the same renamed base step GREEN charges the suite to "
          "the task, and a base run that ran no step over the suite at all is "
          "never base-only: %r / %r" % (green, unrelated),
          green is not None and green.get("run") == "r-base"
          and green.get("introduced") == [K03R_GATE]
          and green.get("verdict") == "introduced"
          and unrelated is not None and unrelated.get("verdict") != "base-only"
          and unrelated.get("atBase") == [])


def _base_red_evidence_cases(check):
    """A suite is red at base too only on CASE evidence both runs name: a red
    whose lines name no case, a case list cut at its bound, a crash label the
    harness prints with the same words whatever raised, and a suite list cut
    at its bound each leave the base unable to say, never base-only - because
    base-only stops the task with no writer session to look again."""
    repo = _mini_repo("rtg-baseevid-")
    head = "c0ffee34"
    clean_digest, clean_basis = _tree_stamp.dirty_digest([])
    suite = "tests/test_x.py"
    escape_body = ("FAIL selftest body raised before reaching the end - every "
                   "case after this point did NOT run (%s)")
    escape_block = ("FAIL xb9 RAISED WHILE ITS CASES WERE BEING BUILT - the "
                    "cases in THIS block did not run; every later block did (%s)")

    def _res(steps):
        outputs = dict(("cmd-%d" % (n,), (code, text))
                       for n, (_name, text, code) in enumerate(steps))
        return M.run_gate(repo, [(name, "cmd-%d" % (n,))
                                 for n, (name, _t, _c) in enumerate(steps)],
                          runner=_scripted(outputs))

    def _read(task_steps, base_steps):
        base = _ev_io.row_for(repo, _res(base_steps), "base", {"phaseId": "P1"},
                              {"runId": "r-base", "ts": "2026-11-05T00:10:00Z"})
        base["testedState"] = dict(base.get("testedState") or {}, head=head,
                                   dirtyDigest=clean_digest,
                                   dirtyBasis=clean_basis)
        return M.base_red(_res(task_steps)["steps"], head, "P1.1", [base])

    def _sweep_crash(path):
        """A sweep red on `path` whose own output printed no case at all: the
        file died on import, so the only line naming it is the sweep's own."""
        return ("--- %s: exited 1 ---\nTraceback (most recent call last):\n"
                "ImportError: cannot import name 'gone'\n\nFAIL  %s: exited 1\n"
                "2/3 files ok, 0 migrated to tests/, %d cases\n"
                % (path, path, 21))

    def _unknown_only(found, names):
        return (found is not None and found.get("run") == "r-base"
                and found.get("atBase") == [] and found.get("introduced") == []
                and found.get("verdict") == "not-knowable"
                and len(found.get("unknown") or []) == len(names)
                and all(any(n in u for u in found["unknown"]) for n in names))

    jest_step = ("unit", JEST_CART_FAIL, 1)
    many = ["FAIL mc%d a case the base fails too" % (n,)
            for n in range(_ev_io.MAX_FAILING + 3)]
    wide = dict(("tests/test_w%d.py" % (n,), ("FAIL wd%d a wide red" % (n,),))
                for n in range(_ev_io.MAX_PATHS + 3))
    try:
        jest = _read([jest_step], [jest_step])
        crash = _read([("selftests", _sweep_crash(suite), 1)],
                      [("selftests", _sweep_crash(suite), 1)])
        cut = _read([("selftests", sweep_red({suite: many}), 1)],
                    [("selftests", sweep_red({suite: many}), 1)])
        body = _read([("selftests", sweep_red(
                          {suite: (escape_body % ("KeyError: 'task'"),)}), 1)],
                     [("selftests", sweep_red(
                          {suite: (escape_body % ("TypeError: base"),)}), 1)])
        block = _read([("selftests", sweep_red(
                           {suite: (escape_block % ("KeyError: 'task'"),)}), 1)],
                      [("selftests", sweep_red(
                           {suite: (escape_block % ("TypeError: base"),)}), 1)])
        # The task's own case the base names too, beside a crash the task's
        # run printed and the base's did not: the crash is the task's to
        # explain, so the suite is not red at base on the case alone.
        crashed_too = _read(
            [("selftests", sweep_red({suite: (
                "FAIL ab1 a case the base fails too",
                escape_body % ("KeyError: 'task'",))}), 1)],
            [("selftests", sweep_red({suite: (
                "FAIL ab1 a case the base fails too",)}), 1)])
        # A suite list cut at its bound always comes with a case list cut at
        # its own, smaller bound, which be2 already refuses; so the cut suite
        # list is read on a step whose cases were NOT cut, its suites and
        # their basis taken from a real wide run, in each direction.
        wide_basis = _res([("selftests", sweep_red(wide), 1)])["steps"][0].get(
            "failingSuitesBasis")
        one_case = _res([("selftests", sweep_red(
            {suite: ("FAIL ab1 a case the base fails too",)}), 1)])["steps"][0]
        other = "tests/test_y.py"
        theirs_other = _res([("selftests", sweep_red(
            {other: ("FAIL yy1 a case of another file",)}), 1)])["steps"][0]
        cut_mine = M._charge_step(dict(one_case, failingSuitesBasis=wide_basis),
                                  [one_case])
        cut_theirs = M._charge_step(
            one_case, [dict(theirs_other, failingSuitesBasis=wide_basis)])
        whole_theirs = M._charge_step(one_case, [theirs_other])
        # THE ALLOW CASE, for every narrowing above: the task's one case, which
        # the base names too beside a crash of its own and a case of another
        # id, is red at base - a reading that refused every suite would pass
        # each case above and fail this one.
        allow = _read(
            [("selftests", sweep_red({suite: (
                "FAIL ab1 a case the base fails too",)}), 1)],
            [("selftests", sweep_red({suite: (
                "FAIL ab1 a case the base fails too",
                "FAIL ab2 another case the base alone fails",
                escape_body % ("TypeError: base",))}), 1)])
    finally:
        _harness.remove_tree(repo)
    check("be1 a suite red on both runs whose lines name no case on either "
          "side - a jest suite's bare titles, a sweep file that died before "
          "printing a case - is not red at base too: the two verdicts alone "
          "cannot say the same thing failed: %r / %r" % (jest, crash),
          _unknown_only(jest, ["src/cart.test.ts"])
          and _unknown_only(crash, [suite]))
    check("be2 a suite whose failing cases were cut at their bound on both "
          "runs is not red at base too, since a case past the cut is on "
          "neither row: %r" % (cut,),
          _unknown_only(cut, [suite]))
    check("be3 two runs whose only shared line is a fixed escape label - the "
          "body raised before its end, a block raised while being built - are "
          "not red at base too, whatever raised in each; nor is a task's case "
          "the base names when the task's run also crashed and the base's did "
          "not: %r / %r / %r" % (body, block, crashed_too),
          _unknown_only(body, [suite]) and _unknown_only(block, [suite])
          and _unknown_only(crashed_too, [suite]))
    check("be4 failing suites cut at their bound are not-knowable past the "
          "cut: the task's cut list leaves a suite it does not carry unread "
          "beside the one red at base, and the base's cut list cannot say a "
          "suite it does not carry was green there - the same base uncut "
          "does (%r): %r / %r / %r"
          % (wide_basis, cut_mine, cut_theirs, whole_theirs),
          M.CASES_CUT in (wide_basis or "")
          and cut_mine[0] == [suite] and cut_mine[1] == []
          and len(cut_mine[2]) == 1 and "selftests" in cut_mine[2][0]
          and cut_theirs[0] == [] and cut_theirs[1] == []
          and len(cut_theirs[2]) == 1 and suite in cut_theirs[2][0]
          and whole_theirs == ([], [suite], []))
    check("be5 THE ALLOW CASE: a task case the base also names is red at base "
          "too, and the verdict is base-only, beside a crash and another case "
          "the base alone printed: %r" % (allow,),
          allow is not None and allow.get("run") == "r-base"
          and allow.get("atBase") == [suite] and allow.get("unknown") == []
          and allow.get("introduced") == []
          and allow.get("verdict") == "base-only")


def _pytest_red(*suites):
    """pytest's own output for one failing test in each of `suites`."""
    return ("".join("FAILED %s::test_x - assert 0\n" % (s,) for s in suites)
            + "%d failed, 4 passed in 0.02s\n" % (len(suites),))


def _base_red_cases(check):
    """A task gate red on a suite its base is red on too: the verdict says so
    and names the base run, a suite red only in the task's run is charged to
    the task, no recorded base run is said rather than assumed - and the red
    still binds as red, so commit-task-work refuses each of them."""
    import _verdict_binding as _vb
    import _journal_io as _jio
    repo = _mini_repo("rtg-basered-")
    head, gate = "b6252aae", [("unit", "pytest -q")]
    ids = {"taskId": "P1.1", "phaseId": "P1"}

    def _res(text):
        return M.run_gate(repo, gate,
                          runner=lambda _p, _c, _t=None: (1, text, {}))

    # A base run is one whose tested tree WAS the base commit: the producer's own
    # digest of an empty status, and of a status holding one edited file.
    clean_digest, clean_basis = _tree_stamp.dirty_digest([])
    dirty_digest, dirty_basis = _tree_stamp.dirty_digest([" M a.py"])

    def _row(res, task_id, run_id, ts, at=head, clean=True):
        row = _ev_io.row_for(repo, res, "task",
                             {"taskId": task_id, "phaseId": "P1"},
                             {"runId": run_id, "ts": ts})
        row["testedState"] = dict(
            row.get("testedState") or {}, head=at,
            dirtyDigest=clean_digest if clean else dirty_digest,
            dirtyBasis=clean_basis if clean else dirty_basis)
        return row

    def _verdict(res, rows):
        found = M.base_red(res["steps"], head, "P1.1", rows)
        lines = []
        M.render(dict(res, baseRed=found), out=lines.append)
        return found, "\n".join(lines)

    def _refused(res, found, run_id):
        row = _row(dict(res, baseRed=found), "P1.1", run_id,
                   "2026-10-19T06:00:00Z")
        text = json.dumps(row) + "\n"
        answer = _vb.binding(repo, ids, ["unit"], "task", [],
                             os.path.join(repo, "audit-plan.json"), "record it",
                             "no gate", config=_jio.load_config(repo),
                             texts=[("ledger.jsonl", text)])
        return (row.get("status"), answer["state"], answer.get("arm"),
                (row.get("baseRed") or {}).get("run"))

    suite_s, suite_t = "tests/test_s.py", "tests/test_t.py"
    try:
        base = _row(_res(_pytest_red(suite_s)), "P1.0", "r-base",
                    "2026-10-19T05:00:00Z")
        # Two decoys the lookup must pass over: a run red on S at ANOTHER head,
        # and the task's own earlier attempt at this head - neither is the base.
        elsewhere = _row(_res(_pytest_red(suite_s, suite_t)), "P1.0",
                         "r-elsewhere", "2026-10-19T05:30:00Z", at="d83608a5")
        mine = _row(_res(_pytest_red(suite_s)), "P1.1", "r-mine",
                    "2026-10-19T05:40:00Z")
        # A third decoy, NEWER than the base: another task's red on S at this
        # head, on a tree carrying that task's own work - not the base commit.
        dirty_other = _row(_res(_pytest_red(suite_s)), "P1.5", "r-dirty",
                           "2026-10-19T05:50:00Z", clean=False)
        rows = [base, elsewhere, mine, dirty_other]

        only_s = _res(_pytest_red(suite_s))
        one, one_text = _verdict(only_s, rows)
        both = _res(_pytest_red(suite_s, suite_t))
        two, two_text = _verdict(both, rows)
        none, none_text = _verdict(only_s, [elsewhere, mine])
        dirty_only, dirty_text = _verdict(only_s, [elsewhere, mine, dirty_other])
        # The empty-status digest the clean test reads must be the one the
        # producer writes, including when every dirty line is a recorder write.
        clean_spellings = (
            _ev_io.tested_tree_clean({"dirtyDigest": clean_digest}),
            _ev_io.tested_tree_clean({"dirtyDigest": _tree_stamp.dirty_digest(
                [" M docs/audit/x.jsonl"], excluded=["docs/audit"])[0]}),
            _ev_io.tested_tree_clean({"dirtyDigest": dirty_digest}),
            _ev_io.tested_tree_clean({}))
        # THE SWEEP NAMES FILES THAT ARE NOT UNDER tests/: a FAIL line for a
        # file under tools/ or hooks/ is the sweep's verdict on a file it ran
        # as a suite, so it must be carried, never dropped under a basis that
        # says "named as failing".
        odd = ("tools/sweep-selftests.py", "plugins/audit/hooks/require-plan.py")
        odd_text = ("FAIL  %s: exited 1\nFAIL  %s: exited 1\nFAIL  %s: exited 1\n"
                    "%s/%s files ok, %s migrated to tests, %s cases\n"
                    % (odd[0], odd[1], suite_s, "6", "9", "0", "120"))
        odd_suites = M.failing_suites(odd_text)
        # A LEDGER THAT WILL NOT READ is said as that, never as "no base run".
        def _unreadable():
            raise OSError("ledger.jsonl: permission denied")
        unread = M.base_reading(only_s, "P1.1", _unreadable)
        unread_lines = M.base_red_lines(unread)
        refusals = [_refused(only_s, one, "r-one"), _refused(both, two, "r-two"),
                    _refused(only_s, none, "r-none")]
        # THE REAL PAIR, through the sweep runner: run 05:30:44Z.53629a was red
        # on one file and 05:41:28Z.21bec2, at the same head, on that file and
        # one more - each tail verbatim from the evidence ledger.
        sweep = [("selftests", "python3 tools/sweep-selftests.py")]
        refs, drive = ("tests/test__refs.py",
                       "tests/test_drive_phase.py")
        tail = ("PASS tests/test_drive_phase.py: every file the "
                "drive and its fixtures write in text mode names [truncated]\n"
                "SELFTEST FAILED: %s/%s cases passed\n%s"
                "%s/340 files ok, 155 migrated to tests, %s cases\n")
        at_base = tail % ("372", "373", "FAIL  %s: exited 1\n" % (drive,),
                          "339", "16030")
        at_task = tail % ("378", "379", "FAIL  %s: exited 1\nFAIL  %s: exited 1\n"
                          % (refs, drive), "338", "15755")

        def _sweep_res(text):
            return M.run_gate(repo, sweep,
                              runner=lambda _p, _c, _t=None: (1, text, {}))
        swept = _sweep_res(at_task)
        sweep_base = _row(_sweep_res(at_base), "P130.22-ywo",
                          "2026-10-19T05:30:44Z.53629a", "2026-10-19T05:30:44Z")
        replay = M.base_red(swept["steps"], head, "P130.24-ywo", [sweep_base])
        step_suites = (swept["steps"][0].get("failingSuites"),
                       swept["steps"][0].get("failingSuitesBasis"))
    finally:
        _harness.remove_tree(repo)
    # The pair's tails name no case of the file red at both, so that file is
    # not-knowable rather than red at base too: two suite verdicts are not
    # evidence that the same case failed (`be1` holds the rule).
    check("bz2 a sweep step records the files the sweep's FAIL lines name as "
          "its failingSuites, so the real pair of runs charges the file red "
          "only in the task's run to the task, and reads the file red at both, "
          "whose tails name no case, as not comparable: %r / %r"
          % (step_suites, replay),
          step_suites[0] == [refs, drive]
          and _ev_io.NAMED_FAILING in (step_suites[1] or "")
          and "sweep" in (step_suites[1] or "")
          and replay.get("run") == "2026-10-19T05:30:44Z.53629a"
          and replay.get("atBase") == []
          and len(replay.get("unknown") or []) == 1
          and drive in replay["unknown"][0]
          and replay.get("introduced") == [refs]
          and replay.get("verdict") == "introduced")
    check("bz1 a task run red only on a suite its base run is also red on names "
          "the base run and says red at base too, a suite red only in the task "
          "run is charged to the task, and with no base run the verdict says "
          "none was recorded: %r"
          % ((one, one_text, two, two_text, none, none_text, refusals),),
          one.get("run") == "r-base" and one.get("atBase") == [suite_s]
          and one.get("introduced") == [] and one.get("verdict") == "base-only"
          and "red at base too" in one_text and "r-base" in one_text
          and "red only where the base is red" in one_text
          and two.get("run") == "r-base" and two.get("atBase") == [suite_s]
          and two.get("introduced") == [suite_t]
          and two.get("verdict") == "introduced"
          and "red the task introduced" in two_text
          and suite_t in two_text.split("red the task introduced", 1)[1]
          and none.get("run") is None and none.get("verdict") == "no-base"
          and "no run of this gate is recorded at base %s" % (head,) in none_text
          and "red at base too" not in none_text
          and refusals == [("failed", "refused", _vb.ARM_RED, "r-base"),
                           ("failed", "refused", _vb.ARM_RED, "r-base"),
                           ("failed", "refused", _vb.ARM_RED, None)])
    # The over-fire direction is bz1 itself: a clean test that refused every
    # row would turn `one` into no-base. This case is the under-fire one.
    check("bz3 another task's red on a suite, recorded at the base head on a "
          "tree carrying its own work, is not a base run: alone it leaves the "
          "verdict no-base, and beside a clean base run it is passed over; the "
          "clean test agrees with the digest the recorder writes: %r"
          % ((dirty_only, dirty_text, one.get("run"), clean_spellings),),
          dirty_only.get("run") is None and dirty_only.get("verdict") == "no-base"
          and "red at base too" not in dirty_text
          and one.get("run") == "r-base"
          and clean_spellings == (True, True, False, False))
    check("bz4 a sweep step carries every file its FAIL lines name, a file "
          "under tools/ or hooks/ included, under a basis that says so: %r"
          % (odd_suites,),
          odd_suites[0] == [odd[0], odd[1], suite_s]
          and _ev_io.NAMED_FAILING in (odd_suites[1] or "")
          and "3 suite file(s)" in (odd_suites[1] or ""))
    check("bz5 a ledger that cannot be read is reported as that, with the "
          "reason, and never as no base run recorded: %r / %r"
          % (unread, unread_lines),
          unread.get("verdict") == "unreadable" and unread.get("run") is None
          and "could not read the ledger" in (unread.get("basis") or "")
          and "permission denied" in (unread.get("basis") or "")
          and not any("no run of this gate is recorded" in ln
                      for ln in unread_lines)
          and any("could not read the ledger" in ln for ln in unread_lines))
    # AN ERROR THE READER WAS NOT EXPECTED TO RAISE (anything but OSError and
    # ValueError) must still leave the gate's verdict alone: the reading is
    # advisory, so it is said as unreadable with the error named.
    def _odd_reader():
        raise KeyError("rows")
    headed = dict(only_s, testedState={"head": head})
    before = json.dumps(headed, sort_keys=True)

    def _reading(read_rows):
        # A crash is carried as a value, so the case below fails on it rather
        # than the whole block dying before the case is built.
        try:
            return M.base_reading(headed, "P1.1", read_rows)
        except Exception as exc:                               # noqa: BLE001
            return {"crashed": "%s: %s" % (type(exc).__name__, exc)}
    odd_read = _reading(_odd_reader)
    # And an error from the comparison itself, over rows that are not a list.
    odd_rows = _reading(lambda: 5)
    check("bz6 an unexpected error inside the base reading leaves the gate "
          "verdict unchanged and reports the base as could-not-read with the "
          "error named: %r / %r" % (odd_read, odd_rows),
          json.dumps(headed, sort_keys=True) == before
          and odd_read.get("verdict") == "unreadable"
          and odd_read.get("run") is None
          and "could not read" in (odd_read.get("basis") or "")
          and "KeyError" in (odd_read.get("basis") or "")
          and odd_rows.get("verdict") == "unreadable"
          and odd_rows.get("run") is None
          and "TypeError" in (odd_rows.get("basis") or ""))


# --- a red the recorder's own writes cause -----------------------------------
# A project gate that reads the plan and fails on a base run the plan names but
# no ledger of its own holds - the shape of a project's ledger check meeting the
# drive's records. `gate-out/<base|task>.json` is the rest of the gate's verdict,
# `{suite: [FAIL lines]}`, chosen by whether the task's work is in the tree; the
# check over the plan adds its own suite whenever any plan file names a kept
# base run. The output is the sweep's, as `sweep_red` prints it.
RECORDER_GATE_SUITE = "tools/check_ledgers.py"
RECORDER_GATE_SCRIPT = r'''
import glob
import json
import sys
with open("src/f1.txt", encoding="utf-8") as fh:
    which = "base" if fh.read() == "v0\n" else "task"
with open("gate-out/%s.json" % (which,), encoding="utf-8") as fh:
    fails = json.load(fh)
for path in sorted(glob.glob("docs/audit/**/*.json", recursive=True)):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if '"baseRuns"' in text:
        fails.setdefault("tools/check_ledgers.py", []).append(
            "FAIL el2 every run the plan names resolves in a ledger "
            "(a base run named in %s does not)" % (path,))
    if "plan" + "Broken" in text:
        fails.setdefault("tools/check_ledgers.py", []).append(
            "FAIL el3 the plan holds no marker a task wrote by hand "
            "(%s holds one)" % (path,))
blocks, tail = [], []
for path in sorted(fails):
    blocks.append("--- %s: exited 1 ---\nPASS ok1 a case that passes\n%s\n"
                  "SELFTEST FAILED: 1/%d cases passed\n"
                  % (path, "\n".join(fails[path]), 1 + len(fails[path])))
    tail.append("FAIL  %s: exited 1\n" % (path,))
files = len(fails) + 3
sys.stdout.write("%s%s%d/%d files ok, 0 migrated to tests/, %d cases\n" % (
    "\n".join(blocks) + ("\n" if blocks else ""), "".join(tail), 3, files,
    7 * files))
raise SystemExit(1 if fails else 0)
'''
RECORDER_OWN_SUITE = "tests/test_own.py"
RECORDER_OWN_RED = {RECORDER_OWN_SUITE: ["FAIL ow1 the task's own case"]}
# The writer's second round leaving a red of its own: another case of the same
# suite, so the tree the gate reads differs from the first round's and the run
# is measured rather than repeated.
RECORDER_OWN_AGAIN = {RECORDER_OWN_SUITE: ["FAIL ow2 the task's other case"]}


def _recorder_repo(prefix, declared=("src/f1.txt",), plan_edit=False):
    """A one-task plan, sharded, whose gate is `RECORDER_GATE_SCRIPT`, with the
    task's work in the tree: `(root, mpath)`. Nothing recorded yet. P1.1
    declares `declared`; `plan_edit` makes the task's work also write, by hand,
    the marker the plan check fails on into its own task's title in the
    shard - a plan edit of the task's own, uncommitted beside its source."""
    root = _harness.fixture_root(prefix)
    for sub in (("docs", "audit", "phases"), (".claude",), ("src",),
                ("gate-out",)):
        os.makedirs(os.path.join(root, *sub))
    gate = '"%s" gate.py' % (sys.executable.replace("\\", "/"),)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    files = (
        (".claude/audit.config.json",
         json.dumps({"manifestPath": "docs/audit/audit-plan.json"})),
        ("docs/audit/audit-plan.json", json.dumps(
            {"meta": {"version": 3},
             "phases": [{"id": "P1", "title": "one",
                         "shard": "phases/P1.json"}]})),
        ("docs/audit/phases/P1.json", json.dumps(
            {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": [gate], "tasks": [
                 {"id": "P1.1", "title": "the work", "status": "in_progress",
                  "files": list(declared),
                  "tests": {"mode": "regression", "gate": [gate]}}]})),
        ("gate.py", RECORDER_GATE_SCRIPT), ("src/f1.txt", "v0\n"),
        ("gate-out/base.json", "{}"), ("gate-out/task.json", "{}"))
    for rel, body in files:
        with open(os.path.join(root, *rel.split("/")), "w",
                  newline="\n") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    with open(os.path.join(root, "src", "f1.txt"), "w", newline="\n") as fh:
        fh.write("changed by the task\n")
    if plan_edit:
        shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
        with open(shard, encoding="utf-8") as fh:
            body = json.load(fh)
        body["tasks"][0]["title"] = "the work, %s" % ("plan" + "Broken",)
        with open(shard, "w", newline="\n") as fh:
            fh.write(json.dumps(body))
    return root, mpath


def _recorder_task_run(root, mpath, task_fails):
    """Record a task gate of P1.1 printing `task_fails` beside whatever the
    plan check adds: the recorded row, newest of the task's."""
    with open(os.path.join(root, "gate-out", "task.json"), "w",
              newline="\n") as fh:
        fh.write(json.dumps(task_fails))
    M.main([mpath, "P1", "--task", "P1.1", "--project-dir", root, "--record"],
           out=lambda _line: None)
    rows = [r for r in _ev_io.read_rows(root, manifest_path=mpath)["rows"]
            if r.get("taskId") == "P1.1"
            and r.get("scope") != _ev_io.BASE_SCOPE]
    return _ev_io.newest_row(rows) or {}


def _recorder_writes_cases(check):
    """A red that the recorder's own uncommitted writes cause is not charged to
    the task: a base run lays the recorder's writes over its tree, so the base
    and the red differ by the task's work alone, and a base measured for
    another red - which carried the writes as they stood then - charges no
    suite to a red whose tree held writes it did not carry. A suite red at
    base stays at base either way, and a red the task's work alone causes is
    still the task's."""
    held_key = getattr(M, "RECORDER_HELD_KEY", "recorderHeld")
    repo = _mini_repo("rtg-recorder-reading-")
    head, gate = "b6252aae", [("unit", "pytest -q")]
    clean_digest, clean_basis = _tree_stamp.dirty_digest([])
    suite_s, suite_t = "tests/test_s.py", "tests/test_t.py"

    def _res(text):
        return M.run_gate(repo, gate,
                          runner=lambda _p, _c, _t=None: (1, text, {}))

    def _base(base_of):
        row = _ev_io.row_for(repo, _res(_pytest_red(suite_s)), _ev_io.BASE_SCOPE,
                             {}, {"runId": "r-base", "ts": "2026-11-26T10:00:00Z"})
        row["testedState"] = dict(row.get("testedState") or {}, head=head,
                                  dirtyDigest=clean_digest,
                                  dirtyBasis=clean_basis)
        row[_ev_io.BASE_OF_KEY] = base_of
        return row

    def _reading(held, run_id, base_of):
        red = dict(_res(_pytest_red(suite_s, suite_t)),
                   testedState={"head": head})
        red[held_key] = held
        if run_id is not None:
            red["runId"] = run_id
        return M.base_reading(red, "P1.1", lambda: [_base(base_of)]) or {}

    try:
        other = _reading(True, None, "r-earlier")
        lines = M.base_red_lines(other)
        bare = _reading(False, None, "r-earlier")
        mine = _reading(True, "r-red", "r-red")
    finally:
        _harness.remove_tree(repo)
    uncarried = [u for u in other.get("unknown") or [] if suite_t in u]
    check("rcw1 A BASE THAT DID NOT CARRY THE RECORDER'S WRITES CHARGES NOTHING "
          "TO THE TASK: a red whose tree held the recorder's writes, read "
          "against a base measured for another red, keeps the suite red there "
          "at base and leaves the suite red only here not comparable - naming "
          "the run the base was measured for and the recorder's writes - so "
          "the verdict is not-knowable, never introduced: %r / %r"
          % (other, lines),
          other.get("verdict") == "not-knowable"
          and other.get("atBase") == [suite_s]
          and other.get("introduced") == [] and len(uncarried) == 1
          and "r-earlier" in uncarried[0] and "recorder" in uncarried[0]
          and not any(M.BASE_RED_INTRODUCED in ln for ln in lines))
    check("rcw2 THE TWIN, both ways the base does carry what the red's tree "
          "held: a red whose tree held no recorder write, and a red read "
          "against the base measured for it, still charge the suite red only "
          "here to the task: %r / %r" % (bare, mine),
          bare.get("verdict") == "introduced"
          and bare.get("introduced") == [suite_t]
          and bare.get("atBase") == [suite_s] and bare.get("unknown") == []
          and mine.get("verdict") == "introduced"
          and mine.get("introduced") == [suite_t]
          and mine.get("unknown") == [])

    # THE k15p SHAPE, through the CLI: the task's own red is measured at its
    # base and the base kept on the plan; the writer's fix leaves the plan's
    # own check red on that kept base alone.
    seen = {}
    for name, second in (("fixed", {}), ("still", RECORDER_OWN_AGAIN)):
        root, mpath = _recorder_repo("rtg-recorder-%s-" % (name,))
        try:
            first = _recorder_task_run(root, mpath, RECORDER_OWN_RED)
            code1, answer1, _l1 = _base_of_answer(root, mpath,
                                                  first.get("runId"))
            red = _recorder_task_run(root, mpath, second)
            code2, answer2, lines2 = _base_of_answer(root, mpath,
                                                     red.get("runId"))
            bases = [r for r in _ev_io.read_rows(root, manifest_path=mpath)[
                "rows"] if r.get("scope") == _ev_io.BASE_SCOPE]
            seen[name] = (first, code1, answer1, red, code2, answer2, lines2,
                          bases)
        finally:
            _harness.remove_tree(root)
    first, code1, answer1, red, code2, answer2, lines2, bases = seen["fixed"]
    at_gate = red.get(_ev_io.BASE_RED_KEY) or {}
    again = answer2.get(_ev_io.BASE_RED_KEY) or {}
    measured = [b for b in bases if b.get(_ev_io.BASE_OF_KEY) == red.get("runId")]
    check("rcw3 THE RED THE RECORDER'S WRITES ALONE CAUSE IS NEVER THE TASK'S AT "
          "THE GATE: the first red's base is measured and kept on the plan, and "
          "the next gate, red only on the plan check over that kept base, reads "
          "it not-knowable against the base measured for the first red rather "
          "than introduced: first %r / base %r / red %r"
          % ((first.get("status"), (first.get(_ev_io.BASE_RED_KEY) or {})
              .get("introduced")), (code1, (answer1.get(_ev_io.BASE_RED_KEY)
                                            or {}).get("verdict")),
             (red.get("status"), at_gate)),
          code1 == M.E_OK
          and (answer1.get(_ev_io.BASE_RED_KEY) or {}).get("introduced")
          == [RECORDER_OWN_SUITE]
          and red.get("status") == "failed"
          and at_gate.get("verdict") == "not-knowable"
          and at_gate.get("introduced") == []
          and any(RECORDER_GATE_SUITE in u for u in at_gate.get("unknown") or []))
    check("rcw4 ...AND ITS BASE IS MEASURED AGAIN FOR IT, carrying the recorder's "
          "writes: `--base-of` that red runs the step rather than answering from "
          "the base kept for the first red, the run it records was measured for "
          "this red on a tree that reads clean once the recorder's writes are "
          "left out - its basis says how many - and the plan check is red at "
          "base too: base-only: %r / %r / %r"
          % ((code2, answer2.get("kept"), answer2.get("steps"), again),
             [(b.get(_ev_io.BASE_OF_KEY), (b.get("testedState") or {})
               .get("dirtyBasis")) for b in bases], lines2[-3:]),
          code2 == M.E_OK and answer2.get("kept") is None
          and len(answer2.get("steps") or []) == 1
          and again.get("verdict") == "base-only"
          and again.get("atBase") == [RECORDER_GATE_SUITE]
          and again.get("introduced") == []
          and len(measured) == 1
          and _ev_io.tested_tree_clean(measured[0].get("testedState"))
          and "recorder writes were left out" in str(
              (measured[0].get("testedState") or {}).get("dirtyBasis")))
    _f, _c1, _a1, s_red, s_code, s_answer, _sl, _sb = seen["still"]
    s_again = s_answer.get(_ev_io.BASE_RED_KEY) or {}
    check("rcw5 THE TWIN: the same plan check red beside the task's own red "
          "that the writer did not fix - measured again, the plan check is red "
          "at base and the task's own suite is still charged to the task: %r"
          % ((s_red.get(_ev_io.BASE_RED_KEY), s_code, s_again),),
          s_code == M.E_OK and s_again.get("verdict") == "introduced"
          and s_again.get("introduced") == [RECORDER_OWN_SUITE]
          and s_again.get("atBase") == [RECORDER_GATE_SUITE])
    _recorder_declared_cases(check)
    _recorder_held_row_cases(check)


def _recorder_declared_cases(check):
    """A recorder path the red task itself declares is the task's work, not
    the recorder's: the base keeps its commit's content there, so a red the
    task's own plan edit causes is charged to the task - while every recorder
    path it does not declare is still laid, so the k15p shape still reads as
    red at base when the task declares some other recorder path."""
    shard = "docs/audit/phases/P1.json"
    root, mpath = _recorder_repo("rtg-recorder-own-plan-",
                                 declared=("src/f1.txt", shard), plan_edit=True)
    try:
        own = _recorder_task_run(root, mpath, {})
        code, answer, lines = _base_of_answer(root, mpath, own.get("runId"))
    finally:
        _harness.remove_tree(root)
    reading = answer.get(_ev_io.BASE_RED_KEY) or {}
    check("rcw6 A TASK'S OWN PLAN EDIT IS NEVER LAID INTO ITS BASE: the task "
          "declares the plan shard and writes into it what the plan check "
          "fails on; the base keeps the shard its commit holds, so the check "
          "is green at base and the red is charged to the task - never read "
          "as red at base too: %r / %r / %r"
          % ((own.get("status"), own.get(_ev_io.BASE_RED_KEY)), (code, reading),
             lines[-3:]),
          own.get("status") == "failed" and code == M.E_OK
          and reading.get("verdict") == "introduced"
          and reading.get("introduced") == [RECORDER_GATE_SUITE]
          and reading.get("atBase") == [])

    root, mpath = _recorder_repo("rtg-recorder-index-declared-",
                                 declared=("src/f1.txt",
                                           "docs/audit/audit-plan.json"))
    try:
        first = _recorder_task_run(root, mpath, RECORDER_OWN_RED)
        code1, _a1, _l1 = _base_of_answer(root, mpath, first.get("runId"))
        red = _recorder_task_run(root, mpath, {})
        code2, answer2, lines2 = _base_of_answer(root, mpath, red.get("runId"))
    finally:
        _harness.remove_tree(root)
    again = answer2.get(_ev_io.BASE_RED_KEY) or {}
    check("rcw7 THE TWIN: the k15p shape while the task declares a recorder "
          "path other than the one the kept base lands in (the plan's index) - "
          "the shard holding the kept base is still laid, so the plan check is "
          "red at base too, base-only: %r / %r"
          % ((code1, code2, again), lines2[-3:]),
          code1 == M.E_OK and code2 == M.E_OK
          and again.get("verdict") == "base-only"
          and again.get("atBase") == [RECORDER_GATE_SUITE]
          and again.get("introduced") == [])

    src = _harness.fixture_root("rtg-lay-source-")
    dst = _harness.fixture_root("rtg-lay-tree-")
    try:
        for top, body in ((src, {"plan.json": "red's plan\n",
                                 "ret/a.json": "red's a\n",
                                 "ret/b.json": "red's b\n",
                                 "ret/own/x.json": "red's x\n"}),
                          (dst, {"plan.json": "base plan\n",
                                 "ret/a.json": "base a\n",
                                 "ret/c.json": "base c\n",
                                 "ret/own/y.json": "base y\n"})):
            for rel, text in body.items():
                path = os.path.join(top, *rel.split("/"))
                if not os.path.isdir(os.path.dirname(path)):
                    os.makedirs(os.path.dirname(path))
                _write(path, text)
        laid, problem = M.lay_recorder_writes(
            src, dst, ["plan.json", "ret"],
            declared=["plan.json", "ret/a.json", "ret/own/"])
        after = {}
        for here, _dirs, names in os.walk(dst):
            for name in names:
                path = os.path.join(here, name)
                with open(path, encoding="utf-8") as fh:
                    after[os.path.relpath(path, dst).replace("\\", "/")] = \
                        fh.read()
    finally:
        _harness.remove_tree(src)
        _harness.remove_tree(dst)
    check("rcw8 THE OVERLAY LAYS ONLY WHAT THE TASK DOES NOT DECLARE: a "
          "declared file keeps the base's bytes, a declared file inside a "
          "mirrored directory is neither copied over nor removed, a declared "
          "directory's files are left as the base has them, and every other "
          "recorder file is made the red tree's: %r" % ((laid, problem, after),),
          problem is None and laid == 2
          and after == {"plan.json": "base plan\n", "ret/a.json": "base a\n",
                        "ret/b.json": "red's b\n",
                        "ret/own/y.json": "base y\n"})


def _recorder_held_row_cases(check):
    """Whether the red's tree held a recorder write is kept on the run's row,
    so a kept base measured for another red still answers a red whose tree
    held none - and does not answer one whose tree held some."""
    held_key = getattr(M, "RECORDER_HELD_KEY", "recorderHeld")
    repo = _mini_repo("rtg-recorder-held-row-")
    head, gate = "b6252aae", [("unit", "pytest -q")]
    clean_digest, clean_basis = _tree_stamp.dirty_digest([])
    suite_s, suite_t = "tests/test_s.py", "tests/test_t.py"
    answers = {}
    try:
        def _res(text):
            return M.run_gate(repo, gate,
                              runner=lambda _p, _c, _t=None: (1, text, {}))
        base = _ev_io.row_for(repo, _res(_pytest_red(suite_s)),
                              _ev_io.BASE_SCOPE, {},
                              {"runId": "r-base", "ts": "2026-11-26T10:00:00Z"})
        base["testedState"] = dict(base.get("testedState") or {}, head=head,
                                   dirtyDigest=clean_digest,
                                   dirtyBasis=clean_basis)
        base[_ev_io.BASE_OF_KEY] = "r-earlier"
        for held in (False, True):
            result = dict(_res(_pytest_red(suite_s, suite_t)))
            result[held_key] = held
            red = _ev_io.row_for(repo, result, "task",
                                 {"taskId": "P1.1", "phaseId": "P1"},
                                 {"runId": "r-red-%s" % (held,),
                                  "ts": "2026-11-26T11:00:00Z"})
            red["testedState"] = dict(red.get("testedState") or {}, head=head)
            answers[held] = (red.get(held_key), M.kept_base_answer(
                red["runId"], red, [base, red]))
    finally:
        _harness.remove_tree(repo)
    kept_on, (kept, _missing) = answers[False]
    held_on, (none, unmeasured) = answers[True]
    check("rcw9 A ROW KEEPS WHETHER ITS TREE HELD A RECORDER WRITE, and a red "
          "whose tree held none is answered by the base kept for another red - "
          "the suite red only here charged to the task: %r"
          % ((kept_on, kept),),
          kept_on is False and isinstance(kept, dict)
          and kept.get("kept") == "r-base"
          and (kept.get(_ev_io.BASE_RED_KEY) or {}).get("introduced")
          == [suite_t])
    check("rcw10 THE TWIN: a red whose tree held one is not answered by it - "
          "the suite it would charge to the task stands unmeasured: %r"
          % ((held_on, none, unmeasured),),
          held_on is True and none is None
          and any(suite_t in u for u in unmeasured or []))


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _gate_task_env_cases(check):
    """The task a task-scope run grades reaches the plan's `gate` step as an
    explicit `--task` on that step's own argv - never through the environment,
    which every other `audit-status.py --gate` (CI, sign-off, a release check)
    inherits too."""
    # The plugin's OWN script, spelled absolutely: `--task` is only appended to
    # that file (`_foreign_status_cases` is the other direction).
    status = "python3 %s plan.json --gate" % shlex.quote(
        os.path.join(_output.SCRIPTS_DIR, "status", "audit-status.py"))
    attached = M.with_gate_task(status, "P1.2")
    left = dict((label, M.with_gate_task(command, "P1.2")) for label, command in (
        ("compound", status + " && echo done"),
        ("piped", status + " | tee out.txt"),
        ("not-status", "npx jest src/cart.test.js"),
        ("no-gate", status.replace(" --gate", "")),
        ("has-task", status + " --task P1.3"),
        ("commented", status + " # the gate")))
    check("gte1 a lone `audit-status.py ... --gate` step gets `--task <id>` "
          "appended for a task run; a compound or piped command, a command that "
          "is not that script, one without --gate, one already carrying --task "
          "and one ending in a comment are left exactly as declared, and so is "
          "every command of a run for no task: %r / %r" % (attached, left),
          attached == status + " --task P1.2"
          and M.with_gate_task(status, None) == status
          and all(left[label] == command for label, command in (
              ("compound", status + " && echo done"),
              ("piped", status + " | tee out.txt"),
              ("not-status", "npx jest src/cart.test.js"),
              ("no-gate", status.replace(" --gate", "")),
              ("has-task", status + " --task P1.3"),
              ("commented", status + " # the gate"))))
    repo = _mini_repo("run-test-gate-task-arg-")
    seen = []

    def runner(_project, command, _timeout=None):
        seen.append(command)
        return 0, "ok\n", {}
    commands = [("gate", status), ("test", "npx jest")]
    task_res = M.run_gate(repo, commands, runner=runner, task="P1.2")
    task_seen, seen[:] = list(seen), []
    M.run_gate(repo, commands, runner=runner)
    none_seen = list(seen)
    check("gte3 run_gate runs the gate step with the task attached and records "
          "the command the plan declared; the other step and a run for no task "
          "run as declared: ran=%r recorded=%r no-task=%r"
          % (task_seen, [st.get("command") for st in task_res["steps"]],
             none_seen),
          task_seen == [status + " --task P1.2", "npx jest"]
          and [st.get("command") for st in task_res["steps"]]
          == [status, "npx jest"]
          and none_seen == [status, "npx jest"])
    # THE WIRING: `main --task` is what hands run_gate the task.
    mp = os.path.join(repo, "task-arg-plan.json")
    with open(mp, "w") as fh:
        json.dump(_mute_plan({"test": "x", "bugId": "B1", "until": "9999-12-31"},
                             gate_command=status), fh)
    real_shell = M._shell
    ran = []
    M._shell = lambda _project, command, _timeout=None: (
        ran.append(command) or (0, "GATE PASSED: open-high-bugs\n", {}))
    try:
        code = M.main([mp, "P1", "--task", "P1.2", "--project-dir", repo,
                       "--no-reuse"], out=lambda _line: None)
    finally:
        M._shell = real_shell
    check("gte4 `run-test-gate.py <plan> P1 --task P1.2` runs the plan's gate "
          "step as `... --gate --task P1.2`: exit=%r ran=%r" % (code, ran),
          code == M.E_OK and ran == [status + " --task P1.2"])


def _foreign_status_cases(check):
    """`--task` goes to a gate step whose `audit-status.py` DECLARES that option,
    whichever copy of the script it is: the project's own in-repo copy, the
    plugin root spelled through an environment variable, a symlink. A copy that
    does not declare it (an older release a project pins), or one that cannot be
    read, is run as declared and the output says which and why."""
    own = os.path.join(_output.SCRIPTS_DIR, "status", "audit-status.py")
    repo = _mini_repo("run-test-gate-foreign-status-")
    # The dogfood shape: the PROJECT holds its own audit-status, a different
    # file from the runner's, and it declares --task.
    mine_dir = os.path.join(repo, "plugins", "audit", "scripts", "status")
    os.makedirs(mine_dir)
    mine = os.path.join(mine_dir, "audit-status.py")
    _write(mine, "import argparse\n"
                 "p = argparse.ArgumentParser()\n"
                 "p.add_argument('plan')\n"
                 "p.add_argument('--gate', action='store_true')\n"
                 "p.add_argument('--task', default=None, metavar='ID')\n"
                 "p.parse_args()\n"
                 "print('GATE PASSED')\n")
    old_dir = os.path.join(repo, "tools", "old")
    os.makedirs(old_dir)
    old = os.path.join(old_dir, "audit-status.py")
    # An older release: it refuses any argument it does not know, exit 2.
    _write(old, "import sys\n"
                "known = ('plan.json', '--gate')\n"
                "bad = [a for a in sys.argv[1:] if a not in known]\n"
                "if bad:\n"
                "    sys.stderr.write('unrecognized arguments: %s\\n' % ' '.join(bad))\n"
                "    sys.exit(2)\n"
                "print('GATE PASSED')\n")
    def gate(script):
        return "python3 %s plan.json --gate" % script
    foreign = gate("tools/old/audit-status.py")
    in_repo = gate("plugins/audit/scripts/status/audit-status.py")
    own_abs = gate(shlex.quote(own))
    # From the REAL paths: a temp dir behind a symlink (macOS /var) makes a
    # textual relpath climb one level too few, and the OS resolves `..`
    # from where the directory really is.
    # Across drives (windows: the checkout on one, the scratch repo on another)
    # there is no relative spelling, `rel_or_abs` answers the absolute path, and
    # `gtf4` says which of the two it exercised.
    own_rel_path = _harness.rel_or_abs(os.path.realpath(own),
                                       os.path.realpath(repo))
    own_rel = gate(shlex.quote(own_rel_path))
    # The spelling a user project's gate uses; set around the runs below.
    var_name = "RTG_FOREIGN_CASES_PLUGIN_ROOT"
    via_var = gate('"${%s}/scripts/status/audit-status.py"' % var_name)
    unset_var = gate('"${RTG_FOREIGN_CASES_NEVER_SET}/audit-status.py"')
    missing = gate("tools/nowhere/audit-status.py")
    dotted = gate("tools/old/../../plugins/audit/scripts/status/audit-status.py")
    dotted_old = gate("plugins/audit/../../tools/old/audit-status.py")
    linked, linked_old = gate("link-new/audit-status.py"), gate(
        "link-old/audit-status.py")
    try:
        os.symlink(mine_dir, os.path.join(repo, "link-new"))
        os.symlink(old_dir, os.path.join(repo, "link-old"))
        symlinks = True
    except (OSError, NotImplementedError, AttributeError):
        symlinks = False

    def run(command):
        seen = []

        def runner(_project, cmd, _timeout=None):
            seen.append(cmd)
            return 0, "ok\n", {}
        buf = _io.StringIO()
        with _ctx.redirect_stdout(buf), _ctx.redirect_stderr(buf):
            M.run_gate(repo, [("gate", command)], runner=runner, task="P1.2")
        return seen, buf.getvalue()
    os.environ[var_name] = _output.PLUGIN_ROOT
    try:
        via_seen, via_out = run(via_var)
    finally:
        del os.environ[var_name]
    foreign_seen, foreign_out = run(foreign)
    abs_seen, abs_out = run(own_abs)
    rel_seen, rel_out = run(own_rel)
    repo_seen, repo_out = run(in_repo)
    unset_seen, unset_out = run(unset_var)
    gone_seen, gone_out = run(missing)
    dot_seen, dot_out = run(dotted)
    dot_old_seen, dot_old_out = run(dotted_old)
    if symlinks:
        link_seen, link_out = run(linked)
        link_old_seen, link_old_out = run(linked_old)
    else:
        link_seen, link_out = [linked + " --task P1.2"], ""
        link_old_seen, link_old_out = [linked_old], (
            "the task exemption was not applied: does not declare --task "
            "tools/old/audit-status.py")
    # The fixture is real: run unchanged the old script exits 0, with --task 2.
    unchanged = subprocess.run([sys.executable, old, "plan.json", "--gate"],
                               cwd=repo, capture_output=True, text=True)
    attached = subprocess.run([sys.executable, old, "plan.json", "--gate",
                               "--task", "P1.2"], cwd=repo, capture_output=True,
                              text=True)
    check("gtf1 THE FIXTURE: the stand-in old audit-status exits 0 as declared "
          "and 2 with `--task` appended, which is the red this task removes: "
          "%r / %r" % (unchanged.returncode, attached.returncode),
          unchanged.returncode == 0 and attached.returncode == 2
          and "unrecognized arguments: --task" in attached.stderr)
    check("gtf2 a gate step whose audit-status.py does not declare --task runs "
          "exactly as declared, with no --task: %r" % (foreign_seen,),
          foreign_seen == [foreign])
    check("gtf3 and says so once, naming the script, that the task exemption "
          "was not applied and why (it does not declare --task): %r"
          % (foreign_out,),
          foreign_out.count("task exemption was not applied") == 1
          and foreign_out.count("tools/old/audit-status.py") == 1
          and foreign_out.count("does not declare --task") == 1)
    # The other direction: a guard that refuses everything would pass gtf2/gtf3.
    check("gtf4 a step naming the runner's own audit-status.py - by absolute "
          "path and by a project-relative path (relative here: %s; across "
          "drives there is none and it is the absolute path again) - still gets "
          "`--task <id>` and prints no such line: %r / %r / %r"
          % (not os.path.isabs(own_rel_path), abs_seen, rel_seen,
             (abs_out, rel_out)),
          abs_seen == [own_abs + " --task P1.2"]
          and rel_seen == [own_rel + " --task P1.2"]
          and "not applied" not in abs_out + rel_out)
    check("gtf5 THE DOGFOOD SHAPE: the project's own in-repo audit-status.py, a "
          "different file from the runner's that declares --task, gets it and "
          "prints nothing: %r / %r" % (repo_seen, repo_out),
          repo_seen == [in_repo + " --task P1.2"] and repo_out == "")
    check("gtf6 the plugin root spelled `${VAR}/scripts/...`, the form a user "
          "project's gate uses, is expanded the way the shell will and gets "
          "--task: %r / %r" % (via_seen, via_out),
          via_seen == [via_var + " --task P1.2"] and via_out == ""
          and unset_seen == [unset_var]
          and "could not be read" in unset_out
          and "does not declare" not in unset_out)
    check("gtf7 a script that is not there is run as declared with a note "
          "saying it could not be read, not that it lacks the option: %r / %r"
          % (gone_seen, gone_out),
          gone_seen == [missing]
          and gone_out.count("task exemption was not applied") == 1
          and "could not be read" in gone_out
          and "tools/nowhere/audit-status.py" in gone_out)
    check("gtf8 a `../` spelling and a symlink (symlinks made here: %s) give "
          "the answer the real path gives, for the declaring and the old "
          "script alike: %r / %r / %r / %r"
          % (symlinks, dot_seen, dot_old_seen, link_seen, link_old_seen),
          dot_seen == [dotted + " --task P1.2"] and dot_out == ""
          and dot_old_seen == [dotted_old]
          and "does not declare --task" in dot_old_out
          and link_seen == [linked + " --task P1.2"] and link_out == ""
          and link_old_seen == [linked_old]
          and "does not declare --task" in link_old_out)


def _task_bug_definition_cases(check):
    """`withheld_mutes` reads a task's bugs through the one definition a task
    gate's exemption reads too."""
    plan = {"meta": {"version": 3},
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "tasks": [{"id": "P1.2", "title": "fix",
                                   "status": "in_progress", "bugId": "B1"}]}],
            "bugs": [{"id": "B1", "title": "b", "status": "open",
                      "severity": "high"}]}
    check("gte2 THE ONE DEFINITION: a bug linked only from its fix task's own "
          "`bugId` is that task's bug for a withheld mute exactly as it is "
          "for a task gate's exemption: %r / %r"
          % (sorted(M.withheld_mutes(plan, "P1.2")),
             M._status_facts.task_bug_ids(plan, "P1.2")),
          sorted(M.withheld_mutes(plan, "P1.2")) == ["B1"]
          == M._status_facts.task_bug_ids(plan, "P1.2")
          and M.withheld_mutes(plan, None) == {})


def _lr_repo():
    """`(root, manifest, shard)`: a committed sharded project whose phase P1
    holds a green task (P1.1, its own gate `ok`) and a red one (P1.2, its own
    gate `red`), the phase's own gate being `ok` too."""
    root = _harness.fixture_root("run-test-gate-lastrun-")
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    os.makedirs(os.path.join(root, ".claude"))
    os.makedirs(os.path.join(root, "src"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    with open(os.path.join(root, "src", "a.py"), "w") as fh:
        fh.write("declared = 1\n")
    mp = os.path.join(root, "docs", "audit", "audit-plan.json")
    with open(mp, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": {
                       "ok": "true", "red": "false"}},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"}]}, fh)
    shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
    with open(shard, "w") as fh:
        json.dump({"id": "P1", "title": "P1", "status": "in_progress",
                   "testGate": ["ok"], "tasks": [
                       {"id": "P1.1", "title": "t", "status": "in_progress",
                        "files": ["src/a.py"], "tests": {"gate": ["ok"]}},
                       {"id": "P1.2", "title": "r", "status": "in_progress",
                        "files": ["src/a.py"], "tests": {"gate": ["red"]}}]},
                  fh)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "docs", ".claude", "src"],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    return root, mp, shard


def _lr_read(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    return raw, json.loads(raw.decode("utf-8"))


def _lr_subject(body, task_id):
    if task_id is None:
        return body
    return [t for t in body.get("tasks") or [] if t.get("id") == task_id][0]


def _lr_without(body, keys):
    """`body` with `keys` taken off the phase and off every task."""
    body = json.loads(json.dumps(body))
    for holder in [body] + list(body.get("tasks") or []):
        for key in keys:
            holder.pop(key, None)
    return body


def _last_run_record_cases(check):
    """(lr) A recorded run's newest record is one `lastRun` in its subject's
    shard, written under the plan-file lock every writer of the shard takes,
    and never an exit 0 or 1 without it."""
    root, mp, shard = _lr_repo()
    evdir = os.path.join(root, "docs", "audit", "evidence")

    def _run(*extra):
        lines = []
        code = M.main([mp, "P1", "--project-dir", root, "--record",
                       "--no-reuse"] + list(extra), out=lines.append)
        text = "\n".join(lines)
        said = re.findall(r"evidence: recorded (\S+)", text)
        return code, text, said[-1] if said else None

    # --- five runs of one phase gate: one record, a shard that did not grow --
    phase_runs = []
    for _i in range(5):
        code, _text, run_id = _run()
        raw, body = _lr_read(shard)
        phase_runs.append((code, run_id, raw, body))
    first, last = phase_runs[0], phase_runs[-1]
    record = last[3].get("lastRun")
    rest_first = _lr_without(first[3], ("lastRun", "testEvidence"))
    rest_last = _lr_without(last[3], ("lastRun", "testEvidence"))
    width = (len(json.dumps(record, sort_keys=True))
             - len(json.dumps(first[3].get("lastRun"), sort_keys=True))
             if isinstance(record, dict) and isinstance(first[3].get("lastRun"),
                                                        dict) else None)
    check("lr1 FIVE RECORDED RUNS, ONE RECORD: the phase holds exactly one "
          "`lastRun`, a dict naming the LAST runId printed, every byte outside "
          "the record and its pointer is what the first run left, and the "
          "shard is no larger than after the first run beyond the width of the "
          "record's own figures: %r"
          % (([(c, r, len(raw)) for c, r, raw, _b in phase_runs], width),),
          all(c == M.E_OK and r for c, r, _raw, _b in phase_runs)
          and len(set(r for _c, r, _raw, _b in phase_runs)) == 5
          and isinstance(record, dict) and record.get("runId") == last[1]
          and isinstance(record.get("steps"), list)
          and rest_first == rest_last and width is not None
          and len(last[2]) - len(first[2]) <= max(width, 0) + 32)

    # --- the same, at task scope: the stages the recorder appends ----------
    # Each run's record is read before the next run replaces it - the record is
    # the only copy a run has.
    task_runs, each = [], []
    for _i in range(5):
        task_runs.append(_run("--task", "P1.1"))
        each.append(_task_run(evdir, "P1.1"))
    _raw, body = _lr_read(shard)
    task = _lr_subject(body, "P1.1")
    gates = [s for s in (task.get("timing") or {}).get("stages") or []
             if s.get("kind") == "gate"]
    picks = [s for s in (task.get("timing") or {}).get("stages") or []
             if s.get("kind") == "selection"]
    printed = [r for _c, _t, r in task_runs]
    rows = dict((r.get("runId"), r) for r in each)
    check("lr2 ...and at task scope the recorder appends each run's gate and "
          "selection stage to the task's timing itself, once per run, with the "
          "run's own figures - the record names only the newest run, the "
          "timing keeps all five: %r"
          % ((printed, [(g.get("runId"), g.get("ms")) for g in gates],
              (task.get("lastRun") or {}).get("runId")),),
          all(c == M.E_OK for c, _t, _r in task_runs)
          and (task.get("lastRun") or {}).get("runId") == printed[-1]
          and [g.get("runId") for g in gates] == printed
          and [p.get("runId") for p in picks] == printed
          and sorted(rows) == sorted(printed)
          and all(g["ms"] == rows[g["runId"]]["durationMs"]
                  and g["startedAt"] == rows[g["runId"]]["startedAt"]
                  for g in gates)
          and all(p["ms"] == rows[p["runId"]].get("selectionMs")
                  for p in picks))
    keys = [rows[r].get("reuseKey") for r in printed if r in rows]
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"], cwd=root,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    changed = sorted(_ev_io.porcelain_paths(ln)[-1]
                     for ln in status.stdout.splitlines() if ln.strip())
    recorded, _dropped = _ev_io.recorded_paths(root, mp)
    outside = [p for p in changed
               if not any(p == r or p.startswith(r.rstrip("/") + "/")
                          for r in recorded)]
    check("lr3 A RECORDED RUN MOVES NO BYTE INSIDE THE CONTENT IDENTITY: the "
          "reuse key of every one of those runs is the same - each run's record "
          "landed before the next one read the tree - and every path the runs "
          "modified is one `recorded_paths` names, the shard among them: %r"
          % ((keys, changed, recorded, outside),),
          len(keys) == 5 and len(set(keys)) == 1 and keys[0]
          and outside == [] and "docs/audit/phases/P1.json" in changed)

    # --- exit 0 or 1 implies the record; the launch token; the row ---------
    g_code, _g, g_id = _run("--task", "P1.1", "--launch", "tok-green")
    r_code, _r, r_id = _run("--task", "P1.2")
    _raw, body = _lr_read(shard)
    green = _lr_subject(body, "P1.1").get("lastRun") or {}
    red = _lr_subject(body, "P1.2").get("lastRun") or {}
    check("lr4 EXIT 0 OR 1 IMPLIES THE RECORD: the green run's exit 0 and the "
          "red run's exit 1 each have their subject's record naming the runId "
          "printed and the status the exit stands for, and the launch token a "
          "background caller passed is on its record: %r"
          % ((g_code, g_id, green.get("runId"), green.get("status"),
              green.get("launch"), r_code, r_id, red.get("runId"),
              red.get("status")),),
          g_code == M.E_OK and green.get("runId") == g_id
          and green.get("status") == "passed" and green.get("launch") == "tok-green"
          and r_code == M.E_FAIL and red.get("runId") == r_id
          and red.get("status") == "failed"
          and _lr_subject(body, "P1.2").get("testEvidence")
          == {"runId": r_id, "status": "failed", "at": red.get("at")})
    check("lr5 NO EVIDENCE ROW IS WRITTEN BESIDE THE RECORD: after every run "
          "above the project has no evidence directory at all, and a run "
          "launched with no token carries none on its record: %r"
          % ((_tree_bytes(evdir), red.get("launch")),),
          _tree_bytes(evdir) is None and "launch" not in red
          and green.get("launch") == "tok-green")

    # --- a lock held past the wait: exit 3, the log named, the shard unchanged
    import _locks
    held_before, _b = _lr_read(shard)
    was_session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    was_wait = getattr(_ev_io, "RECORD_WAIT_SECONDS", None)
    os.environ["CLAUDE_CODE_SESSION_ID"] = "lr-gate-run"
    _ev_io.RECORD_WAIT_SECONDS = 0.3
    _locks.acquire(root, "index", session="lr-holder", out=lambda *_a: None)
    try:
        h_code, h_text, h_id = _run("--task", "P1.1")
        hr_code, hr_text, _hr_id = _run("--task", "P1.2")
    finally:
        _locks.release(root, "index", session="lr-holder", out=lambda *_a: None)
        if was_session is None:
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        else:
            os.environ["CLAUDE_CODE_SESSION_ID"] = was_session
        if was_wait is None:
            delattr(_ev_io, "RECORD_WAIT_SECONDS")
        else:
            _ev_io.RECORD_WAIT_SECONDS = was_wait
    held_after, _a = _lr_read(shard)
    check("lr6 THE PLAN-FILE LOCK (`index`, the one every verb takes) HELD "
          "PAST THE WAIT is exit 3 on a green run AND on a red one - never 0 or "
          "1 without the record - the output names the lock and the repair "
          "(re-run this gate once the plan file can be written), claims no run "
          "recorded, and the shard is byte for byte what it was: %r"
          % ((h_code, hr_code, h_id, h_text[-500:]),),
          h_code == M.E_UNRECORDED and hr_code == M.E_UNRECORDED
          and h_id is None
          and held_after == held_before
          and "GATE GREEN" not in h_text
          and "index lock" in h_text and "phase lock" not in h_text
          and "re-run this gate" in hr_text)


# --- a recorded run writes its record and nothing beside it ---------------------
def _tree_bytes(directory):
    """`{path under directory: sha256}` of every file there, or None when there
    is no such directory - so "absent" and "present but empty" read apart."""
    if not os.path.isdir(directory):
        return None
    out = {}
    for base, _dirs, names in os.walk(directory):
        for name in names:
            path = os.path.join(base, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, directory).replace(os.sep, "/")] = (
                    hashlib.sha256(fh.read()).hexdigest())
    return out


def _anchors(root):
    """`(anchor rows, every row)` counted over `root`'s journal: the anchor is
    the row a recorded run once wrote naming its ledger file."""
    every = []
    for path in _journal_io.journal_files(_journal_io.journal_dir(root)):
        rows, _torn = _journal_io.read_file(path)
        every.extend(r for r in rows if isinstance(r, dict))
    return ([r for r in every if r.get("action") == _ev_io.ACTION_RECORDED],
            every)


def _frozen_ledger(root):
    """Write a ledger as the previous release left it: one chained row of a
    run of P1.1, in its own file under the evidence directory."""
    evdir = _ev_io.evidence_dir(root)
    os.makedirs(evdir)
    row = _ev_io.row_for(root, {"status": "passed", "durationMs": 5,
                                "failed": [], "steps": [{"name": "ok",
                                                         "exit": 0}]},
                         "task", {"taskId": "P1.1", "phaseId": "P1"},
                         {"runId": "2026-01-02T03:04:05Z.frozen",
                          "ts": "2026-01-02T03:04:05Z", "via": "cli"})
    name = "2026-01.previous-release.jsonl"
    with open(os.path.join(evdir, name), "w", encoding="utf-8",
              newline="\n") as fh:
        for linked in _ev_io.chain_file([row], name):
            fh.write(_journal_io.canonical(linked) + "\n")
    return evdir


def _no_row_runs(mp, root):
    """`[(scope, exit, printed run id, text)]` for a recorded run of every
    subject scope the fixture of `_lr_repo` has: the green task, the red task
    and the phase."""
    out = []
    for scope, extra in (("task green", ["--task", "P1.1"]),
                         ("task red", ["--task", "P1.2"]),
                         ("phase", [])):
        lines = []
        code = M.main([mp, "P1", "--project-dir", root, "--record",
                       "--no-reuse"] + extra, out=lines.append)
        text = "\n".join(lines)
        said = re.findall(r"evidence: recorded (\S+)", text)
        out.append((scope, code, said[-1] if said else None, text))
    return out


def _no_row_cases(check):
    """(nrw) A recorded task, phase or base run appends no evidence row, writes
    no journal anchor for one and chains nothing: its record in the plan is the
    only copy, a ledger the previous release left is never touched, and exit 3
    means the record was not written. A full run appends none either: its
    record is the plan's `meta.lastFullRun` (the frr block holds what it
    keeps)."""
    root, mp, shard = _lr_repo()
    old_root, old_mp, _old_shard = _lr_repo()
    full_root, full_mp, _head = _full_repo("nr-full")
    fails = {"tests/test_other.py": ("FAIL c1 a case the base fails too",)}
    red = sweep_red(fails)
    base_root, base_mp, _plan, base_row = _derived_base_repo(
        "rtg-nr-base-", red, red, gate=_LONE_GATE)
    # A second red of its own, so its base is measured afresh rather than
    # answered from the base the first fixture keeps.
    lone_root, lone_mp, _lone_plan, lone_row = _derived_base_repo(
        "rtg-nr-base-busy-", red, red, gate=_LONE_GATE)
    try:
        evdir = _ev_io.evidence_dir(root)
        old_evdir = _frozen_ledger(old_root)
        before_old = _tree_bytes(old_evdir)
        verified_before = _ev_io.verify(old_root)
        anchors_before = len(_anchors(root)[0]), len(_anchors(old_root)[0])

        fresh = _no_row_runs(mp, root)
        frozen = _no_row_runs(old_mp, old_root)
        _raw, body = _lr_read(shard)
        held = {"task green": _lr_subject(body, "P1.1").get("lastRun") or {},
                "task red": _lr_subject(body, "P1.2").get("lastRun") or {},
                "phase": body.get("lastRun") or {}}
        full_lines = []
        full_code = M.main([full_mp, "--full", "--project-dir", full_root,
                            "--record"], out=full_lines.append)
        base_code, base_answer, _base_lines = _base_of_answer(
            base_root, base_mp, base_row.get("runId"))
        full_said = re.findall(r"evidence: recorded (\S+)",
                               "\n".join(full_lines))
        full_rows = _ev_io.read_rows(full_root, manifest_path=full_mp)
        # The ledger's own rows and the plan's, told apart by the read's
        # sources.
        full_ledger = [r.get("runId") for r, src in zip(
            full_rows["rows"], full_rows["rowSources"])
            if src == _ev_io.ROW_FROM_LEDGER]
        full_kept = [r.get("runId") for r, src in zip(
            full_rows["rows"], full_rows["rowSources"])
            if src == _ev_io.ROW_FROM_RECORD and r.get("scope") == "full"]
        check("nrw1 NO ROW, NO DIRECTORY: in a project that never had a ledger, "
              "a recorded run of the green task, the red task, the phase and "
              "the full gate each exits on its verdict and prints the run its "
              "record in the plan names, a base run exits 0 kept on the red's "
              "record - and no evidence directory comes into being for any of "
              "them: %r"
              % (([(s, c, r, held[s].get("runId")) for s, c, r, _t in fresh],
                  full_code, full_said, full_ledger, full_kept, base_code,
                  base_answer.get("recorded"), _tree_bytes(evdir),
                  _tree_bytes(_ev_io.evidence_dir(full_root)),
                  _tree_bytes(_ev_io.evidence_dir(base_root))),),
              [(s, c) for s, c, _r, _t in fresh]
              == [("task green", M.E_OK), ("task red", M.E_FAIL),
                  ("phase", M.E_OK)]
              and all(r and held[s].get("runId") == r
                      for s, _c, r, _t in fresh)
              and full_code == M.E_OK and len(full_said) == 1
              and full_ledger == [] and full_kept == full_said
              and base_code == M.E_OK and base_answer.get("recorded") is True
              and _tree_bytes(evdir) is None
              and _tree_bytes(_ev_io.evidence_dir(full_root)) is None
              and _tree_bytes(_ev_io.evidence_dir(base_root)) is None)
        verified_after = _ev_io.verify(old_root)
        check("nrw2 A LEDGER OF THE PREVIOUS RELEASE IS NEVER TOUCHED: the same "
              "three runs in a project holding one leave every byte under its "
              "evidence directory as it was - no file added, none grown - and "
              "the ledger still verifies, holding the one row it held: %r"
              % ((before_old, _tree_bytes(old_evdir),
                  [(s, c) for s, c, _r, _t in frozen],
                  verified_before.get("rows"), verified_after.get("ok"),
                  verified_after.get("rows"), verified_after.get("findings")),),
              before_old is not None and len(before_old) == 1
              and _tree_bytes(old_evdir) == before_old
              and [(s, c) for s, c, _r, _t in frozen]
              == [("task green", M.E_OK), ("task red", M.E_FAIL),
                  ("phase", M.E_OK)]
              and verified_before.get("ok") is True
              and verified_after.get("ok") is True
              and verified_after.get("rows") == verified_before.get("rows") == 1)
        anchors_after = len(_anchors(root)[0]), len(_anchors(old_root)[0])
        check("nrw3 NO JOURNAL ANCHOR: the journal of either project gains no "
              "row anchoring a ledger file for any of those runs, while the "
              "runs did write their records: %r"
              % ((anchors_before, anchors_after,
                  [r for _s, _c, r, _t in fresh + frozen]),),
              anchors_after == anchors_before == (0, 0)
              and all(r for _s, _c, r, _t in fresh + frozen))

        # --- exit 3: the record could not be written, and nothing stands in --
        import _locks
        held_before, _b = _lr_read(shard)
        was_session = os.environ.get("CLAUDE_CODE_SESSION_ID")
        was_wait = getattr(_ev_io, "RECORD_WAIT_SECONDS", None)
        os.environ["CLAUDE_CODE_SESSION_ID"] = "nr-gate-run"
        _ev_io.RECORD_WAIT_SECONDS = 0.3
        lone_shard = os.path.join(lone_root, "docs", "audit", "phases",
                                  "P1.json")
        lone_before, _lb = _lr_read(lone_shard)
        _locks.acquire(root, "index", session="nr-holder", out=lambda *_a: None)
        _locks.acquire(lone_root, "index", session="nr-holder",
                       out=lambda *_a: None)
        try:
            refused = []
            for task in ("P1.1", "P1.2"):
                lines = []
                code = M.main([mp, "P1", "--project-dir", root, "--record",
                               "--no-reuse", "--task", task],
                              out=lines.append)
                refused.append((code, "\n".join(lines)))
            lone_code, lone_answer, lone_lines = _base_of_answer(
                lone_root, lone_mp, lone_row.get("runId"))
        finally:
            _locks.release(root, "index", session="nr-holder",
                           out=lambda *_a: None)
            _locks.release(lone_root, "index", session="nr-holder",
                           out=lambda *_a: None)
            if was_session is None:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            else:
                os.environ["CLAUDE_CODE_SESSION_ID"] = was_session
            if was_wait is None:
                delattr(_ev_io, "RECORD_WAIT_SECONDS")
            else:
                _ev_io.RECORD_WAIT_SECONDS = was_wait
        held_after, _a = _lr_read(shard)
        check("nrw4 EXIT 3 MEANS THE SHARD RECORD WAS NOT WRITTEN: with the "
              "plan-file lock held past the wait a green and a red run each "
              "exit 3, the shard is byte for byte what it was, no evidence "
              "directory stands in for the record, and the output says the "
              "record was not written - claiming no run recorded and naming "
              "no ledger file: %r"
              % ([(c, t[-400:]) for c, t in refused],),
              [c for c, _t in refused] == [M.E_UNRECORDED, M.E_UNRECORDED]
              and held_after == held_before
              and _tree_bytes(evdir) is None
              and all("NOT written" in t or "NOT recorded" in t
                      for _c, t in refused)
              and not any(re.search(r"evidence: recorded \S", t)
                          for _c, t in refused)
              and not any(".jsonl" in t for _c, t in refused)
              and all("GATE GREEN" not in t for _c, t in refused))
        lone_after, _la = _lr_read(lone_shard)
        lone_text = "\n".join(lone_lines)
        check("nrw5 ...AND A BASE RUN THE PLAN COULD NOT KEEP IS EXIT 3 TOO: "
              "with the plan-file lock held past the wait, `--base-of` "
              "measures the base and exits 3, answers that nothing was kept, "
              "the red's shard is byte for byte what it was, and no evidence "
              "directory stands in for the record: %r"
              % ((lone_code, lone_answer.get("recorded"),
                  lone_answer.get("keptOn"), lone_text[-300:]),),
              lone_code == M.E_UNRECORDED
              and lone_answer.get("recorded") is False
              and (lone_answer.get("keptOn") or {}).get("written") is False
              and lone_after == lone_before
              and _tree_bytes(_ev_io.evidence_dir(lone_root)) is None
              and not re.search(r"evidence: recorded \S", lone_text))
    finally:
        for path in (root, old_root, full_root, base_root, lone_root):
            _harness.remove_tree(path)


def _record_repeat_gate_cases(check):
    """(rpt) A WHOLE repeat at gate level - reuse on, a second run - carries the
    steps of the run it repeated on its record, with a ledger to read and with
    none: once the evidence directory is gone, the plan's record is the only
    copy of the run repeated."""
    root, mp, shard = _lr_repo()
    evdir = os.path.join(root, "docs", "audit", "evidence")
    unread = getattr(_ev_io, "REPEAT_UNREAD_KEY", "repeatedRunUnread")

    def ask(*extra):
        lines = []
        code = M.main([mp, "P1", "--project-dir", root, "--record",
                       "--task", "P1.1"] + list(extra), out=lines.append)
        _raw, body = _lr_read(shard)
        # As a reader resolves it: a whole repeat stores its copied steps
        # once, in the run it carries (`resolved_shared`).
        return code, "\n".join(lines), _ev_io.resolved_shared(
            _lr_subject(body, "P1.1").get("lastRun") or {})

    def steps(record):
        return [(s.get("name"), (s.get("reusedFrom") or {}).get("runId"),
                 "durationMs" in s) for s in record.get("steps") or []]
    try:
        c1, _t1, first = ask("--no-reuse")
        c2, t2, second = ask()
        carried = second.get(_ev_io.REPEATED_RUN_KEY) or {}
        check("rpt1 REUSE ON, SECOND RUN: the record is a whole repeat of the "
              "first run, and it carries that run's steps - each naming it, "
              "none with a duration of its own - and that run whole under "
              "`repeatedRun`; no `startedAt` (it measured nothing), its own "
              "`durationMs`, and no unread marker: %r"
              % ((c1, c2, first.get("runId"), second.get("verdictSource"),
                  steps(second), carried.get("runId"), sorted(second),
                  t2[-300:]),),
              c1 == M.E_OK and c2 == M.E_OK
              and second.get("verdictSource") == "reused"
              and (second.get("reusedFrom") or {}).get("runId")
              == first.get("runId")
              and steps(second) == [(n, first.get("runId"), False)
                                    for n, _r, _d in steps(first)]
              and bool(steps(first))
              and carried.get("runId") == first.get("runId")
              and carried.get("durationMs") == first.get("durationMs")
              and "startedAt" not in second
              and isinstance(second.get("durationMs"), int)
              and unread not in second)
        _harness.remove_tree(evdir)
        c3, t3, third = ask()
        check("rpt2 ...AND WITH NO LEDGER AT ALL: the evidence directory is "
              "removed, so the run repeated is read from the plan's record "
              "alone, and the third record still carries the measured run's "
              "steps under its name: %r"
              % ((c3, third.get("verdictSource"), steps(third),
                  (third.get(_ev_io.REPEATED_RUN_KEY) or {}).get("runId"),
                  t3[-300:]),),
              c3 == M.E_OK and third.get("verdictSource") == "reused"
              and steps(third) == [(n, first.get("runId"), False)
                                   for n, _r, _d in steps(first)]
              and bool(steps(first))
              and bool((third.get(_ev_io.REPEATED_RUN_KEY) or {}).get("runId"))
              and unread not in third)
    finally:
        _harness.remove_tree(root)


def _record_wording_cases(check):
    """(rw) What `--record` promises, said where a reader meets it: exit 3 is a
    run (green or red) whose row or record in the plan was not stored."""
    with _io.open(M.__file__, encoding="utf-8") as fh:
        source = fh.read()
    helps = [ast.literal_eval(kw.value) for node in ast.walk(ast.parse(source))
             if isinstance(node, ast.Call)
             and getattr(node.func, "attr", None) == "add_argument"
             and node.args and isinstance(node.args[0], ast.Constant)
             and node.args[0].value == "--record"
             for kw in node.keywords if kw.arg == "help"]
    lines = source.splitlines()
    at = [i for i, ln in enumerate(lines) if ln.startswith("E_UNRECORDED = ")]
    comment = []
    for ln in reversed(lines[:at[0]] if at else []):
        if not ln.startswith("#"):
            break
        comment.insert(0, ln)
    said = " ".join(c.lstrip("# ") for c in comment)
    red = M.unrecorded_line({"status": "failed", "failed": ["red"],
                             "recorded": {"recorded": False, "pointer": False,
                                          "record": False}})
    check("rw1 the `--record` help and the comment beside E_UNRECORDED both "
          "say a run GREEN OR RED whose row or record could not be stored "
          "exits 3 - neither says a green run alone - and the line a red "
          "unrecorded run prints says exit 3 not 1 and names the index lock "
          "it is to wait for: %r" % ((helps, said, red),),
          len(helps) == 1 and "green or red" in helps[0]
          and "record in the plan" in helps[0]
          and "passed but unrecorded" not in helps[0]
          and "green or red" in said and "the gate is green" not in said
          and "Exit 3, not 1" in red and "index lock" in red
          and "phase lock" not in red)

    # A full run whose record stands in the plan but whose hold no phase's
    # plan file took: the line names the record's file as the repository
    # spells it.
    import argparse
    root = _harness.fixture_root("run-test-gate-unrecorded-full-")
    plan_file = os.path.join(root, "docs", "audit", "audit-plan.json")
    names = ("row_for", "write_full_record", "_hold_full_run")
    real = (M._ev.row_for, M._ev.write_full_record, M._hold_full_run)
    M._ev.row_for = lambda *_a, **_k: {"runId": "RW-FULL", "scope": "full",
                                       "status": "passed",
                                       "ts": "2026-11-01T00:00:00Z"}
    M._ev.write_full_record = lambda *_a, **_k: {
        "written": True, "reason": None, "path": plan_file,
        "releaseRefused": None, "replaced": None,
        "since": {"written": False, "at": "2026-11-01T00:00:00Z",
                  "reason": None}}
    M._hold_full_run = lambda *_a, **_k: False
    try:
        answer = M._record_full_run(
            root, argparse.Namespace(manifest=plan_file), {},
            {"status": "passed"}, [], "RW-FULL", out=lambda *_a: None)
    finally:
        M._ev.row_for, M._ev.write_full_record, M._hold_full_run = real
        _harness.remove_tree(root)
    full = M.unrecorded_line({"status": "passed", "recorded": answer})
    check("rw2 A FULL RUN'S RECORD STANDING WITH NO PHASE HOLDING IT names "
          "the record's plan file repo-relative - the line is read by a "
          "person, and an absolute path names this machine's checkout: "
          "%r / %r" % (names, full),
          "docs/audit/audit-plan.json" in full
          and root not in full and "Exit 3, not 0" in full)

    # A record the plan refused for a cause that is not a busy lock: the line
    # names that cause as the repair, never the lock.
    no_meta = M.unrecorded_line({"status": "passed", "recorded": {
        "recorded": False, "pointer": False, "record": False,
        "reason": M._ev.NO_META}})
    busy = M.unrecorded_line({"status": "passed", "recorded": {
        "recorded": False, "pointer": False, "record": False,
        "reason": "%s 5s (held)" % (M._ev.INDEX_BUSY_HEAD,)}})
    check("rw4 A RECORD REFUSED FOR A PLAN WITH NO META OBJECT names that "
          "cause as what to fix, not the index lock to wait for; a busy lock "
          "still names the lock: %r / %r" % (no_meta, busy),
          M._ev.NO_META in no_meta and "index lock" not in no_meta
          and "Exit 3, not 0" in no_meta
          and "index lock is free" in busy)

    # `--base-of` a launched run a later run of its task replaced: a task keeps
    # one run, so the id is answered by what replaced it - the red it holds
    # now, named so it can be asked for, or no red at all.
    root, mp, _shard = _lr_repo()
    tree = _harness.fixture_root("run-test-gate-replaced-tree-")
    try:
        def _recorded(task, *extra):
            lines = []
            M.main([mp, "P1", "--project-dir", root, "--record", "--no-reuse",
                    "--task", task] + list(extra), out=lines.append)
            said = re.findall(r"evidence: recorded (\S+)", "\n".join(lines))
            return said[-1] if said else None

        def _base_of(run_id):
            lines = []
            code = M.main([mp, "P1", "--project-dir", root, "--base-of",
                           str(run_id), "--tree", tree], out=lines.append)
            return code, "\n".join(lines)
        red_a = _recorded("P1.2", "--launch", "rw-red")
        red_b = _recorded("P1.2")
        green_a = _recorded("P1.1", "--launch", "rw-green")
        green_b = _recorded("P1.1")
        red_code, red_said = _base_of(red_a)
        green_code, green_said = _base_of(green_a)
    finally:
        _harness.remove_tree(root)
        _harness.remove_tree(tree)
    check("rw3 `--base-of` A REPLACED RUN SAYS IT WAS REPLACED, and names the "
          "red the task holds now so that one can be asked for; the twin, "
          "replaced by a green run, says no red of it stands - both refused "
          "exit 2, neither a bare 'no run': %r"
          % ((red_a, red_b, red_code, red_said[-300:], green_a, green_b,
              green_code, green_said[-300:]),),
          None not in (red_a, red_b, green_a, green_b)
          and red_code == M.E_ASK and green_code == M.E_ASK
          and ("run %s was replaced" % (red_a,)) in red_said
          and ("--base-of %s" % (red_b,)) in red_said
          and ("run %s was replaced" % (green_a,)) in green_said
          and green_b in green_said and "no red" in green_said
          and "--base-of %s" % (green_b,) not in green_said)


def _record_part_reuse_cases(check):
    """(rpr) The part repeat answered from the plan's records alone: before
    every ask the evidence directory is removed whole, so the only run a repeat
    could find is the one the phase's record holds. Each step appends its name
    to an ignored log, so how often a step RAN is counted from the commands."""
    root = _harness.fixture_root("run-test-gate-record-reuse-")
    try:
        for rel in (os.path.join("docs", "audit", "phases"), ".claude", "src"):
            os.makedirs(os.path.join(root, rel))
        with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        sources = {
            ".gitignore": "runs.log\n",
            "src/a.py": "declared = 1\n",
            "tree.py": ("with open('runs.log', 'a') as fh:\n"
                        "    fh.write('tree\\n')\n"),
            "plan.py": ("import json\nimport sys\n"
                        "with open('runs.log', 'a') as fh:\n"
                        "    fh.write('plan\\n')\n"
                        "with open(sys.argv[1]) as fh:\n"
                        "    json.load(fh)\n"),
        }
        for rel, body in sources.items():
            with open(os.path.join(root, rel), "w") as fh:
                fh.write(body)
        mp = os.path.join(root, "docs", "audit", "audit-plan.json")
        with open(mp, "w") as fh:
            json.dump({"meta": {"version": 3, "buildCommands": {
                "tree": "python3 tree.py",
                "plan": "python3 plan.py docs/audit/audit-plan.json"}},
                "phases": [{"id": "P1", "title": "one",
                            "shard": "phases/P1.json"}]}, fh)
        shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
        with open(shard, "w") as fh:
            json.dump({"id": "P1", "title": "one", "status": "in_progress",
                       "testGate": ["tree", "plan"], "tasks": [
                           {"id": "P1.1", "title": "t", "status": "in_progress",
                            "files": ["src/a.py"]}]}, fh)
        _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
        for arg in (["add", "--", ".gitignore", "docs", ".claude", "src",
                     "tree.py", "plan.py"],
                    ["-c", "user.email=fixture@example.com",
                     "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                     "commit", "-qm", "fixture"]):
            _harness.git(root, *arg, prefix=_PLAIN_GIT)
        evdir = os.path.join(root, "docs", "audit", "evidence")

        def runs():
            path = os.path.join(root, "runs.log")
            if not os.path.exists(path):
                return 0, 0
            with open(path) as fh:
                said = fh.read().split()
            return said.count("tree"), said.count("plan")

        def ask():
            """One recorded ask with no ledger to read: the evidence directory
            goes first (no run writes one, so it is gone already - the removal
            holds that whatever a run did), and the run is read off its
            record."""
            _harness.remove_tree(evdir)
            lines = []
            code = M.main([mp, "P1", "--project-dir", root, "--record"],
                          out=lines.append)
            return code, "\n".join(lines), _printed_run(evdir, "\n".join(lines))

        def source(row, name):
            step = next((s for s in row.get("steps") or []
                         if s.get("name") == name), {})
            return (step.get("reusedFrom") or {}).get("runId")

        _c1, _t1, first = ask()
        code2, text2, second = ask()
        code3, text3, third = ask()
        check("rpr1 WITH RECORDS ONLY, a second ask on an unchanged tree "
              "measures exactly the step the left-out reading names (the plan "
              "step) and copies the tree step from the run that measured it - "
              "and so does a third, whose copy still names that FIRST run, "
              "not the second that only copied it: runs=%r exit=%r/%r "
              "sources=%r/%r first=%r %r"
              % (runs(), code2, code3, source(second, "tree"),
                 source(third, "tree"), first.get("runId"), text3[-400:]),
              runs() == (1, 3) and code2 == M.E_OK and code3 == M.E_OK
              and second.get("verdictSource") == "part-reused"
              and third.get("verdictSource") == "part-reused"
              and bool(first.get("runId"))
              and source(second, "tree") == first.get("runId")
              and source(third, "tree") == first.get("runId")
              and source(third, "plan") is None)
        with open(os.path.join(root, "src", "a.py"), "w") as fh:
            fh.write("declared = 2\n")
        code4, _t4, fourth = ask()
        check("rpr2 a record under another key repeats nothing: once a declared "
              "file moves the identity, the next ask from records alone "
              "measures BOTH steps and copies none: runs=%r exit=%r source=%r"
              % (runs(), code4, fourth.get("verdictSource")),
              runs() == (2, 4) and code4 == M.E_OK
              and fourth.get("verdictSource") is None
              and not any("reusedFrom" in s for s in fourth.get("steps") or []))
    finally:
        _harness.remove_tree(root)


# --- every reader, with the ledger directory gone -------------------------------
def _lg_repo():
    """`(root, manifest)`: a committed sharded project whose phase P1's own
    gate is red AND owes a follower (its step prints the follower line), whose
    task P1.1 has a green gate of its own, and whose task P1.2 a red one."""
    root = _harness.fixture_root("run-test-gate-ledger-gone-")
    for d in (("docs", "audit", "phases"), (".claude",), ("src",)):
        os.makedirs(os.path.join(root, *d))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    with open(os.path.join(root, "src", "a.py"), "w") as fh:
        fh.write("declared = 1\n")
    line = _ev_io.follower_line("docs/page.html", "make page", "lint.page")
    owe = "%s -c %s %s" % (
        shlex.quote(sys.executable),
        shlex.quote("import sys; print(sys.argv[1]); sys.exit(1)"),
        shlex.quote(line))
    mp = os.path.join(root, "docs", "audit", "audit-plan.json")
    with open(mp, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": {
                       "ok": "true", "red": "false", "owe": owe}},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"}]}, fh)
    with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
              "w") as fh:
        json.dump({"id": "P1", "title": "P1", "status": "in_progress",
                   "testGate": ["owe"], "tasks": [
                       {"id": "P1.1", "title": "t", "status": "in_progress",
                        "files": ["src/a.py"], "tests": {"gate": ["ok"]}},
                       {"id": "P1.2", "title": "r", "status": "in_progress",
                        "files": ["src/a.py"], "tests": {"gate": ["red"]}}]},
                  fh)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "docs", ".claude", "src"],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    return root, mp


def _lg_answers(root, mp, runs, mods):
    """`{reader: answer}` - every reader of recorded runs asked about the
    runs `runs` names, in the project `root`, each answer normalized to what
    the reader decides (the project's path spelled `<P>`), so two projects
    holding the same runs compare equal."""
    import _manifest_io
    import _verdict_binding as _vb
    import _evidence_view
    import _panel_composition
    D, AT, CP, AS = mods
    manifest = _manifest_io.load_manifest(mp)
    phase = manifest["phases"][0]
    tasks = dict((t["id"], t) for t in phase["tasks"])

    def norm(value):
        return json.loads(json.dumps(value, sort_keys=True, default=str)
                          .replace(os.path.realpath(root), "<P>")
                          .replace(root, "<P>"))

    def binding(answer):
        return norm({"state": answer.get("state"), "arm": answer.get("arm"),
                     "row": (answer.get("row") or {}).get("runId"),
                     "measured": (answer.get("measured") or {}).get("runId")})

    def asked(fn):
        try:
            return fn()
        except Exception as exc:                               # noqa: BLE001
            return "raised %s: %s" % (type(exc).__name__, exc)

    ctx = {"project": root, "config": _journal_io.load_config(root),
           "manifest": mp, "gitRoot": root}
    out = {}
    out["commit binding (accept)"] = asked(lambda: binding(_vb.task_binding(
        root, mp, manifest, phase, tasks["P1.1"], "record", "no gate")))
    out["commit binding (refuse)"] = asked(lambda: binding(_vb.task_binding(
        root, mp, manifest, phase, tasks["P1.2"], "record", "no gate")))
    out["close-phase"] = asked(lambda: binding(
        CP.gate_answer(root, mp, manifest, phase)[0]))
    out["drive read-back"] = asked(lambda: norm(D.new_gate_row(
        ctx, {"launch": "lg-tok"}, ("task", "P1.1"))))
    out["drive followers"] = asked(lambda: norm(
        D.run_followers(ctx, runs["phase"])))
    out["--failing-from"] = asked(lambda: norm(
        (lambda r: ((r[0] or {}).get("runId"), r[1]))(
            AT._failing_from_lookup(root, mp, phase, runs["phase"]))))
    out["couple --basis-run"] = asked(lambda: norm(
        (lambda r: ((r[0] or {}).get("runId"), r[1]))(
            AT._ledger_run(root, mp, "--basis-run", runs["phase"], "w"))))
    # The report ships the row it graded whole. Two kinds of key are not an
    # answer and differ between the two by design: the ledger's chain and its
    # line format (`CHAIN_KEYS` and `v` - a record is no link of it), and the
    # two lines only the record keeps (`machine`, `attribution`, which the
    # recorder printed and wrote beside the run, never on its row).
    unanswered = set(_ev_io.CHAIN_KEYS) | set(("v", "machine", "attribution"))

    def facts(value):
        if isinstance(value, dict):
            return dict((k, facts(v) if k != "row" else (
                dict((rk, rv) for rk, rv in v.items() if rk not in unanswered)
                if isinstance(v, dict) else v))
                for k, v in value.items())
        if isinstance(value, list):
            return [facts(v) for v in value]
        return value
    out["report evidence facts"] = asked(lambda: norm(facts(
        dict((k, v) for k, v in (_evidence_view.load_evidence(
            manifest, mp, root) or {}).items()
             if k not in ("files", "unreadable", "ledgerAbsent")))))
    composition = {"tasks": [dict(t) for t in phase["tasks"]],
                   "phases": [dict(phase)]}
    out["panel evidence facts"] = asked(lambda: norm(
        (lambda v: {"runs": v.get("runs"), "fields": v.get("fields"),
                    "readError": v.get("readError")})(
            _panel_composition.evidence_view(root, composition))))
    buf = _io.StringIO()
    with _ctx.redirect_stdout(buf):
        code = asked(lambda: AS.main([mp, "--json"]))
    status = asked(lambda: json.loads(buf.getvalue()))
    out["status"] = (status if isinstance(status, str)
                     else code if isinstance(code, str)
                     else norm([code, status]))
    return out


def _ledger_gone_cases(check):
    """(lg) The ledger directory REMOVED after recording: every reader of
    recorded runs answers, from the plan's records alone, as it answers with
    the ledger there - or says what it could not read - in two copies of one
    project, one keeping its ledger and one without it."""
    root, mp = _lg_repo()
    gone = None
    try:
        lines = []
        M.main([mp, "P1", "--project-dir", root, "--record", "--no-reuse"],
               out=lines.append)
        M.main([mp, "P1", "--project-dir", root, "--record", "--no-reuse",
                "--task", "P1.2"], out=lines.append)
        M.main([mp, "P1", "--project-dir", root, "--record", "--no-reuse",
                "--task", "P1.1", "--launch", "lg-tok"], out=lines.append)
        said = re.findall(r"evidence: recorded (\S+)", "\n".join(lines))
        runs = dict(zip(("phase", "red", "green"), said))
        gone = root + "-gone"
        shutil.copytree(root, gone, symlinks=True)
        _harness.remove_tree(_ev_io.evidence_dir(gone))
        mp_gone = os.path.join(gone, os.path.relpath(mp, root))
        mods = (_loader.load_script("drive-phase.py", "dp_lg"),
                _loader.load_script("audit-task.py", "at_lg"),
                _loader.load_script("close-phase.py", "cp_lg"),
                _loader.load_script("audit-status.py", "as_lg"))
        held = _lg_answers(root, mp, runs, mods)
        alone = _lg_answers(gone, mp_gone, runs, mods)
        differ = sorted(k for k in held if held[k] != alone.get(k))
        check("lg1 THE LEDGER GONE, EVERY READER ANSWERS AS BEFORE: the commit "
              "binding (accept and refuse), close-phase, the drive's read-back "
              "and its followers, --failing-from, couple --basis-run, status, "
              "the report's and the panel's evidence facts each answer from "
              "the plan's records alone as they do with the ledger there - "
              "differing: %r" % (dict((k, (held[k], alone.get(k)))
                                      for k in differ),),
              len(runs) == 3 and not os.path.isdir(_ev_io.evidence_dir(gone))
              and differ == [])
        check("lg2 ...and the table is not vacuous: the accepted binding is "
              "bound to the green run, the refused one names the red, the "
              "drive reads back the launched run and the follower the phase's "
              "red owes, and the lookups find the phase's run: %r"
              % (dict((k, alone.get(k)) for k in (
                  "commit binding (accept)", "commit binding (refuse)",
                  "drive read-back", "drive followers", "couple --basis-run")),),
              not [k for k, v in list(alone.items()) + list(held.items())
                   if str(v).startswith("raised ")]
              and (alone["commit binding (accept)"] or {}).get("state") == "bound"
              and (alone["commit binding (accept)"] or {}).get("row")
              == runs.get("green")
              and (alone["commit binding (refuse)"] or {}).get("row")
              == runs.get("red")
              and alone["drive read-back"] == [[runs.get("green"), "passed"],
                                               None]
              and [f.get("path") for f in alone["drive followers"] or []]
              == ["docs/page.html"]
              and (alone["couple --basis-run"] or [None])[0] == runs.get("phase"))
        rl = []
        code = M.main([mp_gone, "P1", "--project-dir", gone, "--record",
                       "--task", "P1.1"], out=rl.append)
        shard = os.path.join(gone, "docs", "audit", "phases", "P1.json")
        _raw, body = _lr_read(shard)
        record = _lr_subject(body, "P1.1").get("lastRun") or {}
        check("lg3 GATE REUSE with the ledger gone: the next run of the green "
              "task repeats the run held only as its record, as it would the "
              "ledger's row: %r"
              % ((code, record.get(_ev_io.VERDICT_SOURCE),
                  record.get("reusedFrom")),),
              code == M.E_OK
              and record.get(_ev_io.VERDICT_SOURCE) == _ev_io.REUSED
              and (record.get("reusedFrom") or {}).get("runId")
              == runs.get("green"))
    finally:
        _harness.remove_tree(root)
        if gone:
            _harness.remove_tree(gone)


# --- the seam reads the plan it was handed -------------------------------------
def _tp_second_plan(root):
    """A second plan in `root` - `plans/b/audit-plan.json`, which no config
    names - whose phase and task ids collide with the configured plan's
    (`_lr_repo`): P1 and its P1.1, on the same file and the same gate."""
    path = os.path.join(root, "plans", "b", "audit-plan.json")
    os.makedirs(os.path.dirname(path))
    with open(path, "w") as fh:
        json.dump({"meta": {"version": 3, "buildCommands": {
                       "ok": "true", "red": "false"}},
                   "phases": [{"id": "P1", "title": "b", "status": "in_progress",
                               "testGate": ["ok"], "tasks": [
                                   {"id": "P1.1", "title": "b-t",
                                    "status": "in_progress",
                                    "files": ["src/a.py"],
                                    "tests": {"gate": ["ok"]}}]}]}, fh)
    for arg in (["add", "--", "plans"],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "second plan"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    return path


def _counts_sample_cases(check):
    """(cs) The step names a count's basis samples are held to the sample
    budget, the first one included: a step named by a whole sweep command
    carried that command into the sentence - and so into every ledger row
    and record of its run - entire."""
    long_name = "python3 tools/sweep-selftests.py " + " ".join(
        "tests/test_%03d.py" % (i,) for i in range(300))
    basis = M.counts_basis([{"name": long_name, "ran": None}], ())
    budget = getattr(M, "SAMPLE_BUDGET", 0)
    check("cs1 A STEP NAME LONGER THAN THE SAMPLE BUDGET is cut to it in the "
          "count's basis, saying how much was left out: %d characters, %r"
          % (len(basis), basis[-120:]),
          len(basis) < budget + 200 and long_name not in basis
          and long_name[:budget] in basis and "more characters" in basis)
    short = M.counts_basis([{"name": "sweep", "ran": None},
                            {"name": "lint", "ran": None}], ())
    check("cs2 SECOND DIRECTION: names within the budget are named whole and "
          "nothing says a name was cut - the case that fails if every name "
          "were cut: %r" % (short,),
          "sweep, lint" in short and "more characters" not in short)


def _plan_handed_cases(check):
    """(tp) Every caller hands the one seam (`read_rows`) the plan it was
    handed: in a project holding two plans whose task ids collide, a run
    recorded for one - held only as its record, the ledger gone - is not
    reused for the other's task, not bound to it, and not found from it."""
    import _verdict_binding as _vb
    root, mp_a, _shard = _lr_repo()
    # `--base-of` measures in a tree that is not the project; the lookup this
    # asks about refuses before anything is measured there.
    base_tree = _harness.fixture_root("run-test-gate-tp-tree-")
    try:
        mp_b = _tp_second_plan(root)
        evdir = _ev_io.evidence_dir(root)
        lines = []
        code_a = M.main([mp_a, "P1", "--project-dir", root, "--record",
                         "--no-reuse", "--task", "P1.1"], out=lines.append)
        run_a = (re.findall(r"evidence: recorded (\S+)", "\n".join(lines))
                 or [None])[-1]
        _harness.remove_tree(evdir)
        try:
            M._ev.read_rows(root)
            bare = "no refusal"
        except TypeError as exc:
            bare = "TypeError: %s" % (exc,)
        try:
            M._ev.read_rows(root, manifest_path=None)
            none = "no refusal"
        except ValueError as exc:
            none = "ValueError: %s" % (exc,)
        check("tp1 THE PLAN IS A REQUIRED ARGUMENT OF THE SEAM: `read_rows` "
              "with no plan refuses, and so does one handed None - no reader "
              "falls back to the plan the config names: %r" % ((bare, none),),
              bare.startswith("TypeError") and "manifest_path" in bare
              and none.startswith("ValueError"))
        read_a = M._ev.read_rows(root, manifest_path=mp_a)
        read_b = M._ev.read_rows(root, manifest_path=mp_b)
        check("tp2 the run recorded for the configured plan, held only as its "
              "record, is read beside that plan and not beside the second one, "
              "whose task ids collide: %r"
              % ((code_a, run_a, [r.get("runId") for r in read_a["rows"]],
                  [r.get("runId") for r in read_b["rows"]]),),
              code_a == M.E_OK and run_a
              and _ev_io.row_by_run(read_a["rows"], run_a) is not None
              and _ev_io.row_by_run(read_b["rows"], run_a) is None)
        manifest_b = _mio_load(mp_b)
        phase_b = manifest_b["phases"][0]
        bound = _vb.task_binding(root, mp_b, manifest_b, phase_b,
                                 phase_b["tasks"][0], "record a run",
                                 "no gate")
        check("tp3 NOT BOUND: the second plan's P1.1 does not stand under the "
              "first plan's run - its binding names no row: %r"
              % ((bound.get("state"), (bound.get("row") or {}).get("runId")),),
              (bound.get("row") or {}).get("runId") != run_a
              and bound.get("state") != "bound")
        base_lines = []
        code_base = M.main([mp_b, "P1", "--project-dir", root, "--base-of",
                            run_a, "--tree", base_tree], out=base_lines.append)
        base_text = "\n".join(base_lines)
        check("tp4 NOT FOUND: `--base-of` that run on the second plan is "
              "refused exit 2 - no run of that id beside THIS plan - naming the "
              "second plan's file, never the configured one: %r"
              % ((code_base, base_text[-400:]),),
              code_base == M.E_ASK and ("no run %s" % (run_a,)) in base_text
              and "plans/b/audit-plan.json" in base_text
              and "docs/audit/audit-plan.json" not in base_text)
        # The two plans' identity keys differ anyway (each run rewrites its
        # own plan's shard, which the other plan's key reads as content), so
        # "the record repeats nothing" alone cannot fail. What the reuse
        # lookup was HANDED is the claim: the rows it searched, captured at
        # `reusable_run`, with a run of the first plan as the control that
        # the capture sees a record at all.
        real_reusable = M._ev.reusable_run
        searched = []

        def capturing(rows, *a, **k):
            searched.append([r.get("runId") for r in rows or []
                             if isinstance(r, dict)])
            return real_reusable(rows, *a, **k)
        M._ev.reusable_run = capturing
        try:
            reuse_lines = []
            code_b = M.main([mp_b, "P1", "--project-dir", root, "--record",
                             "--task", "P1.1"], out=reuse_lines.append)
            searched_b, searched[:] = list(searched), []
            code_a2 = M.main([mp_a, "P1", "--project-dir", root, "--record",
                              "--task", "P1.1"], out=[].append)
            searched_a = list(searched)
        finally:
            M._ev.reusable_run = real_reusable
        record_b = (_lr_subject(_mio_load(mp_b)["phases"][0], "P1.1")
                    .get("lastRun") or {})
        check("tp5 NOT REUSED: the second plan's P1.1, run with reuse on, "
              "searched rows holding none of the first plan's runs, and is "
              "measured - its record repeats no run - while the first plan's "
              "own reuse searched its record (the control): %r"
              % ((code_b, searched_b, code_a2, searched_a,
                  record_b.get("runId"), record_b.get(_ev_io.VERDICT_SOURCE),
                  record_b.get("reusedFrom")),),
              code_b == M.E_OK and searched_b
              and not any(run_a in ids for ids in searched_b)
              and searched_a and any(run_a in ids for ids in searched_a)
              and record_b.get("runId")
              and record_b.get("runId") != run_a
              and (record_b.get("reusedFrom") or {}).get("runId") != run_a
              and record_b.get(_ev_io.VERDICT_SOURCE)
              not in (_ev_io.REUSED, _ev_io.PART_REUSED))
    finally:
        _harness.remove_tree(root)
        _harness.remove_tree(base_tree)


def _mio_load(path):
    import _manifest_io
    return _manifest_io.load_manifest(path)


# --- a refusal names both places, and a plan file that would not read ----------
def _both_places_cases(check):
    """(bp) A run looked for and not found is refused naming BOTH places it
    was looked for - the ledger's directory (said as absent when it is) and
    the plan file - and a plan shard that will not read is said as that,
    with its file, by every reader of the plan's records: never read as no
    run."""
    import _verdict_binding as _vb
    root, mp, _shard = _lr_repo()
    base_tree = _harness.fixture_root("run-test-gate-bp-tree-")
    try:
        lines = []
        code = M.main([mp, "P1", "--project-dir", root, "--base-of",
                       "NO-SUCH-RUN", "--tree", base_tree], out=lines.append)
        text = "\n".join(lines)
        check("bp1 `--base-of` an unknown run with no ledger directory is "
              "refused exit 2 naming the ledger directory as not existing AND "
              "the plan file whose records were read: %r" % ((code, text),),
              code == M.E_ASK and "no run NO-SUCH-RUN" in text
              and "docs/audit/evidence, which does not exist" in text
              and "docs/audit/audit-plan.json" in text)
        # A second phase whose shard will not read: the index names it.
        with open(mp, "r") as fh:
            index = json.load(fh)
        index["phases"].append({"id": "P2", "title": "two",
                                "shard": "phases/P2.json"})
        with open(mp, "w") as fh:
            json.dump(index, fh)
        torn = os.path.join(root, "docs", "audit", "phases", "P2.json")
        with open(torn, "w") as fh:
            fh.write('{"id": "P2", "tasks": [')
        read = _ev_io.read_rows(root, manifest_path=mp)
        said = _ev_io.run_not_found(root, read, mp, "NO-SUCH-RUN")
        check("bp2 A SHARD THAT WILL NOT READ IS NAMED, with its file, by the "
              "seam - and a run not found beside it is said as possibly in "
              "what the read lost, never as no run: %r"
              % ((read.get("unreadablePlanFiles"), said),),
              any(str(p).replace(os.sep, "/").endswith("phases/P2.json")
                  for p in read.get("unreadablePlanFiles") or [])
              and "phases/P2.json" in said.replace(os.sep, "/")
              and "could not be" in said and "is in the evidence ledger" not in said)
        check("bp2b ...and both sentences - nothing lost, and a read that lost a "
              "file - end saying a run a newer one replaced is no longer held, "
              "the one clause every lookup by run id (`--base-of`, "
              "`--learn-from`, `--basis-run`, `--caught`, `--failing-from`) "
              "refuses with: %r" % ((text[-200:], said[-200:]),),
              text.rstrip().endswith("a run a newer one replaced is no longer held")
              and said.endswith("a run a newer one replaced is no longer held"))
        records, lost = _vb.plan_records(root, mp)
        refused = _vb.binding(root, {"taskId": "P2.1", "phaseId": "P2"},
                              ["ok"], "task", ["src/a.py"], mp, "record a run",
                              "no gate")
        other = _vb.binding(root, {"taskId": "P1.1", "phaseId": "P1"},
                            ["ok"], "task", ["src/a.py"], mp, "record a run",
                            "no gate")
        check("bp3 THE BINDING refuses a subject whose own shard will not read "
              "as unreadable, naming the file - its newest run may be the "
              "record that read lost - and a subject of another, readable "
              "shard is not refused for it: %r"
              % ((lost, refused.get("arm"), refused.get("sentence"),
                  other.get("arm")),),
              refused.get("arm") == _vb.ARM_UNREADABLE
              and "phases/P2.json" in str(refused.get("sentence")).replace(
                  os.sep, "/")
              and other.get("arm") != _vb.ARM_UNREADABLE)
        report = _ev_io.reconcile(root, mp)
        check("bp4 reconcile names the plan file it could not read rather than "
              "reporting every subject reconciled: %r"
              % (report.get("unreadablePlanFiles"),),
              any(str(p).replace(os.sep, "/").endswith("phases/P2.json")
                  for p in report.get("unreadablePlanFiles") or []))
    finally:
        _harness.remove_tree(root)
        _harness.remove_tree(base_tree)


def _rcp_repo():
    """`_lr_repo` whose index also declares `meta.fullGate`, committed, so a
    task, a phase and a full run can each be recorded in one project."""
    root, mp, shard = _lr_repo()
    with open(mp, "r") as fh:
        index = json.load(fh)
    index["meta"]["fullGate"] = ["ok"]
    with open(mp, "w") as fh:
        json.dump(index, fh)
    _harness.git(root, "-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qam", "full gate", prefix=_PLAIN_GIT)
    return root, mp, shard


def _recorded_paths_cases(check):
    """(rcp) The set of paths a recorded run writes is what `recorded_paths`
    names - measured by git status over a task, a phase and a full run - and
    the plan's meta moves across each run only in the keys the recorder
    writes itself, so the reuse key a run is matched on holds still."""
    root, mp, _shard = _rcp_repo()
    try:
        def meta_now():
            with open(mp, "r") as fh:
                return json.load(fh).get("meta") or {}

        import _manifest_io

        def key_now():
            return M.reuse_identity(root, mp, _manifest_io.load_manifest(mp),
                                    [("ok", "true")], ["src/a.py"])["key"]

        runs = ([mp, "P1", "--record", "--no-reuse"],
                [mp, "P1", "--task", "P1.1", "--record", "--no-reuse"],
                [mp, "P1", "--task", "P1.2", "--record", "--no-reuse"],
                [mp, "--full", "--record"])
        codes, moved, keys = [], [], [key_now()]
        for argv in runs:
            before = meta_now()
            codes.append(M.main(argv + ["--project-dir", root],
                                out=lambda *_a: None))
            after = meta_now()
            moved.append(sorted(k for k in set(before) | set(after)
                                if (k in before) != (k in after)
                                or before.get(k) != after.get(k)))
            keys.append(key_now())
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True)
        changed = sorted(_ev_io.porcelain_paths(ln)[-1]
                         for ln in status.stdout.splitlines() if ln.strip())
        recorded, dropped = _ev_io.recorded_paths(root, mp)

        def under(path, rel):
            return path == rel or path.startswith(rel.rstrip("/") + "/")

        reached = sorted(r for r in recorded
                         if any(under(p, r) for p in changed))
        outside = [p for p in changed
                   if not any(under(p, r) for r in recorded)]
        evidence = _output.posix_rel(_ev_io.evidence_dir(root), root)
        check("rcp1 RECORDED_PATHS IS WHAT A RECORDED RUN WRITES, BY GIT STATUS: "
              "after a phase, a green task, a red task and a full run, every "
              "path git status lists is under an entry `recorded_paths` names, "
              "the entries those paths reach are the index, the journal and "
              "the shard, and the set holds beside them only the filed "
              "returns' folder, which the return's filing writes - and NOT the "
              "evidence directory, which no run writes: %r"
              % ((codes, changed, recorded, reached, outside, dropped),),
              codes == [M.E_OK, M.E_OK, M.E_FAIL, M.E_OK]
              and outside == [] and dropped == []
              and reached == ["docs/audit/audit-plan.json",
                              "docs/audit/journal",
                              "docs/audit/phases/P1.json"]
              and recorded == ["docs/audit/audit-plan.json",
                               "docs/audit/evidence/returns",
                               "docs/audit/journal",
                               "docs/audit/phases/P1.json"]
              and evidence == "docs/audit/evidence"
              and not any(under(r, evidence) and r != "docs/audit/evidence/returns"
                          for r in recorded))
        recorder = set(M.RECORDER_META)
        check("rcp2 THE PLAN'S META MOVES ACROSS A RECORDED RUN ONLY IN THE "
              "RECORDER'S OWN KEYS: each run's change to `meta` is within "
              "`RECORDER_META` - the full run's record and measured run "
              "included - and the boundary stamp and the full record did move, "
              "so the case is not passing over runs that wrote nothing; the "
              "reuse key of a task run therefore holds still across all of "
              "them: %r" % ((moved, sorted(recorder), keys),),
              all(set(m) <= recorder for m in moved)
              and _ev_io.SINCE_KEY in moved[0]
              and _ev_io.FULL_RECORD_KEY in moved[3]
              and keys[0] is not None and len(set(keys)) == 1)
    finally:
        _harness.remove_tree(root)


# --- the pre-gate: the project's fast check, run ahead of a task's gate --------
# One script stands for every step: it appends its own name to `out/log.txt`, so
# a case reads what actually ran and in which order, and exits with the code
# `out/exits.json` maps its name to, printing the house tally either way. `out/`
# is ignored, so neither file is a tree the gate could call rewritten.
PRE_GATE_STEP_SCRIPT = r'''
import json
import sys
name = sys.argv[1]
with open("out/log.txt", "a", encoding="utf-8") as fh:
    fh.write(name + "\n")
with open("out/exits.json", encoding="utf-8") as fh:
    code = json.load(fh).get(name, 0)
if code:
    sys.stdout.write("FAIL %s1 the %s check\nSELFTEST FAILED: 0/1 cases passed\n"
                     % (name, name))
else:
    sys.stdout.write("PASS %s1 the %s check\n1/1 cases passed\n" % (name, name))
raise SystemExit(code)
'''


def _pre_gate_build(pre_gate):
    """The fixture's `meta.buildCommands`: `unit` and `lint` and, unless
    `pre_gate` is False, a `preGate` - the value itself when `pre_gate` is a
    string, else the step script named `pre`."""
    run = '"%s" step.py %%s' % (sys.executable.replace("\\", "/"),)
    build = {"unit": run % "unit", "lint": run % "lint"}
    if pre_gate is True:
        build["preGate"] = run % "pre"
    elif pre_gate is not False:
        build["preGate"] = pre_gate
    return build


def _pre_gate_repo(prefix, pre_gate=True, task_gate=("unit",), exits=None):
    """`(root, mpath)` - a committed one-task plan whose `meta.buildCommands`
    is `_pre_gate_build(pre_gate)`. P1.1 gates on `task_gate`; the phase gate
    is `["unit"]`. `exits` maps a step name to its exit code."""
    root = _harness.fixture_root(prefix)
    for sub in (("docs", "audit", "phases"), (".claude",), ("src",), ("out",)):
        os.makedirs(os.path.join(root, *sub))
    build = _pre_gate_build(pre_gate)
    files = (
        (".gitignore", "out/\n"),
        (".claude/audit.config.json",
         json.dumps({"manifestPath": "docs/audit/audit-plan.json"})),
        ("docs/audit/audit-plan.json", json.dumps(
            {"meta": {"version": 3, "buildCommands": build},
             "phases": [{"id": "P1", "title": "one",
                         "shard": "phases/P1.json"}]})),
        ("docs/audit/phases/P1.json", json.dumps(
            {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": ["unit"], "tasks": [
                 {"id": "P1.1", "title": "the work", "status": "in_progress",
                  "files": ["src/a.py"],
                  "tests": {"mode": "regression", "gate": list(task_gate)}}]})),
        ("step.py", PRE_GATE_STEP_SCRIPT), ("src/a.py", "a = 1\n"),
        ("out/log.txt", ""), ("out/exits.json", json.dumps(exits or {})))
    for rel, body in files:
        with open(os.path.join(root, *rel.split("/")), "w",
                  newline="\n") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    return root, os.path.join(root, "docs", "audit", "audit-plan.json")


def _pre_gate_run(prefix, task=True, **fixture):
    """`(exit code, printed text, recorded row, steps run in order)` for one
    recorded gate run over a fresh `_pre_gate_repo` - P1.1's task gate, or
    the phase's own gate when `task` is False."""
    root, mpath = _pre_gate_repo(prefix, **fixture)
    try:
        said = []
        argv = [mpath, "P1", "--project-dir", root, "--record", "--no-reuse"]
        code = M.main(argv + (["--task", "P1.1"] if task else []),
                      out=said.append)
        evdir = os.path.join(os.path.dirname(mpath), "evidence")
        row = _task_run(evdir, "P1.1") if task else _phase_run(evdir)
        with open(os.path.join(root, "out", "log.txt"),
                  encoding="utf-8") as fh:
            ran = fh.read().split()
        return code, "\n".join(str(s) for s in said), row, ran
    finally:
        _harness.remove_tree(root)


def _pre_gate_cases(check):
    """A task gate runs the plan's declared pre-gate (`meta.buildCommands.
    preGate`) as its first step, and a red there stops the gate: the steps it
    did not start are recorded by name as not run, and the run is red. A green
    pre-gate never stands in for the gate - every declared step still runs and
    decides - and a value that cannot be run is a step of its own that keeps
    the run from reading green. Only a task-scope run has the stage; a gate
    that already names the pre-gate's key runs it there, once."""
    step = getattr(_ev_io, "PRE_GATE_STEP", None)
    code, text, row, ran = _pre_gate_run("rtg-pre-red-", exits={"pre": 1})
    steps = row.get("steps") or []
    names = [s.get("name") for s in steps]
    unrun = steps[1] if len(steps) > 1 else {}
    check("pre1 A RED PRE-GATE STOPS THE GATE AND THE RUN IS RED: the pre-gate "
          "ran first and alone, its step leads the record red, the gate's own "
          "step was never started and is recorded by name as not run - no "
          "exit, `could-not-run`, a basis naming the pre-gate: %r / %r / %r / %r"
          % (code, row.get("status"), ran, steps),
          step is not None and code == M.E_FAIL
          and row.get("status") == "failed" and ran == ["pre"]
          and names == [step, "unit"]
          and steps[0].get("exit") == 1
          and unrun.get("exit") is None
          and unrun.get("outcome") == M.CANNOT_RUN
          and "pre-gate" in str(unrun.get("outcomeBasis"))
          and "not run" in str(unrun.get("outcomeBasis")))
    check("pre2 ...AND THE RED IS THE PRE-GATE'S ALONE: the reader that names a "
          "row's failed steps names the pre-gate and never a step it did not "
          "start, and the row keeps the pre-gate's command verbatim, so its "
          "base can run it again: %r / %r"
          % ([s.get("name") for s in steps if _ev_io._counts_as_failed(s)],
             steps[0].get("command") if steps else None),
          [s.get("name") for s in steps if _ev_io._counts_as_failed(s)]
          == [step] and step is not None
          and str(steps[0].get("command")).endswith("step.py pre"))
    banners = [ln for ln in text.splitlines() if ln.startswith("GATE ")]
    check("pre10 ...AND IT PRINTS AS THE TASK'S RED: one `GATE RED` naming the "
          "pre-gate, and no `GATE COULD NOT RUN` over the step it stopped - "
          "that banner's repair is the runner's and spends no retry: %r"
          % (banners,),
          step is not None and len(banners) == 1
          and banners[0].startswith("GATE RED:") and step in banners[0])
    code, text, row, ran = _pre_gate_run("rtg-pre-green-red-",
                                         exits={"unit": 1})
    steps = row.get("steps") or []
    check("pre3 A GREEN PRE-GATE NEVER STANDS IN FOR THE GATE: the pre-gate "
          "green and the gate's own step red, both ran, in that order, and the "
          "run is red on the step it declared: %r / %r / %r / %r"
          % (code, row.get("status"), ran, steps),
          step is not None and code == M.E_FAIL
          and row.get("status") == "failed" and ran == ["pre", "unit"]
          and [s.get("name") for s in steps] == [step, "unit"]
          and [s.get("exit") for s in steps] == [0, 1])
    code, text, row, ran = _pre_gate_run("rtg-pre-green-")
    steps = row.get("steps") or []
    check("pre4 ALL GREEN IS GREEN WITH THE PRE-GATE IN ITS STEPS, ahead of the "
          "gate's own: %r / %r / %r / %r" % (code, row.get("status"), ran, steps),
          step is not None and code == M.E_OK
          and row.get("status") == "passed" and ran == ["pre", "unit"]
          and [s.get("name") for s in steps] == [step, "unit"]
          and [s.get("exit") for s in steps] == [0, 0])
    bound = _verdict_binding.gate_mismatch(row, ["unit"], "task",
                                           _pre_gate_build(True))
    check("pre5 ...AND THAT GREEN STILL BINDS THE TASK'S DECLARED GATE: the "
          "leading pre-gate step is not read as a gate entry, so the commit "
          "binding compares the gate the task declares: %r" % (bound,),
          step is not None and row.get("status") == "passed" and bound is None)
    code, text, row, ran = _pre_gate_run("rtg-pre-blank-", pre_gate="   ")
    steps = row.get("steps") or []
    lead = steps[0] if steps else {}
    check("pre6 AN UNUSABLE PRE-GATE IS SAID AND NEVER GREEN: a blank value is "
          "a leading step that could not run, its basis the plan's own problem "
          "sentence; the gate's step still ran, and the run is not `passed`: "
          "%r / %r / %r / %r" % (code, row.get("status"), ran, steps),
          step is not None and code != M.E_OK
          and row.get("status") == M.CANNOT_RUN and ran == ["unit"]
          and [s.get("name") for s in steps] == [step, "unit"]
          and lead.get("outcome") == M.CANNOT_RUN
          and "blank" in str(lead.get("outcomeBasis"))
          and "preGate" in text)
    code, text, row, ran = _pre_gate_run("rtg-pre-named-",
                                         task_gate=("preGate", "unit"))
    steps = row.get("steps") or []
    check("pre7 NEVER TWICE: a task gate that names the pre-gate's key runs it "
          "there, once, as its declared entry - no stage ahead of it - and the "
          "run says so: %r / %r / %r" % (code, ran, steps),
          code == M.E_OK and ran == ["pre", "unit"]
          and [s.get("name") for s in steps] == ["preGate", "unit"]
          and "preGate" in text and "once" in text)
    code, text, row, ran = _pre_gate_run("rtg-pre-phase-", task=False)
    steps = row.get("steps") or []
    check("pre8 THE STAGE IS A TASK GATE'S: the phase's own gate runs what it "
          "declares and no pre-gate ahead of it: %r / %r / %r"
          % (code, ran, steps),
          code == M.E_OK and ran == ["unit"]
          and [s.get("name") for s in steps] == ["unit"])
    measured = {"steps": [{"name": step, "exit": 0, "ran": 1},
                          {"name": "plan", "exit": 0, "ran": 1}],
                "failed": [], "status": "passed", "overlap": None}
    source = {"runId": "r-src", "ts": "2026-11-26T10:00:00Z",
              "status": "passed",
              "steps": [{"name": "unit", "exit": 0, "ran": 1}]}
    joined = M.part_reused_result(measured, source, ["unit"],
                                  [("unit", "u"), ("plan", "p")])
    order = [s.get("name") for s in joined.get("steps") or []]
    check("pre11 A GATE REPEATED IN PART STILL LEADS WITH ITS PRE-GATE: the "
          "steps measured here and the ones copied are joined in declared "
          "order behind the pre-gate, so the row binds as its gate: %r / %r"
          % (order, _ev_io.declared_steps(order)),
          step is not None and order == [step, "unit", "plan"]
          and _ev_io.declared_steps(order) == (["unit", "plan"], 0))
    code, text, row, ran = _pre_gate_run("rtg-pre-none-", pre_gate=False)
    steps = row.get("steps") or []
    check("pre9 ALLOW: a plan declaring no pre-gate runs its task gate exactly "
          "as before - no leading step, nothing said about one: %r / %r / %r"
          % (code, ran, steps),
          code == M.E_OK and ran == ["unit"]
          and [s.get("name") for s in steps] == ["unit"]
          and "pre-gate" not in text.lower())


def _sweep_loud(oks, red, summary):
    """A sweep's loud output, built through its own line formats: `oks` is
    `[(path, cases[, seconds])]` printed as ok rows (0.4 seconds when none is
    given), `red` is `[(path, passed, total)]`
    printed as FAILED rows whose suite output the sweep reprints whole under
    its `--- <path>: <why> ---` header, and `summary` is `(ok, files, cases)`."""
    out = ["sweep: %d files, %d workers" % (summary[1], 8)]
    out += ["  ok      %-58s %d cases  [%.1fs]"
            % (o[0], o[1], o[2] if len(o) > 2 else 0.4) for o in oks]
    out += ["  FAILED  %-58s exit 1  [%.1fs]" % (p, 0.9) for p, _a, _b in red]
    out.append("")
    for path, passed, total in red:
        out.append("--- %s: exit 1 ---" % (path,))
        out.append("PASS x1 kept")
        out.append("FAIL x2 broke")
        out.append("SELFTEST FAILED: %d/%d cases passed" % (passed, total))
    out.append("")
    out += ["FAIL  %s: exit 1" % (p,) for p, _a, _b in red]
    out.append("%d/%d files ok, %d cases" % summary)
    return "\n".join(out) + "\n"


def _sweep_cases_cases(check):
    """(swc) A sweep step's record carries the cases it ran, whole and per
    suite file, read from the sweep's own printed tallies and from nothing
    else - so a proof that left its fix leg to the gate can be bound to the
    step, and a file whose count was never printed stays unknown."""
    root = _mini_repo("run-test-gate-swc-")
    cmd = "python3 tools/sweep-selftests.py tests/test_a.py tests/test_b.py"
    # Values chosen so each wrong reading disagrees with the right one: the
    # red file's suite passed fewer than it ran (a reader taking the passed
    # half would say 3, not 5), and the summary total is not the sum of the
    # ok rows alone.
    loud = _sweep_loud([("tests/test_a.py", 120), ("tests/test_c.py", 7)],
                       [("tests/test_b.py", 3, 5)], (2, 3, 130))
    res = M.run_gate(root, [("sweep", cmd)],
                     runner=_scripted({cmd: (1, loud)}))
    step = res["steps"][0]
    got = step.get("sweepCases")
    check("swc1 a sweep step records the cases it ran WHOLE, off the sweep's "
          "own summary line, and PER FILE, off each ok row and each red file's "
          "own reprinted tally - the red file at the total its suite ran, not "
          "the half that passed: %r" % (got,),
          isinstance(got, dict) and got.get("total") == 130
          and got.get("files") == [{"path": "tests/test_a.py", "cases": 120,
                                    "seconds": 0.4},
                                   {"path": "tests/test_b.py", "cases": 5},
                                   {"path": "tests/test_c.py", "cases": 7,
                                    "seconds": 0.4}]
          and "filesDropped" not in got)
    quiet = ("sweep: 2 files, 8 workers\n\n"
             + "%d/%d files ok, %d cases\n" % (2, 2, 41))
    res_q = M.run_gate(root, [("sweep", cmd)],
                       runner=_scripted({cmd: (0, quiet)}))
    got_q = res_q["steps"][0].get("sweepCases")
    check("swc2 THE QUIET FORM PRINTS NO ROW PER PASSING FILE, so no file is "
          "given a count: the whole is the summary's and the per-file list is "
          "empty, never a share of the total guessed for each file: %r"
          % (got_q,),
          isinstance(got_q, dict) and got_q.get("total") == 41
          and got_q.get("files") == [])
    plain = M.run_gate(root, [("unit", "pytest -q")],
                       runner=_scripted({"pytest -q": (
                           0, "=== 4 passed in 0.10s ===\n")}))
    check("swc3 OVER-FIRE GUARD: a step whose output is not the sweep's carries "
          "no sweep count at all - the key's presence is the claim that a "
          "sweep printed one: %r" % (plain["steps"][0],),
          "sweepCases" not in plain["steps"][0]
          and plain["steps"][0].get("ran") == 4)
    many = [("tests/test_%03d.py" % (i,), i + 1)
            for i in range(_ev_io.MAX_PATHS + 5)]
    wide = _sweep_loud(many, [], (len(many), len(many),
                                  sum(n for _p, n in many)))
    res_w = M.run_gate(root, [("sweep", cmd)],
                       runner=_scripted({cmd: (0, wide)}))
    _ident = {"runId": "run-swc", "ts": "2026-11-27T00:00:00Z"}
    row_w = _ev_io.row_for(root, res_w, "phase", {"phaseId": "P1"}, _ident)
    kept = (row_w["steps"][0] or {}).get("sweepCases") or {}
    check("swc4 THE ROW KEEPS IT, BOUNDED: the per-file list is cut at the "
          "row's path bound and says how many files it left out, and the whole "
          "is the summary's untouched - a file past the cut is unknown, never "
          "zero: %r" % ((kept.get("total"), len(kept.get("files") or []),
                         kept.get("filesDropped")),),
          kept.get("total") == sum(n for _p, n in many)
          and len(kept.get("files") or []) == _ev_io.MAX_PATHS
          and kept.get("filesDropped") == 5
          and (kept.get("files") or [{}])[0] == {"path": "tests/test_000.py",
                                                 "cases": 1, "seconds": 0.4})
    stored = _ev_io.stored_record({"steps": row_w["steps"]})
    check("swc5 ...and the record a plan stores projects it through the step "
          "grammar rather than dropping it as a key the grammar does not name: "
          "%r" % (((stored.get("steps") or [{}])[0].get("sweepCases")
                   or {}).get("total"),),
          bool(kept)
          and ((stored.get("steps") or [{}])[0].get("sweepCases") or {})
          == kept)
    # Fixture: the longest file is NOT the one with the most cases and not the
    # one sorting first, and four files carry seconds, so a basis that named the
    # first three by path or by cases names the wrong ones.
    timed = _sweep_loud([("tests/test_a.py", 90, 4.0),
                         ("tests/test_b.py", 3, 250.5),
                         ("tests/test_c.py", 2, 31.2),
                         ("tests/test_d.py", 70, 12.0)], [], (4, 4, 165))
    res_t = M.run_gate(root, [("sweep", cmd)],
                       runner=_scripted({cmd: (0, timed)}))
    basis = res_t["steps"][0].get("sweepBasis")
    row_t = _ev_io.row_for(root, res_t, "phase", {"phaseId": "P1"}, _ident)
    check("swc8 THE STEP'S BASIS NAMES THE THREE LONGEST FILES by the seconds "
          "the sweep printed, longest first - not the first three by path or "
          "by cases - and the committed row keeps it: %r / %r"
          % (basis, (row_t["steps"][0] or {}).get("sweepBasis") == basis),
          isinstance(basis, str)
          and basis.index("tests/test_b.py") < basis.index("tests/test_c.py")
          < basis.index("tests/test_d.py") and "tests/test_a.py" not in basis
          and (row_t["steps"][0] or {}).get("sweepBasis") == basis)
    check("swc9 OVER-FIRE GUARD: a step that is not the sweep's carries no "
          "basis, and a sweep whose rows printed no seconds carries none "
          "either - absent, not an empty sentence: %r"
          % ((plain["steps"][0].get("sweepBasis"),
              res_q["steps"][0].get("sweepBasis")),),
          "sweepBasis" not in plain["steps"][0]
          and "sweepBasis" not in res_q["steps"][0])
    _sweep_keep_run_cases(check)


_SWEEP_EMIT_SCRIPT = (
    "import sys\n"
    "with open('sweep.txt', encoding='utf-8', newline='') as fh:\n"
    "    sys.stdout.write(fh.read())\n")


def _sweep_keep_repo(prefix, declared, printed):
    """`(root, mpath)` - a committed one-task plan whose task declares
    `tests.add` over `declared` and gates on a command that prints the sweep
    output `printed` (a sweep's own rows, as `_sweep_loud` builds them)."""
    root = _harness.fixture_root(prefix)
    for sub in (("docs", "audit", "phases"), (".claude",), ("src",)):
        os.makedirs(os.path.join(root, *sub))
    gate = '"%s" emit.py' % (sys.executable.replace("\\", "/"),)
    files = (
        (".claude/audit.config.json",
         json.dumps({"manifestPath": "docs/audit/audit-plan.json"})),
        ("docs/audit/audit-plan.json", json.dumps(
            {"meta": {"version": 3},
             "phases": [{"id": "P1", "title": "one",
                         "shard": "phases/P1.json"}]})),
        ("docs/audit/phases/P1.json", json.dumps(
            {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": [gate], "tasks": [
                 {"id": "P1.1", "title": "the work", "status": "in_progress",
                  "files": ["src/a.py"] + list(declared),
                  "tests": {"mode": "tdd", "gate": [gate],
                            "add": ["%s: the case it adds" % (d,)
                                    for d in declared]}}]})),
        ("emit.py", _SWEEP_EMIT_SCRIPT), ("sweep.txt", printed),
        ("src/a.py", "a = 1\n"))
    for rel, body in files:
        with open(os.path.join(root, *rel.split("/")), "w",
                  newline="\n") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    return root, os.path.join(root, "docs", "audit", "audit-plan.json")


def _sweep_keep_run(prefix, declared, printed, task):
    """The recorded row of one run over `_sweep_keep_repo`: the task's gate
    when `task`, the phase's own gate otherwise."""
    root, mpath = _sweep_keep_repo(prefix, declared, printed)
    try:
        argv = [mpath, "P1", "--project-dir", root, "--record", "--no-reuse"]
        M.main(argv + (["--task", "P1.1"] if task else []), out=lambda _s: None)
        evdir = os.path.join(os.path.dirname(mpath), "evidence")
        return _task_run(evdir, "P1.1") if task else _phase_run(evdir)
    finally:
        _harness.remove_tree(root)


def _sweep_keep_run_cases(check):
    """(swc6, swc7) A recorded run of one task reads the sweep's counts with
    the task's own declared test files kept first, so a full sweep printing
    more files than the row's bound still carries the proof's own count."""
    declared = "tests/test_zzz_declared.py"
    many = ["tests/test_%03d.py" % (i,) for i in range(_ev_io.MAX_PATHS + 20)]
    ok = many + [declared]
    printed = _sweep_loud([(p, i + 1) for i, p in enumerate(ok)], [],
                          (len(ok), len(ok), sum(range(1, len(ok) + 1))))
    row = _sweep_keep_run("rtg-swc6-", [declared], printed, task=True)
    kept = ((row.get("steps") or [{}])[0].get("sweepCases")) or {}
    by_path = dict((f.get("path"), f.get("cases"))
                   for f in kept.get("files") or [])
    check("swc6 A RECORDED TASK RUN KEEPS THE DECLARED TEST FILE'S COUNT PAST "
          "THE CUT: the sweep printed more files than the row's bound, the "
          "file the task declares sorts last of them, and its own count is "
          "the first of the kept files, the rest of the list cut as before: "
          "%r" % ((by_path.get(declared), len(by_path),
                   kept.get("filesDropped")),),
          by_path.get(declared) == len(ok)
          and (kept.get("files") or [{}])[0].get("path") == declared
          and len(by_path) == _ev_io.MAX_PATHS
          and kept.get("filesDropped") == len(ok) - _ev_io.MAX_PATHS)
    phase = _sweep_keep_run("rtg-swc7-", [declared], printed, task=False)
    cut = ((phase.get("steps") or [{}])[0].get("sweepCases")) or {}
    check("swc7 OVER-FIRE GUARD: the phase's own gate has no task to keep a "
          "file for, so the same sweep is read in path order and the same "
          "file is cut - the keep belongs to the task scope alone: %r"
          % (sorted(f.get("path") for f in cut.get("files") or [])[-1:],),
          bool(cut.get("files"))
          and declared not in [f.get("path") for f in cut["files"]]
          and cut.get("filesDropped") == len(ok) - _ev_io.MAX_PATHS)


# --- a red run names the step that took more than twice its last time ----------
# The fixture is a committed one-phase plan whose one gate step exits 1 while a
# flag file exists. The prior run's recorded duration is rewritten on the plan's
# own record, so the ratio the case reads is chosen here and not left to how
# long a child process happens to take.
_STT_GATE = ("import os, sys\n"
             "sys.exit(1 if os.path.exists('red.flag') else 0)\n")


def _step_time_repo(prefix):
    """`(root, mpath, shard)` - a committed plan whose phase gates on `check`,
    a step that is red while `red.flag` exists."""
    root = _harness.fixture_root(prefix)
    for sub in (("docs", "audit", "phases"), (".claude",)):
        os.makedirs(os.path.join(root, *sub))
    command = '"%s" gate.py' % (sys.executable.replace("\\", "/"),)
    files = (
        (".claude/audit.config.json",
         json.dumps({"manifestPath": "docs/audit/audit-plan.json"})),
        ("docs/audit/audit-plan.json", json.dumps(
            {"meta": {"version": 3, "buildCommands": {"check": command}},
             "phases": [{"id": "P1", "title": "one",
                         "shard": "phases/P1.json"}]})),
        ("docs/audit/phases/P1.json", json.dumps(
            {"id": "P1", "title": "one", "status": "in_progress",
             "testGate": ["check"], "tasks": []})),
        ("gate.py", _STT_GATE))
    for rel, body in files:
        with open(os.path.join(root, *rel.split("/")), "w",
                  newline="\n") as fh:
            fh.write(body)
    _harness.git(None, "init", "-q", root, prefix=_PLAIN_GIT)
    for arg in (["add", "--", "."],
                ["-c", "user.email=fixture@example.com",
                 "-c", "user.name=Fixture", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "fixture"]):
        _harness.git(root, *arg, prefix=_PLAIN_GIT)
    return (root, os.path.join(root, "docs", "audit", "audit-plan.json"),
            os.path.join(root, "docs", "audit", "phases", "P1.json"))


def _step_time_set_last(shard, ms):
    """Rewrite the duration the phase's recorded run holds for its one step."""
    with open(shard) as fh:
        body = json.load(fh)
    for step in body["lastRun"]["steps"]:
        step["durationMs"] = ms
    with open(shard, "w", newline="\n") as fh:
        json.dump(body, fh)


def _step_time_run(root, mpath, shard, red, last_ms):
    """`(output text, the record the run left)` - one recorded phase run, red or
    green, after the previous record's step duration was set to `last_ms`
    (None leaves the plan with no previous record)."""
    flag = os.path.join(root, "red.flag")
    if red:
        with open(flag, "w") as fh:
            fh.write("x")
    elif os.path.exists(flag):
        os.remove(flag)
    if last_ms is not None:
        _step_time_set_last(shard, last_ms)
    lines = []
    M.main([mpath, "P1", "--project-dir", root, "--record", "--no-reuse"],
           out=lines.append)
    with open(shard) as fh:
        return "\n".join(lines), json.load(fh).get("lastRun") or {}


def _step_time_cases(check):
    """(stt1-stt6, with stt7-stt9 after) A red run names a step that took more than twice the time
    the same subject's previous record holds for it; a green run says nothing;
    a red run with no previous record says the comparison has no basis."""
    root, mpath, shard = _step_time_repo("rtg-stt-")
    try:
        first_text, first = _step_time_run(root, mpath, shard, True, None)
        check("stt1 NO PREVIOUS RECORD: a red run says the comparison has no "
              "basis, and the record carries that reading with no step named: "
              "%r" % (first_text[-300:],),
              "no basis" in first_text and "its last recorded" not in first_text
              and (first.get(_ev_io.STEP_TIME_KEY) or {}).get("verdict")
              == "no-basis"
              and not (first.get(_ev_io.STEP_TIME_KEY) or {}).get("steps"))
        slow_text, slow = _step_time_run(root, mpath, shard, True, 1)
        reading = slow.get(_ev_io.STEP_TIME_KEY) or {}
        said = re.findall(r"step check took ([0-9.]+) s, ([0-9.]+)x its last "
                          r"recorded ([0-9.]+) s", slow_text)
        check("stt2 A RED RUN NAMES THE SLOW STEP in the one sentence and "
              "carries it on the record: %r" % (said, ),
              len(said) == 1 and float(said[0][1]) > 2
              and float(said[0][2]) == 0.0
              and reading.get("verdict") == "slower"
              and [s.get("name") for s in reading.get("steps") or []]
              == ["check"]
              and reading["steps"][0].get("lastMs") == 1
              and reading["steps"][0].get("durationMs")
              == slow["steps"][0]["durationMs"])
        calm_text, calm = _step_time_run(root, mpath, shard, True, 10 ** 7)
        calm_reading = calm.get(_ev_io.STEP_TIME_KEY) or {}
        check("stt3 OVER-FIRE GUARD, the other direction: a red step far "
              "UNDER its last recorded time is named nowhere - the reading is "
              "kept as compared and not slower: %r" % (calm_text[-300:],),
              "its last recorded" not in calm_text
              and "no basis" not in calm_text
              and calm_reading.get("verdict") == "within"
              and not calm_reading.get("steps"))
        green_text, green = _step_time_run(root, mpath, shard, False, 1)
        check("stt4 A GREEN RUN PRINTS NOTHING, however slow the step ran "
              "against the last record, and carries no reading: %r"
              % (green_text[-300:],),
              "its last recorded" not in green_text
              and "no basis" not in green_text
              and _ev_io.STEP_TIME_KEY not in green)
    finally:
        _harness.remove_tree(root)

    rows = [{"scope": "task", "taskId": "P1.1", "phaseId": "P1",
             "status": "failed", "ts": "2026-11-28T10:00:00Z", "runId": "A",
             "steps": [{"name": "s", "exit": 1, "durationMs": 1000}]},
            {"scope": "task", "taskId": "P1.2", "phaseId": "P1",
             "status": "passed", "ts": "2026-11-28T11:00:00Z", "runId": "B",
             "steps": [{"name": "s", "exit": 0, "durationMs": 100000}]}]
    res = {"failed": ["s"], "steps": [{"name": "s", "exit": 1,
                                       "durationMs": 3000}]}
    found = M.step_time_reading(res, rows, "P1", "P1.1")
    check("stt5 THE SUBJECT IS THE TASK'S OWN: a sibling task's newer, far "
          "slower record is no basis for this one, so 3 s against its own "
          "1 s is 3x: %r" % (found,),
          found["verdict"] == "slower" and found["run"] == "A"
          and found["steps"][0]["lastMs"] == 1000
          and M.step_time_lines(found)
          == ["  step s took 3.0 s, 3.0x its last recorded 1.0 s"])
    exactly = M.step_time_reading(
        dict(res, steps=[dict(res["steps"][0], durationMs=2000)]), rows, "P1",
        "P1.1")
    check("stt6 THE BOUND IS MORE THAN TWICE: exactly twice is not named, and "
          "a subject with no row of its own has no basis (the sibling's row "
          "is not borrowed): %r"
          % ((exactly["verdict"], M.step_time_reading(res, rows, "P1",
                                                      "P1.9")["verdict"]),),
          exactly["verdict"] == "within"
          and M.step_time_reading(res, rows, "P1", "P1.9")["verdict"]
          == "no-basis"
          and M.step_time_lines(exactly) == [])

    _step_time_repeat_cases(check)


def _step_time_repeat_cases(check):
    """(stt7-stt9) Each step is read against the newest earlier run that timed
    THAT step itself, and a ratio just over the bound never prints as it."""
    def row(run_id, ts, steps, status="passed"):
        return {"scope": "task", "taskId": "P1.1", "phaseId": "P1",
                "status": status, "ts": ts, "runId": run_id, "steps": steps}

    def step(name, ms=None, source=None):
        out = {"name": name, "exit": 0}
        if ms is not None:
            out["durationMs"] = ms
        if source is not None:
            out[_ev_io.STEP_REUSED_KEY] = source
        return out

    r1 = row("R1", "2026-11-28T10:00:00Z",
             [step("unit", 1000), step("lint", 500)])
    # r2 repeats `unit` from r1 (reusedFrom, no time) and measures `lint` itself.
    r2 = row("R2", "2026-11-28T11:00:00Z",
             [step("unit", None, "R1"), step("lint", 4000)])
    res = {"failed": ["unit"],
           "steps": [{"name": "unit", "exit": 1, "durationMs": 9000},
                     {"name": "lint", "exit": 0, "durationMs": 4100}]}
    alone = M.step_time_reading(res, [r1], "P1", "P1.1")
    both = M.step_time_reading(res, [r1, r2], "P1", "P1.1")
    check("stt7 A REPEATED STEP HOLDS NO TIME, SO THE NEWER ROW IS NOT ITS "
          "BASIS: `unit` is read against the older run that measured it (9 s "
          "against 1 s is slower, as with that run alone) and `lint` against "
          "the newer run that measured it (4.1 s against 4 s is not), and the "
          "basis names the run each was read against: %r" % (both,),
          alone["verdict"] == "slower" and both["verdict"] == "slower"
          and [(s["name"], s["lastMs"]) for s in both["steps"]]
          == [("unit", 1000)]
          and "unit with run R1" in both["basis"]
          and "lint with run R2" in both["basis"]
          and "2 step(s)" in both["basis"])
    calm = M.step_time_reading(
        dict(res, steps=[dict(res["steps"][0], durationMs=1500)]),
        [r1, r2], "P1", "P1.1")
    only = M.step_time_reading(res, [r2], "P1", "P1.1")
    check("stt8 THE OTHER DIRECTION: a step 1.5x the older run that measured "
          "it is within the bound however the newer row repeated it, and a "
          "step no run of the subject measured has no basis (the repeated "
          "row is not read as a measurement of zero) while `lint` still "
          "compares: %r" % ((calm["verdict"], only),),
          calm["verdict"] == "within" and calm["steps"] == []
          and only["verdict"] == "within" and "unit" not in only["basis"]
          and "lint with run R2" in only["basis"]
          and M.step_time_reading(
              {"steps": [res["steps"][0]]}, [r2], "P1", "P1.1")["verdict"]
          == "no-basis")
    printed = {}
    for now in (2040, 2001, 3000, 2100):
        found = {"steps": [{"name": "s", "durationMs": now, "lastMs": 1000}]}
        printed[now] = M.step_time_lines(found)
    said = dict((now, re.findall(r"([0-9.]+)x its", " ".join(lines)))
                for now, lines in printed.items())
    check("stt9 A RATIO OVER THE BOUND NEVER PRINTS AS IT: 2.04 and 2.001 are "
          "named for taking MORE than twice, so the printed ratio is above 2 "
          "(rounded up, never down); an exact figure keeps its own digits (3.0 "
          "and 2.1 print as they are): %r" % (said,),
          all(len(v) == 1 for v in said.values())
          and float(said[2040][0]) > 2 and float(said[2001][0]) > 2
          and said[3000] == ["3.0"] and said[2100] == ["2.1"])


# One row per block, in the order a run in one process printed them; the sweep
# runs each as a job of its own (the `blocks, not suites` model in
# tools/sweep-selftests.py), so a block is the unit a Windows leg waits on.
STAGES = (("swc-block", "_sweep_cases_cases"),
          ("stt-block", "_step_time_cases"),
          ("pgt-block", "_pre_gate_cases"),
          ("rcp-block", "_recorded_paths_cases"),
          ("tp-block", "_plan_handed_cases"),
          ("cs-block", "_counts_sample_cases"),
          ("bp-block", "_both_places_cases"),
          ("lg-block", "_ledger_gone_cases"),
          ("lr-block", "_last_run_record_cases"),
          ("nrw-block", "_no_row_cases"),
          ("frr-block", "_full_record_cases"),
          ("rpt-block", "_record_repeat_gate_cases"),
          ("rwd-block", "_record_wording_cases"),
          ("rpr-block", "_record_part_reuse_cases"),
          ("gte-block", "_gate_task_env_cases"),
          ("gtf-block", "_foreign_status_cases"),
          ("gtd-block", "_task_bug_definition_cases"),
          ("sfc-block", "_shared_facts_cases"),
          ("srn-block", "_shared_runner_cases"),
          ("sel-block", "_selection_cache_cases"),
          ("grh-block", "_gate_reach_cases"),
          ("fo-block", "_follower_cases"),
          ("br-block", "_base_red_cases"),
          ("brc-block", "_base_red_case_cases"),
          ("bre-block", "_base_red_evidence_cases"),
          ("rcw-block", "_recorder_writes_cases"),
          ("gc-block", "_cases"),
          ("ru-block", "_reuse_cases"),
          ("pr-block", "_part_reuse_cases"),
          ("pgo-block", "_phase_gate_only_cases"),
          ("ur-block", "_unrecorded_cases"),
          ("nv-block", "_no_verdict_cases"),
          ("ce-block", "_empty_and_retry_cases"),
          ("sfi-block", "_suite_files_cases"),
          ("mu-block", "_muted_cases"),
          ("fc-block", "_failing_case_cases"),
          ("pw-block", "_playwright_cases"),
          ("rv-block", "_remedy_cases"),
          ("dg-block", "_record_order_cases"),
          ("xg-block", "_excluded_cases"),
          ("ow-block", "_own_cases"),
          ("dgv-block", "_derived_gate_cases"),
          ("lv-block", "_liveness_cases"),
          ("ng-block", "_nested_gate_cases"),
          ("is-block", "_real_interrupt_cases"),
          ("tr-block", "_tree_cases"),
          ("wt-block", "_wave_tree_cases"),
          ("sl-block", "_success_line_cases"),
          ("ag-block", "_affected_cases"),
          ("as-block", "_affected_scope_cases"),
          ("dfr-block", "_deferred_cases"),
          ("bod-block", "_base_of_derived_cases"),
          ("kbg-block", "_kept_base_gate_cases"),
          ("bps-block", "_base_per_suite_cases"),
          ("bpr-block", "_per_suite_reading_cases"),
          ("rf-block", "_red_first_cases"),
          ("rfu-block", "_red_first_unit_cases"),
          ("rfb-block", "_red_first_beside_cases"),
          ("rfa-block", "_red_first_alongside_cases"),
          ("jn-block", "_joined_run_cases"),
          ("jnr-block", "_joined_repeat_cases"),
          ("jnb-block", "_joined_base_cases"),
          ("sv-block", "_silent_base_step_cases"),
          ("rp-block", "_member_records_cases"),
          ("rs-block", "_shared_records_cases"),
          ("grp-block", "_group_cases"),
          ("crd-block", "_crowd_cases"),
          ("fsc-block", "_full_scope_cases"),
          ("lay-block", "_layout_project_cases"),
          ("fro-block", "_full_review_only_cases"),
          ("hrp-block", "_hand_run_project_cases"),
          ("sm-block", "_selection_miss_cases"),
          ("sc-block", "_selection_code_cases"))


if __name__ == "__main__":
    safe_stdio()
    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, globals(),
                                          "rtg-stages-"))
