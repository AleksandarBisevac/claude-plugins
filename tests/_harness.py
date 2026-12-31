#!/usr/bin/env python3
"""
The two things a moved `--selftest` needs and cannot bring with it: a path, and a runner.

45% of this tree was selftest code living inside the modules it tested, and all 48 files
carried their own copy of `check()`. Moving a block out breaks it twice - it can no longer
reach its module by a bare `import`, and it can no longer reach the `check`/tally contract
that was defined ten lines above it. This module owns both answers so a test file owns
neither.

PATH SETUP HAPPENS AT IMPORT, ON PURPOSE. `scripts/` and `hooks/` go onto `sys.path` when
this module is imported, not when a function is called. A setup function you must remember
to call is a fifth obligation beside the four `CLAUDE.md` already lists, and the failure
mode is an ImportError that reads like a missing file. `import _harness` first, then
`import _output` / `import _config` by basename, is the whole contract. Both directories
are added because a TEST may reach both: `hooks/` may not import `scripts/` (that isolation
is load-bearing and `_deps.layer_violations()` enforces it), but a test of a hook is not a
hook - it runs from a shell, once, with no launcher and no tool call behind it. Their order
cannot matter: `_deps`' r8 case fails the build if a `hooks/**.py` basename ever collides
with a `scripts/**.py` one.

AND EVERY SUBDIRECTORY OF `scripts/` HOLDING A `.py`, THROUGH `_output.install_path()`.
The two directories above are not enough the moment a script sits one level down: the
folders under `scripts/` are LABELS, NOT NAMESPACES, so `import _report_html` has to
resolve out of `scripts/report/` from a test exactly as it does from a production
sibling. That answer is not recomputed here - `install_path()` derives it from the one
recursive `.py` walk `_loader.script_index()` also reads, and a second walk in this file
would be a second answer to "what is in the tree". Found by the first real move: four
suites went red with `ModuleNotFoundError` while two stayed green purely because they
happened to `import _ui_theme` (whose own preamble bootstraps the path) BEFORE the module
under test - green by import order, which is not green.

THE VOCABULARY THIS UNIFIES, AND WHY THIS SHAPE WON. Measured across the 48 files, not
guessed:

  * `check` arity - 18 files take `(label, cond)`, 18 take `(label, cond, detail="")`, and
    12 wrap it in something domain-specific (`check(name, expected, payload)`). KEPT: the
    3-arg form, because it is the superset and a 2-arg call is a 3-arg call with an empty
    detail. The 12 domain wrappers stay in their own test files - a wrapper that calls
    `decide()` for you belongs beside the cases that need it, not in a shared runner.
  * the parameter's name - 22 files say `label`, 20 say `name`. KEPT: `label`, by count.
  * detail rendering - most detail-carrying files print `" (%s)"` on FAILURE only;
    a few print `" :: %s"`. KEPT: `" (%s)"` on failure only. A detail printed on a passing case
    is noise the reader has to skip 3,451 times to find the one that matters, and one of
    the migrated suites proves it: `remind-tdd` printed `(expected record, got record)` on
    every green line.
  * the success tally - 39 files print `ALL PASS: N/M cases passed`; 9 print
    `<modulename>: N/M cases passed`. KEPT: `ALL PASS`. The 9 self-naming ones are not a
    style variant, they are a DEFECT: they print the same last line whether the suite
    passed or failed, so the sentinel that tells the two apart is the numbers being equal.
    Their module name is dropped rather than merged in because CI already echoes the
    filename before running it and every label carries its own suite prefix (`cf1`, `a1`).
  * the failure tally - 25 files say `SELFTEST FAILED`, 14 say `FAILURES`, 9 say nothing.
    KEPT: `SELFTEST FAILED`, by count.

`N/M cases passed` itself is not a choice: CI greps the output for it, and a file that does
not print it fails by name.

WHY `run(body)` AND NOT A BARE `check`. Nothing is printed until every case has run - that
is this repo's shape, and it is what makes the output a report rather than a stream. The
cost is that an exception raised while COMPUTING a case argument escapes before `check()` is
ever entered, and takes the whole suite's unprinted output with it: a traceback, and no idea
which of 90 cases were already green. `run()` puts the body inside a try, so an escape
becomes one more failing case, the cases already recorded still print, and the traceback
still names the line. `attempt()` is the finer-grained half, for a case that must not abort
the rest of the suite - `remind-tdd`'s selftest already hand-rolled exactly that guard
(`except Exception as exc: verdict = "EXC:%s" % exc`) and now borrows it. `stage()` sits
between the two, for a BLOCK of cases whose fixture may raise before any of them is
reached; `skip()` is the other way a case can fail to run, and the one that has to say so
out loud - see each for why.

A SUITE RUNS ON MORE THAN ONE PLATFORM, WHICH IS WHERE BOTH OF THOSE COME FROM. CI runs
these files on every OS named in .github/workflows/ci.yml's selftest matrix, plus whatever
a maintainer's own machine covers locally, and a mechanism a case needs may exist on some
of them and not others. `skip()` is how a case says which, and it is graded on evidence
read the way the product reads it rather than on the platform's name.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import atexit
import builtins
import contextlib
import errno
import io
import json
import locale
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
# The suites sit at the repository root, beside the plugin and not inside it, so
# the plugin is one level down from here. This is the one place a suite derives the
# plugin's location from its own file: `_output` cannot be asked yet, because
# finding it is what this block is for.
_REPO_DIR = os.path.dirname(_HERE)
_PLUGIN_DIR = os.path.join(_REPO_DIR, "plugins", "audit")

TESTS_DIR = _HERE
SCRIPTS_DIR = os.path.join(_PLUGIN_DIR, "scripts")
HOOKS_DIR = os.path.join(_PLUGIN_DIR, "hooks")
# `_deps` and `_refs` live outside the plugin and `install_path()` never adds this
# directory, so a suite that imports either gets it from here.
LINTS_DIR = os.path.join(_REPO_DIR, "tools", "lints")
# The demo generators and the tools `_output_lints.DEV_FILES` names live under
# `tools/`, not in the plugin.
# They are on the path for the same reason `LINTS_DIR` is: nothing else adds them.
TOOLS_DIR = os.path.join(_REPO_DIR, "tools")
DEMO_DIR = os.path.join(TOOLS_DIR, "demo")


# --- path setup ---------------------------------------------------------------
def _install_paths(dirs):
    """Put each of `dirs` on `sys.path`, front-most, skipping ones already there.

    Returns the list actually inserted, so the selftest can assert this ran rather
    than assert that an import happened to work - an import can succeed for reasons
    that have nothing to do with this function.
    """
    added = []
    for d in dirs:
        if d not in sys.path:
            sys.path.insert(0, d)
            added.append(d)
    return added


_install_paths((DEMO_DIR, TOOLS_DIR, LINTS_DIR, HOOKS_DIR, SCRIPTS_DIR))

import _output  # noqa: E402  (the anchor: reachable now that SCRIPTS_DIR is on the path)

# The subdirectories of `scripts/`, from the anchor rather than from a second walk here.
# Returns the list it installed, which is why the cases can assert this ran instead of
# asserting that some import happened to work.
SCRIPT_DIRS = _output.install_path()


# --- fixture roots that do not outlive the suite ------------------------------
# `remove_tree`: `shutil.rmtree` that also works on a fixture containing a git
# repository, whose loose objects git writes read-only. BOUND, NOT COPIED: the
# fact has its home in the anchor, `_output.remove_tree`, whose docstring carries
# the measurement, and `fr3`/`fr4` below still prove both of its directions
# through this name. A body here would be one more copy for the drift checks to
# miss.
remove_tree = _output.remove_tree


def fixture_root(prefix):
    """A temp directory for a suite's fixture, removed before the process exits.

    WHY THIS EXISTS. A set of suites allocated their top-level fixture with
    a bare `tempfile.mkdtemp()` and never removed it - the NESTED fixtures each had
    a `finally`, the one holding the git repositories had none. Nobody noticed
    because `mkdtemp` answers to `TMPDIR`, and on a developer's machine that is the
    system temp, where a leaked `.git/` and `docs/` tree is invisible. Point
    `TMPDIR` at the directory you are working in - which an agent sandbox, a CI
    runner and now `tools/sweep-selftests.py` all do - and the same suites deposit
    a git repository next to your files and leave it there.

    ATEXIT RATHER THAN A `finally`, and that is the whole design decision. These
    roots are allocated in the opening lines of a `_cases()` body that then runs to
    the end of the file; wrapping one in a `try` re-indents the entire body,
    which is a diff nobody can review and a merge conflict for every suite. The
    obligation this removes is also the one most easily forgotten, so it should not
    be an obligation: ask for a root and the removal is already arranged. `atexit`
    covers the paths a trailing `shutil.rmtree` misses anyway - a case that raises,
    a `SystemExit`, `run()` recording an escape and returning normally.

    IT IS NOT A GUARANTEE, AND THE GUARD IS NOT THIS FUNCTION. `atexit` does not
    run for a `SIGKILL`, and a suite is free to go on calling `mkdtemp` directly.
    What proves the tree clean is `sweep-selftests.py`, and BOTH WATCHED halves of
    what it does are load-bearing here. It runs every suite from a scratch directory
    with `TMPDIR` pinned there AND with the suite's HOME pinned to a second
    directory - under every name a home lookup reads, since this product's own state
    (a config tree, a usage ledger, a panel pidfile) lives exactly there and an
    absolute path under `$HOME` is invisible to a `TMPDIR` pin. Both watched
    directories are planted with a file first, so the runner refuses the suite not
    only when something is left behind but when that planted file is DELETED or
    REWRITTEN - the destructive half, which a strays-only check reports as spotless.

    THE CHECKOUT'S OWN `.claude/` IS A THIRD WATCHED DIRECTORY, watched by looking:
    a suite that finds its project by its own location touches neither directory
    above, so the runner reads that `.claude/` before the pool starts and after it
    drains and names what changed (a write is pinned on a suite only when exactly
    one suite's run holds its moment; a removal carries no time and is reported
    unattributed). The live session's own slots in `state/` are left out by name
    and nothing else in it is. And the sweep refuses to start when its temp
    directory has a `.git` above it, since every directory a suite is handed is
    made there.

    THE BYTECODE CACHE'S DIRECTORY IS PINNED AND DELIBERATELY NOT WATCHED:
    `PYTHONPYCACHEPREFIX`
    sends the interpreter's bytecode cache out of both watched trees. An interpreter
    writes that cache where its own configuration says, and macOS's system python
    says "under the HOME I was given" - so without it a suite that merely started a
    grandchild would be convicted of a leak the interpreter committed. Pinning it
    rather than exempting one platform's spelling of a cache directory is what keeps
    the two watched channels free of a premise nobody re-checks.

    AND THE REST OF THE ENVIRONMENT IS FILTERED. The runner drops the Claude
    session's variables - every `CLAUDE_` name, plus `CLAUDECODE`,
    `AUDIT_LOCK_TOKENS`, the writer-session marker
    (`_config.WRITER_SESSION_ENV`), the session subject `AUDIT_SESSION_SUBJECT`
    and the drive's origin mark `AUDIT_DRIVE_ORIGIN` - and any identity the caller exports (`GIT_AUTHOR_*`,
    `GIT_COMMITTER_*`, `EMAIL`), and runs git with `GIT_CONFIG_NOSYSTEM` set and
    `user.useConfigOnly` refusing a guessed identity, supplying no branch and no
    identity instead. So a fixture here that commits must configure its own
    identity, and one that names a branch must create it, exactly as on a bare CI
    runner. The same `GIT_CONFIG_COUNT` set turns `maintenance.auto` and
    `gc.auto` off for every git a suite starts, through a fixture prefix or bare,
    but one: git's local transport drops that protocol (and any `-c`) before it
    starts receive-pack, the receiving side of a push to a local path. So
    `GIT_CONFIG_GLOBAL` names a runner-owned file, outside both watched
    directories and checked back like their planted files, carrying
    `receive.autogc` off and nothing else - and no detached housekeeping run is left
    working in a fixture the suite is about to read or delete, unless the suite
    points `GIT_CONFIG_GLOBAL` elsewhere for its own git. The caller's own pairs
    in that protocol are dropped first, so the runner's set is the whole of it.

    AND PATH OPENS WITH THE RUNNER'S SHADOW DIRECTORY: a refusing `claude`, `gh`
    and `az` (a sh script, or a `.cmd` on windows), each recording the call beside
    itself, so a suite that runs one with no stub of its own is named red even when
    it swallowed the refusal. A fixture here that needs one of them puts a stub of
    its own on a directory ahead of the shadow on PATH, as the session suites do.

    This function is only the easy way to be clean.
    """
    root = tempfile.mkdtemp(prefix=prefix)
    atexit.register(remove_tree, root)
    return root


def python3_shim(parent):
    """`parent/shim-python3`: a directory holding one executable `python3` that
    runs `sys.executable`, returned as a PATH entry.

    The interpreter running a suite is not always reachable as `python3`: it may
    sit under a directory holding no `python3` (a versioned name, a virtualenv
    `bin`), and its absolute path is not a safe thing to hand a command a plan
    records, because a path under the home directory is redacted to a token
    there. A PATH that must resolve an interpreter puts this directory on it
    instead. The single quotes keep a backslash in a windows path from being
    read as an escape by the shell.
    """
    shim = os.path.join(parent, "shim-python3")
    os.makedirs(shim)
    exe = os.path.join(shim, "python3")
    with open(exe, "w", newline="\n") as fh:
        fh.write("#!/bin/sh\nexec '%s' \"$@\"\n"
                 % (sys.executable.replace("'", "'\\''"),))
    os.chmod(exe, 0o755)
    return shim


@contextlib.contextmanager
def python3_on_path():
    """Yield a `python3_shim` directory that is also first on this process's
    PATH, so a gate step spelled `python3 ...` and every child that inherits the
    environment find the running interpreter. The PATH and the directory are put
    back in `finally`."""
    parent = tempfile.mkdtemp(prefix="py3-shim-")
    held = os.environ.get("PATH")
    shim = python3_shim(parent)
    os.environ["PATH"] = shim + os.pathsep + held if held else shim
    try:
        yield shim
    finally:
        if held is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = held
        remove_tree(parent)


def running_plan(running, files, other):
    """A manifest running phase `running` (its one task declares `files`), with
    phase `other` pending beside it - so the two trees of `worktree_pair` hold
    the SAME phase ids with opposite statuses, and a verdict that names the
    wrong tree's phase is visible in its text."""
    return {"meta": {"version": 3, "developmentBranch": "main"},
            "phases": [{"id": other, "title": "o", "status": "pending",
                        "tasks": [{"id": other + ".1", "title": "o",
                                   "status": "pending", "files": []}]},
                       {"id": running, "title": "r", "status": "in_progress",
                        "tasks": [{"id": running + ".1", "title": "r",
                                   "status": "in_progress", "files": files}]}]}


def worktree_pair(prefix):
    """A git repository and a REAL linked worktree of it beside it, each running
    a different phase of one plan - the fixture every hook's "which tree's plan
    governs this" case needs.

    -> {"root", "main", "wt", "manifest_rel", "sources"}
       main   runs P41, whose task declares `src/other.ts`
       wt     runs P48, whose task declares `src/app.ts`; its manifest is an
              UNCOMMITTED edit, which is the ordinary state of a phase worktree
              and the reason the main tree's copy cannot stand in for it
       both carry `src/app.ts`, `src/other.ts` and `src/undeclared.ts`

    The worktree is a SIBLING of the main checkout, where `git worktree add`
    puts one by default, so no path-containment test can call them one tree.
    Paths are realpath'd: git answers `--show-toplevel` resolved, and a fixture
    under a symlinked temp root would otherwise compare two spellings of one
    directory. Removed at exit through `fixture_root`. Raises when git cannot
    build it - a caller that cannot run without git says so through `skip`.
    """
    root = os.path.realpath(fixture_root(prefix))
    main = os.path.join(root, "main")
    wt = os.path.join(root, "main-P48")
    rel = os.path.join("docs", "audit", "audit-plan.json")
    sources = ("app.ts", "other.ts", "undeclared.ts")
    os.makedirs(os.path.join(main, "src"))
    os.makedirs(os.path.join(main, "docs", "audit"))
    for name in sources:
        with open(os.path.join(main, "src", name), "w", encoding="utf-8") as fh:
            fh.write("export const a = 1;\n")
    with open(os.path.join(main, ".gitignore"), "w", encoding="utf-8") as fh:
        fh.write(".claude/\n")
    with open(os.path.join(main, rel), "w", encoding="utf-8") as fh:
        json.dump(running_plan("P41", ["src/other.ts"], "P48"), fh, indent=2)
    flags = WORKTREE_PAIR_GIT
    for argv in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "init"],
                 ["worktree", "add", "-q", wt, "-b", "chore/p48"]):
        git(main, *argv, prefix=flags, timeout=30)
    with open(os.path.join(wt, rel), "w", encoding="utf-8") as fh:
        json.dump(running_plan("P48", ["src/app.ts"], "P41"), fh, indent=2)
    return {"root": root, "main": main, "wt": wt,
            "manifest_rel": rel.replace(os.sep, "/"),
            "sources": ["src/" + n for n in sources]}


# --- fixture git and child reports --------------------------------------------
# A fixture's git: an identity and a signing switch of its own, because a sweep
# pins HOME and refuses a guessed identity, and a branch name that does not
# depend on the host's git version.
#
# NO BACKGROUND HOUSEKEEPING. A commit, merge or fetch ends by spawning a
# DETACHED `git maintenance run --auto`, which outlives the command that
# started it - so it can still be running in a fixture repository while the
# suite goes on reading that repository, and while the suite deletes it.
# Traced over one ordinary fixture it was spawned after most commits and never
# found work to do, so this removes an uncontrolled process; it is not a
# proven cure for any failure. Both keys, because `maintenance.auto` stops the
# spawn and `gc.auto` stops the direct `gc --auto` an older git runs instead.
# Every suite-local fixture prefix carries `NO_AUTO_MAINTENANCE` too.
#
# THE SWEEP SETS BOTH KEYS ITSELF, for every git any suite starts, so inside it
# this prefix is a second copy. It stays for a suite run OUTSIDE the sweep - by
# hand, `--selftest` on one file - which inherits no runner environment, and
# the sweep's own selftest holds the two copies to the same keys.
#
# THE PREFIX DOES NOT REACH A LOCAL PUSH'S RECEIVING SIDE: git's local transport
# drops `-c` switches before it starts receive-pack. Inside the sweep the
# runner's global config file covers it; run by hand, such a push still ends in
# one detached run in the receiving repository.
NO_AUTO_MAINTENANCE = ("-c", "maintenance.auto=false", "-c", "gc.auto=0")
GIT = ("git",) + NO_AUTO_MAINTENANCE + (
    "-c", "user.email=fixture@example.com", "-c", "user.name=Fixture",
    "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main")
WORKTREE_PAIR_GIT = ("git",) + NO_AUTO_MAINTENANCE + (
    "-c", "user.email=t@t.t", "-c", "user.name=t",
    "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main")
GIT_TIMEOUT = 60


def _decoded(raw):
    """Bytes git wrote, as text whatever the locale: git writes UTF-8, and a
    byte the codec cannot read is replaced rather than raised over."""
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    return raw.decode("utf-8", "replace")


TRACE_TAIL_BYTES = 2000


def _trace_tail(path):
    """The last `TRACE_TAIL_BYTES` of a trace2 file, or a sentence saying why
    there is none - a hang report that silently omitted its trace would read
    the same as one git never traced."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        return "(trace unreadable: %s)" % (exc,)
    if not raw:
        return "(trace empty: git wrote no region before it was stopped)"
    return _decoded(raw[-TRACE_TAIL_BYTES:]).strip()


def git(cwd, *argv, prefix=GIT, timeout=GIT_TIMEOUT):
    """git's stdout, decoded, for one call a fixture needs to succeed - raising
    `RuntimeError` naming the argv and carrying git's own message when it does
    not, and naming the timeout when it hangs.

    `subprocess.run(..., check=True)` is not that: its `CalledProcessError`
    names the command and the exit code and keeps stderr in an attribute its
    message never prints, so a fixture failing on a CI runner reported that
    git exited and nothing about why. `cwd` None runs where the caller stands,
    for an `init` that names its own directory. A caller that reads a non-zero
    exit as an answer keeps its own `subprocess.run`."""
    import subprocess
    import tempfile
    words = [str(a) for a in argv]
    fd, trace = tempfile.mkstemp(prefix="git-trace2-")
    os.close(fd)
    env = dict(os.environ)
    env["GIT_TRACE2_PERF"] = trace
    try:
        done = subprocess.run(list(prefix) + words, cwd=cwd, capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("git %s did not finish within %ss; stderr so far: %s;"
                           " trace2 tail: %s"
                           % (" ".join(words), timeout,
                              _decoded(exc.stderr).strip(),
                              _trace_tail(trace)))
    finally:
        with contextlib.suppress(OSError):
            os.remove(trace)
    if done.returncode != 0:
        raise RuntimeError("git %s failed: %s (exit %d)" % (
            " ".join(words), _decoded(done.stderr).strip(), done.returncode))
    return _decoded(done.stdout)


def tail_bytes(text, limit):
    """The END of `text`, at most `limit` bytes of UTF-8, never inside a
    character - how a failing child's stderr is reported. A child prints the
    exception that stopped it last, so the head `_output.clip_bytes` keeps is
    the half without the answer."""
    raw = text.encode("utf-8")
    if len(raw) <= limit:
        return text
    return raw[len(raw) - max(limit, 0):].decode("utf-8", "ignore")


# --- the shared runner --------------------------------------------------------
def attempt(fn, *args, **kwargs):
    """`(True, value)` from `fn(*args, **kwargs)`, or `(False, "TypeError: boom")`.

    For the case that must report its own exception and let the rest of the suite
    continue. `run()` covers the whole body; this covers one case, and the two are
    not the same choice: an escape from a fixture builder should stop the suite,
    while an escape from the eleventh of twenty independent probes should be the
    eleventh result.

    The message carries the exception's TYPE as well as its text, because a bare
    `str(exc)` on a KeyError is a quoted key with no clue what raised it.
    """
    try:
        return True, fn(*args, **kwargs)
    except Exception as exc:                                   # noqa: BLE001
        return False, "%s: %s" % (type(exc).__name__, exc)


def stage(check, label, fn):
    """Run `fn(check)` so an escape becomes ONE NAMED failing case and the rest of
    the body still runs. True when `fn` returned normally.

    THE THIRD GRANULARITY, AND THE HOLE THE OTHER TWO LEAVE BETWEEN THEM. `run()`
    guards the WHOLE body: the escape is recorded, but every case after it is lost
    and the report cannot say which block was at fault. `attempt()` guards ONE
    CALL, which only helps a case whose author already knew that call could raise.
    Neither covers the failure this exists for - a block of cases whose FIXTURE
    raised while it was being BUILT, before any of its `check()` calls were
    reached. That is what happened on the windows leg: a directory the fixture
    expected was never created, `os.listdir` raised, and the escape took every
    case after it out of the run while naming none of them.

    The label is the BLOCK's rather than a case's, and it leads with an identifier
    for the same reason every case label does: `tools/prove-gates.py` credits a
    mutation to that token, so a block that raises has to be nameable too.

    The traceback still goes to stderr, exactly as `run()` prints one, because the
    line that raised is the whole diagnosis and a message alone cannot carry it.
    """
    try:
        fn(check)
        return True
    except Exception as exc:                                   # noqa: BLE001
        traceback.print_exc()
        check("%s RAISED WHILE ITS CASES WERE BEING BUILT - the cases in THIS "
              "block did not run; every later block did" % (label,), False,
              "%s: %s" % (type(exc).__name__, exc))
        return False


# The words `skip()` puts between a case's id and its mechanism. `_render` reads a
# skip back off the label by them, so the writer and the counter share one spelling.
SKIP_MARK = " SKIPPED HERE - "


def skip(check, label, mechanism, absent):
    """Record `label` as a case that did NOT run here, and say why - as a case.

    A SKIP IS A CLAIM ABOUT THE PLATFORM, so it is graded like one. `absent` is the
    evidence that the mechanism this case needs is missing, and it is read the way
    the PRODUCT reads it - `hasattr(os, "killpg")` and its neighbours - never off
    `sys.platform`, because the product does not branch on `sys.platform` either.
    A test that guessed the platform by name could be right about the name and
    wrong about the mechanism, and the mechanism is what the case needed.

    WHEN `absent` IS FALSE THIS IS A FAILURE, and that direction is the entire
    reason the helper exists rather than an `if` around the cases. Something was
    skipped on a machine that could have run it: the case asserted nothing, and
    the sentence explaining why it was allowed to assert nothing is untrue. An
    `if` would have printed no line at all, and a suite that quietly stops
    asserting on one platform is the silent pass this repository is arranged
    against.

    The identifier stays at the FRONT of the label so the case keeps its name
    across platforms - `prove-gates.py` attributes by that token, and a skipped
    `lc10` that renamed itself would be a different case to every reader and every
    tool that reads the report.
    """
    check("%s%s%s" % (label, SKIP_MARK, mechanism), bool(absent),
          "skipped on a platform that HAS this mechanism, so the case asserted "
          "nothing and the reason printed for skipping it is false")


def could_not_run(check, label, reason):
    """Record `label` as a case that could NOT BE RUN here, and why.

    The case's own assertion was never reached - a child it needed never
    started, a resource it waits for never came - so reporting it as that
    assertion failing would name a defect nobody saw. It is still a FAILING
    case: a case that ran nothing has proved nothing, and a pass would be the
    silent kind. The identifier stays at the front, as `skip()` keeps it, so
    the case keeps its name in every report.
    """
    check("%s COULD NOT RUN HERE - %s" % (label, reason), False, reason)


# What a suite run with `--stage LABEL` prints when it holds no such block. The
# red-first helper reads this case back: a label that is new in the task's own
# test files makes HEAD's run fail on this check alone, and that is the stage
# being new, not HEAD being red.
UNKNOWN_STAGE = "--stage names a block of this suite"


def unknown_stage_label(unknown):
    """The failing case's label for the `--stage` labels `unknown` names."""
    return "%s: %r" % (UNKNOWN_STAGE, list(unknown))


def module_source(mod):
    """The SOURCE TEXT of `mod`, read off `mod.__file__`.

    THE ONE THING A SOURCE-READING CASE CANNOT SPELL FROM HERE. Three files -
    `panel-server.py`, `_panel_state.py` and `_panel_write.py` - each carried an
    identical `_src_of_this_file()` reading `open(__file__)`, and each one's ONLY
    caller was its own `--selftest` (six call sites, all inside the three suites;
    nothing in the product ever asked). Moved literally they would each read the
    TEST file: every "this route is only a GET", "these aliases exist", "this
    command passes --name-only" case would then be asking about a file that
    contains none of those things, and the `... not in ...` halves would pass by
    describing an empty room. Naming the module is the whole fix, and one helper
    is why three copies did not become three more.

    `mod` is a module OBJECT, so this works for a `_loader.load_script()` return
    (a hyphenated entry point has no importable name) exactly as it does for an
    `import x as M`.
    """
    with open(mod.__file__, encoding="utf-8") as fh:
        return fh.read()


def _module_body_offset(text):
    """Where the CODE starts, for text that is a Python module with a docstring.

    A marker quoted in a module's own docstring is prose ABOUT the code, so a
    slice that starts there is a check about the wrong region - this was found
    twice in one day. Both firings were loud, and the polarity that is not
    happened to be absent rather than impossible: with the two markers named
    either side of the flag in one plausible sentence, the `--name-only`
    security case in `test__panel_viewer.py` passes on the docstring's prose
    while guarding nothing - measured by injecting such a sentence into that
    module's docstring and taking the slice, not argued from the shape.
    Rewording the docstring - the repair that closed the gap - leaves that one edit
    away, for every marker in every suite. Starting below the docstring does
    not.

    Text that is not a Python module keeps every byte: `ast.parse` refuses it
    and the offset is zero. Text that IS one and has no docstring keeps every
    byte too, because the first statement is then code the caller may point at.
    """
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return 0
    if not tree.body:
        return 0
    first = tree.body[0]
    if not isinstance(first, ast.Expr):
        return 0
    if not isinstance(first.value, ast.Constant):
        return 0
    if not isinstance(first.value.value, str):
        return 0
    end_line = getattr(first, "end_lineno", None)
    if end_line is None:
        return 0
    return len("".join(text.splitlines(True)[:end_line]))


def _only_in_docstring(text, offset, marker):
    """The half of a missing-marker message that says where the marker actually is.

    "You moved it" and "you are pointing at your own prose" are different
    diagnoses and the caller cannot tell them apart from the marker alone.
    """
    if offset and marker in text[:offset]:
        return (" below its module docstring - it appears only INSIDE that "
                "docstring, which is prose ABOUT the code and not the code")
    return ""


def between(text, start, end):
    """The slice of `text` after the first `start` and before the next `end`.

    RAISES on a marker that is not there, and that is the entire point. The
    hand-rolled form this replaces was `text.split(start)[1].split(end)[0]`, whose
    two halves fail in OPPOSITE ways: a missing `start` raises IndexError (loud),
    while a missing `end` quietly returns the whole remainder of the file. The
    slices that matter here are exactly the ones where the second half is the
    dangerous one - `_write_src` ran from `def do_PUT` to `def _free_port` and
    ended there only because `_free_port` happened to be the next top-level def,
    so moving that one function would have silently widened the slice to the rest
    of the file and turned four `"... not in _write_src"` cases vacuously true.

    An escape from here is not a crash: `run()` records it as a failing case with
    the traceback, so a marker that has moved is reported by name.

    THE SLICE STARTS BELOW A MODULE DOCSTRING, which is where every marker this
    is ever pointed at lives. `_module_body_offset` carries the reason and the
    measurement behind this.
    """
    offset = _module_body_offset(text)
    body = text[offset:]
    i = body.find(start)
    if i < 0:
        raise ValueError("between(): start marker %r is not in the text%s - the "
                         "slice cannot be taken, and a whole-text fallback would "
                         "be a check about the wrong region"
                         % (start, _only_in_docstring(text, offset, start)))
    j = body.find(end, i + len(start))
    if j < 0:
        raise ValueError("between(): end marker %r is not in the text after %r%s - "
                         "the slice would silently run to the end of the file and "
                         "every `not in` case over it would pass vacuously"
                         % (end, start, _only_in_docstring(text, offset, end)))
    return body[i + len(start):j]


# --- a relative path that does not raise across drives -------------------------
def rel_or_abs(path, start, pathmod=None):
    """`path` relative to `start` in `/` spelling, or `path` absolute when no
    relative spelling exists.

    WHY A SUITE MAY NOT CALL `os.path.relpath` BETWEEN A SCRATCH PATH AND THE
    CHECKOUT. On windows a path has a drive, and a relative path between two drives
    does not exist: `os.path.relpath` raises `ValueError` (`path is on mount 'D:',
    start on mount 'C:'`). The checkout and `tempfile`'s directory are on the same
    drive on a developer's machine and on different ones on the hosted runner, so
    the call is green everywhere a developer looks and takes the suite down on the
    one machine nobody does. It raised while a suite's cases were still being BUILT,
    so no case after it ran and the tally was the only thing that said so.

    THE ANSWER ACROSS DRIVES IS THE ABSOLUTE PATH, not an empty string, not `None`
    and not a `..` climb that names a different file: every caller here puts the
    result back into a command line or a path join, where the absolute spelling
    still names the file and the relative one is a convenience. A caller whose
    CASE is about the relative spelling checks `os.path.isabs()` on the answer and
    says so in its title, instead of reading a pass that never exercised it.

    `pathmod` is `os.path` unless a case names another: `ntpath` on posix raises
    for the same inputs the windows runner does, which is how the cross-drive branch
    is exercised on a machine that has only one drive.
    """
    mod = pathmod if pathmod is not None else os.path
    try:
        rel = mod.relpath(path, start)
    except ValueError:
        rel = mod.abspath(path)
    return rel.replace("\\", "/")


# --- a needle spelled the way the haystack spells it ---------------------------
def in_json(text):
    """`text` as a JSON string spells it - the needle for counting a path in JSON.

    Cases in more than one suite counted a temp-directory path in a feed file with
    `feed_text.count(str(tmpdir))`. On POSIX that is one string looked for in a
    copy of itself. On Windows `str(tmpdir)` is `C:\\Users\\RUNNER~1\\...`, the
    encoder doubles every separator on the way in, and the needle is nowhere in
    the haystack - so the `== 1` halves went red on the windows runner and the
    `== 0` halves went GREEN by describing an empty room. The vacuous half is the
    worse one: a check that cannot fail is not a check, and it had been on that
    runner for as long as the red one.

    `json.dumps(text)[1:-1]` is the encoder itself with its quotes taken off, so
    the needle is BY CONSTRUCTION what the writer put in the file rather than a
    second opinion about escaping. For text holding none of the characters JSON
    escapes - every POSIX path these suites build - it returns `text` unchanged,
    so an assertion it feeds is the assertion it always was.

    Only for haystacks that are JSON. A path quoted in PROSE - a hook's reason, a
    rendered report - is spelled natively there, and `str(path)` is already the
    right needle for it.
    """
    return json.dumps(text)[1:-1]


# --- two cases wearing one name -----------------------------------------------
# A leading token is an IDENTIFIER when it carries a digit: `pn10`, `sc9`, `h2b`,
# `bw1-a`. A leading `the`, `every` or `viewer:` is an English word or a group
# tag, and a suite spelled that way cannot be named from a `prove-gates.py` row
# at all - so it is not held to a convention it never adopted.
_CASE_ID = re.compile(r"^[A-Za-z][A-Za-z_-]*[0-9][A-Za-z0-9_-]*$")


def case_id(label):
    """The label's leading token when it is an identifier, else None.

    NOT A FORMATTING DETAIL. `tools/prove-gates.py` credits a mutation to the
    case that went red by taking exactly this token off a `FAIL <label>` line -
    it is the key the whole proof harness attributes by. Two cases claiming one
    key defeats that: the "RED, WRONG CASE" verdict that stops an
    unrelated breakage being called a proof is defeated for that key, silently,
    and a rule proven through the other case reads as proven.
    """
    head = label.split(None, 1)
    if not head or not _CASE_ID.match(head[0]):
        return None
    return head[0]


def label_faults(labels, sites):
    """Extra FAILING cases for two cases wearing one name; empty when clean.

    Two spellings of one defect, reported apart because they fail apart: an
    identifier claimed from more than one `check()` CALL SITE, and a whole label
    printed more than once.

    WHY THE CALL SITE AND NOT THE OCCURRENCE COUNT. A suite may legitimately
    print one identifier many times - `t3 0 is not a tier`, `t3 -3 is not a
    tier`, seven fixtures driven from one loop over one rule - and crediting a
    mutation to that family is exactly right, because the family IS one authored
    assertion. Measured over the tree rather than argued from the shape, and
    written in the past tense because the count is evidence for a decision and
    not a fact to keep true: 31 identifiers across 19 suites repeated that way
    the day this shipped, so a rule that counted occurrences would have called
    every one of them a duplicate and renumbered the family idiom wherever it
    appears. One call site is one authored assertion; two hand-written cases
    claiming `pn10` are two.

    `sites` maps an identifier to the set of `(filename, line)` call sites that
    produced it - see `_call_site()` for which frame that is and why a skip has
    none. `run()` collects it because a call site is the one thing a rendered
    report has already thrown away, and it is what turns "this id is ambiguous"
    into two places to go and look.
    """
    faults = []
    for cid in sorted(sites):
        places = sorted(sites[cid])
        if len(places) > 1:
            faults.append(
                ("DUPLICATE CASE ID `%s` - claimed by %d separate check() call "
                 "sites, at %s. prove-gates.py credits a mutation to the "
                 "case whose id went red, so an id naming two cases defeats that "
                 "verdict silently"
                 % (cid, len(places),
                    ", ".join("%s:%d" % (os.path.basename(f), n)
                              for f, n in places)),
                 False, ""))
    seen = {}
    for label in labels:
        seen[label] = seen.get(label, 0) + 1
    for label in sorted(seen):
        if seen[label] > 1:
            faults.append(
                ("DUPLICATE CASE LABEL printed %d times, so no reader and no "
                 "tool can tell the two apart: %r" % (seen[label], label),
                 False, ""))
    return faults


def _call_site(frame):
    """`(filename, line)` naming the authored assertion behind a `check()` call,
    or None when the call came through `skip()`.

    A SKIP IS NOT AN AUTHORED SITE. `skip()` calls `check()` from its own body, so
    a bare caller line put every skip in a suite at one harness line - and a case
    that runs on one platform and is skipped on another then read as two sites
    under one id, on exactly the platform that lacked the mechanism. The skip's
    docstring promises the case keeps its id across platforms; recording no site
    for it is what makes that true. The whole stack up to `run()` is searched for
    it, so a suite that hands `skip()` its own wrapper around `check()` is read
    the same way.

    THE SITE IS THE FIRST FRAME OUTSIDE THIS FILE, and it carries the filename, so
    a line in the harness can never collide with the same number in a suite.
    `stage()` reports its block's escape from here too, and is attributed to the
    suite line that staged the block. The walk ends at `run()` itself: every frame
    past it is whatever launched the suite, never an author. Reaching `run()`
    without leaving this file means the harness is running its own cases, and then
    the immediate caller is the site.
    """
    site = None
    first = frame
    while frame is not None and frame.f_code is not run.__code__:
        if frame.f_code is skip.__code__:
            return None
        if site is None and frame.f_code.co_filename != _HARNESS_SOURCE:
            site = (frame.f_code.co_filename, frame.f_lineno)
        frame = frame.f_back
    if site is None:
        site = (first.f_code.co_filename, first.f_lineno)
    return site


# What every frame of THIS module reports as its file - read off a code object
# rather than `__file__`, so it is the same string the walk compares against
# whether the module was imported or launched as a script.
_HARNESS_SOURCE = _call_site.__code__.co_filename


# The line `_render` prints when a suite skipped a case; `tools/sweep-selftests.py`
# reads it back with a pattern of its own, so a change of spelling is red there.
SKIPPED_LINE = "skipped: %d"


def skipped_count(cases):
    """How many of `cases` - `(label, ok, detail)` rows - are a passing `skip()`.

    A skip that FAILED (the mechanism was present) is a failure already and is
    not counted here: this is the number of cases that asserted nothing and were
    allowed to."""
    return sum(1 for label, ok, _detail in cases if ok and SKIP_MARK in label)


def _render(cases):
    """`(text, passed, total)` - the report, not printed yet.

    Split from `run()` so the selftest can read what would be printed without
    capturing a stream, and so the exit code and the text are computed from one
    list rather than from two walks that could disagree.

    AN EMPTY SUITE IS `SELFTEST FAILED`, not `ALL PASS: 0/0`. `passed == total` is
    true of nothing at all, and a body whose cases were skipped, filtered away or
    never reached would otherwise print the calmest line in the file. Found by the
    case that asserts it rather than reasoned about afterwards.
    """
    lines = []
    passed = 0
    for label, ok, detail in cases:
        if ok:
            passed += 1
        lines.append("%s %s%s" % ("PASS" if ok else "FAIL", label,
                                  (" (%s)" % detail) if detail and not ok else ""))
    lines.append("")
    # A skip is recorded as a passing case, so the N/M line below cannot tell a
    # suite that skipped half its cases from one that ran them. The count goes on
    # its own line ABOVE that line, which stays the last and keeps its spelling
    # for the sweep and the runner that parse it; a suite with no skip prints none.
    skipped = skipped_count(cases)
    if skipped:
        lines.append(SKIPPED_LINE % (skipped,))
    lines.append("%s: %d/%d cases passed"
                 % ("ALL PASS" if cases and passed == len(cases) else "SELFTEST FAILED",
                    passed, len(cases)))
    return "\n".join(lines), passed, len(cases)


def run(body):
    """Run `body(check)`, print every case and the tally, return an exit code.

    `body` is called with one argument, `check(label, cond, detail="")`, and is
    expected to call it once per case. `cond` is coerced with `bool()` so a case
    can assert on a list or a count without spelling the comparison twice.

    An exception escaping `body` is recorded as a final failing case and the
    traceback is written to stderr - see the module docstring for why that is the
    whole reason this wrapper exists. It is a FAILING case rather than a silent
    truncation, so a suite that dies half way cannot exit 0 with a plausible-looking
    `ALL PASS` over the cases that did run.

    EVERY SUITE ALSO GETS THE UNIQUENESS CHECK FOR FREE, because this is the one
    place that has already seen every label the suite produced - `label_faults()`
    carries what it rules and why. The caller's line number comes from
    `sys._getframe`, not from `inspect` or `traceback`: both of those read the
    source file to build a frame record, and this runs once per case across
    thousands of cases in one sweep.
    """
    cases = []
    sites = {}

    def check(label, cond, detail=""):
        cases.append((label, bool(cond), str(detail)))
        cid = case_id("%s" % (label,))
        site = _call_site(sys._getframe(1)) if cid is not None else None
        if site is not None:
            sites.setdefault(cid, set()).add(site)

    try:
        body(check)
    except Exception as exc:                                   # noqa: BLE001
        traceback.print_exc()
        cases.append(("selftest body raised before reaching the end - "
                      "every case after this point did NOT run", False,
                      "%s: %s" % (type(exc).__name__, exc)))

    cases.extend(label_faults([c[0] for c in cases], sites))
    text, passed, total = _render(cases)
    # A FAIL line carries its case's detail, and a replayed detail is text
    # another process wrote: printed strictly to a cp1252 stdout, one character
    # that codec cannot spell raised here and the tally never printed.
    print(encodable(text, sys.stdout))
    return 0 if passed == total and total else 1


# --- blocks run side by side, each in a process of its own --------------------
# A suite whose time goes to process starts - a verb run as a fresh interpreter,
# a fixture built out of `git` calls - lasts as long as the sum of its blocks
# when it runs them in one process, and the windows leg starts a process far
# slower than the others. So such a suite names its blocks in a `STAGES` table
# of `(label, function name)` rows and hands its `__main__` to `staged_main()`:
# a full run starts one child per block, a few at a time, and replays every case
# they report in `STAGES` order through one `run()`, so the case ids, their
# order and their verdicts are those of a run in one process. `--stage LABEL`
# still runs the named blocks in this process, for a red-first proof in a
# throwaway tree.
#
# How many blocks run at once, at most: past this a suite's blocks contend with
# each other for the same process starts rather than finishing sooner.
STAGE_WORKERS = 6
# THE SWEEP'S GRANT. `tools/sweep-selftests.py` runs files side by side out of
# one budget of slots. A staged suite whose `STAGES` it reads has its blocks run
# as the sweep's own jobs and replayed here (`replay_selftest`); one whose table
# it cannot read is run whole and holds several slots at once, and the sweep
# names how many in this variable, and the file timeout it applies in the next,
# in the environment of the child it starts. Both names are the sweep's too,
# and its own cases fail when the two copies part.
STAGE_GRANT_VAR = "SWEEP_STAGE_GRANT"
FILE_TIMEOUT_VAR = "SWEEP_FILE_TIMEOUT"
# A block's timeout with no file timeout handed down: under the sweep's default
# per-file cap, so a block that hangs is reported by its own label rather than
# as the whole file timing out.
STAGE_TIMEOUT = 280
# How far under a handed-down file timeout a block's own timeout sits.
STAGE_TIMEOUT_MARGIN = 20


def _positive_int(text):
    """`text` as a count of at least one, or None when it is not one."""
    try:
        value = int(text)
    except (TypeError, ValueError):
        return None
    return value if value >= 1 else None


def stage_grant(environ=None):
    """The slots a sweep granted this suite (`STAGE_GRANT_VAR`), or None when no
    sweep ran it or the grant is not a positive count."""
    environ = os.environ if environ is None else environ
    return _positive_int(environ.get(STAGE_GRANT_VAR))


def stage_workers(cpus=None, environ=None):
    """Blocks to run at once: the slots the sweep granted, capped at
    `STAGE_WORKERS`; with no grant, the machine's cores (`cpus`, this machine's
    when omitted), at least two and at most `STAGE_WORKERS`.

    ONE BUDGET, OWNED BY THE SWEEP. A pool sized from the core count alone was
    sized for a machine with nothing else on it, while the sweep was running
    other suites on the same cores: on a four-core runner that is a share the
    two pools never agreed on, oversubscribed when both were busy and a heavy
    suite starved of cores its siblings had already freed when they were not.
    So the sweep holds a staged suite's slots out of its own count and passes
    the number down, and this reads it. Without a grant nothing else is running
    from the same budget, and the machine is the suite's. The floor of two is
    there because a block spends much of its time waiting on a child it
    started, so one core carries more than one of them."""
    grant = stage_grant(environ)
    if grant is not None:
        return min(STAGE_WORKERS, grant)
    if cpus is None:
        cpus = os.cpu_count() or 1
    return max(2, min(STAGE_WORKERS, cpus))


def stage_timeout(environ=None):
    """A block's timeout: `STAGE_TIMEOUT_MARGIN` under the file timeout the
    sweep handed down (`FILE_TIMEOUT_VAR`), else `STAGE_TIMEOUT`. A sweep that
    gives a heavy file longer than its default cap gives its blocks longer too,
    and each block still times out before the file does."""
    environ = os.environ if environ is None else environ
    handed = _positive_int(environ.get(FILE_TIMEOUT_VAR))
    if handed is None:
        return STAGE_TIMEOUT
    return max(1, handed - STAGE_TIMEOUT_MARGIN)


def stage_pool_line(workers, blocks, timeout, environ=None, cpus=None):
    """The line a full run prints before it starts its blocks: how many run at
    once, of how many, and what set that number - the grant, or the cores."""
    grant = stage_grant(environ)
    if grant is not None:
        basis = "the %d slots the sweep granted (capped at %d)" % (
            grant, STAGE_WORKERS)
    else:
        basis = "no sweep grant, so this machine's %d cores (2 to %d)" % (
            cpus or os.cpu_count() or 1, STAGE_WORKERS)
    return "stage pool: %d of %d blocks at once, %s; each block allowed %ds\n" % (
        workers, blocks, basis, timeout)


def flag_values(args, flag):
    """Every value given after `flag` in `args`, in order. A flag that ends the
    list carries no value, and is not read as one."""
    return [args[i + 1] for i, a in enumerate(args[:-1]) if a == flag]


def stream_text(stream):
    """A captured stream as text: a timeout hands it back as bytes even when
    the run asked for text, and as None when nothing was captured. Bytes are
    not translated by universal newlines, so a Windows child's `\\r\\n` is read
    as `\\n` here, the way a child that finished is."""
    if isinstance(stream, bytes):
        import _runner_output
        return _runner_output.plain_text(stream.decode("utf-8", "replace"))
    return stream or ""


def stage_reach(src, stages):
    """`{"orphans", "doubled"}` over the case functions `src` defines - every
    top-level `_..._cases` - read from `stages` down through the calls one case
    function makes to another. An orphan runs in no stage; a doubled one runs in
    two places, which is what a block lifted into a stage of its own while its
    old caller still calls it reads as.

    WHY THIS IS READ AND NOT TRUSTED. A long block is cut by lifting the call
    that ends it into a `STAGES` row of its own, so each cut is two edits in two
    places; leaving out the first runs the cases twice, leaving out the second
    runs them never, and a full run that is green in both shapes says nothing."""
    tree = ast.parse(src)
    defs = dict((node.name, node) for node in tree.body
                if isinstance(node, ast.FunctionDef)
                and node.name.startswith("_") and node.name.endswith("_cases"))

    def callees(name):
        return [node.func.id for node in ast.walk(defs[name])
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in defs and node.func.id != name]
    runs = dict((name, 0) for name in defs)
    todo = [fn for _label, fn in stages]
    while todo:
        name = todo.pop()
        if name not in runs:
            continue
        runs[name] += 1
        if runs[name] == 1:
            todo.extend(callees(name))
    return {"orphans": sorted(n for n, k in runs.items() if k == 0),
            "doubled": sorted(n for n, k in runs.items() if k > 1)}


def _written_id(node):
    """The case id a `check()` label spells in the source: the leading token
    of the string literal it starts with - a `%` format or a `+`
    concatenation reads its leftmost operand, a `.format()` call the literal
    it is called on - when that token is an identifier (`case_id`); None for
    a label built when the case runs (a loop variable, a name, any other
    call), which only a run reads."""
    while True:
        if isinstance(node, ast.BinOp):
            node = node.left
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == "format"):
            node = node.func.value
        else:
            break
    if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
        return None
    return case_id(node.value)


def _label_arg(call):
    """The label a `check()` call is handed: its first argument, or its
    `label=` keyword; None when it is given neither."""
    if call.args:
        return call.args[0]
    return next((kw.value for kw in call.keywords if kw.arg == "label"), None)


def block_written_ids(src, stages):
    """`{case id: {line: (top-level function, set of block labels)}}` - every
    `check()` call in `src` whose label spells its id in the source
    (`_written_id`, `_label_arg`), keyed by the line it is written on, with
    the top-level function holding that line and the labels of the `STAGES`
    rows that reach it: a row reaches its function and every top-level
    function a reached one calls or hands to a call, unless the name is one
    that function binds itself (`_staged_cases.handed_names`,
    `_staged_cases.bound_locally`, the reading `_staged_cases.stage_reach`
    takes too)."""
    import _staged_cases
    tree = ast.parse(src)
    defs = dict((node.name, node) for node in tree.body
                if isinstance(node, ast.FunctionDef))

    def named(name):
        return ((_staged_cases.handed_names(defs[name]) & set(defs))
                - _staged_cases.bound_locally(defs[name]))

    def written(name):
        return [(node.lineno, _written_id(_label_arg(node)))
                for node in ast.walk(defs[name])
                if isinstance(node, ast.Call) and _label_arg(node) is not None
                and isinstance(node.func, ast.Name) and node.func.id == "check"]
    found = {}
    for label, fn in stages:
        seen, todo = set(), [fn]
        while todo:
            name = todo.pop()
            if name in seen or name not in defs:
                continue
            seen.add(name)
            todo.extend(named(name))
        for name in seen:
            for line, cid in written(name):
                if cid is not None:
                    found.setdefault(cid, {}).setdefault(
                        line, (name, set()))[1].add(label)
    return found


def cross_block_ids(src, stages):
    """Extra FAILING cases for a case id written on two lines that two
    different blocks reach; empty when there is none.

    READ OFF THE SOURCE, NOT OFF A RUN. A sharded sweep deals one suite's
    blocks to several CI jobs, each replaying only the blocks it ran, so the
    call sites a replay collects (`replay_results`) never hold two blocks
    another part ran - and a check that read them would pass or fail by how
    the blocks happened to be dealt. The source is the same in every part, so
    every replay and every full run reads the same answer here.

    WHAT IT LEAVES TO THE RUN: two lines of ONE block, which every run of that
    block reads at its call sites; an id built when the case runs, which no
    reading of the source can spell; and two lines of ONE top-level function,
    which are one site here - the `if`/`else` that writes `k1 posix` on one
    line and `k1 win` on the next is one case on any machine, and the source
    cannot tell it from a branch that takes the other line in the other
    block. A part that runs both blocks reads those last two at its call
    sites; nothing reads them across parts."""
    faults = []
    for cid, lines in sorted(block_written_ids(src, stages).items()):
        sites = {}
        for _line, (owner, labs) in lines.items():
            sites.setdefault(owner, set()).update(labs)
        # Two sites are two blocks' unless one block, and only it, reaches both.
        apart = [(a, b) for a in sites for b in sites if a < b
                 and not (sites[a] == sites[b] and len(sites[a]) == 1)]
        if not apart:
            continue
        faults.append(
            ("DUPLICATE CASE ID `%s` ACROSS BLOCKS - written at %s, so a run "
             "of those blocks prints two cases under one id wherever each "
             "block runs; prove-gates.py credits a mutation to the case whose "
             "id went red, and an id naming two cases defeats that verdict"
             % (cid, ", ".join("line %d (%s)" % (line, ", ".join(sorted(labs)))
                               for line, (_o, labs) in sorted(lines.items()))),
             False, ""))
    return faults


def unplaced_cases(src, stages):
    """Extra FAILING cases, one per top-level function of `src` holding a
    `check(...)` call that no `STAGES` row reaches, and one for such calls at
    module level; empty when every case sits in a block.

    WHY A CASE OUTSIDE EVERY BLOCK IS A FAULT EVEN WHEN IT NEVER RUNS. A red-first
    proof runs only the blocks holding the cases it proves
    (`_suite_command.narrow_command`), placing each case by the same reading
    (`_staged_cases.stage_reach`); a case no block reaches cannot be placed,
    so the proof runs the whole suite - in a suite this size, past its deadline.
    And a function nothing reaches is cases a full run never runs while it
    still reads green."""
    import _staged_cases
    unplaced = _staged_cases.unplaced_check_calls(src, stages)
    if not unplaced:
        return []
    by_fn = {}
    for fn, literal in unplaced:
        by_fn.setdefault(fn, []).append(_staged_cases.case_id(literal))
    return [("CASES IN NO BLOCK - %s holds check(...) case(s) %s that no "
             "`STAGES` row reaches, so no block runs them and a red-first proof "
             "of one runs the whole suite; call it from a block, or give it a "
             "row" % ("the module's top level" if fn is None else fn,
                      ", ".join(sorted(set(ids)))), False, "")
            for fn, ids in sorted(by_fn.items(), key=lambda kv: kv[0] or "")]


def stage_faults(src, stages):
    """Extra FAILING cases for a `STAGES` table that does not run every block of
    `src` exactly once, for a case no block reaches (`unplaced_cases`), and for
    a case id two blocks write (`cross_block_ids`); empty when none - so a
    clean suite's case list is the one it had before it was staged."""
    got = stage_reach(src, stages)
    faults = []
    if got["orphans"]:
        faults.append(("STAGED BLOCKS NEVER RUN - no `STAGES` row reaches %r, so "
                       "its cases are missing from a full run that still reads "
                       "green" % (got["orphans"],), False, ""))
    if got["doubled"]:
        faults.append(("STAGED BLOCKS RUN TWICE - %r is both a `STAGES` row and "
                       "called by a block that is one" % (got["doubled"],),
                       False, ""))
    return faults + unplaced_cases(src, stages) + cross_block_ids(src, stages)


def collect_stages(stages, namespace, only, path):
    """Child side of a full run: run the blocks of `stages` named in `only`
    (every one when it is empty), looked up in the suite's `namespace`, and
    write every case, and the call sites each case id came from, to `path` as
    JSON. Printing nothing is the point - the parent prints the one report, so
    the tally and the duplicate-id check cover every block together."""
    cases, sites = [], {}

    def check(label, cond, detail=""):
        label = "%s" % (label,)
        cases.append([label, bool(cond), str(detail)])
        cid = case_id(label)
        site = _call_site(sys._getframe(1)) if cid is not None else None
        if site is not None and list(site) not in sites.setdefault(cid, []):
            sites[cid].append(list(site))
    for label, fn in stages:
        if not only or label in only:
            stage(check, label, namespace[fn])
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"cases": cases, "sites": sites}, fh)
    return 0


def run_stage(script, label, out_dir, timeout=STAGE_TIMEOUT):
    """`{label, report, out, err, why}` for one block of `script` run as a
    child; `report` is None when the child wrote no cases, and `why` then says
    what it did. The child's stdin is empty: blocks run side by side, and one
    that read the terminal would hang every other's report behind it.

    EACH CHILD GETS A TEMP DIRECTORY OF ITS OWN, under every name `tempfile`
    reads. Blocks that ran one after another in one process could compare the
    temp directory's listing before and after a call and call any new entry
    theirs; run side by side, a sibling block's scratch directory lands in the
    same listing mid-call and reads as a leak this block never made."""
    import subprocess
    path = os.path.join(out_dir, "%s.json" % (label,))
    own_tmp = os.path.join(out_dir, "%s.tmp" % (label,))
    os.makedirs(own_tmp)
    env = dict(os.environ, TMPDIR=own_tmp, TEMP=own_tmp, TMP=own_tmp)
    argv = [sys.executable, script, "--selftest", "--stage", label,
            "--cases-to", path]
    try:
        done = subprocess.run(argv, capture_output=True, text=True,
                              errors="replace", stdin=subprocess.DEVNULL,
                              env=env, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        return block_result(label, path, None, stream_text(exc.stdout),
                            stream_text(exc.stderr),
                            "did not finish within %ds" % (timeout,))
    return block_result(label, path, done.returncode, done.stdout, done.stderr)


def block_result(label, path, code, out, err="", why=""):
    """`{label, report, out, err, why}` for one block whose child has ended:
    `report` is the cases it wrote to `path`, or None with `why` saying what it
    did instead. A `why` given here - the child never finished, or never
    started - is kept, and the file is not read.

    ONE READING FOR BOTH RUNNERS of a block: this suite's own pool
    (`run_stage`), and the sweep, which runs a staged suite's blocks as jobs of
    its own and hands their outcomes to `replay_selftest`."""
    res = {"label": label, "report": None, "out": out or "", "err": err or "",
           "why": why}
    if why:
        return res
    try:
        with open(path, encoding="utf-8") as fh:
            report = json.load(fh)
    except (OSError, ValueError) as exc:
        res["why"] = "exit %s, no cases written (%s: %s); stderr ends: %s" % (
            code, type(exc).__name__, exc, res["err"][-2000:])
        return res
    if not isinstance(report, dict) or not report.get("cases"):
        # A block that ran no case is not a block that passed.
        res["why"] = "exit %s, the block reported no case at all" % (code,)
        return res
    res["report"] = report
    return res


def run_stages(check, script, labels, prefix, workers=None, timeout=None):
    """Run each of `labels` as a child of `script`, then replay what each
    reported in `labels` order. A block that wrote no cases is ONE NAMED failing
    case, the way `stage()` reports a block that raised; a case id claimed from
    two call sites in different blocks is still a duplicate, read off the sites
    the children recorded.

    The pool is `stage_workers()` and each block's timeout `stage_timeout()`
    unless a caller names them, and the line `stage_pool_line()` prints says
    which numbers ran and what set them."""
    from concurrent.futures import ThreadPoolExecutor
    out_dir = fixture_root(prefix)
    if workers is None:
        workers = stage_workers()
    if timeout is None:
        timeout = stage_timeout()
    width = max(1, min(workers, len(labels)))
    sys.stdout.write(stage_pool_line(width, len(labels), timeout))
    with ThreadPoolExecutor(max_workers=width) as pool:
        results = list(pool.map(
            lambda lab: run_stage(script, lab, out_dir, timeout), labels))
    replay_results(check, results)


def encodable(text, stream):
    """`text` as `stream` can write it: each character its encoding cannot
    spell becomes a backslash escape, and every other character is kept.

    A BLOCK'S OUTPUT IS TEXT ANOTHER PROCESS DECODED, and the stream it is
    replayed to is this process's, in this process's codec - strict cp1252 on a
    Windows pipe. The sweep reads a block's bytes as UTF-8, so a byte a legacy
    codec wrote arrives as U+FFFD, which cp1252 cannot spell; written strictly,
    one such character raised out of the replay and hid every case of the
    suite behind a `0/1` tally. A stream that names no encoding (a `StringIO`)
    is treated as UTF-8."""
    encoding = getattr(stream, "encoding", None) or "utf-8"
    return text.encode(encoding, "backslashreplace").decode(encoding)


def replay_results(check, results):
    """Replay what each block of `results` reported, in that order, through
    `check`; a block that wrote no cases is ONE NAMED failing case, and a case
    id claimed from call sites in two blocks is a duplicate. What each block
    printed is written through `encodable`, so it cannot fail on this
    process's codec."""
    sites = {}
    for res in results:
        sys.stdout.write(encodable(res["out"], sys.stdout))
        sys.stderr.write(encodable(res["err"], sys.stderr))
        if res["report"] is None:
            check("%s DID NOT REPORT - its process ended without writing its "
                  "cases, so the cases in THIS block did not run; every other "
                  "block did" % (res["label"],), False, res["why"])
            continue
        for label, ok, detail in res["report"]["cases"]:
            check(label, ok, detail)
        for cid, places in res["report"]["sites"].items():
            sites.setdefault(cid, set()).update(tuple(p) for p in places)
    for label, ok, detail in label_faults([], sites):
        check(label, ok, detail)


def staged_selftest(stages, namespace, prefix, only=()):
    """Every block of `stages`, each in a process of its own, or only the ones
    `only` names, run in this process - a narrowed run for one block, which a
    red-first proof in a throwaway tree can afford - plus, in that narrowed run
    too, the source's cross-block duplicate-id scan. The exit code `run()`
    gives."""
    script = os.path.abspath(namespace["__file__"])
    unknown = [o for o in only if o not in dict(stages)]

    def body(check):
        if unknown:
            check(unknown_stage_label(unknown), False)
        with open(script, "r", encoding="utf-8") as fh:
            src = fh.read()
        if not only:
            run_stages(check, script, [label for label, _fn in stages], prefix)
            for label, ok, detail in stage_faults(src, stages):
                check(label, ok, detail)
            return
        # Each block staged, so one that raises still lets the others run.
        for label, fn in stages:
            if label in only:
                stage(check, label, namespace[fn])
        # A NARROWED RUN STILL READS THE WHOLE SOURCE for a case id two blocks
        # write: the scan is static and runs no block, and a writer's own-suite
        # command runs only the blocks it touched - the one place a new id that
        # collides with another block's can be heard before the full gate.
        for label, ok, detail in cross_block_ids(src, stages):
            check(label, ok, detail)
    return run(body)


# --- blocks the sweep ran, replayed here ----------------------------------------
# THE SWEEP SCHEDULES BLOCKS, NOT SUITES. A suite running its own pool held a
# fixed share of the sweep's slots for as long as its longest block, while the
# other suites queued for the rest; so `tools/sweep-selftests.py` reads a staged
# suite's `STAGES` table, runs each block as a job of its own out of its one
# budget - `--stage LABEL --cases-to PATH`, each in its own watched scratch
# directory - and, once every block has ended, starts the suite once more with
# `--replay PATH`. That run is this: it reads what each block wrote and replays
# it in `STAGES` order through one `run()`, with the checks a full run makes -
# a block that wrote nothing, a duplicate id across blocks, a block no row
# reaches - so its case ids, their order, its tally and its exit code are a full
# run's. `PATH` holds a JSON list with one object per block the sweep ran:
# `label`, `cases` (the file the block wrote), `code` (its exit code, or None
# when it never finished), `out` (its output) and `why` (set when it never
# finished or never started). The sweep owns the writing, this the reading, and
# `block_result` is the one reading of a block for both runners.
#
# A SHARDED SWEEP DEALS ONE SUITE'S BLOCKS TO SEVERAL PARTS, each a CI job of its
# own, and each part replays the suite over the blocks it ran. The list then
# also names every block dealt to another part, as `{label, elsewhere}`; such a
# block is neither run nor missing here, and the replay says how many there
# were. A label listed both as run here and as run elsewhere is a block run
# twice. A case id claimed by blocks in two different parts is in no call site
# one part collects, so it is read off the source instead (`cross_block_ids`,
# in `stage_faults`), which every replay reads whichever blocks it was dealt;
# an id built when its case runs is in no source, and only a run holding both
# blocks - an unsharded one - reads that.
REPLAY_LINE = ("stage pool: %d blocks run by the sweep, each a job of its own, "
               "replayed here\n")
REPLAY_PART_LINE = ("stage pool: %d of the suite's %d blocks run by this part of "
                    "a sharded sweep, replayed here; the other %d ran in other "
                    "parts and are replayed there\n")
# ...and when every block left out was left out by the sweep's `--blocks`, the
# cut a task gate runs: those blocks ran nowhere, and the line says so. The
# words are the sweep's `NOT_CHOSEN`, held twice because the sweep runs this
# file and may not import it.
NOT_CHOSEN = "not chosen by this sweep's --blocks"
REPLAY_CHOSEN_LINE = ("stage pool: %d of the suite's %d blocks chosen by the "
                      "sweep's --blocks, replayed here; the other %d were not "
                      "chosen and did not run - the full run is the phase "
                      "gate's\n")


def replayed(stages, entries):
    """`(results, strays, twice)`: one `block_result` per row of `stages`, in
    its order, from the sweep's `entries`; the labels the sweep ran that no row
    names; and `{label: runs}` for every label the list carries more than once.
    A row the sweep ran no block for is a result whose `why` says so - a block
    missing from the replay fails by name, never reads as passed.

    A LABEL RUN TWICE IS NOT A BLOCK THAT RAN. Which of its runs stands for the
    block cannot be said - one may have passed and the other failed - so the
    caller fails it by name; the first run's result is still replayed, so its
    cases stay readable.

    AN ENTRY CARRYING `elsewhere` is a block another part of a sharded sweep
    ran: it yields no result here, and it counts as a run, so a block listed
    both ways is a block run twice."""
    by, runs, away = {}, {}, set()
    for entry in entries:
        label = entry.get("label")
        runs[label] = runs.get(label, 0) + 1
        if entry.get("elsewhere"):
            away.add(label)
            continue
        by.setdefault(label, entry)
    results = []
    for label, _fn in stages:
        entry = by.get(label)
        if entry is None and label in away:
            continue
        if entry is None:
            results.append(block_result(
                label, None, None, "", "", "the sweep ran no block by this "
                "label, so its cases never ran"))
            continue
        results.append(block_result(label, entry.get("cases"), entry.get("code"),
                                    entry.get("out"), "", entry.get("why") or ""))
    staged = set(label for label, _fn in stages)
    strays = sorted("%s" % (label,) for label in set(by) | away
                    if label not in staged)
    twice = dict(("%s" % (label,), n) for label, n in runs.items() if n > 1)
    return results, strays, twice


def replay_selftest(stages, namespace, path):
    """Child side of a sweep that ran this suite's blocks as its own jobs: the
    outcomes listed in `path` replayed in `STAGES` order, then the table's own
    faults. The exit code `run()` gives."""
    script = os.path.abspath(namespace["__file__"])

    def body(check):
        try:
            with open(path, encoding="utf-8") as fh:
                entries = json.load(fh)
        except (OSError, ValueError) as exc:
            check("REPLAY READ NOTHING - the list of blocks the sweep ran could "
                  "not be read, so no case of this suite is known", False,
                  "%s: %s" % (type(exc).__name__, exc))
            return
        if not isinstance(entries, list):
            check("REPLAY READ NOTHING - the list of blocks the sweep ran is "
                  "not a list", False, repr(entries)[:200])
            return
        results, strays, twice = replayed(stages, entries)
        away = len(stages) - len(results)
        chosen = away > 0 and all(
            e.get("elsewhere") == NOT_CHOSEN for e in entries
            if isinstance(e, dict) and e.get("elsewhere"))
        if away > 0:
            sys.stdout.write((REPLAY_CHOSEN_LINE if chosen else REPLAY_PART_LINE)
                             % (len(results), len(stages), away))
        else:
            sys.stdout.write(REPLAY_LINE % (len(results),))
        replay_results(check, results)
        for label in strays:
            check("%s RAN BUT IS NOT STAGED - the sweep ran a block this "
                  "suite's `STAGES` does not name" % (label,), False)
        for label in sorted(twice):
            check("%s RAN %d TIMES - the sweep ran more than one block by this "
                  "label, so which run's cases stand for it cannot be said; "
                  "the first run's are replayed above" % (label, twice[label]),
                  False)
        with open(script, "r", encoding="utf-8") as fh:
            src = fh.read()
        for label, ok, detail in stage_faults(src, stages):
            check(label, ok, detail)
    return run(body)


def staged_main(argv, stages, namespace, prefix):
    """A staged suite's whole command line: `--selftest`, narrowed by
    `--stage LABEL ...`; a child's `--cases-to PATH`; the sweep's
    `--replay PATH`; anything else a usage error. The exit code."""
    if "--selftest" not in argv:
        sys.stderr.write("usage: %s --selftest [--stage LABEL ...]\n"
                         % (os.path.basename(namespace["__file__"]),))
        return 2
    to = flag_values(argv, "--cases-to")
    if to:
        return collect_stages(stages, namespace, flag_values(argv, "--stage"),
                              to[-1])
    again = flag_values(argv, "--replay")
    if again:
        return replay_selftest(stages, namespace, again[-1])
    return staged_selftest(stages, namespace, prefix,
                           flag_values(argv, "--stage"))


# --- a script run in this interpreter ------------------------------------------
# A SCRIPT RUN AS A PROCESS COSTS AN INTERPRETER START AND ITS WHOLE IMPORT GRAPH,
# and a suite that drives its entry point dozens of times a block pays that start
# every time. `run_script_in_process` runs the script as `__main__` here instead -
# the same `__main__` block a process runs, `safe_stdio` included - with its own
# argv, working directory, environment and byte-backed stdio, each put back in a
# `finally`. The modules it imports are the ones this process already holds, which
# is the saving, and why a module-level cache a script fills outlives the run.
#
# WHAT IT CANNOT BE. Anything decided at interpreter start is this process's, not
# the script's: a `sitecustomize` on the `PYTHONPATH` it is handed (refused, by
# name, rather than silently run without), `-X` flags, `sys.flags`, the locale.
# And `os.getpid()` is this suite's pid, which outlives the script: a lock a
# script takes records a holder that is still alive when the next run reads it,
# so a case whose subject is a holder that died needs a process of its own -
# and nothing checks a case for that; its author is the check. Only the three
# `sys.std*` OBJECTS are swapped, not descriptors 0-2: a child process the
# script starts without pipes of its own inherits this suite's descriptors, so
# what that child writes lands in the suite's own output and is missing from
# the returned bytes - a case whose subject includes such a child's output
# runs a process; nothing checks a case for that either. A
# case whose subject is the process boundary itself - argv parsed from a real
# command line, the status the OS reports, stdout bytes under a legacy code page -
# runs a process; this is for the cases whose subject is what the script decides.
def _is_main_guard(node):
    """True for a top-level `if __name__ == "__main__":`."""
    test = getattr(node, "test", None)
    return (isinstance(node, ast.If) and isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name) and test.left.id == "__name__"
            and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__")


# A memo of each script's two halves, so a suite parses each script once. Keyed by
# its path, size and mtime in nanoseconds, so a script edited while this process
# runs is parsed again wherever the filesystem records the edit's time that
# finely; a mutation probe runs each mutant in a process of its own anyway.
_SCRIPT_PARTS = {}


def script_parts(path):
    """`(body, main)` code objects of the script at `path`: every top-level
    statement but a trailing `if __name__ == "__main__":` block, and that block
    alone - `main` None when the script does not end in one. Split so a caller
    can reach into the module between the two (`run_script_in_process`'s
    `before_main`)."""
    st = os.stat(path)
    key = (path, st.st_mtime_ns, st.st_size)
    if key not in _SCRIPT_PARTS:
        with open(path, "rb") as fh:
            parsed = ast.parse(fh.read(), path)
        tail = [n for n in parsed.body[-1:] if _is_main_guard(n)]
        body = parsed.body[:len(parsed.body) - len(tail)]
        _SCRIPT_PARTS[key] = tuple(
            compile(ast.Module(body=part, type_ignores=[]), path, "exec")
            if part else None for part in (body, tail))
    return _SCRIPT_PARTS[key]


def child_codec(environ=None):
    """`(encoding, errors)` a child interpreter started under `environ` gives its
    stdin and stdout: `PYTHONIOENCODING` when set, else the locale's encoding,
    with the error handler the interpreter picks - `surrogateescape` under UTF-8
    mode or the C or POSIX locale, `strict` otherwise - so under a legacy code
    page or the ASCII locale a script reads its stdin the way a process of its
    own would."""
    environ = os.environ if environ is None else environ
    spec = environ.get("PYTHONIOENCODING") or ""
    encoding, _sep, errors = spec.partition(":")
    lenient = (sys.flags.utf8_mode
               or locale.setlocale(locale.LC_CTYPE) in ("C", "POSIX"))
    return ((encoding or locale.getpreferredencoding(False)),
            (errors or ("surrogateescape" if lenient else "strict")))


def exit_status(code, err):
    """The exit status `sys.exit(code)` gives a process; a code that is not an
    int is printed on `err` first, as the interpreter prints it."""
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    err.write("%s\n" % (code,))
    return 1


def _restore_environ(held):
    """Make `os.environ` exactly `held`, through `os.environ` itself so the
    process environment a grandchild inherits follows it."""
    for name in [n for n in os.environ if n not in held]:
        del os.environ[name]
    for name, value in held.items():
        if os.environ.get(name) != value:
            os.environ[name] = value


def planted_sitecustomize(environ):
    """The `sitecustomize.py` a fresh interpreter under `environ` would import
    from its `PYTHONPATH`, or None - the one start-up hook a fixture here plants,
    and one this interpreter, already started, never runs."""
    for where in (environ.get("PYTHONPATH") or "").split(os.pathsep):
        found = os.path.join(where, "sitecustomize.py") if where else ""
        if found and os.path.isfile(found):
            return found
    return None


def run_script_in_process(path, args, cwd, stdin=None, env=None, before_main=None):
    """`(code, stdout bytes, stderr bytes)` of the script at `path` run as
    `__main__` in this interpreter from `cwd`, the way `subprocess.run` would run
    it as a process: `env` is the whole environment it sees (None: this one),
    `stdin` its stdin as bytes (a str is sent as UTF-8; None is empty). An
    exception that escapes the script is its traceback on stderr and status 1,
    as a process reports it. `before_main(namespace)`, when given, is called
    between the script's top-level body and its `__main__` block, for a caller
    that reroutes something the command line will call.

    Refuses with ValueError, before anything is swapped, an `env` whose
    `PYTHONPATH` plants a `sitecustomize`: only a fresh interpreter imports one,
    so in here the script would run without it and read as if it had."""
    environ = dict(os.environ if env is None else env)
    planted = planted_sitecustomize(environ)
    if planted:
        raise ValueError("%s is imported only at interpreter start; run this "
                         "script as a process" % (planted,))
    body, main = script_parts(path)
    encoding, errors = child_codec(environ)
    raw_in = stdin.encode("utf-8") if isinstance(stdin, str) else (stdin or b"")
    out_raw, err_raw = io.BytesIO(), io.BytesIO()
    streams = (io.TextIOWrapper(io.BytesIO(raw_in), encoding=encoding, errors=errors),
               io.TextIOWrapper(out_raw, encoding=encoding, errors=errors),
               io.TextIOWrapper(err_raw, encoding=encoding,
                                errors="backslashreplace"))
    held = (sys.stdin, sys.stdout, sys.stderr, list(sys.argv), list(sys.path),
            os.getcwd(), dict(os.environ))
    module = types.ModuleType("__main__")
    module.__dict__.update(__file__=path, __builtins__=builtins, __cached__=None)
    try:
        sys.stdin, sys.stdout, sys.stderr = streams
        sys.argv = [path] + list(args)
        sys.path.insert(0, os.path.dirname(path))
        _restore_environ(environ)
        os.chdir(cwd)
        try:
            if body is not None:
                exec(body, module.__dict__)
            if before_main is not None:
                before_main(module.__dict__)
            if main is not None:
                exec(main, module.__dict__)
            code = 0
        except SystemExit as exc:
            code = exit_status(exc.code, streams[2])
        except Exception:                                      # noqa: BLE001
            traceback.print_exc(file=streams[2])
            code = 1
        for stream in streams[1:]:
            stream.flush()
        return code, out_raw.getvalue(), err_raw.getvalue()
    finally:
        sys.stdin, sys.stdout, sys.stderr = held[:3]
        sys.argv = held[3]
        sys.path[:] = held[4]
        os.chdir(held[5])
        _restore_environ(held[6])


def run_script(path, args, cwd, stdin=None, env=None, timeout=300):
    """`run_script_in_process`'s `(code, stdout bytes, stderr bytes)`, from
    this interpreter - or, when `env` (None: this one) plants a
    `sitecustomize`, from the script run as a process of its own, since only a
    fresh interpreter imports one. A caller that has no other reason to want a
    process calls this rather than the in-process runner, so a `PYTHONPATH`
    somebody else planted - a tracer's hook - changes how the script runs and
    never whether the case can run at all."""
    environ = dict(os.environ if env is None else env)
    if planted_sitecustomize(environ) is None:
        return run_script_in_process(path, args, cwd, stdin=stdin, env=environ)
    raw_in = stdin.encode("utf-8") if isinstance(stdin, str) else (stdin or b"")
    done = subprocess.run([sys.executable, path] + list(args), cwd=cwd,
                          env=environ, input=raw_in, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=timeout)
    return done.returncode, done.stdout, done.stderr


# --- a process table this run may not read -------------------------------------
# Where there is no /proc, a process's state letter comes from `ps`, and a
# sandbox may refuse to start it: macOS will not let a sandboxed process run a
# setuid binary, and /bin/ps is one. A case whose whole subject is that letter -
# a zombie told apart from a running process - then has nothing to assert, so it
# skips with the refusal as its evidence. The refusal is read HERE, by asking
# `ps` about this very process, and not through the product: a product that
# answered "unreadable" while `ps` works would otherwise make its own cases skip.
def ps_refusal():
    """None when `ps` prints this process's state letter, else the refusal, worded."""
    try:
        done = subprocess.run(["ps", "-o", "stat=", "-p", str(os.getpid())],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True)
    except OSError as exc:
        return "starting ps raised %s (%s: %s)" % (
            type(exc).__name__, errno.errorcode.get(exc.errno, exc.errno),
            exc.strerror)
    if done.returncode != 0 or not done.stdout.strip():
        return "ps exited %d reading this process's own state%s" % (
            done.returncode,
            (": %s" % done.stderr.strip()[-200:]) if done.stderr.strip() else "")
    return None


def state_refusal():
    """None when a process's state letter is readable here - from /proc where it
    exists, from `ps` elsewhere - else the refusal `ps_refusal()` words."""
    if os.path.isfile(os.path.join(os.sep, "proc", str(os.getpid()), "stat")):
        return None
    return ps_refusal()


def with_stub_ps(fn, script):
    """`fn()`'s value, with a `ps` of the suite's own first on PATH.

    `script` is the stub's POSIX-sh body (`exit 71` is a refused start, as
    `sandbox-exec` reports one), or None for a `ps` that cannot be executed at
    all and is the only one on PATH, so starting it raises rather than finding
    the real one further along. PATH is restored and the stub removed whatever
    `fn` does.
    """
    stub_dir = tempfile.mkdtemp(prefix="harness-stub-ps-")
    saved = os.environ.get("PATH")
    try:
        stub = os.path.join(stub_dir, "ps")
        with open(stub, "w") as fh:
            fh.write("#!/bin/sh\n%s\n" % (script or "exit 0",))
        os.chmod(stub, 0o644 if script is None else 0o755)
        os.environ["PATH"] = (stub_dir if script is None
                              else stub_dir + os.pathsep + (saved or ""))
        return fn()
    finally:
        if saved is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = saved
        shutil.rmtree(stub_dir, ignore_errors=True)


def recorded(fn):
    """`[(label, ok, detail)]` from `fn(check)` run with a check of its own - a
    block run so a case can read back what it reported (which cases skipped, and
    why) rather than have it reported."""
    seen = []
    fn(lambda label, cond, detail="": seen.append((label, bool(cond),
                                                   str(detail))))
    return seen


# --- waiting for a killed process to be gone ------------------------------------
# A killed child stays a zombie until its parent reaps it, and a zombie still
# answers `kill(pid, 0)`. The product's liveness rule, `_locks.pid_alive`, reads
# the process table's state letter as well and counts that zombie as gone, so
# `_pid_present` is that rule and nothing more. One look a fixed time after a
# kill still reads a successful teardown as a survivor on a loaded runner, so the
# wait below polls to a deadline instead.
def _pid_present(pid):
    """A pid that is not known to be gone: `_locks.pid_alive` is True or unknown (None)."""
    import _locks
    return _locks.pid_alive(pid) is not False


def _group_present(pgid):
    """A process group with at least one member that is not a zombie."""
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass                     # macOS answers EPERM for an all-zombie group too
    try:
        out = subprocess.run(["ps", "-A", "-o", "pgid=,stat="],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True)
    except OSError:
        return True
    if out.returncode != 0:
        return True              # cannot enumerate: not confirmed gone
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == str(pgid) and not parts[1].startswith("Z"):
            return True
    return False


def gone_within(target, seconds, group=False, interval=0.05):
    """True once `target` (a pid, or a process-group id with `group=True`) is gone.

    Polls until `seconds` have passed and looks at least once, so a process that
    needs a moment to be reaped is waited for and one that never goes is reported
    after the deadline. Never the single look after a fixed sleep.
    """
    present = _group_present if group and hasattr(os, "killpg") else _pid_present
    deadline = time.time() + seconds
    while True:
        if not present(target):
            return True
        if time.time() >= deadline:
            return False
        time.sleep(interval)


# --- a growth series long enough for the clock it reads ---------------------------
# A timing case that asks "does this grow faster than linearly" reads one call per
# size, and on a clock that steps in 1/64 s - windows' process-time clock does - a
# call of a few milliseconds reads as no time or as one whole step. The ratio is
# then the clock's: a doubling read as 0x or 15.62x, which is what turned such a
# case red on a windows runner while the code under it had not changed, and a
# series read as all zeros is the same fault passing. So the calls are repeated
# until their total is long enough that one step is a small share of it.
#
# The floor is `steps` times the step the clock takes, measured here by reading
# it until it changes, and never less than what `time.get_clock_info` documents
# for it: a documented resolution can be finer than the step a clock really
# takes. A minimum duration the caller states lifts it further. A batch at the
# floor reads off by at most one step at each end, so a doubling reads between
# (steps - 1) / (steps + 1) and its inverse times its own size: at GROWTH_STEPS a
# linear doubling reads under 2 ** 1.5, the power cw8 and esc53 hold, while a
# series on a 1/64 s clock still fits inside their children's deadlines.
#
# Each round is one batch of `repeats` calls per input, the inputs in turn, so a
# slower stretch of the machine falls on every input alike rather than on one of
# them. A round counts only when its batch reached the floor, and the least
# per-call time of `rounds` such batches is kept, so a pause inflates one round
# that the least discards - a pause that lifts a short batch over the floor
# included. A batch below the floor raises that input's repeat count and the
# input is tried again, never skipped; an input not measured when `deadline`
# seconds have passed is the series' fault.
GROWTH_STEPS = 10
GROWTH_MIN_SECONDS = 1e-3
CLOCK_PROBE_SECONDS = 1.0
# A batch below the floor is retried at this many more calls when it read no time
# at all, since there is no reading to scale from.
GROWTH_BLIND_FACTOR = 8


def clock_step(clock, wall=time.perf_counter, budget=CLOCK_PROBE_SECONDS):
    """The least step `clock` was seen taking between two distinct readings, from
    an edge, over three steps; None when it did not advance within `budget`
    seconds of `wall`. Reading a process-time clock is itself work, so it advances
    as this reads it."""
    began = wall()
    last = clock()
    steps = []
    edge = False
    while len(steps) < 3:
        if wall() - began > budget:
            return None
        now = clock()
        if now == last:
            continue
        if edge:
            steps.append(now - last)
        edge, last = True, now
    return min(steps)


def _input_name(index, inputs):
    """`input 2 of 3 (length 4000)` - an input named by its place, and by its
    length when it has one, never by its value: a timed input is long text."""
    x = inputs[index]
    told = ("length %d" % len(x)) if hasattr(x, "__len__") else repr(x)[:40]
    return "input %d of %d (%s)" % (index + 1, len(inputs), told)


def _growth_fault(name, floor, deadline, kept, rounds, repeats, read):
    """The sentence for an input the deadline left short of its rounds."""
    return ("%s: the deadline of %gs passed with %d of %d rounds at the floor of "
            "%gs (its last batch, %d calls, read %gs)"
            % (name, deadline, kept, rounds, floor, repeats, read))


def growth_series(call, inputs, clock=time.perf_counter, clock_name="perf_counter",
                  steps=GROWTH_STEPS, min_seconds=GROWTH_MIN_SECONDS, rounds=3,
                  deadline=60.0, wall=time.perf_counter):
    """`call(x)` for each `x` of `inputs`, timed on `clock`, as per-call seconds.

    Returns `{"seconds", "repeats", "totals", "floor", "resolution", "fault"}`:
    per size, the least per-call time of `rounds` batches that each reached the
    floor, the calls in the batch kept, and that batch's total; the floor every
    kept batch reached; the step the floor was built on; and None, or the
    sentence saying which size could not be measured. A faulted series holds
    the sizes measured before the fault and none after it, so no unmeasured size
    can read as fast. `clock_name` names the `time` clock to ask for its
    documented resolution (None for a clock that is not one); `wall` is what
    `deadline` is counted on.
    """
    began = wall()
    documented = time.get_clock_info(clock_name).resolution if clock_name else 0.0
    measured = clock_step(clock, wall)
    if measured is None:
        return {"seconds": [], "repeats": [], "totals": [], "floor": None,
                "resolution": None,
                "fault": "the clock did not advance in %gs of reading it"
                         % (CLOCK_PROBE_SECONDS,)}
    resolution = max(documented, measured)
    floor = max(steps * resolution, min_seconds)
    inputs = list(inputs)
    repeats = [1] * len(inputs)
    last = [(0, 0.0)] * len(inputs)
    kept = [[] for _ in inputs]
    while any(len(k) < rounds for k in kept):
        for index, x in enumerate(inputs):
            if len(kept[index]) >= rounds:
                continue
            if wall() - began > deadline:
                return _growth_result(kept, rounds, floor, resolution, _growth_fault(
                    _input_name(index, inputs), floor, deadline, len(kept[index]),
                    rounds, last[index][0], last[index][1]))
            n = repeats[index]
            start = clock()
            for _ in range(n):
                call(x)
            read = clock() - start
            last[index] = (n, read)
            if read >= floor:
                kept[index].append((read / n, n, read))
                continue
            # Scaled from the reading with a quarter to spare, since a reading a
            # few steps long can be off by a whole step; at least doubled.
            repeats[index] = (n * GROWTH_BLIND_FACTOR if read <= 0
                              else max(2 * n, int(n * floor * 1.25 / read) + 1))
    return _growth_result(kept, rounds, floor, resolution, None)


def _growth_result(kept, rounds, floor, resolution, fault):
    """The series from each input's kept rounds: the inputs before the first one
    short of `rounds`, each its least per-call round, and none after it."""
    whole = []
    for rows in kept:
        if len(rows) < rounds:
            break
        whole.append(min(rows))
    return {"seconds": [row[0] for row in whole], "repeats": [row[1] for row in whole],
            "totals": [row[2] for row in whole], "floor": floor,
            "resolution": resolution, "fault": fault}


# --- selftest -----------------------------------------------------------------
def _capture(fn, *args, **kwargs):
    """`(stdout_text, returned)` for a call that prints. Restores the stream in
    `finally` - a case that swallows stdout forever takes every later case's output
    with it, which is the exact failure this module exists to prevent."""
    import io

    held = sys.stdout
    sys.stdout = io.StringIO()
    try:
        returned = fn(*args, **kwargs)
        return sys.stdout.getvalue(), returned
    finally:
        sys.stdout = held


def _quiet_stderr(fn, *args, **kwargs):
    """Call `fn` with stderr redirected, and throw the text away.

    `run()` prints a traceback on an escape; the cases below deliberately cause
    escapes, and an unsuppressed traceback in the middle of a green suite reads
    like a real failure to whoever is scrolling the CI log."""
    import io

    held = sys.stderr
    sys.stderr = io.StringIO()
    try:
        return fn(*args, **kwargs)
    finally:
        sys.stderr = held


def _labels(text):
    """Every case label in a rendered report, in order - what the migration proof
    compares. The tally line and the blank line before it are not cases."""
    return [line[5:] for line in text.splitlines()
            if line.startswith("PASS ") or line.startswith("FAIL ")]


def _shim_cases(check):
    _held = os.environ.get("PATH")
    with python3_on_path() as _shim:
        _during = os.environ.get("PATH", "").split(os.pathsep)[0]
        _probe = None
        if os.path.exists("/bin/sh"):
            # PATH holds the shim alone: the only way `python3` resolves is the shim.
            _probe = subprocess.run(
                ["/bin/sh", "-c", "python3 -c 'import sys; print(sys.executable)'"],
                env={"PATH": _shim}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    check("py3sh1 a PATH holding only the shim directory resolves `python3` to the "
          "interpreter running the suite, wherever that interpreter lives: %r"
          % (_probe,),
          _probe is None
          or (_probe.returncode == 0
              and os.path.realpath(_probe.stdout.decode().strip())
              == os.path.realpath(sys.executable)))
    check("py3sh2 ...and the PATH it set and the directory it made are gone when the "
          "block ends: first entry %r, restored %r, shim kept %r"
          % (_during, os.environ.get("PATH") == _held, os.path.exists(_shim)),
          _during == _shim and os.environ.get("PATH") == _held
          and not os.path.exists(_shim))


def _cases(check):
    # -- path setup ------------------------------------------------------------
    check("h1 scripts/ and hooks/ are both on sys.path after import - a test may "
          "reach either, because a test of a hook is not a hook",
          SCRIPTS_DIR in sys.path and HOOKS_DIR in sys.path)
    check("h2 the directories are derived from this file's own location, not from "
          "the caller's cwd: %r" % (SCRIPTS_DIR,),
          os.path.isdir(SCRIPTS_DIR) and os.path.isdir(HOOKS_DIR)
          and os.path.basename(SCRIPTS_DIR) == "scripts"
          and os.path.basename(HOOKS_DIR) == "hooks")
    _subdirs = [d for d in SCRIPT_DIRS if d != SCRIPTS_DIR]
    check("h2b every SUBDIRECTORY of scripts/ holding a `.py` is on sys.path too, so "
          "`import _report_html` resolves out of scripts/report/ from a test exactly "
          "as it does from a sibling - the folders there are labels, not namespaces: "
          "%r" % (_subdirs,),
          SCRIPT_DIRS[0] == SCRIPTS_DIR
          and all(d in sys.path for d in SCRIPT_DIRS))
    check("h2c ...and there IS at least one, which is the direction that fails if "
          "this becomes the no-op it was while the tree was flat. Four suites went "
          "red on the first real move and two stayed green only by import order",
          _subdirs and all(os.path.isdir(d) for d in _subdirs))
    _shim_cases(check)
    check("h3 _install_paths is idempotent - importing twice must not grow "
          "sys.path, and 'already there' is the answer, not 'insert again'",
          _install_paths((SCRIPTS_DIR, HOOKS_DIR)) == [])
    check("h4 ...and it DOES insert one that is absent. Reads vacuous beside h3 and "
          "is the only case that fails if the function becomes a no-op",
          _install_paths((os.path.join(TESTS_DIR, "no-such-dir"),))
          == [os.path.join(TESTS_DIR, "no-such-dir")])
    sys.path.remove(os.path.join(TESTS_DIR, "no-such-dir"))
    check("h5 a basename import through those paths actually resolves - the paths "
          "are the product, so one real import is the proof",
          __import__("_output").py_files is not None
          and __import__("_config").DEFAULTS is not None)

    # -- the report's shape ----------------------------------------------------
    text, passed, total = _render([("one", True, ""), ("two", False, "why")])
    check("r1 a passing case renders as `PASS <label>` with no detail",
          text.splitlines()[0] == "PASS one")
    check("r2 a failing case renders its detail, which is the only time a detail "
          "is worth printing", text.splitlines()[1] == "FAIL two (why)")
    check("r3 a detail on a PASSING case is not printed - the second direction, and "
          "the one that fails if detail rendering becomes unconditional",
          _render([("one", True, "noise")])[0].splitlines()[0] == "PASS one")
    check("r4 the tally is the last line and carries the contract CI greps for",
          text.splitlines()[-1] == "SELFTEST FAILED: 1/2 cases passed")
    check("r5 an all-green suite says ALL PASS, so the sentinel and not the "
          "arithmetic is what tells a reader which happened",
          _render([("one", True, "")])[0].splitlines()[-1]
          == "ALL PASS: 1/1 cases passed")
    check("r6 counts come from one walk: %d/%d" % (passed, total),
          (passed, total) == (1, 2))

    # -- run(): exit codes -----------------------------------------------------
    out_ok, code_ok = _capture(run, lambda c: c("x", True))
    check("n1 run() exits 0 on an all-green body", code_ok == 0)
    out_bad, code_bad = _capture(run, lambda c: c("x", False))
    check("n2 run() exits 1 on a failing case", code_bad == 1)
    check("n3 both printed their report rather than returning it silently",
          "ALL PASS: 1/1 cases passed" in out_ok
          and "SELFTEST FAILED: 0/1 cases passed" in out_bad)
    out_none, code_none = _capture(run, lambda c: None)
    check("n4 a body that records NO case exits 1, not 0 - an empty suite is the "
          "shape a filter that narrowed to nothing produces, and `0/0 passed` must "
          "never read as all clear", code_none == 1
          and "SELFTEST FAILED: 0/0 cases passed" in out_none)

    # -- run(): the guarded call, which is the reason it exists ----------------
    def _dies_midway(c):
        c("k1 first case, recorded before the explosion", True)
        c("k2 second case", True)
        raise ValueError("boom from a case argument")

    out_exc, code_exc = _quiet_stderr(_capture, run, _dies_midway)
    check("g1 an exception escaping the body does NOT take the suite's output with "
          "it: the cases already recorded still print",
          "PASS k1 first case, recorded before the explosion" in out_exc
          and "PASS k2 second case" in out_exc)
    check("g2 ...and the escape is itself a FAILING case, named, carrying the "
          "exception type and text",
          "FAIL selftest body raised before reaching the end" in out_exc
          and "ValueError: boom from a case argument" in out_exc)
    check("g3 ...so the suite exits 1. This is the case that fails if the guard "
          "ever swallows the exception and reports the green cases as a pass",
          code_exc == 1)
    check("g4 ...and the tally counts the escape, so 2 green cases read as 2/3 "
          "rather than as a complete 2/2 run",
          "SELFTEST FAILED: 2/3 cases passed" in out_exc)

    # -- attempt(): the per-case half ------------------------------------------
    ok_val, val = attempt(int, "12")
    check("t1 attempt() returns (True, value) when the call succeeds",
          ok_val is True and val == 12)
    ok_raise, msg = attempt(int, "not a number")
    check("t2 attempt() turns a raise into (False, message) instead of unwinding",
          ok_raise is False)
    check("t3 ...and the message names the exception TYPE, not just its text: %r"
          % (msg,), msg.startswith("ValueError: "))
    ok_kw, kw = attempt(dict, a=1)
    check("t4 attempt() forwards keyword arguments, not only positional ones",
          ok_kw is True and kw == {"a": 1})

    # -- stage(): a BLOCK that raises while being built ------------------------
    def _blocks(c):
        c("y1 a case before the block", True)

        def _explodes(inner):
            inner("y2 a case the block DID reach", True)
            raise FileNotFoundError("no such fixture directory")

        stage(c, "y3 the block", _explodes)
        c("y4 a case AFTER the block, which is the whole point", True)

    out_st, code_st = _quiet_stderr(_capture, run, _blocks)
    _st = _labels(out_st)
    check("bk1 a block that raises does not take the cases AFTER it with it - this "
          "is the failure the windows leg hit, and the case that fails if stage() "
          "goes back to letting the escape reach run(): %r" % (_st,),
          any(lb.startswith("y4 ") for lb in _st))
    check("bk2 ...and the cases the block DID reach before raising are kept, so a "
          "block is not all-or-nothing either",
          any(lb.startswith("y2 ") for lb in _st))
    check("bk3 ...and the escape is a FAILING case carrying the block's own label "
          "and the exception type, rather than a generic one from run()",
          "FAIL y3 the block RAISED WHILE ITS CASES WERE BEING BUILT" in out_st
          and "FileNotFoundError: no such fixture directory" in out_st)
    check("bk4 ...so the suite still exits 1. The direction that fails if stage() "
          "ever records the escape as anything but a failure", code_st == 1)
    _kept = []
    _ok_st = stage(lambda *a: _kept.append(a), "y5 the block",
                   lambda c: c("y6", True))
    check("bk5 SECOND DIRECTION, and it is the one that looks vacuous: a block that "
          "returns normally records NO extra case and answers True. It passes on a "
          "stage() that never guards anything, and it is the only case that fails "
          "when the guard becomes unconditional: %r" % (_kept,),
          _ok_st is True and len(_kept) == 1 and _kept[0][0] == "y6")

    # -- skip(): a case that did not run, said out loud ------------------------
    _sk = []
    skip(lambda *a: _sk.append(a), "y7", "no `os.killpg` here", True)
    check("bk6 skip() records a PASSING case whose label still leads with the "
          "case's own identifier, so the case keeps its name across platforms and "
          "prove-gates.py can still attribute it: %r" % (_sk,),
          len(_sk) == 1 and _sk[0][1] is True
          and case_id(_sk[0][0]) == "y7")
    check("bk7 ...and the line SAYS it was skipped and why, because a skip a reader "
          "cannot see in the report is a case that quietly stopped asserting",
          "SKIPPED HERE" in _sk[0][0] and "no `os.killpg` here" in _sk[0][0])
    _sk2 = []
    skip(lambda *a: _sk2.append(a), "y8", "no `os.killpg` here", False)
    check("bk8 THE DIRECTION THAT MAKES IT A CHECK AND NOT AN `if`: a skip taken "
          "where the mechanism IS present is a FAILING case. Mutation-proved by "
          "calling it with the evidence this platform actually reports - a skip "
          "that fires on posix has to go red: %r" % (_sk2,),
          len(_sk2) == 1 and _sk2[0][1] is False and _sk2[0][2])

    # -- could_not_run(): a case whose assertion was never reached -------------
    _cn = []
    could_not_run(lambda *a: _cn.append(a), "y9 the removal", "child never started")
    check("bk9 could_not_run() records ONE FAILING case that keeps its id, says it "
          "could not run, and carries the reason - never a pass, and never the "
          "assertion's own failure: %r" % (_cn,),
          len(_cn) == 1 and _cn[0][1] is False and case_id(_cn[0][0]) == "y9"
          and "COULD NOT RUN HERE - child never started" in _cn[0][0]
          and _cn[0][2] == "child never started")
    check("bk10 the unknown-stage label names the labels as a list, behind the "
          "one prefix the red-first helper reads: %r"
          % (unknown_stage_label(("zz",)),),
          unknown_stage_label(("zz",)) == UNKNOWN_STAGE + ": ['zz']")

    # -- the label extractor the migration proof leans on ----------------------
    check("l1 _labels() recovers the labels a report printed, and nothing else - "
          "the tally line is not a case",
          _labels(text) == ["one", "two (why)"])

    # -- two cases wearing one name --------------------------------------------
    # THE TWO CALLS BELOW MUST SIT ON DIFFERENT LINES. Written as a one-line
    # lambda they would share one call site, the rule would correctly stay
    # silent, and the case would pass against a `run()` that never learned any
    # of this - the fixture, not the assertion, is what tells the two versions
    # apart.
    def _claims_one_id_twice(c):
        c("dup7 first case claiming the id", True)
        c("dup7 second case claiming the SAME id", True)

    out_dup, code_dup = _capture(run, _claims_one_id_twice)
    check("u1 an id claimed from two check() call sites is reported by NAME, "
          "with the count and both line numbers. prove-gates.py credits a "
          "mutation to the case whose id went red, so an ambiguous id defeats "
          "its 'RED, WRONG CASE' verdict silently",
          "FAIL DUPLICATE CASE ID `dup7`" in out_dup
          and "2 separate check() call sites" in out_dup, out_dup)
    check("u2 ...and the report says so as a FAILING case, so a suite nothing "
          "can attribute cannot exit 0. The mutation this catches is reporting "
          "the duplicate as a detail hung off a passing line",
          code_dup == 1
          and "SELFTEST FAILED: 2/3 cases passed" in out_dup, out_dup)
    # u3 AND u4 LOOK VACUOUS AND ARE THE SECOND-DIRECTION CASES. Both pass on
    # the pre-fix code by construction, and they are the only ones here that
    # fail if the rule starts firing where it should not: u3 if it fires
    # unconditionally, u4 if it counts OCCURRENCES instead of call sites.
    check("u3 a suite whose ids are all distinct is told nothing at all",
          label_faults(["a1 one", "a2 two"],
                       {"a1": set([("s.py", 10)]),
                        "a2": set([("s.py", 11)])}) == [])
    # THROUGH `run()`, NOT THROUGH `label_faults()` DIRECTLY. A hand-built
    # `sites` dict would assert nothing about the half that keys on the call
    # site, so the mutation this case exists for - collecting one key per case
    # instead of one per call site - would leave it green.
    def _one_site_many_fixtures(c):
        for _bad in (0, -3, None, 1.5):
            c("t3 %r is not a tier, so the phase sorts as unprioritised"
              % (_bad,), True)

    out_fam, code_fam = _capture(run, _one_site_many_fixtures)
    check("u4 ...and one id printed many times from ONE call site is not a "
          "duplicate: `t3 0 is not a tier`, `t3 -3 is not a tier`, fixtures "
          "driven from one loop over one rule, which is one authored assertion. "
          "Counting occurrences instead would have called 31 ids across 19 "
          "suites duplicates the day this was written - measured, which is why "
          "the rule reads the call site and not the count",
          code_fam == 0 and "DUPLICATE" not in out_fam, out_fam)
    _same = label_faults(["...and a refused PUT wrote nothing"] * 2, {})
    check("u5 a whole label printed twice is the other spelling of the defect "
          "and fails apart from the first: there is no id to name, and no "
          "reader and no tool can tell the two lines apart",
          len(_same) == 1 and _same[0][1] is False
          and "printed 2 times" in _same[0][0], repr(_same))
    check("u6 an id has to carry a digit, so a suite whose labels open with "
          "`the`, `every` or `viewer:` is not held to a convention it never "
          "adopted - while `bw1-a`, `h2b` and `pn10` are ids",
          [case_id(_lbl) for _lbl in
           ("the page renders", "viewer: a GET and nothing else",
            "bw1-a a borrowed wrapper", "h2b every SUBDIRECTORY",
            "pn10 COMPLETENESS is caught")]
          == [None, None, "bw1-a", "h2b", "pn10"])
    # A NAMED LOCAL BELOW rather than the same call twice, which is the whole
    # reason now. It arrived for a different one: the prose scanner used to split
    # an identifier on the underscore, so a numeric index in front of `case_id(`
    # read as a cardinality claim, and naming the local was the rewording. The
    # scanner keeps an identifier whole now, so the workaround is no longer
    # load-bearing - kept because computing one id twice in one assertion is
    # worse, not because anything forces it.
    _pn10b_id = case_id("pn10b the BARE count")
    check("u7 the id is read here the way prove-gates.py reads it back off a "
          "rendered line - two spellings of one key, pinned rather than "
          "commented, because that tool is the only consumer and a comment "
          "claiming they agree is not a test that they do",
          _render([("pn10b the BARE count", False, "")])[0]
          .splitlines()[0].split(None, 2)[1] == _pn10b_id)

    # -- a skip is not a call site ---------------------------------------------
    # A SUITE FILE THAT IS NOT THIS ONE, built from source under a name of its
    # own, because the defect lived exactly at that seam: the real case ran at a
    # suite line while the skipped one was recorded at the line inside skip()
    # that calls check(), and the two read as two sites under one id. The loop
    # is the shape of the shell-lock case whose third shell is absent on a
    # runner.
    def _suite_body(name, src):
        _ns = {"skip": skip}
        exec(compile(src, name, "exec"), _ns)                  # noqa: S102
        return _ns["body"]

    _sk_suite = _suite_body("fake_suite_sk.py", (
        "def body(c):\n"
        "    for shell in ('sh', 'bash', 'zsh'):\n"
        "        if shell == 'zsh':\n"
        "            skip(c, 'sk9 %s' % (shell,), 'not on PATH here', True)\n"
        "            continue\n"
        "        c('sk9 %s runs the recipe' % (shell,), True)\n"))
    out_sk, code_sk = _capture(run, _sk_suite)
    check("cs1 one id checked by a real case on one branch and through skip() on "
          "another is ONE case, not a duplicate - a skip is recorded with no call "
          "site of its own, so the case keeps its id across platforms as skip() "
          "promises",
          code_sk == 0 and "DUPLICATE" not in out_sk
          and "SKIPPED HERE" in out_sk, out_sk)

    # The same shape with every frame inside THIS file, which is the branch of
    # `_call_site()` that falls back to the immediate caller.
    def _skips_one_branch(c):
        for _shell in ("sh", "zsh"):
            if _shell == "zsh":
                skip(c, "sk10 %s" % (_shell,), "not on PATH here", True)
                continue
            c("sk10 %s runs the recipe" % (_shell,), True)

    out_sk2, code_sk2 = _capture(run, _skips_one_branch)
    check("cs2 ...and the same holds when the harness itself is the author, so "
          "the rule does not depend on which file called skip()",
          code_sk2 == 0 and "DUPLICATE" not in out_sk2, out_sk2)

    # THE ALLOW SIDE, and the fixture is chosen so a key of bare line numbers
    # cannot pass it: two suite files whose real check() calls sit on the SAME
    # line number. A line-only key reads them as one site and says nothing; the
    # filename is what tells two authored assertions apart.
    _src_a = ("def body(c):\n"
              "    c('dupf9 the first file claims the id', True)\n")
    _dup_a = _suite_body("fake_suite_a.py", _src_a)
    _dup_b = _suite_body("fake_suite_b.py", _src_a.replace("first", "second"))

    def _two_files_one_id(c):
        _dup_a(c)
        _dup_b(c)

    out_df, code_df = _capture(run, _two_files_one_id)
    check("cs3 two real check() call sites under one id are still a duplicate, "
          "even on the same line number of two different files - and the report "
          "names each place by file and line",
          code_df == 1 and "FAIL DUPLICATE CASE ID `dupf9`" in out_df
          and "fake_suite_a.py:2" in out_df and "fake_suite_b.py:2" in out_df,
          out_df)
    check("cs4 ...and u1's fixture, both sites inside this file, is still "
          "reported with this file's name on each place",
          out_dup.count("_harness.py:") == 2, out_dup)

    # -- module_source(): the subject's file, never the test's -----------------
    import _output as _ms_probe

    # Assembled at runtime, not written out: a literal here would plant itself in
    # THIS file and the second half of the case would fail on its own text - which
    # is the same self-matching bug that made a panel route check find its
    # own assertion line.
    _ms_needle = "def " + "write_lf_lines("
    # Read here, independently of module_source(), so m2 compares two reads
    # rather than one read with itself; each handle is closed by its `with`.
    with open(__file__, encoding="utf-8") as _ms_fh:
        _ms_own = _ms_fh.read()
    with open(_ms_probe.__file__, encoding="utf-8") as _ms_fh:
        _ms_disk = _ms_fh.read()
    check("m1 module_source() reads the module it is HANDED, and this is the "
          "whole reason it exists: a source-slice case moved to tests/ that kept "
          "reading `__file__` would be asking about this file instead",
          _ms_needle in module_source(_ms_probe)
          and _ms_needle not in _ms_own)
    check("m2 ...and it is the file on disk, byte for byte - not a re-render, so "
          "an assertion about whitespace or comment text still means something",
          module_source(_ms_probe) == _ms_disk)

    # -- between(): both markers are load-bearing ------------------------------
    _bt = "aaa START middle END zzz"
    check("s1 between() returns what sits between the two markers",
          between(_bt, "START", "END") == " middle ")
    _s_ok, _s_msg = attempt(between, _bt, "NOPE", "END")
    check("s2 a missing START raises rather than returning something - the half "
          "the hand-rolled `.split(x)[1]` already got right",
          _s_ok is False and "start marker" in _s_msg, _s_msg)
    _e_ok, _e_msg = attempt(between, _bt, "START", "NOPE")
    check("s3 ...and a missing END raises TOO, which is the half `.split(y)[0]` "
          "got wrong: it returns the whole remainder, and every `not in` case "
          "over that slice then passes by describing a region it never meant",
          _e_ok is False and "end marker" in _e_msg, _e_msg)
    check("s4 the naive form really does fail silently - measured, not asserted "
          "from memory: splitting on an absent END hands back everything after "
          "START, including the `zzz` the slice was supposed to exclude",
          _bt.split("START")[1].split("NOPE")[0] == " middle END zzz")
    check("s5 END is looked for AFTER start, so a marker that also appears "
          "before it cannot produce an empty slice",
          between("END aaa START middle END zzz", "START", "END") == " middle ")

    # -- between(): a marker in the module docstring is prose, not code --------
    # The rest of that same fix's cases. Each fixture below is chosen so the pre-fix and post-fix
    # implementations DISAGREE - a fixture both versions answer the same way
    # would leave these green against a `between()` that never learned this.
    _prose = ('"""`def target` runs with PAYLOAD before `def stop` ranks it.\n'
              '"""\n'
              'def target():\n'
              '    return 1\n'
              '\n'
              'def stop():\n'
              '    return 2\n')
    # Through `attempt`, not bare: a mutation that makes this marker unfindable
    # would otherwise escape and stop the suite AT this line, so the cases below
    # would not run and a red-first proof would learn nothing about them.
    _p_ok, _p_sl = attempt(between, _prose, "def target", "def stop")
    check("s6 the QUIET polarity: with both markers named either side of "
          "a payload in the docstring, the pre-fix slice was that sentence and "
          "the payload was IN it, so the case passed guarding nothing. The slice "
          "is now the code, and the payload is absent from it",
          _p_ok is True and "PAYLOAD" not in _p_sl and "return 1" in _p_sl,
          repr(_p_sl))
    _only_doc = ('"""The slice runs from `def gone` to `def alsogone`.\n'
                 '"""\n'
                 'def real():\n'
                 '    return 1\n')
    _d_ok, _d_msg = attempt(between, _only_doc, "def gone", "def alsogone")
    check("s7 ...and the LOUD polarity now says which of the two diagnoses it "
          "is: a marker that exists only in the docstring raises, and the "
          "message names the docstring rather than only the marker",
          _d_ok is False and "module docstring" in _d_msg, _d_msg)
    # s8 LOOKS VACUOUS AND IS THE SECOND-DIRECTION CASE. It passes on the
    # pre-fix code by construction; it is the only one here that fails if
    # `_module_body_offset` starts returning an offset for anything - a broad
    # `except`, or dropping the `isinstance` guards - because this text opens
    # with a quoted string and is NOT a Python module.
    _notpy = '"START only-in-the-leading-string END" {not python at all\n'
    _n_ok, _n_sl = attempt(between, _notpy, "START", "END")
    check("s8 text that is not a Python module keeps every byte: a leading "
          "quoted string is not a docstring just because it looks like one",
          _n_ok is True and _n_sl == " only-in-the-leading-string ", repr(_n_sl))
    _nodoc = 'import os\n\n\ndef target():\n    return 1\n\n\ndef stop():\n    return 2\n'
    check("s9 a module whose first statement is CODE keeps every byte too - the "
          "caller may legitimately point at it, so only a docstring is skipped",
          _module_body_offset(_nodoc) == 0, repr(_nodoc[:12]))
    check("s10 the offset lands exactly where the docstring ends, not a line "
          "either side of it - an off-by-one here would either re-admit the "
          "prose or eat the first line of code",
          _prose[_module_body_offset(_prose):].startswith("def target"),
          repr(_prose[_module_body_offset(_prose):][:20]))

    # -- in_json(): the needle for a path counted inside JSON -------------------
    # THE WINDOWS SPELLING IS BUILT HERE RATHER THAN TAKEN FROM tempfile, so this
    # runs on every platform: what broke was the ENCODING of a separator, and a
    # literal reproduces that on macOS exactly as the runner does on Windows.
    _posix_p = "/var/folders/d1/T/gate-feed-outside-abc/probe.py"
    check("j1 a path with nothing for JSON to escape comes back unchanged, so "
          "every assertion this feeds on POSIX is the assertion it already was",
          in_json(_posix_p) == _posix_p)
    _win_p = "C:\\Users\\RUNNER~1\\AppData\\Local\\Temp\\gate-feed-outside-abc"
    _row = json.dumps({"event": "deny", "file": _win_p + "\\probe.py"},
                      sort_keys=True, separators=(",", ":"))
    check("j2 ...and the windows spelling is found in what the ENCODER actually "
          "wrote, exactly once - driven through json.dumps rather than compared "
          "to a hand-written expectation, which would agree with a wrong needle "
          "forever: %r" % (_row,),
          _row.count(in_json(_win_p)) == 1)
    check("j3 ...where the RAW spelling occurs 0 times, which is the half the "
          "broken cases were leaning on: `feed.count(str(tmpdir)) == 0` passed "
          "on the windows runner by looking for something no encoder can emit",
          _row.count(_win_p) == 0 and in_json(_win_p) != _win_p)

    # --- fixture_root, driven through a real interpreter exit ------------------
    # THE CLAIM IS ABOUT WHAT SURVIVES THE PROCESS, so it cannot be asserted from
    # inside this one: nothing registered with `atexit` has run yet, and reading
    # the registry back would assert that a callback was recorded rather than that
    # a directory is gone. A child that exits is the only place the question has an
    # answer. The PAIR is the point - the same child, allocating the same fixture
    # the two available ways - because a case that only watched `fixture_root`
    # would pass just as happily against a version that did nothing, on a machine
    # where something else swept the temp directory.
    import subprocess
    _fr_work = tempfile.mkdtemp(prefix="harness-fixture-root-")
    try:
        _fr_script = os.path.join(_fr_work, "probe_child")
        _fr_src = (
            "import sys, tempfile\n"
            "sys.path.insert(0, %r)\n"
            "import _harness\n"
            "kept = tempfile.mkdtemp(prefix='probe-bare-')\n"
            "swept = _harness.fixture_root('probe-managed-')\n"
            "sys.stdout.write(kept + '\\n' + swept + '\\n')\n" % (TESTS_DIR,))
        with open(_fr_script, "w") as _fh:
            _fh.write(_fr_src)
        _fr_out = subprocess.run([sys.executable, _fr_script],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 timeout=60)
        # ONE PATH PER LINE, read as lines: a temp directory may hold a space,
        # and a split on whitespace would read one path as two.
        _fr_lines = _fr_out.stdout.decode("utf-8", "replace").splitlines()
        _fr_kept = _fr_lines[0] if len(_fr_lines) > 1 else ""
        _fr_swept = _fr_lines[1] if len(_fr_lines) > 1 else ""
        check("fr1 a root from fixture_root() is GONE once the process that asked "
              "for it has exited - the whole contract, and the only place it can "
              "be observed (child exit %r, %r)"
              % (_fr_out.returncode, _fr_swept),
              _fr_out.returncode == 0 and _fr_swept != ""
              and not os.path.exists(_fr_swept))
        check("fr2 ...and a bare tempfile.mkdtemp() in the SAME child is still "
              "there, which is what makes fr1 a claim about this function rather "
              "than about the machine's temp directory (%r)" % (_fr_kept,),
              _fr_kept != "" and _fr_kept != _fr_swept
              and os.path.isdir(_fr_kept))
        if _fr_kept and os.path.isdir(_fr_kept):
            shutil.rmtree(_fr_kept, ignore_errors=True)

        # THE FIXTURE IS A READ-ONLY FILE INSIDE A DIRECTORY, which is what `git
        # init` plus a commit produces and what windows refuses to unlink. Built
        # here rather than by running git, so the case says what it means and costs
        # nothing; `remove_tree`'s docstring carries the measurement that chose it.
        # WHETHER THE FALLBACK RAN IS THE THING BEING ASSERTED, and "the tree is
        # gone" cannot say it: on POSIX both a correct implementation and one that
        # chmods everything up front remove both trees. So `os.chmod` is watched
        # across each removal, and restored either way.
        _chmods = []
        _real_chmod = os.chmod

        def _spy_chmod(target, mode, *a, **kw):
            _chmods.append(target)
            return _real_chmod(target, mode, *a, **kw)

        _ro_root = os.path.join(_fr_work, "read-only-tree")
        os.makedirs(os.path.join(_ro_root, "objects", "ab"))
        _ro_file = os.path.join(_ro_root, "objects", "ab", "loose")
        with open(_ro_file, "w") as _fh:
            _fh.write("x")
        _real_chmod(_ro_file, 0o444)
        _ok_root = os.path.join(_fr_work, "ordinary-tree")
        os.makedirs(os.path.join(_ok_root, "nested"))
        with open(os.path.join(_ok_root, "nested", "plain"), "w") as _fh:
            _fh.write("x")
        os.chmod = _spy_chmod
        try:
            # POSIX unlinks a read-only file happily, so the fallback is reached
            # here only by taking the directory's write bit away as well - which is
            # the permission windows reports for the file itself.
            _real_chmod(os.path.dirname(_ro_file), 0o500)
            remove_tree(_ro_root)
            _ro_chmods = list(_chmods)
            del _chmods[:]
            remove_tree(_ok_root)
            _ok_chmods = list(_chmods)
        finally:
            os.chmod = _real_chmod
        check("fr3 remove_tree() takes a tree it could not remove first time with "
              "it, by clearing the permission and retrying - the shape a git "
              "fixture always has, and the one a plain rmtree leaves behind while "
              "reporting nothing (%r)" % (_ro_chmods,),
              not os.path.exists(_ro_root) and _ro_chmods != [])

        # fr4 is the OTHER direction. A version that chmod'ed the whole tree before
        # removing it passes fr3 exactly as well, and quietly relaxes permissions on
        # every fixture in the tree; this is the only case that fails against it.
        check("fr4 ...and an ordinary tree is removed by the plain rmtree with the "
              "fallback never entered, so a real permission failure is still a "
              "permission failure rather than something to chmod away (%r)"
              % (_ok_chmods,),
              not os.path.exists(_ok_root) and _ok_chmods == [])
    finally:
        shutil.rmtree(_fr_work, ignore_errors=True)

    # -- worktree_pair ---------------------------------------------------------
    # The fixture is only worth its cases if the two trees really are one
    # repository and really do disagree: a pair of unrelated repos, or a
    # worktree whose manifest is the committed copy, would leave every case
    # built on it green for the wrong reason.
    _wp_ok, _wp = attempt(worktree_pair, "harness-wp-")
    if _wp_ok:
        def _wp_common(d):
            out = git(d, "rev-parse", "--git-common-dir", prefix=("git",),
                      timeout=10)
            return os.path.realpath(os.path.join(d, out.strip()))

        def _wp_running(d):
            with open(os.path.join(d, _wp["manifest_rel"]), "r",
                      encoding="utf-8") as fh:
                return [p["id"] for p in json.load(fh)["phases"]
                        if p["status"] == "in_progress"]
        check("wp1 worktree_pair builds ONE repository with a linked worktree "
              "beside it - the same git common dir, two different toplevels",
              _wp_common(_wp["main"]) == _wp_common(_wp["wt"])
              and _wp["main"] != _wp["wt"]
              and not _wp["wt"].startswith(_wp["main"] + os.sep))
        check("wp2 ...and the two trees run DIFFERENT phases, so a verdict "
              "read off the wrong tree names the wrong phase: %r"
              % ((_wp_running(_wp["main"]), _wp_running(_wp["wt"])),),
              _wp_running(_wp["main"]) == ["P41"]
              and _wp_running(_wp["wt"]) == ["P48"])
    else:
        check("wp1 worktree_pair builds its fixture (%s)" % (_wp,), False)


# A suite staged through `staged_main`, written into a fixture and run for real.
# `a-block` sleeps first, so a runner that replayed blocks in the order they
# FINISHED would print `y1` before `x1`; each block's label carries the temp
# directory its process saw, which is how the cases read that each child had one
# of its own.
_STAGED_SUITE = '''import os, sys, tempfile, time
sys.path.insert(0, %(tests)r)
import _harness


def _a_cases(check):
    time.sleep(0.5)
    check("x1 first of a", True)
    check("x2 second of a tmp=" + tempfile.gettempdir(), True)


def _b_cases(check):
    check("y1 only of b tmp=" + tempfile.gettempdir(), True)
%(more)s

STAGES = (("a-block", "_a_cases"), ("b-block", "_b_cases")%(rows)s)

if __name__ == "__main__":
    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, globals(),
                                          "harness-staged-run-"))
'''
# The same suite with the faults a staged run must report: `z1` claimed from a
# line in each of two blocks, a block slower than the timeout `sr11` hands it,
# and a `_c_cases` no row reaches.
_STAGED_FAULTS = {
    "more": '''

def _dup_cases(check):
    check("z1 claimed here", True)


def _dup_again_cases(check):
    check("z1 and claimed here too", True)


def _slow_cases(check):
    time.sleep(3)
    check("w1 too late to count", True)


def _c_cases(check):
    check("c1 never staged", True)
''',
    "rows": ', ("d-block", "_dup_cases"), ("e-block", "_dup_again_cases"), '
            '("s-block", "_slow_cases")',
}

# Five blocks, each one case: wider than the pool a four-slot sweep grants.
_STAGED_WIDE = {
    "more": '''

def _p_cases(check):
    check("p1 only of p", True)


def _q_cases(check):
    check("q1 only of q", True)


def _r_cases(check):
    check("r1 only of r", True)
''',
    "rows": ', ("p-block", "_p_cases"), ("q-block", "_q_cases"), '
            '("r-block", "_r_cases")',
}


def _load_sweep():
    """`tools/sweep-selftests.py` as a module: the runner that schedules a
    staged suite's blocks, loaded by path because its name is not an
    identifier."""
    import importlib.util
    path = os.path.join(_output.REPO_ROOT, "tools", "sweep-selftests.py")
    spec = importlib.util.spec_from_file_location("harness_sweep_selftests", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _stage_runner_cases(check):
    """The runner a staged suite hands its `__main__` to, driven over a fixture
    suite run as a real command - replay order, isolation and every fault it
    must name."""
    import subprocess
    check("sr1 flag_values reads every value after the flag, in order, and not "
          "a flag that ends the list: %r"
          % (flag_values(["--stage", "a", "--x", "--stage", "b", "--stage"],
                         "--stage"),),
          flag_values(["--stage", "a", "--x", "--stage", "b", "--stage"],
                      "--stage") == ["a", "b"])
    check("sr2 stream_text turns the bytes a timeout hands back into text, and "
          "nothing captured into an empty string rather than None",
          stream_text(b"caf\xc3\xa9") == u"caf\xe9" and stream_text(None) == ""
          and stream_text("x") == "x")
    check("sr2b ...and bytes a timed-out child wrote with CRLF line ends read "
          "as LF, as a child that finished does, so the replay of a block "
          "that timed out is counted the same way: %r"
          % (stream_text(b"one\r\ntwo\r\n"),),
          stream_text(b"one\r\ntwo\r\n") == "one\ntwo\n")

    twin = ("def _a_cases(check):\n    _b_cases(check)\n\n\n"
            "def _b_cases(check):\n    pass\n\n\n"
            "def _c_cases(check):\n    pass\n")
    clean = stage_faults(twin, (("a", "_a_cases"), ("c", "_c_cases")))
    lifted = stage_faults(twin, (("a", "_a_cases"), ("b", "_b_cases")))
    check("sr3 stage_faults adds no case for a table running every block once - "
          "a clean suite's case list is the one it had unstaged: %r" % (clean,),
          clean == [])
    check("sr3b ...and for a block lifted into a row while its caller still "
          "calls it, and a block no row reaches, one failing case each naming "
          "the block: %r" % (lifted,),
          [(ok, "_b_cases" in lab, "_c_cases" in lab) for lab, ok, _d in lifted]
          == [(False, False, True), (False, True, False)])

    # Read off the source, so it holds whichever blocks a run reached: `k1`
    # is written in two blocks, and `k5` in one block and in a helper only
    # the other block calls - the two faults here. `k2` is one line two
    # blocks reach through a helper - one authored site; `k3` is two lines
    # of ONE block, which every run of that block reads at runtime; `k4`'s
    # first spelling is built when the case runs, so no source reading can
    # name it - each is the direction a reading that over-fires would fail.
    ids_src = ("def _a_cases(check):\n"
               "    check('k1 in a', True)\n"
               "    _shared(check)\n"
               "    check('k3 first', True)\n"
               "    check('k3 again in a', True)\n"
               "    check('k%d built' % (4,), True)\n"
               "    check('k5 in a', True)\n\n\n"
               "def _b_cases(check):\n"
               "    check('k1 in b too %r' % (1,), True)\n"
               "    _shared(check)\n"
               "    check('k4 literal', True)\n"
               "    _only_b(check)\n\n\n"
               "def _shared(check):\n"
               "    check('k2 shared helper', True)\n\n\n"
               "def _only_b(check):\n"
               "    check('k5 through a helper of b', True)\n")
    cross = stage_faults(ids_src, (("a", "_a_cases"), ("b", "_b_cases")))
    check("sr3c stage_faults reads a case id written in two BLOCKS off the "
          "source, through the helpers a block calls - one failing case per "
          "id, naming each line and its block - and no case for one line two "
          "blocks share, two lines of one block, or an id built at runtime: "
          "%r" % (cross,),
          [(lab.split(" - ")[0], ok) for lab, ok, _d in cross]
          == [("DUPLICATE CASE ID `k1` ACROSS BLOCKS", False),
              ("DUPLICATE CASE ID `k5` ACROSS BLOCKS", False)]
          and "line 2 (a), line 11 (b)," in cross[0][0]
          and "line 7 (a), line 22 (b)," in cross[1][0])

    # The other spellings of a written id, and the two over-reaches. `k6` is
    # spelled through `.format` in one block and `k7` through `label=`, each
    # beside a plain literal in the other block - a reading that skips either
    # spelling sees one site and is quiet. `k8` is written on both arms of an
    # `if`/`else` in one helper both blocks call: one site, whichever arm a
    # machine takes. `k9` is written in block a and in two helpers NOTHING
    # calls: block b calls a parameter of its own that shares one helper's
    # name, and puts the other helper in a list - a reach that followed every
    # name, or a called name it binds itself, would hand one to b. `k10` is the
    # direction a reach narrowed too far fails: a helper handed to a call as
    # an argument is still reached.
    more_src = ("def _a_cases(check):\n"
                "    check('k6 {} in a'.format(1), True)\n"
                "    check(label='k7 in a', cond=True)\n"
                "    _branchy(check, True)\n"
                "    check('k9 in a', True)\n"
                "    check('k10 in a', True)\n\n\n"
                "def _b_cases(check, _k9_helper=None):\n"
                "    check('k6 in b', True)\n"
                "    check('k7 in b', True)\n"
                "    _branchy(check, False)\n"
                "    kept = [_unused]\n"
                "    if _k9_helper is not None:\n"
                "        _k9_helper(check)\n"
                "    stage(check, 'x', _handed)\n\n\n"
                "def _branchy(check, posix):\n"
                "    if posix:\n"
                "        check('k8 posix', True)\n"
                "    else:\n"
                "        check('k8 win', True)\n\n\n"
                "def _k9_helper(check):\n"
                "    check('k9 in a helper nothing calls', True)\n\n\n"
                "def _unused(check):\n"
                "    check('k9 in another helper nothing calls', True)\n\n\n"
                "def _handed(check):\n"
                "    check('k10 handed to a call', True)\n")
    more = cross_block_ids(more_src, (("a", "_a_cases"), ("b", "_b_cases")))
    check("sr3d a written id is read through `.format` on a literal and through "
          "the `label=` keyword; two lines of one helper are one site, so an "
          "`if`/`else` both blocks reach is no duplicate; a name a block binds "
          "itself, or only puts in a list, reaches nothing - while a helper "
          "handed to a call is still reached: %r" % (more,),
          [lab.split(" - ")[0] for lab, _ok, _d in more]
          == ["DUPLICATE CASE ID `k10` ACROSS BLOCKS",
              "DUPLICATE CASE ID `k6` ACROSS BLOCKS",
              "DUPLICATE CASE ID `k7` ACROSS BLOCKS"]
          and all(ok is False for _lab, ok, _d in more))
    unplaced = stage_faults(more_src, (("a", "_a_cases"), ("b", "_b_cases")))
    placed = unplaced_cases(ids_src, (("a", "_a_cases"), ("b", "_b_cases")))
    check("sr3e a function holding a case that no row reaches is one failing "
          "case of the full run naming it - the helper a block only binds as "
          "its own parameter and the one it only puts in a list - while the "
          "helpers a block calls or hands to a call are placed, and a suite "
          "whose every case is reached adds none: %r %r" % (unplaced, placed),
          sorted(lab.split(" holds ")[0] for lab, _ok, _d in unplaced
                 if lab.startswith("CASES IN NO BLOCK"))
          == ["CASES IN NO BLOCK - _k9_helper", "CASES IN NO BLOCK - _unused"]
          and all(ok is False for _lab, ok, _d in unplaced)
          and placed == [])

    work = fixture_root("harness-staged-")
    good = os.path.join(work, "good_suite.py")
    bad = os.path.join(work, "bad_suite.py")
    with open(good, "w", encoding="utf-8") as fh:
        fh.write(_STAGED_SUITE % {"tests": TESTS_DIR, "more": "", "rows": ""})
    with open(bad, "w", encoding="utf-8") as fh:
        fh.write(_STAGED_SUITE % dict(_STAGED_FAULTS, tests=TESTS_DIR))

    def suite(path, *args):
        done = subprocess.run([sys.executable, path] + list(args),
                              capture_output=True, text=True, errors="replace",
                              stdin=subprocess.DEVNULL, timeout=120)
        return done.returncode, done.stdout, done.stderr

    code, out, _err = suite(good, "--selftest")
    order = [line.split()[1] for line in out.splitlines()
             if line.startswith(("PASS ", "FAIL "))]
    check("sr4 a full run starts a child per block and replays their cases in "
          "`STAGES` order, not the order the blocks finished in: exit %r, %r"
          % (code, order),
          code == 0 and order == ["x1", "x2", "y1"]
          and out.rstrip().endswith("ALL PASS: 3/3 cases " + "passed"))
    # TO THE END OF THE LINE, not to the first space: the label ends on the
    # temp directory, and a temp directory may hold a space.
    tmps = re.findall(r"tmp=(.+?)\s*$", out, re.M)
    check("sr5 each child ran with a temp directory of its own, so a block "
          "reading the temp listing cannot see a sibling's scratch: %r" % (tmps,),
          len(tmps) == 2 and tmps[0] != tmps[1]
          and tmps[0].endswith("a-block.tmp") and tmps[1].endswith("b-block.tmp"))
    code, out, _err = suite(good, "--selftest", "--stage", "b-block")
    order = [line.split()[1] for line in out.splitlines()
             if line.startswith(("PASS ", "FAIL "))]
    check("sr6 `--stage LABEL` runs the named block alone, in this process, for "
          "a red-first proof: exit %r, %r" % (code, order),
          code == 0 and order == ["y1"] and "b-block.tmp" not in out)
    code, out, err = suite(good, "--no-such-flag")
    check("sr7 anything but `--selftest` is a usage error, exit 2, naming the "
          "suite: exit %r, %r" % (code, err),
          code == 2 and "good_suite.py --selftest" in err and out == "")

    code, out, _err = suite(bad, "--selftest")
    check("sr8 a case id claimed from a line in each of two blocks is a "
          "duplicate in the replayed run, read off the call sites the children "
          "recorded: exit %r, %r" % (code, out[-600:]),
          code == 1 and "DUPLICATE CASE ID `z1`" in out
          and "bad_suite.py" in out)
    check("sr9 ...and a block no `STAGES` row reaches fails the full run by "
          "name, where a green tally over the other blocks would read complete: "
          "%r" % (out[-600:],),
          "STAGED BLOCKS NEVER RUN" in out and "['_c_cases']" in out)

    seen = []

    def keep(label, cond, detail=""):
        seen.append(("%s" % (label,), bool(cond), str(detail)))
    run_stages(keep, good, ["no-such-block"], "harness-staged-none-")
    check("sr10 a block whose process writes no case is ONE failing case naming "
          "it, not a quiet zero: %r" % (seen,),
          len(seen) == 1 and not seen[0][1]
          and seen[0][0].startswith("no-such-block DID NOT REPORT")
          and "no case at all" in seen[0][2])
    del seen[:]
    run_stages(keep, bad, ["s-block"], "harness-staged-slow-", timeout=1)
    check("sr11 a block that outlasts its timeout is ONE failing case naming "
          "it and the timeout, not the whole file timing out: %r" % (seen,),
          len(seen) == 1 and not seen[0][1]
          and seen[0][0].startswith("s-block DID NOT REPORT")
          and "did not finish within 1s" in seen[0][2])

    alone = dict((c, stage_workers(c, {})) for c in (1, 2, 4, 8, 12, 64))
    granted = dict((g, stage_workers(64, {STAGE_GRANT_VAR: g}))
                   for g in ("1", "3", "64"))
    unread = [stage_workers(4, {STAGE_GRANT_VAR: g}) for g in ("0", "x", "")]
    check("sr12 the block pool is what the sweep GRANTED when a sweep runs the "
          "suite - its slots, capped at `STAGE_WORKERS`, whatever the machine "
          "holds - and with no grant the machine's cores, at least two and at "
          "most `STAGE_WORKERS`; a grant that is not a positive count is no "
          "grant: %r %r %r" % (granted, alone, unread),
          granted == {"1": 1, "3": 3, "64": STAGE_WORKERS}
          and alone == {1: 2, 2: 2, 4: 4, 8: STAGE_WORKERS, 12: STAGE_WORKERS,
                        64: STAGE_WORKERS}
          and unread == [4, 4, 4])
    timeouts = [stage_timeout({}), stage_timeout({FILE_TIMEOUT_VAR: "600"}),
                stage_timeout({FILE_TIMEOUT_VAR: "nope"})]
    check("sr12b a block's timeout sits under the file timeout the sweep "
          "handed the suite, so a block that hangs is still named before the "
          "whole file is killed; with none handed it is `STAGE_TIMEOUT`: %r"
          % (timeouts,),
          timeouts == [STAGE_TIMEOUT, 600 - STAGE_TIMEOUT_MARGIN, STAGE_TIMEOUT])

    # THE WIRING, THROUGH THE SWEEP THAT SCHEDULES BLOCKS. A suite with five
    # blocks is run by the sweep itself on a four-slot budget: the sweep reads
    # its `STAGES` table, runs each block as a job of its own and then the
    # replay, so the suite's own pool never starts - its line is absent - and
    # the replay's line counts every block.
    wide = os.path.join(work, "wide_suite.py")
    with open(wide, "w", encoding="utf-8") as fh:
        fh.write(_STAGED_SUITE % dict(_STAGED_WIDE, tests=TESTS_DIR))
    sweeper = _load_sweep()
    rows = sweeper.sweep(["wide_suite.py"], jobs=4, repo=work, costs={})
    out = rows[0].get("output") or ""
    pools = re.findall(r"^stage pool: (\d+) of (\d+) blocks at once", out, re.M)
    order = [line.split()[1] for line in out.splitlines()
             if line.startswith(("PASS ", "FAIL "))]
    tmps = re.findall(r"tmp=(.+?)\s*$", out, re.M)
    check("sr13 a staged suite run BY THE SWEEP has its blocks run as the "
          "sweep's own jobs, one slot each, and replayed in `STAGES` order - "
          "its own pool never starts, and each block had a temp directory of "
          "its own: ok %r, blocks %r, slots %r, pools %r, order %r, tmps %r"
          % (rows[0].get("ok"), rows[0].get("blocks"), rows[0].get("grant"),
             pools, order, tmps),
          rows[0].get("ok") is True and rows[0].get("blocks") == 5
          and rows[0].get("grant") == 1 and pools == []
          and out.count(REPLAY_LINE % (5,)) == 1
          and order == ["x1", "x2", "y1", "p1", "q1", "r1"]
          and len(tmps) == 2 and tmps[0] != tmps[1])

    # THE REPLAY, DRIVEN DIRECTLY: the blocks run as `--cases-to` children the
    # way the sweep starts them, then the list handed to `--replay` in an order
    # that is not `STAGES` order, with a block missing, a stray, and a block
    # that never finished - each a fault the replay must name by itself.
    def block_child(label):
        path = os.path.join(work, "%s.cases.json" % (label,))
        code, out, _err = suite(good, "--selftest", "--stage", label,
                                "--cases-to", path)
        return {"label": label, "cases": path, "code": code, "out": out,
                "why": ""}

    def replay(entries):
        path = os.path.join(work, "replay-%d.json" % (len(entries),))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(entries, fh)
        return suite(good, "--selftest", "--replay", path)
    a_entry, b_entry = block_child("a-block"), block_child("b-block")
    code, out, _err = replay([b_entry, a_entry])
    order = [line.split()[1] for line in out.splitlines()
             if line.startswith(("PASS ", "FAIL "))]
    check("sr14 `--replay` prints the cases the sweep's block runs wrote, in "
          "`STAGES` order whatever order the list holds them in, with a full "
          "run's tally and exit code: exit %r, %r" % (code, order),
          code == 0 and order == ["x1", "x2", "y1"]
          and out.count(REPLAY_LINE % (2,)) == 1
          and out.rstrip().endswith("ALL PASS: 3/3 cases " + "passed"))
    code, out, _err = replay([a_entry, dict(b_entry, label="stray-block")])
    fails = [line for line in out.splitlines() if line.startswith("FAIL ")]
    check("sr15 ...and a staged block the list does not carry is ONE failing "
          "case naming it and saying the sweep ran no block by its label, and a "
          "block the list carries that `STAGES` does not name is one more - "
          "neither reads as passed: exit %r, %r" % (code, fails),
          code == 1 and len(fails) == 2
          and fails[0].startswith("FAIL b-block DID NOT REPORT")
          and "ran no block by this label" in out
          and fails[1].startswith("FAIL stray-block RAN BUT IS NOT STAGED")
          and out.count("PASS x1 ") == 1 and "PASS y1 " not in out)
    code, out, _err = replay([a_entry, dict(b_entry, code=None, out="",
                                            why="did not finish within 7s")])
    fails = [line for line in out.splitlines() if line.startswith("FAIL ")]
    check("sr16 ...a block the sweep killed is ONE failing case carrying why, "
          "and its cases file is not read even when one is there: exit %r, %r"
          % (code, fails),
          code == 1 and len(fails) == 1
          and fails[0].startswith("FAIL b-block DID NOT REPORT")
          and "did not finish within 7s" in out and "PASS y1 " not in out)
    unread = os.path.join(work, "no-such-list.json")
    code, out, _err = suite(good, "--selftest", "--replay", unread)
    check("sr17 ...and a list that cannot be read is a failing run saying so, "
          "never an empty green one: exit %r, %r" % (code, out[-300:]),
          code == 1 and "REPLAY READ NOTHING" in out
          and "0/1 cases " + "passed" in out)
    # The second run of `b-block` carries a failing exit and no cases file: a
    # replay that kept only the first entry, silently, reads the suite green.
    # sr14 is the other direction - a list naming each block once replays
    # with no failing case at all.
    code, out, _err = replay([a_entry, b_entry,
                              dict(b_entry, cases=unread, code=1)])
    fails = [line for line in out.splitlines() if line.startswith("FAIL ")]
    check("sr18 ...and a block the list carries twice is ONE failing case "
          "naming it and how many times it ran, while each case of it is "
          "still replayed once: exit %r, %r" % (code, fails),
          code == 1 and len(fails) == 1
          and fails[0].startswith("FAIL b-block RAN 2 TIMES")
          and out.count("PASS y1 ") == 1 and out.count("PASS x1 ") == 1)
    # A part of a sharded sweep ran `a-block` and was told `b-block` ran in
    # another part: green over its own cases, the other block's neither run
    # nor read as missing - the shape sr15 reports as a failure when the
    # list does not say where `b-block` went.
    code, out, _err = replay([a_entry, {"label": "b-block",
                                        "elsewhere": "another part"}])
    fails = [line for line in out.splitlines() if line.startswith("FAIL ")]
    check("sr20 ...and a block the list names as run in another part of a "
          "sharded sweep is neither replayed nor failed here, the part's own "
          "blocks replay green, and the pool line counts both: exit %r, %r"
          % (code, out[-400:]),
          code == 0 and fails == [] and out.count("PASS x1 ") == 1
          and "PASS y1 " not in out
          and out.count(REPLAY_PART_LINE % (1, 2, 1)) == 1
          and REPLAY_LINE % (1,) not in out)
    # A sweep whose `--blocks` chose `a-block` alone: `b-block` is not run
    # anywhere, and the line says so rather than pointing at another part.
    code, out, _err = replay([a_entry, {"label": "b-block",
                                        "elsewhere": NOT_CHOSEN}])
    fails = [line for line in out.splitlines() if line.startswith("FAIL ")]
    check("sr20b ...and a block the sweep's --blocks did not choose is neither "
          "replayed nor failed, and the pool line says it did not run, never "
          "that another part ran it: exit %r, %r" % (code, out[-400:]),
          code == 0 and fails == [] and out.count("PASS x1 ") == 1
          and out.count(REPLAY_CHOSEN_LINE % (1, 2, 1)) == 1
          and REPLAY_PART_LINE % (1, 2, 1) not in out)
    # The part that ran `d-block` alone: `e-block`, the other block claiming
    # `z1`, ran in another part, so no call site this replay collects names
    # it twice - the source does.
    d_path = os.path.join(work, "d-block.cases.json")
    suite(bad, "--selftest", "--stage", "d-block", "--cases-to", d_path)
    d_list = os.path.join(work, "replay-part-dup.json")
    with open(d_list, "w", encoding="utf-8") as fh:
        json.dump([{"label": "d-block", "cases": d_path, "code": 0, "out": "",
                    "why": ""}]
                  + [{"label": lab, "elsewhere": "another part"}
                     for lab in ("a-block", "b-block", "e-block", "s-block")],
                  fh)
    code, out, _err = suite(bad, "--selftest", "--replay", d_list)
    check("sr21 ...and a part that ran only one of two blocks claiming one case "
          "id still fails it by name, so a sharded sweep checks every suite "
          "whichever blocks each part ran: exit %r, %r" % (code, out[-700:]),
          code == 1 and out.count(REPLAY_PART_LINE % (1, 5, 4)) == 1
          and out.count("DUPLICATE CASE ID `z1` ACROSS BLOCKS") == 1
          and "(d-block)" in out and "(e-block)" in out)

    # A block's output reaches the replay as text the sweep decoded, and the
    # replay prints it to a stream in the child's own codec - strict cp1252 on a
    # Windows pipe. The fixture text carries one character cp1252 holds and two
    # it does not (an arrow, and the U+FFFD a cp1252 byte decodes to as UTF-8),
    # so a replay that writes it strictly raises before a single case prints.
    told = u"café → � printed by a passing block\n"
    listed = os.path.join(work, "replay-legacy.json")
    with open(listed, "w", encoding="utf-8") as fh:
        json.dump([dict(a_entry, out=told + a_entry["out"]), b_entry], fh)
    legacy = subprocess.run(
        [sys.executable, good, "--selftest", "--replay", listed],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
        env=dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0"),
        timeout=120)
    shown = legacy.stdout.decode("cp1252", "replace")
    order = [line.split()[1] for line in shown.splitlines()
             if line.startswith(("PASS ", "FAIL "))]
    told_lines = [line for line in shown.splitlines()
                  if line.endswith("printed by a passing block")]
    check("sr19 a block that printed text a strict cp1252 stdout cannot encode "
          "replays green there, every case and the exact tally kept, and the "
          "block's own line still printed once: exit %r, %r, %r, %r"
          % (legacy.returncode, order, told_lines,
             legacy.stderr.decode("cp1252", "replace")[-300:]),
          legacy.returncode == 0 and order == ["x1", "x2", "y1"]
          and shown.rstrip().endswith("ALL PASS: 3/3 cases " + "passed")
          and len(told_lines) == 1 and told_lines[0].startswith(u"café "))
    # sr19b's second half is the direction a helper that escaped every
    # non-ASCII character would fail: a codec that spells the text keeps it.
    import io
    spelled = [encodable(told, io.TextIOWrapper(io.BytesIO(), encoding=enc))
               for enc in ("cp1252", "utf-8")]
    check("sr19b encodable escapes only what the stream's codec cannot spell - "
          "cp1252 keeps the e-acute and escapes the arrow and U+FFFD, UTF-8 "
          "keeps all three: %r" % (spelled,),
          spelled == [u"café \\u2192 \\ufffd printed by a passing block\n",
                      told])
    # The report's own lines are the other half: a FAILING replayed case
    # prints its detail, and a detail is text the block's process wrote. The
    # cases file below is the shape `--cases-to` writes, with `y1` failing on
    # a detail cp1252 cannot spell - a report printed strictly raises before
    # the tally, so the run ends on a traceback and no count at all.
    failed_cases = os.path.join(work, "b-block.failing.cases.json")
    with open(failed_cases, "w", encoding="utf-8") as fh:
        json.dump({"cases": [["y1 only of b", False, told.strip()]],
                   "sites": {}}, fh)
    failing_list = os.path.join(work, "replay-legacy-failing.json")
    with open(failing_list, "w", encoding="utf-8") as fh:
        json.dump([a_entry, dict(b_entry, cases=failed_cases, code=1)], fh)
    legacy = subprocess.run(
        [sys.executable, good, "--selftest", "--replay", failing_list],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
        env=dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0"),
        timeout=120)
    shown = legacy.stdout.decode("cp1252", "replace")
    fails = [line for line in shown.splitlines() if line.startswith("FAIL ")]
    check("sr19c ...and a replayed case that FAILS on a detail a strict cp1252 "
          "stdout cannot encode still prints its FAIL line, escaped, and the "
          "exact tally: exit %r, %r, %r"
          % (legacy.returncode, fails,
             legacy.stderr.decode("cp1252", "replace")[-300:]),
          legacy.returncode == 1
          and fails == [u"FAIL y1 only of b (café \\u2192 \\ufffd printed by a "
                        u"passing block)"]
          and shown.rstrip().endswith("SELFTEST FAILED: 2/3 cases " + "passed"))


# A suite that pushes to a local bare repository with BARE git, no fixture prefix,
# and reports what its git did. The push is traced and every housekeeping spawn
# counted off git's own `run_command:` line, on the client and on the receive-pack
# side alike - one trace file, because receive-pack inherits `GIT_TRACE`. `deny`
# is the same push with the runner's global file swapped for one that only keeps
# maintenance in the FOREGROUND, so the one run it is expected to start is finished
# before its repository is removed; a detached one would outlive the fixture.
_PUSH_SUITE = r'''
import json, os, shutil, subprocess, sys, tempfile


def push(env, own_global):
    root = tempfile.mkdtemp(prefix="rp-")
    remote = os.path.join(root, "remote.git")
    wt = os.path.join(root, "wt")
    trace = os.path.join(root, "trace")
    git = ["git", "-c", "user.name=Fixture", "-c",
           "user.email=fixture@fixture.invalid", "-c", "commit.gpgsign=false"]
    try:
        if own_global is not None:
            env = dict(env, GIT_CONFIG_GLOBAL=os.path.join(root, "global"))
            with open(env["GIT_CONFIG_GLOBAL"], "w") as fh:
                fh.write(own_global)
        subprocess.run(["git", "init", "-q", "--bare", remote], env=env, check=True)
        subprocess.run(["git", "init", "-q", wt], env=env, check=True)
        with open(os.path.join(wt, "a"), "w") as fh:
            fh.write("a")
        subprocess.run(git + ["-C", wt, "add", "a"], env=env, check=True)
        subprocess.run(git + ["-C", wt, "commit", "-qm", "a"], env=env, check=True)
        subprocess.run(git + ["-C", wt, "push", "-q", remote, "HEAD:refs/heads/main"],
                       env=dict(env, GIT_TRACE=trace), check=True)
        with open(trace, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
        return {"receive": sum(1 for ln in lines if "receive-pack" in ln),
                "spawns": sum(1 for ln in lines
                              if "run_command: git maintenance run" in ln
                              or "run_command: git gc --auto" in ln)}
    finally:
        shutil.rmtree(root, ignore_errors=True)


env = dict(os.environ)
autogc = subprocess.run(["git", "config", "--global", "--get", "receive.autogc"],
                        stdout=subprocess.PIPE, env=env)
sys.stdout.write("PUSH=" + json.dumps({
    "global": env.get("GIT_CONFIG_GLOBAL"),
    "cwd": os.getcwd(),
    "home": env.get("HOME"),
    "autogc": autogc.stdout.decode("utf-8", "replace").strip(),
    "with": push(env, None),
    "deny": push(env, "[maintenance]\n\tautoDetach = false\n")}) + "\n")
'''


def _inside(path, root):
    """True when `path` is `root` or sits anywhere under it, both resolved."""
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _receive_pack_cases(check):
    """A local push under the sweep's own environment: the git process the
    runner's `GIT_CONFIG_COUNT` set cannot reach, because git's local transport
    drops that protocol before it starts receive-pack."""
    work = fixture_root("harness-push-")
    with open(os.path.join(work, "push_suite"), "w", encoding="utf-8") as fh:
        fh.write(_PUSH_SUITE)
    ran = _load_sweep().run_one("push_suite", repo=work, timeout=120)
    seen = {}
    for line in (ran.get("output") or "").splitlines():
        if line.startswith("PUSH="):
            seen = json.loads(line[len("PUSH="):])
    shown = seen or (ran.get("output") or "")[-600:]
    held = seen.get("global")
    outside = (bool(held) and not _inside(held, seen.get("cwd") or "")
               and not _inside(held, seen.get("home") or ""))
    check("Close the gap or name it (rp1 the gap closed: a traced `git push` to a "
          "local bare repository, from a suite calling bare git under the sweep's "
          "own environment, reaches receive-pack and spawns NO maintenance there - "
          "the runner's `GIT_CONFIG_GLOBAL` file, which sits outside both watched "
          "directories, is what reaches it, and the child's git reads "
          "receive.autogc=false back from it): %r" % (shown,),
          ran.get("code") == 0 and bool(seen) and outside
          and seen.get("autogc") == "false"
          and (seen.get("with") or {}).get("receive", 0) > 0
          and (seen.get("with") or {}).get("spawns") == 0)
    # rp2 IS THE SECOND DIRECTION of rp1: a trace receive-pack never writes to, or
    # a match string git never prints, reads zero spawns under any environment.
    # The same push without the runner's global file must spawn exactly one.
    check("rp2 ...while the same push with the runner's global file swapped for one "
          "that only keeps maintenance in the foreground spawns exactly one on the "
          "receive-pack side, so rp1's zero is a count that could have been "
          "otherwise: %r" % (shown,),
          ran.get("code") == 0 and bool(seen)
          and (seen.get("deny") or {}).get("receive", 0) > 0
          and (seen.get("deny") or {}).get("spawns") == 1)


_IN_PROCESS_STUB = (
    "import os, sys\n"
    "os.environ['AUDIT_IP_PROBE'] = 'set by the stub'\n"
    "os.chdir(%r)\n"
    "print('argv=%%s cwd=%%s given=%%s' %% (sys.argv[1:], os.getcwd(),\n"
    "                                     os.environ.get('AUDIT_IP_GIVEN')))\n"
    "sys.exit(int(sys.argv[1]) if sys.argv[1].isdigit() else sys.argv[1])\n")

# Every way out a script has, each after it has moved what the runner swaps:
# the cwd, the environment, argv and the import path. `raise` is an escape a
# process turns into status 1 and a traceback; the three `exit-*` modes are
# the three shapes `SystemExit.code` takes; `swap-streams` replaces all three
# std stream objects with its own before it exits; `stdin-*` read what the
# runner handed them, as bytes and as text; `env-seen` prints two variables.
# A script ending in a `__main__` block whose answer comes from its body, so a
# `before_main` that reroutes the body's function shows in what it prints.
_IN_PROCESS_GUARDED = (
    "def said():\n"
    "    return 'from the body'\n"
    "\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    print(said())\n")

_IN_PROCESS_WAYS_OUT = (
    "import io, os, sys\n"
    "mode = sys.argv[1]\n"
    "if mode == 'stdin-bytes':\n"
    "    got = sys.stdin.buffer.read()\n"
    "    sys.stdout.write('%%s %%s\\n' %% (type(got).__name__, ascii(got)))\n"
    "    sys.exit(0)\n"
    "if mode == 'env-seen':\n"
    "    sys.stdout.write('%%s %%s\\n' %% (os.environ.get('AUDIT_IP_OUTER'),\n"
    "                                    os.environ.get('AUDIT_IP_GIVEN')))\n"
    "    sys.exit(0)\n"
    "if mode == 'stdin-text':\n"
    "    got = sys.stdin.read()\n"
    "    sys.stdout.write('%%s %%s\\n' %% (type(got).__name__, ascii(got)))\n"
    "    sys.exit(0)\n"
    "print('main' if __name__ == '__main__' else 'imported as %%s' %% __name__)\n"
    "os.environ['AUDIT_IP_PROBE'] = 'set by the stub'\n"
    "os.chdir(%r)\n"
    "sys.argv.append('appended')\n"
    "sys.path.insert(0, os.getcwd())\n"
    "if mode == 'swap-streams':\n"
    "    sys.stdout.flush()\n"
    "    sys.stdin = io.TextIOWrapper(io.BytesIO(b''))\n"
    "    sys.stdout = io.TextIOWrapper(io.BytesIO())\n"
    "    sys.stderr = io.TextIOWrapper(io.BytesIO())\n"
    "    sys.exit(0)\n"
    "if mode == 'raise':\n"
    "    raise RuntimeError('boom from the stub')\n"
    "if mode == 'exit-none':\n"
    "    sys.exit()\n"
    "if mode == 'exit-int':\n"
    "    sys.exit(4)\n"
    "if mode == 'exit-str':\n"
    "    sys.exit('said on the way out')\n")


def _last_line(raw):
    """The last non-blank line of captured bytes, as a one-item list (empty
    when there is none) - where a traceback names its exception."""
    return raw.rstrip().splitlines()[-1:]


def _process_state():
    """What a script run in this interpreter could leave behind, by name -
    the stream OBJECTS, not their text, since a script that swaps a stream
    and is not undone leaves this suite printing into the script's buffer."""
    return {"cwd": os.getcwd(), "argv": list(sys.argv),
            "environment": dict(os.environ), "import path": list(sys.path),
            "stdin": sys.stdin, "stdout": sys.stdout, "stderr": sys.stderr}


def _in_process_runner_cases(check):
    """`run_script_in_process` gives a script the argv, working directory and
    environment a process of its own would see, reads `sys.exit` and an escape
    the way the interpreter turns them into a status, hands stdin as the bytes
    a process would read, and leaves none of the script's own changes behind
    in this interpreter."""
    where = os.path.realpath(fixture_root("harness-in-process-"))
    try:
        away = os.path.join(where, "elsewhere")
        os.mkdir(away)
        stub = os.path.join(where, "stub.py")
        with open(stub, "w", encoding="utf-8") as fh:
            fh.write(_IN_PROCESS_STUB % (away,))
        before = _process_state()
        runs, leaked = [], []
        for arg in ("x", "3", "0"):
            code, out, err = run_script_in_process(
                stub, [arg, "--flag"], where, env={"AUDIT_IP_GIVEN": "handed"})
            runs.append((code, out.decode("utf-8"), err.decode("utf-8")))
            after = _process_state()
            leaked.extend("%s after sys.exit(%r)" % (name, arg)
                          for name in sorted(before) if before[name] != after[name])
        check("ip1 a script run in this process changes no cwd, argv, "
              "environment or import path that outlives it, whichever way it "
              "exits: %r" % (leaked,),
              leaked == [] and "AUDIT_IP_PROBE" not in os.environ
              and "AUDIT_IP_GIVEN" not in os.environ)
        check("ip2 the script saw its own argv, the environment it was handed "
              "and the cwd it moved to: %r" % ([r[1] for r in runs],),
              [r[1].replace("\r\n", "\n") for r in runs] == [
                  "argv=%r cwd=%s given=handed\n" % ([a, "--flag"], away)
                  for a in ("x", "3", "0")])
        check("ip3 sys.exit('x') is status 1 with 'x' on stderr, sys.exit(3) is "
              "3, sys.exit(0) is 0 with nothing on stderr: %r"
              % ([(r[0], r[2]) for r in runs],),
              [(r[0], r[2].replace("\r\n", "\n")) for r in runs]
              == [(1, "x\n"), (3, ""), (0, "")])

        ways = os.path.join(where, "ways_out.py")
        with open(ways, "w", encoding="utf-8") as fh:
            fh.write(_IN_PROCESS_WAYS_OUT % (away,))
        env = dict(os.environ, AUDIT_IP_GIVEN="handed")
        modes = ("raise", "exit-none", "exit-int", "exit-str", "swap-streams")
        seen, real, leaked = {}, {}, []
        for mode in modes:
            seen[mode] = attempt(run_script_in_process, ways, [mode], where,
                                 env=env)[1]
            after = _process_state()
            leaked.extend("%s after %s" % (name, mode)
                          for name in sorted(before) if before[name] != after[name])
            ran = subprocess.run([sys.executable, ways, mode], cwd=where, env=env,
                                 stdin=subprocess.DEVNULL, capture_output=True,
                                 timeout=60)
            real[mode] = (ran.returncode, ran.stdout, ran.stderr)
        shown = dict((m, g if not isinstance(g, tuple)
                      else (g[0], g[1][-120:], g[2][-200:]))
                     for m, g in seen.items())
        check("ip4 a script that moves argv, cwd, environment and the import "
              "path, then raises, exits by any of `SystemExit`'s three code "
              "shapes, or swaps all three std stream objects for its own, "
              "leaves none of them changed behind it - each restored in the "
              "runner's `finally`, not by the script: %r" % ((leaked, shown),),
              leaked == [] and all(isinstance(g, tuple) for g in seen.values())
              and "AUDIT_IP_PROBE" not in os.environ
              and "AUDIT_IP_GIVEN" not in os.environ)
        raised = seen["raise"] if isinstance(seen["raise"], tuple) else (None, b"", b"")
        check("ip5 an escape is what a process makes of it: status 1, what the "
              "script printed before it kept, and a traceback on stderr whose "
              "last line is the one the same script's own process ends on - "
              "not raised into the caller: %r" % ((shown.get("raise"),
                                                   real["raise"][2][-200:]),),
              raised[0] == 1 == real["raise"][0]
              and raised[1].replace(b"\r\n", b"\n") == b"main\n"
              and b"Traceback (most recent call last)" in raised[2]
              and _last_line(raised[2]) == [b"RuntimeError: boom from the stub"]
              == _last_line(real["raise"][2]))
        exits = dict((m, seen[m]) for m in modes if m != "raise")
        check("ip6 `sys.exit()` is status 0 with nothing on stderr, "
              "`sys.exit(4)` is 4, `sys.exit('...')` is 1 with the text on "
              "stderr, a script that swapped the streams still had its output "
              "read, and each is byte for byte what the same script's own "
              "process gives: %r" % ((exits, dict((m, real[m]) for m in exits)),),
              exits == dict((m, real[m]) for m in exits)
              and dict((m, (g[0], g[1].replace(b"\r\n", b"\n"),
                            g[2].replace(b"\r\n", b"\n")))
                       for m, g in exits.items() if isinstance(g, tuple))
              == {"exit-none": (0, b"main\n", b""),
                  "exit-int": (4, b"main\n", b""),
                  "exit-str": (1, b"main\n", b"said on the way out\n"),
                  "swap-streams": (0, b"main\n", b"")})
        payload = u"caf\u00e9 \u2192 done\n".encode("utf-8")
        pairs = {}
        for mode in ("stdin-bytes", "stdin-text"):
            here = attempt(run_script_in_process, ways, [mode], where,
                           stdin=payload, env=env)[1]
            real = subprocess.run([sys.executable, ways, mode], cwd=where,
                                  input=payload, env=env, capture_output=True,
                                  timeout=60)
            pairs[mode] = (here, (real.returncode, real.stdout, real.stderr))
        check("ip7 stdin is handed as the bytes a process would read - "
              "`sys.stdin.buffer` gives them back as `bytes`, unchanged, and "
              "`sys.stdin` decodes them the way the same script run as a "
              "process of its own does, under the same environment: %r" % (pairs,),
              all(isinstance(h, tuple) and h[0] == 0 and h == r
                  for h, r in pairs.values())
              and pairs["stdin-bytes"][0][1].replace(b"\r\n", b"\n")
              == ("bytes %s\n" % (ascii(payload),)).encode("ascii"))
        check("ip8 ...and after those runs too, nothing the stdin runs touched "
              "is left behind: %r" % ([n for n in sorted(before)
                                       if before[n] != _process_state()[n]],),
              before == _process_state())
        outer = os.environ.get("AUDIT_IP_OUTER")
        os.environ["AUDIT_IP_OUTER"] = "outer"
        try:
            whole = dict((k, v) for k, v in os.environ.items()
                         if k != "AUDIT_IP_OUTER")
            whole["AUDIT_IP_GIVEN"] = "handed"
            here = attempt(run_script_in_process, ways, ["env-seen"], where,
                           env=whole)[1]
            inherited = attempt(run_script_in_process, ways, ["env-seen"],
                                where)[1]
            ran = subprocess.run([sys.executable, ways, "env-seen"], cwd=where,
                                 env=whole, stdin=subprocess.DEVNULL,
                                 capture_output=True, timeout=60)
        finally:
            if outer is None:
                os.environ.pop("AUDIT_IP_OUTER", None)
            else:
                os.environ["AUDIT_IP_OUTER"] = outer
        check("ip9 `env` is the whole environment the script sees, as "
              "`subprocess.run`'s is - a variable this process holds and `env` "
              "leaves out is absent, and no `env` inherits this one: %r"
              % ((here, inherited, ran.stdout),),
              isinstance(here, tuple) and isinstance(inherited, tuple)
              and here == (ran.returncode, ran.stdout, ran.stderr)
              and here[1].replace(b"\r\n", b"\n") == b"None handed\n"
              and inherited[1].replace(b"\r\n", b"\n") == b"outer None\n")

        site = os.path.join(where, "site")
        os.mkdir(site)
        planted = dict(os.environ, PYTHONPATH=site)
        bare = attempt(run_script_in_process, ways, ["exit-int"], where,
                       env=planted)
        with open(os.path.join(site, "sitecustomize.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("pass\n")
        refused = attempt(run_script_in_process, ways, ["exit-int"], where,
                          env=planted)
        check("ip10 an `env` whose `PYTHONPATH` plants a `sitecustomize` is "
              "refused by name before anything is swapped - this interpreter "
              "is already started and would run the script without it - while "
              "the same `PYTHONPATH` with no `sitecustomize` in it runs: %r"
              % ((bare, refused),),
              bare[0] and bare[1][0] == 4
              and refused[0] is False
              and refused[1].startswith("ValueError: ")
              and os.path.join(site, "sitecustomize.py") in refused[1]
              and before == _process_state())

        guarded = os.path.join(where, "guarded.py")
        with open(guarded, "w", encoding="utf-8") as fh:
            fh.write(_IN_PROCESS_GUARDED)

        def reroute(namespace):
            namespace["said"] = lambda: "rerouted before main"
        plain = attempt(run_script_in_process, guarded, [], where)[1]
        hooked = attempt(run_script_in_process, guarded, [], where,
                         before_main=reroute)[1]
        check("ip11 `before_main` is handed the script's namespace after its "
              "body ran and before its `__main__` block does, so what it "
              "reroutes is what the command line calls - and without it the "
              "body's own function answers: %r" % ((plain, hooked),),
              isinstance(plain, tuple) and isinstance(hooked, tuple)
              and plain[1].replace(b"\r\n", b"\n") == b"from the body\n"
              and hooked[1].replace(b"\r\n", b"\n") == b"rerouted before main\n")

        # The routing half of ip10: what `run_script` does with the env that
        # `run_script_in_process` refuses. The planted file sets a variable, so
        # a run that skipped it reads None; the pid says which route ran.
        whose = os.path.join(where, "whose.py")
        with open(whose, "w", encoding="utf-8") as fh:
            fh.write("import os\nprint(os.getpid(), "
                     "os.environ.get('AUDIT_IP_SITE'))\n")
        with open(os.path.join(site, "sitecustomize.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("import os\nos.environ['AUDIT_IP_SITE'] = 'ran'\n")
        routed = attempt(run_script, whose, [], where, env=planted)[1]
        plain_env = dict((k, v) for k, v in os.environ.items()
                         if k != "PYTHONPATH")
        here_run = attempt(run_script, whose, [], where, env=plain_env)[1]

        def said(got):
            if not isinstance(got, tuple) or got[0] != 0:
                return None
            words = got[1].decode("ascii", "replace").split()
            return (words[0] == str(os.getpid()), words[1]) if len(words) == 2 else None
        check("ip12 `run_script` runs a script whose env plants a "
              "`sitecustomize` as a process of its own - the planted file ran "
              "and the pid is not this one - and every other script in this "
              "interpreter, its pid this one's, in the same `(code, out, err)` "
              "shape: %r" % ((routed, here_run),),
              said(routed) == (False, "ran") and said(here_run) == (True, "None")
              and before == _process_state())
    finally:
        remove_tree(where)


def _virtual_clock(step, read_cost=1e-6):
    """`(now, clock, wall, spend)` over one virtual time: `clock` reads it quantized
    to `step` (None for no step) and costs `read_cost` a reading, the way a real
    reading costs a little time; `wall` reads it exactly; `spend` advances it.
    Nothing here sleeps, so a case over it answers the same on every host."""
    now = [0.0]

    def clock():
        now[0] += read_cost
        return now[0] if step is None else (now[0] // step) * step

    def wall():
        return now[0]

    def spend(seconds):
        now[0] += seconds
    return now, clock, wall, spend


def _growth_series_cases(check):
    """`growth_series` under a virtual clock with the step windows' process-time
    clock takes (1/64 s): a single call of one to eight milliseconds reads as no
    time or as one whole step, which is the reading that turned the timing cases
    red there."""
    step = 1.0 / 64
    sizes = (100, 200, 400, 800)
    owed = [n * 1e-5 for n in sizes]

    def within(got, want, share):
        return len(got) == len(want) and all(abs(g - w) <= share * w
                                             for g, w in zip(got, want))

    _now, clock, wall, spend = _virtual_clock(step)
    got = growth_series(lambda n: spend(n * 1e-5), sizes, clock=clock,
                        clock_name="perf_counter", steps=20, min_seconds=1e-3,
                        rounds=3, deadline=60.0, wall=wall)
    floor = 20 * step
    check("gs1 a growth series over calls of 1-8 ms read through a clock with a 1/64 s "
          "step comes back as per-call seconds within 6%% of what each call spent, "
          "every size repeated until its total is at or above the floor of 20 steps, "
          "so each doubling reads about 2x: seconds %r, repeats %r, totals %r, "
          "fault %r"
          % (got["seconds"], got["repeats"], got["totals"], got["fault"]),
          got["fault"] is None and within(got["seconds"], owed, 0.06)
          and all(r > 1 for r in got["repeats"])
          and all(t >= floor for t in got["totals"])
          and all(1.75 <= b / a <= 2.3 for a, b in zip(got["seconds"],
                                                       got["seconds"][1:])))
    check("gs2 the floor is the stated multiple of the step the clock was MEASURED "
          "taking (1/64 s), not of the finer resolution `time.get_clock_info` "
          "documents for the clock named: resolution %r, floor %r"
          % (got["resolution"], got["floor"]),
          abs(got["resolution"] - step) < 1e-9 and abs(got["floor"] - floor) < 1e-9)

    _now, clock, wall, spend = _virtual_clock(step)
    tall = growth_series(lambda n: spend(n * 1e-5), sizes[:1], clock=clock,
                         clock_name=None, steps=20, min_seconds=1.0, rounds=1,
                         deadline=60.0, wall=wall)
    check("gs3 a stated minimum duration above the clock's floor is the floor, and the "
          "calls are repeated to it: floor %r, totals %r, repeats %r"
          % (tall["floor"], tall["totals"], tall["repeats"]),
          tall["fault"] is None and tall["floor"] == 1.0
          and all(t >= 1.0 for t in tall["totals"])
          and within(tall["seconds"], owed[:1], 0.06))

    _now, clock, wall, spend = _virtual_clock(step)
    calls = [0]

    def paused(n):
        calls[0] += 1
        spend(n * 1e-5 + (0.5 if calls[0] == 1 else 0.0))
    held = growth_series(paused, sizes[:2], clock=clock, clock_name=None, steps=20,
                         min_seconds=1e-3, rounds=3, deadline=60.0, wall=wall)
    check("gs4 a pause that lifts a batch of ONE call over the floor is a round the "
          "least of the rounds discards: the series is the calls' own time and the "
          "first size is repeated; seconds %r, repeats %r, fault %r"
          % (held["seconds"], held["repeats"], held["fault"]),
          held["fault"] is None and within(held["seconds"], owed[:2], 0.06)
          and held["repeats"][0] > 1)

    now, clock, wall, spend = _virtual_clock(step)

    def stretched(n):
        spend(n * 1e-5 * (3.0 if 0.6 <= now[0] < 6.6 else 1.0))
    alike = growth_series(stretched, sizes, clock=clock, clock_name=None, steps=20,
                          min_seconds=1e-3, rounds=3, deadline=60.0, wall=wall)
    check("gs8 a stretch of the machine three times slower, long enough to hold "
          "every round of one input were the inputs measured one after another, "
          "falls on one round of EVERY input because the rounds take the inputs in "
          "turn, and the least of the rounds discards it: seconds %r, fault %r"
          % (alike["seconds"], alike["fault"]),
          alike["fault"] is None and within(alike["seconds"], owed, 0.06))

    _now, clock, wall, spend = _virtual_clock(step)
    short = growth_series(lambda n: spend(n * 1e-5), sizes, clock=clock,
                          clock_name=None, steps=20, min_seconds=1e-3, rounds=3,
                          deadline=0.2, wall=wall)
    check("gs5 a series the helper cannot bring to the floor inside its deadline is "
          "a fault that says so - naming the input by its place, the floor and the "
          "deadline - and no input from the one it could not measure on has a time "
          "in the series, so a caller cannot read it as fast: fault %r, seconds %r"
          % (short["fault"], short["seconds"]),
          short["fault"] is not None and "deadline of 0.2s" in short["fault"]
          and "floor of 0.3125s" in short["fault"]
          and re.search(r"^input [0-9]+ of 4 \(", short["fault"]) is not None
          and len(short["seconds"]) < len(sizes))

    now = [0.0]

    def frozen():
        now[0] += 1e-4
        return 0.0
    def spent(_n):
        now[0] += 1e-3
    still = growth_series(spent, sizes, clock=frozen, clock_name=None,
                          steps=20, min_seconds=1e-3, rounds=3, deadline=60.0,
                          wall=lambda: now[0])
    check("gs6 a clock that never advances is a fault, not a series of zeros a "
          "growth ratio would read as flat: fault %r, seconds %r"
          % (still["fault"], still["seconds"]),
          still["fault"] is not None and "advance" in still["fault"]
          and still["seconds"] == [])

    real = growth_series(lambda n: sum(range(n)), (2000, 4000), min_seconds=2e-3,
                         rounds=1, deadline=5.0)
    check("gs7 on this host's own perf_counter the defaults measure a short call: "
          "no fault, every total at the floor, a repeat count per size; %r" % (real,),
          real["fault"] is None and len(real["seconds"]) == 2
          and all(t >= real["floor"] for t in real["totals"])
          and all(r >= 1 for r in real["repeats"]))


def _selftest():
    def body(check):
        _cases(check)
        _stage_runner_cases(check)
        _receive_pack_cases(check)
        _in_process_runner_cases(check)
        stage(check, "gs-growth", _growth_series_cases)
    return run(body)


if __name__ == "__main__":
    from _output import safe_stdio  # scripts/ is on sys.path by import of this module
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: _harness.py --selftest\n")
    raise SystemExit(2)
