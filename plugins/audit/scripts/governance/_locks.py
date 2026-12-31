#!/usr/bin/env python3
"""
Where a lock lives, what its name may be, and whether the run holding it is alive.

EVERY LOCK THIS PRODUCT TAKES IS TAKEN HERE. `acquire` and `release` below are
the only implementation; `audit-lock.py` wraps them for a shell, the panel's
write path and the manifest commands call them in process, the usage
backfill takes the name it guards the monthly ledger files with, and a
background base measurement (`drive-phase.py base-run`) takes the claim on its
launch. Everything that
only ever ASKS about a lock asks here too -- `_panel_state` badges one in the
panel, `audit-doctor` lists what is held, and `hooks/_config.py` answers "is
someone else writing this shard" on tool calls.

The journal's per-file append lock is the one deliberate exception, and it is a
different resource: it serializes two writers of ONE file's tail inside the
working tree, for as long as one append takes, and declines rather than waits.
`_journal_io` carries why.

WHY IT IS ITS OWN MODULE. Those three scripts each reached the verdict by loading
`audit-lock.py` through `_loader`, and `_deps.layer_violations()` reads a
`_loader` call as a real edge — so `_panel_state` and two entry-point commands
pointing at an entry point were three of the seventeen entries in
`KNOWN_LAYER_DEBT`. A liveness rule four callers share is not an entry point's
private business; it belongs at the bottom of the graph where all four can import
it. Moving the CALL into a new module that then loaded
`audit-lock.py` would have hidden those edges rather than retired them.

THE VERDICT'S BIAS IS THE LOAD-BEARING PART, AND IT IS NOT SYMMETRIC. Every
uncertainty resolves to LIVE. A false "dead" means two writers and a silently
corrupted shard; a false "alive" means a refusal a human clears by deleting one
file, which `/audit:doctor` already explains. `audit-lock.py`'s own docstring
carries the full argument for liveness-over-age, including why the 60-minute rule
was wrong in BOTH directions and why `os.kill(pid, 0)` cannot be used on Windows.

AN EMPTY CLAIM IS NOT AN UNCERTAINTY, WHICH IS WHY IT IS THE ONE THING THAT READS
DEAD. A file with no record in it names no session, no pid and no start, so there
is no holder for the bias to be protecting -- it is a take that was interrupted
before it said who it was, and `_interrupted_take()` grades it as that instead of
making every run on the machine wait out a threshold on its behalf. Anything
present but unparseable stays LIVE: something wrote it.

`judge()` returns a BASIS beside every verdict, never a bare boolean: "another
session holds this" is a claim a human is about to act on, and the sentence that
makes it checkable is the difference between a lock and a superstition.

A CONTENDED LOCK IS WAITED OUT BEFORE IT IS REFUSED, and that bound is the whole
of the concession. Refusing the instant the name exists is the right answer on a
machine running one command at a time; this product spawns executors in parallel
by design and the index lock is taken for a single structural write, so two of
those overlapping for as long as a file write takes turned ordinary parallelism
into a stopped command. `WAIT_SECONDS` is how much overlap is absorbed, `--wait`
and the `wait` argument move it, and a lock held for a whole phase run outlives
any bound and reaches the same refusal it always did.

A LOCK THIS RUN ALREADY HOLDS IS ANSWERED, NEVER WAITED FOR. `held_by_us()` has
been able to say so since the day a hand-held index lock refused the operator who
was holding it, and `acquire` never asked -- so a command that took a lock and
called another command that takes the same one was refused by its own claim, and
with a wait in front of that refusal it would have waited for itself. `E_OURS` is
that answer, and it is deliberately not `0`: the caller may proceed, and the
release at the end of its work would hand back a lock the outer hold still needs.
`held()` reads the first half of that, `took()` the second.

WHO COUNTS AS "THIS RUN" DEPENDS ON HOW THE CLAIM WAS TAKEN. The answer used to be
the session, because the flow it was built for is a lock taken by hand from a
shell and several commands run under it - and that same answer let parallel tool
calls of one session each re-enter a claim another of them had taken for its own
write, so every one wrote over the others and reported success. A claim a process
takes for its own write now carries a TOKEN, re-entered only by that process and
by a child that inherits the token through `TOKEN_ENV`; every other process waits,
session or not. A claim a server takes for one request is `perCall`: its token is
not carried, and no other call re-enters it, the threads beside it included. A claim taken by hand is recorded `handedOff`, and its session
still works under it, because that is the protocol the commands are written to.

THE PID IN A CLAIM IS THE ONE WHOSE DEATH ENDS THE HOLD. A caller that takes the
lock and gives it back before it returns is this process, so this process is what
gets recorded; a command that exits with the lock still held says so with
`handed_off` and records the run that invoked it. Recording the durable identity
for the first shape is what left a killed run holding a lock every gate on the
machine consults, with nothing dead for `judge` to find.

A HAND-OFF CLAIM NAMES A LONG-LIVED PROCESS, AND IT MAY BE THE CALLER'S OWN. A
conversation that continues under a new session id keeps its process, so the
claim its earlier id took reads live to every reader, that conversation
included. The refusals of `acquire` and `release` read the caller's process
ancestry, and where the holder is in it they say so and spell out the release
by name (`_own_earlier_session`). They never adopt the claim: the verdict
stays the refusal, because one process may host more than one session and
nothing here observes the earlier one stopping.

A TAKEOVER IS DECIDED BY THE CREATE, AND RECORDED ONLY WHERE IT DISPLACED
SOMETHING. Read, judge, then write leaves a window wide enough for another taker
to pass the same judgement, and the later write then replaced a claim that was by
then live -- the state this lock exists to make impossible, reached through the
door built for recovery. The judged claim is removed only while it is still that
claim, the exclusive create decides who gets the name, and the loser is told it
lost. What the row says is then bounded by what happened: a holder that let go on
its own was displaced by nobody.

EVERY CHANGE TO A CLAIM FILE IS MADE UNDER ONE KERNEL LOCK PER DIRECTORY. "Still
that claim" is a check and the removal is an act, and every window this module
closed one at a time was a check and an act some other taker could step between.
So a create, a takeover's re-check and removal and create, a release's re-check
and removal, and a fixture's rewrite each run inside `_dir_mutex`: an exclusive
`flock` on POSIX, or `msvcrt.locking` on byte 0 on Windows, of `MUTEX_NAME` in the
lock directory. The kernel drops it when its holder dies, so it needs no liveness
judgement of its own; it is held for file operations only, and the liveness
probe a verdict needs runs before it is taken, with the bytes re-checked under
it. Only takers that come through this module hold it: a hand-run `rm` of a
claim does not, and is not serialised. Nor is a change on a filesystem that
refuses the lock call itself: there `_dir_mutex` runs the change without it, as
before the mutex existed, and the answer names the missing mutex. `tests/test__locks.py` holds the rule
over this file's AST (`mx1`) and races two real processes over it.

This module carries no `--selftest` of its own; its cases live in
`tests/test__locks.py` — see `tests/_harness.py`.
"""
import calendar
import contextlib
import errno
import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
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

import _loader  # noqa: E402  (load_hooks_config: the one place answers are asked)

STALE_MINUTES = 60          # only consulted when liveness is unknowable
# How long a LIVE holder is waited out before the refusal is printed, and how
# often the name is re-asked inside that window. The bound covers a lock taken
# for one structural write and nothing longer: a phase lock is held for a whole
# run, so waiting on one buys the caller the delay and then the same refusal.
# Zero is the old behaviour, and is what a caller passes to read a refusal at once.
WAIT_SECONDS = 5.0
POLL_SECONDS = 0.05
# The plan index lock is never held across a run: every holder takes it for one
# structural write and the revalidation of the whole plan that write must carry,
# and revalidation grows with the plan and with the load parallel drives put on
# the machine. So a caller naming no wait waits a live holder of that name out
# for this multiple of `WAIT_SECONDS` - a writer meeting another phase's write is
# recorded once it lands, and a holder still live past the bound is refused,
# named, as before. A multiple rather than its own figure, so a caller that sets
# `WAIT_SECONDS` to zero to read a refusal at once still reads it at once.
INDEX_LOCK_NAME = "index"
INDEX_WAIT_FACTOR = 6


def default_wait(name):
    """Seconds a live holder of `name` is waited out when the caller names no
    wait: the index lock's longer bound, `WAIT_SECONDS` for every other name."""
    if name == INDEX_LOCK_NAME:
        return WAIT_SECONDS * INDEX_WAIT_FACTOR
    return WAIT_SECONDS


# How many times one acquire asks again after the claim it judged dead turned out
# not to be the one on disk. A claim that vanished settles in one more ask; a name
# whose claim is replaced on every ask is not a vanished holder, and the retry
# skips the deadline check and the sleep, so without a count it never ends.
REVISIT_LIMIT = 3
# The file in a lock directory that every claim mutation there is serialised on
# (`_dir_mutex`). Not a claim: no reader of claims lists a name that does not end
# in `.lock`, and no lock name can be this one.
MUTEX_NAME = ".mutex"
# How long a claim mutation waits for that mutex before it is refused as the
# error answer. It is held for file operations only, so a wait this long means a
# holder stopped while it held it, and a bound is what turns that into an answer.
MUTEX_SECONDS = 10.0
MUTEX_POLL_SECONDS = 0.01
# The exit codes `acquire`/`release` answer with. They live here rather than in
# `audit-lock.py` because they are the CONTRACT of those two functions, and
# `audit-task.py` branches on them - a caller that must read a code cannot be
# made to import a command to find out what it means.
E_LIVE, E_STALE, E_USAGE, E_ERR = 3, 4, 2, 1
# The answer for a caller that already holds what it asked for. HELD, so the work
# may proceed; not `0`, because the claim is not this call's to give back and a
# caller that released on it would drop the lock out from under the hold that is
# still using it.
E_OURS = 5
# The environment variable a holder's tokens travel to its children in: one token
# per claim this process took, separated by spaces. A child inherits it through
# the ordinary environment, which is what makes "a verb's own subprocess" a fact
# the lock can check rather than a guess from a shared session id.
TOKEN_ENV = "AUDIT_LOCK_TOKENS"


# --- liveness -----------------------------------------------------------------
def pid_alive(pid):
    """True / False / None (unknown). None is the caller's cue to fall back to age.

    `liveness(pid)["alive"]`: the reading behind the answer, and the basis that
    makes it checkable, are `liveness`'s.
    """
    return liveness(pid)["alive"]


def _reading(alive, state, basis):
    return {"alive": alive, "state": state, "basis": basis}


def liveness(pid):
    """`{"alive", "state", "basis"}` - whether `pid` runs, and what says so.

    `alive` is True / False / None; None (state "unknown": no usable pid, or a
    probe that answered nothing) is the caller's cue to fall back to age. The
    states that answer it are "running", "gone", "zombie" and "unverified".

    An exited process still waiting for its parent to reap it (a zombie) is
    False: it answers the signal probe, and it is not running.

    A PRESENT PID WHOSE STATE CANNOT BE READ IS LIVE, state "unverified", with
    the refusal in its basis. It is not None: None falls back to age, and a live
    holder older than STALE_MINUTES would then be taken over because a sandbox
    refused `ps`. It is not False either: the signal probe found it, and nothing
    has said it exited.

    NOT os.kill(pid, 0) on Windows: CPython implements os.kill there as
    OpenProcess + TerminateProcess(handle, sig), so signal 0 would TERMINATE the
    process it was asked about -- with exit code 0, invisibly. CI runs
    windows-latest, so this is a probe that had to be written per platform.
    """
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return _reading(None, "unknown", "no pid to probe (%r)" % (pid,))
    if pid <= 0:
        return _reading(None, "unknown", "pid %d names no process" % pid)
    if os.name == "nt":
        alive = _pid_alive_windows(pid)
        return _reading(alive, {True: "running", False: "gone"}.get(alive, "unknown"),
                        {True: "pid %d is running" % pid,
                         False: "pid %d is gone" % pid}.get(
                             alive, "pid %d could not be probed" % pid))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return _reading(False, "gone", "pid %d is not in the process table" % pid)
    except PermissionError:
        pass                    # exists, owned by another user - may still be a zombie
    except Exception as exc:
        return _reading(None, "unknown", "pid %d could not be probed (%s)"
                        % (pid, exc))
    # The signal probe is true of a zombie: an exited process stays in the table
    # until its PARENT reaps it, and only the parent can (waitpid on any other
    # pid raises ECHILD). To every other caller that is a dead process answering
    # "present", so the table's own state letter is the second question. This
    # process is never one: it is running this line.
    if pid == os.getpid():
        return _reading(True, "running", "pid %d is this process" % pid)
    zombie, why = _is_zombie(pid)
    if zombie is True:
        return _reading(False, "zombie", "pid %d has exited (%s)" % (pid, why))
    if zombie is False:
        return _reading(True, "running", "pid %d is running (%s)" % (pid, why))
    return _reading(True, "unverified",
                    "pid %d is present, but whether it has exited could not be "
                    "read (%s), so it counts as running" % (pid, why))


def _is_zombie(pid):
    """`(True | False | None, reason)`: has `pid` exited, awaiting its parent?

    /proc/<pid>/stat where it exists (Linux; the state letter follows the last
    ")" because the command name may itself hold spaces and parentheses), `ps -o
    stat=` otherwise (macOS has no /proc). None is "could not be read" - a `ps`
    that would not start (a macOS sandbox refuses the setuid /bin/ps), exited
    non-zero, timed out or printed nothing - and `reason` names which, so the
    refusal reaches the verdict instead of passing for "not a zombie".
    """
    try:
        with open(os.path.join(os.sep, "proc", str(pid), "stat"),
                  encoding="utf-8", errors="replace") as fh:
            letter = fh.read().rpartition(")")[2].split()[0]
        return letter == "Z", "/proc reads state %s" % letter
    except (OSError, IndexError):
        pass
    try:
        done = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              encoding="utf-8", errors="replace", timeout=10)
    except OSError as exc:
        return None, "ps could not be started: %s (%s) %s" % (
            type(exc).__name__, errno.errorcode.get(exc.errno, exc.errno),
            exc.strerror or exc)
    except subprocess.SubprocessError as exc:
        return None, "ps did not answer: %s" % (type(exc).__name__,)
    state = done.stdout.strip()
    if done.returncode != 0:
        return None, "ps exited %d" % done.returncode
    if not state:
        return None, "ps printed no state"
    return state.startswith("Z"), "ps reads state %s" % state


def _pid_alive_windows(pid):
    """OpenProcess(QUERY_LIMITED) + GetExitCodeProcess: alive only while STILL_ACTIVE.

    A successful OpenProcess is NOT liveness: Windows keeps an exited process's
    kernel object for as long as any handle to it is open, so a pid whose process
    has exited (a Popen the caller still holds, a parent not yet done with it)
    still opens. The exit code is what says it ended. A failed open reads dead
    unless the error is ACCESS_DENIED -- the process exists and belongs to someone
    else. A pid that never existed, or one Windows already handed to another
    process, answers for whoever holds it now; that is the same ambiguity pids
    carry on POSIX.
    """
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        QUERY_LIMITED, ERROR_ACCESS_DENIED, STILL_ACTIVE = 0x1000, 5, 259
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE,
                                           ctypes.POINTER(wintypes.DWORD)]
        k32.GetExitCodeProcess.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k32.OpenProcess(QUERY_LIMITED, False, pid)
        if not handle:
            return True if ctypes.get_last_error() == ERROR_ACCESS_DENIED else False
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return None
            return code.value == STILL_ACTIVE
        finally:
            k32.CloseHandle(handle)
    except Exception:
        return None


def _parent_of(pid):
    """The parent of `pid` as the process table records it, or None unread.

    This process asks the interpreter. Any other pid is read from /proc where it
    exists, `ps -o ppid=` elsewhere on POSIX, and a Toolhelp snapshot on Windows,
    which has neither. Nothing here can make a holder read gone: a parent that
    cannot be read ends the walk, and the walk only ever adds a sentence to a
    refusal.
    """
    if pid == os.getpid():
        return os.getppid() or None
    if os.name == "nt":
        return _parent_of_windows(pid)
    try:
        with open(os.path.join(os.sep, "proc", str(pid), "stat"),
                  encoding="utf-8", errors="replace") as fh:
            return int(fh.read().rpartition(")")[2].split()[1])
    except (OSError, IndexError, ValueError):
        pass
    try:
        out = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             encoding="utf-8", errors="replace",
                             timeout=10).stdout.strip()
        return int(out) if out else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _parent_of_windows(pid):
    """`th32ParentProcessID` of `pid` from one process snapshot, or None.

    Windows records the pid a process was started by and never updates it, so a
    parent that exited may have its pid reused by an unrelated process; the walk
    in `_ancestry` stops on a repeat, and what it finds only ever names a holder
    in a refusal - it never decides one.
    """
    try:
        import ctypes
        from ctypes import wintypes

        class _Entry(ctypes.Structure):     # PROCESSENTRY32W, as tlhelp32.h lays it out
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                        ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t),
                        ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD),
                        ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", ctypes.c_long),
                        ("dwFlags", wintypes.DWORD),
                        ("szExeFile", ctypes.c_wchar * 260)]
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
        k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)        # TH32CS_SNAPPROCESS
        if not snap or snap == wintypes.HANDLE(-1).value:
            return None
        try:
            entry = _Entry()
            entry.dwSize = ctypes.sizeof(_Entry)
            more = k32.Process32FirstW(snap, ctypes.byref(entry))
            while more:
                if entry.th32ProcessID == pid:
                    return int(entry.th32ParentProcessID) or None
                more = k32.Process32NextW(snap, ctypes.byref(entry))
            return None
        finally:
            k32.CloseHandle(snap)
    except Exception:
        return None


def _ancestry(limit=64):
    """This process's ancestors, nearest first, as far as the table can be read.

    Neither this process nor pid 1 is in it: the first is not an ancestor, and the
    second is an ancestor of everything, so naming it as "your own process" would
    be true of every claim it could ever be recorded in. The walk stops on a pid
    it has already seen, which a reused Windows pid can produce.
    """
    chain, seen, pid = [], {os.getpid()}, os.getpid()
    for _ in range(limit):
        parent = _parent_of(pid)
        if not parent or parent <= 1 or parent in seen:
            break
        chain.append(parent)
        seen.add(parent)
        pid = parent
    return chain


def _own_earlier_session(info, session, pid=None):
    """The claim's session id when `info` is a hand-off claim recorded by THIS
    process's ancestor under a session other than the caller's, else None.

    A CONVERSATION THAT CONTINUES UNDER A NEW SESSION ID KEEPS ITS PROCESS. A
    hand-off claim records that long-lived process, so the claim the earlier id
    took goes on reading as a live run - the process is alive because it is the
    caller's own - and the release that lets go has to name the earlier session
    and that pid, which nothing printed. Asked of the process table rather than of
    the pid argument: `$CLAUDE_PID` may be unset where the claim recorded it.

    ONLY A HAND-OFF CLAIM. A claim a process took for its own write names that
    process, and an ancestor holding one is a parent mid-write that its child
    must wait for, not a hold to give back. And the answer only NAMES the holder:
    the claim stays refused, because one process may host more than one session
    and nothing here can tell that the earlier one stopped.

    NOR A CLAIM THAT RECORDS TAKING OVER FROM THE CALLER (`taken_from`). Sessions
    of one process share its pid, so a session that seized this caller's claim
    is in the caller's ancestry too - and that caller was displaced, which is
    the news its refusal exists to carry.
    """
    if not isinstance(info, dict) or not info.get("handedOff"):
        return None
    if taken_from(info, session):
        return None
    sid, _ident = _identity(session, pid)
    owner = info.get("sessionId")
    if not owner or not sid or str(owner) == str(sid):
        return None
    if str(info.get("hostname") or "") != platform.node():
        return None
    try:
        holder = int(info.get("pid"))
    except (TypeError, ValueError):
        return None
    return str(owner) if holder in _ancestry() else None


def _own_release_lines(name, project, owner, holder):
    """The lines naming the caller's own process as the holder, with the release
    that lets go spelled out whole.

    `shlex` is imported here because this is a refusal path and the module is
    resolved by a hook on every tool call."""
    import shlex
    return ["             pid %s is an ancestor of this command - a process it runs "
            "inside, such as the conversation that started it - and the claim "
            "was taken there under another session id (%s)." % (holder, owner),
            "             If that session's work is over, give the lock back by "
            "name:",
            "               audit-lock.py release %s --project %s --session %s "
            "--pid %s" % (name, shlex.quote(str(project)), shlex.quote(str(owner)),
                          holder),
            "             Leave it if anything of this process still works under "
            "%s." % (owner,)]


def _age_minutes(info, path):
    """Minutes since the lock was taken -- from `startedAt`, else the file mtime.

    calendar.timegm, not time.mktime: `startedAt` is UTC, and mktime reads a
    struct_time as LOCAL time. Correcting that with time.timezone is wrong by an
    hour under DST (time.altzone is the summer offset), and the whole comparison
    is against a 60-minute threshold -- so the error and the threshold are the
    same size. CI runners are UTC, where a local-time bug is invisible; the user
    in CEST is the one it would bite. Keep local time out of it entirely.
    """
    started = (info or {}).get("startedAt")
    if started:
        try:
            t = time.strptime(str(started), "%Y-%m-%dT%H:%M:%SZ")
            return (time.time() - calendar.timegm(t)) / 60.0
        except Exception:
            pass
    try:
        return (time.time() - os.path.getmtime(path)) / 60.0
    except OSError:
        return 0.0


def _interrupted_take(info, path):
    """True when the claim at `path` carries no record at all -- an empty file.

    AN EMPTY CLAIM IS A TAKE THAT DID NOT FINISH, NOT A RUN TO WAIT FOR. It names
    no session, no pid and no start, so the identity rules have nothing to read
    and the age rule answers instead -- and answering LIVE there holds a lock
    every run on this machine consults, for as long as the threshold says, on
    behalf of a run that never recorded itself. The one thing that tells this
    apart from a lock somebody wrote by hand is that a hand-written one has
    something in it; zero bytes is the signature of a create whose write never
    came.

    This is the ONLY uncertainty that resolves away from LIVE, and it is not an
    exception to the bias: there is no holder to protect. Anything present but
    unparseable stays live, because something wrote it.
    """
    if info:
        return False
    try:
        return os.path.getsize(path) == 0
    except OSError:
        return False            # no file, or none that can be asked: unchanged


def _claim_holder(info, path):
    """One phrase for whoever left this claim, for a line a human will act on.

    An empty claim names nobody, and calling that "an unknown session" invents a
    run for the reader to go looking for -- the same mistake in the same
    direction as reporting a lock that could not be taken as one that is held.
    """
    return (info.get("sessionId") or info.get("hostname")
            or ("a take that did not finish recording itself"
                if _interrupted_take(info, path) else "an unknown session"))


def holder_gone(info, path=None, host=None):
    """True only where the END of the claim's run was observed.

    Two observations count: an empty claim file at `path` (`_interrupted_take`),
    and a recorded pid that is gone on the host the claim names, when that host is
    this one. Every other not-live reading - no pid, another host, a probe that
    answered nothing, an old claim - is an uncertainty, and those resolve to live.

    THE ONE PREDICATE for that question. `judge`, the release conflict and every
    caller deciding whether a holder may be replaced read it here, so "gone"
    cannot mean one thing to the verdict and another to the takeover.
    """
    info = info if isinstance(info, dict) else {}
    if path is not None and _interrupted_take(info, path):
        return True
    if not info:
        return False
    if str(info.get("hostname") or "") != (host or platform.node()):
        return False
    try:
        holder = int(info.get("pid"))
    except (TypeError, ValueError):
        return False
    return pid_alive(holder) is False


def judge(info, path, host=None):
    """Is this lock held by a live run? -> (live: bool, basis: str).

    `basis` is the sentence that makes the verdict checkable -- every claim this
    plugin prints carries the thing that makes it true, and "another session
    holds this" is a claim the human is about to act on.
    """
    host = host or platform.node()
    info = info if isinstance(info, dict) else {}
    if holder_gone(info, path, host):
        if _interrupted_take(info, path):
            return False, ("the claim file is empty -- a take was interrupted "
                           "before it recorded who took it, so there is no run "
                           "here to wait for")
        return False, "pid %s is gone on this host (%s)" % (info.get("pid"), host)
    pid, lock_host = info.get("pid"), info.get("hostname")
    age = _age_minutes(info, path)
    if pid and lock_host == host:
        reading = liveness(pid)
        if reading["state"] == "unverified":
            # Live, and said so with its reason: the age below is never asked,
            # so a holder past the stale bound is not taken over on a refusal.
            return True, "%s on this host (%s)" % (reading["basis"], host)
        if reading["alive"] is True:
            return True, "pid %s is running on this host (%s)" % (pid, host)
        if reading["alive"] is False:
            return False, "pid %s is gone on this host (%s)" % (pid, host)
        basis = "pid %s on this host could not be probed" % pid
    elif pid:
        basis = "held by %s, not this host" % (lock_host or "an unknown host")
    else:
        basis = "no pid recorded (taken before liveness checks, or by hand)"
    fresh = age < STALE_MINUTES
    return fresh, "%s; %s %.0f min old, threshold %d" % (
        basis, "taken" if fresh else "last touched", age, STALE_MINUTES)


# --- paths --------------------------------------------------------------------
def lock_dir(project):
    """$(git -C <project> rev-parse --git-common-dir)/audit-locks.

    The shared git dir, so the locks span every worktree of one clone and never
    show up in `git status`. None when this is not a git repo.

    Asked through `_config`'s place memo, which every lock taken, read and
    given back in one process shares, and which re-checks a kept answer against
    the disk before reusing it - so a clone moved or a worktree re-added never
    hands back the old directory.
    """
    try:
        got, _why = _loader.load_hooks_config(modname="audit__config").git_place(
            project, ["--git-common-dir"], timeout=15)
        common = (got or [""])[0]
        if not common:
            return None
        if not os.path.isabs(common):
            common = os.path.join(project, common)
        return os.path.join(os.path.realpath(common), "audit-locks")
    except Exception:
        return None


# The resources this directory coordinates under a FIXED name, beside the
# per-phase ones. Every taker of any of them comes through `acquire` below.
#
# `usage` guards the ledger backfill, and it is here for the reason `index` is:
# the backfill rewrites monthly ledger files, so two at once lose rows -- and it
# was taking a lock of its own shape in this same directory, asking whether the
# file was there, judging the holder, and then opening the path for writing.
# That is a read followed by a write, and it is exactly the window `_claim` was
# rebuilt to close. A lock the shared library does not issue is a lock nothing
# else can be refused by.
FIXED_NAMES = ("index", "usage")

# The claim on ONE background base measurement of a red gate: `drive-phase.py
# base-run` takes `base-<phase>.<task>.<launch>` before it measures, so two runs
# started for one launch measure once, and a run killed holding it is taken over
# by the next (`acquire`'s `reclaim`). No reader decides anything from this
# prefix; it is listed by name beside the others.
BASE_PREFIX = "base-"

# The namespace user tooling takes this directory's locks under -- an e2e guard
# driving one backend from several worktrees of one clone is the shape it is for.
# The prefix is what keeps it apart from the plugin's names: every reader that
# decides something from a name keys on `index`, `usage` or a `phase-` prefix, and
# none of them can match a name that begins with this one. `collect()` is the
# reader that lists EVERY name - `audit-lock.py status`, `/audit:status` and
# `/audit:doctor` show user locks beside the plugin's own, by name.
#
# A USER LOCK EXCLUDES BY HOLDER, NOT BY SESSION. Parallel subagents in different
# worktrees share one session id and one pid, so the re-entry answer the plugin's
# own names get would hand the second run a lock the first is still using; for a
# `user-` name a second acquire is refused like any other.
USER_PREFIX = "user-"
USER_NAME_MAX = 64
_USER_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"

# The rules, stated once: the refusal prints this and `commands/worktree.md`
# points at it. LOWER CASE ONLY because the lock directory sits on a
# case-folding filesystem by default on macOS and Windows, so
# two spellings differing in case would be two names and one file. NO DOT so a
# name cannot end in `.lock` and list as something it is not, and so no name
# reaches a filesystem that strips a trailing one.
USER_NAME_RULES = (
    "`user-<name>`, where <name> is 1-%d characters of a-z, 0-9, `-` and `_`, "
    "begins and ends with a letter or digit, and is not itself a lock name - "
    "not `index`, `usage`, `phase-<id>` or another `user-` name"
    % (USER_NAME_MAX,))


_ASCII_ID = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"


def is_plugin_name(name):
    """A name the plugin itself issues: one of `FIXED_NAMES`, or `phase-<id>` or
    `base-<id>` (`BASE_PREFIX`) with the id restricted to ASCII `[A-Za-z0-9._-]`
    so it cannot escape the dir.

    ASCII, not `str.isalnum()`, which admits letters of every script - and a
    filesystem may normalise those, so two ids could meet in one file.
    """
    if name in FIXED_NAMES:
        return True
    prefix = next((p for p in ("phase-", BASE_PREFIX) if name.startswith(p)), None)
    if prefix is None:
        return False
    rest = name[len(prefix):]
    return bool(rest) and all(c in _ASCII_ID for c in rest)


def is_user_name(name):
    """`user-<name>` under `USER_NAME_RULES`.

    The part after the prefix may not be a lock name in its own right. It could
    never EQUAL one -- the prefix sees to that -- but `user-index` would list as
    the index to anyone reading `status`, and that is the spoof this refuses.
    """
    if not name.startswith(USER_PREFIX):
        return False
    rest = name[len(USER_PREFIX):]
    if not rest or len(rest) > USER_NAME_MAX:
        return False
    if not all(c in _USER_ALPHABET or c in "-_" for c in rest):
        return False
    if rest[0] not in _USER_ALPHABET or rest[-1] not in _USER_ALPHABET:
        return False
    return not valid_name(rest)


def valid_name(name):
    """A name the plugin issues, or a user tool's `user-<name>`."""
    return is_plugin_name(name) or is_user_name(name)


def name_refusal(name):
    """The line a refused name gets, from acquire and release alike."""
    return ("[audit-lock] bad lock name %r -- expected one of %s, or `phase-<id>`,"
            " or `%s<id>` for a background base run, or for user tooling %s"
            % (name, ", ".join("`%s`" % (n,) for n in FIXED_NAMES),
               BASE_PREFIX, USER_NAME_RULES))


def _listed(ld, name):
    """Whether `name`'s own spelling is a file in `ld` - asked of the listing,
    because `os.path.exists` answers yes for a variant where case folds."""
    try:
        return (name + ".lock") in os.listdir(ld)
    except OSError:
        return False


def case_variant(ld, name):
    """A lock already in `ld` whose name differs from `name` only in case.

    On a case-folding filesystem - macOS and Windows by default - the two are one
    file, so `phase-P1` and `phase-p1` would share a claim there and not on
    Linux. Refusing the second spelling everywhere makes the answer the same on
    every platform. None when there is no such lock.
    """
    want = (name + ".lock").lower()
    try:
        names = os.listdir(ld)
    except OSError:
        return None
    for other in sorted(names):
        if other.lower() == want and other != name + ".lock":
            return other[:-len(".lock")]
    return None


def claim_path(ld, name):
    """The file the claim on `name` is kept in, in the lock directory `ld` - for
    a caller outside this module, which then never spells the suffix itself."""
    return os.path.join(ld, name + ".lock")


def read_lock(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            info = json.load(fh)
        return info if isinstance(info, dict) else {}
    except Exception:
        return {}


def held_by_us(info, session=None, pid=None):
    """`{"ours", "why"}` -- is this lock THIS session's own?

    `set-priority.py` once refused with exit 3 and `pid 80470 is running on this
    host` — and that pid was the operator, who had taken the index lock by hand
    around several structural writes, which is the flow the lock exists for. The
    documented workaround was "hold no lock by hand", i.e. do not use the thing.
    `release` has always answered this question (`is NOT yours to release`); only
    `acquire` never asked it.

    TWO SPELLINGS, EITHER SUFFICIENT, and `SECURITY.md` records why one is not
    enough: a lock taken from **Bash** carries `$CLAUDE_CODE_SESSION_ID`, while a
    hook is handed `session_id` in its payload and `$CLAUDE_PID` is a third name
    for the same run. Measured in a live session those are different values, so a
    run could lock as one identity and be refused as another — the gate denying
    the orchestrator its own bookkeeping. The tie goes to "ours": matching too
    eagerly costs a missed denial against a stranger who happens to share an id,
    and failing to match breaks the run that is holding the lock correctly.

    THAT RULE NOW COVERS ONLY A CLAIM TAKEN BY HAND, or one written before claims
    carried a token. A claim a process took for its own write is re-entered by
    its token alone - carried by the process and its children - and never across
    a session a caller names as different.

    A SESSION'S CLAIM WHOSE PROCESS IS GONE is still this session's, and is also
    one every other reader judges dead: a resumed session runs under a new
    process, and the claim names the old one. The answer then carries
    `"refresh": True` - the key is present only then - and `acquire` re-records
    the claim under the live process instead of answering "already yours" over
    it, so the lock goes on naming a run that holds it.

    The pid spelling matches only a caller that names no other session: a match
    on `$CLAUDE_PID` alone is the tie the docstring above gives to "ours", and a
    caller naming a different session is not a tie.
    """
    if not isinstance(info, dict) or not info:
        return {"ours": False, "why": "no lock to compare against"}
    sid, ident = _identity(session, pid)
    owner = info.get("sessionId")
    other_session = bool(sid) and bool(owner) and str(owner) != str(sid)
    token = info.get("token")
    # A CLAIM FOR ONE CALL is re-entered by nobody. Threads of one server share
    # a process, its pid and its environment, so neither answer below can tell
    # two of its requests apart - and the second request wrote beside the first.
    if info.get("perCall"):
        return {"ours": False,
                "why": "held for one call by pid %s - another call waits for it, "
                       "even from the same process" % (info.get("pid"),)}
    if token and not other_session and token in carried_tokens():
        return {"ours": True, "why": "this process carries the holder's token"}
    # A CLAIM A PROCESS TOOK FOR ITS OWN WRITE is that process's alone. Sharing
    # the session is what parallel tool calls of one run look like, so letting
    # the session back in here let each of them write over the others while
    # every one reported success; its children carry the token instead.
    if token and not info.get("handedOff"):
        if str(info.get("pid")) == str(os.getpid()) and not other_session:
            return {"ours": True, "why": "held by this process (pid %s)"
                                         % (os.getpid(),)}
        return {"ours": False,
                "why": "held for its own write by pid %s%s - another process of "
                       "one session is serialised, and only a child carrying the "
                       "holder's token is let back in"
                       % (info.get("pid"),
                          " (sessionId %s)" % (owner,) if owner else "")}
    # A claim taken BY HAND (`handedOff`), or one written before claims carried
    # a token: the session is the holder, which is the take-then-run-the-verbs
    # flow `reference/manifest-conventions.md` prescribes.
    if sid and info.get("sessionId") and str(info["sessionId"]) == str(sid):
        if holder_gone(info):
            return {"ours": True, "refresh": True,
                    "why": "held by this session (sessionId %s), under pid %s, "
                           "which is gone on this host" % (sid, info.get("pid"))}
        return {"ours": True,
                "why": "held by this session (sessionId %s)" % (sid,)}
    # THE PID RULE EXCLUDES A CALLER NAMING ANOTHER SESSION, as the token rule
    # does: subagents of one run share its $CLAUDE_PID, so a pid match alone let a
    # different session take a live holder's claim as its own.
    if (ident and info.get("pid") and str(info["pid"]) == str(ident)
            and not other_session):
        return {"ours": True, "why": "held by this session (pid %s)" % (ident,)}
    return {"ours": False,
            "why": "held by %s" % (info.get("sessionId") or info.get("pid")
                                   or info.get("hostname") or "someone else")}


def carried_tokens():
    """The tokens this process carries - its own takes and its parent's."""
    return set((os.environ.get(TOKEN_ENV) or "").split())


def _carry(token, keep):
    """Add `token` to this process's environment, or take it out of it.

    THE ENVIRONMENT IS THE CHANNEL ON PURPOSE: every subprocess a holder starts
    inherits it without the caller doing anything, and a process that did not
    descend from the holder cannot have it. The value names a claim, never a
    person or a machine, and nothing prints it.
    """
    have = [t for t in (os.environ.get(TOKEN_ENV) or "").split() if t != token]
    if keep:
        have.append(token)
    if have:
        os.environ[TOKEN_ENV] = " ".join(have)
    else:
        os.environ.pop(TOKEN_ENV, None)


def _identity(session, pid):
    """Every name THIS run goes by, for comparing against a claim.

    Not what gets written into one -- `_holder_pid` answers that, and the two
    questions came apart the moment the recorded pid had to be the holder's.
    Here the durable spellings are all wanted at once: a lock taken from Bash
    carries `$CLAUDE_CODE_SESSION_ID`, a hook is handed `session_id`, and
    `$CLAUDE_PID` is a third name for the same run, so a comparison that dropped
    one would refuse a run its own claim.
    """
    sid = session or os.environ.get("CLAUDE_CODE_SESSION_ID") or None
    pid = pid or os.environ.get("CLAUDE_PID") or None
    try:
        pid = int(pid) if pid else None
    except (TypeError, ValueError):
        pid = None
    return sid, pid


def anonymous_caller(session=None, pid=None):
    """Whether this run goes by no name a claim could record - no session id
    and no `$CLAUDE_PID` (`_identity`): a terminal, a CI job, a script. A claim
    such a run hands off records neither, so `held_by_us` cannot call it this
    run's, and a caller that took one tells it apart by what else the claim
    says it wrote."""
    return _identity(session, pid) == (None, None)


def _holder_pid(pid, handed_off):
    """The pid to WRITE INTO a claim: the one whose death ends this hold.

    `judge` probes it, so recording a process that outlives the work answers a
    different question than the one asked. A caller that takes the lock and gives
    it back before it returns IS this process, and `os.getpid()` is then the
    identity whose death is the end of the hold -- while a durable session pid,
    alive long after the run it was handed to was killed, answers "still running"
    on behalf of work that stopped, and a claim recording no pid at all leaves the
    age rule holding a lock every run on this machine consults until the threshold
    runs out. Both of those are one killed run stalling every gate; they differ
    only in which door they came through.

    `handed_off` is the other shape, and it is why this default is not universal:
    a command that exits the instant it has taken the lock dies with its own pid,
    so recording that would make every lock taken from a shell read dead at once
    and let the next run seize what the operator is still holding. There the
    holder is the run that invoked the command, named by the caller or by the
    environment -- and with neither available no pid is recorded and the age rule
    applies, which is the answer that shape has always given.
    """
    given = pid or (os.environ.get("CLAUDE_PID") if handed_off else None)
    try:
        given = int(given) if given else None
    except (TypeError, ValueError):
        given = None
    if given is None and not handed_off:
        return os.getpid()
    return given


def _write_lock(path, info):
    """Write via a sibling temp + os.replace, so a reader never sees half a lock;
    under the directory mutex, as every change to a claim file is."""
    d = os.path.dirname(path)
    with _dir_mutex(d or "."):
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".lock-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(info, fh)
            _output.while_shared(lambda: os.replace(tmp, path))
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


# --- the directory mutex ---------------------------------------------------------
def _kernel_primitives():
    """`(fcntl, msvcrt)` - the module of each kernel lock this interpreter has,
    None for one it has not. Imported here rather than at the top: one of the two
    is always absent, and a hook that only asks about a lock never needs either."""
    try:
        import fcntl
    except ImportError:
        fcntl = None
    try:
        import msvcrt
    except ImportError:
        msvcrt = None
    return fcntl, msvcrt


# What `_try_lock` answers for the call that got the lock; a refused call is
# answered with `_output.kernel_lock_refusal`'s reading of its errno.
LOCK_TAKEN = "taken"


def _try_lock(fd, fcntl, msvcrt):
    """One non-blocking attempt at the kernel lock on `fd` -> `(answer, exc)`:
    `LOCK_TAKEN` once this call holds it, else `_output.kernel_lock_refusal`'s
    reading of the OSError the call raised, which comes back beside it."""
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError as exc:
        return _output.kernel_lock_refusal(exc, msvcrt_call=fcntl is None), exc
    return LOCK_TAKEN, None


def _unlock(fd, fcntl, msvcrt):
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
    else:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


@contextlib.contextmanager
def _dir_mutex(ld, primitives=None):
    """Hold the mutex of the lock directory `ld` for the body of a `with`.

    THE ONE PLACE A CLAIM FILE MAY CHANGE. Every create, removal and rewrite of a
    claim in this module runs inside this block, so a check of what a claim is
    and the act taken on it are one step to every other taker that comes through
    here. `flock` on POSIX and `msvcrt.locking` of byte 0 on Windows, both
    released by the kernel when the holder exits however it exits, so a holder
    killed inside the block wedges nothing.

    Raises OSError naming the mutex when it stays held past `MUTEX_SECONDS`, and
    when this interpreter offers neither primitive. `primitives` is
    `(fcntl, msvcrt)`, the modules to use; None asks the interpreter
    (`_kernel_primitives`). Not re-entrant: a body that opened the block again
    would wait on itself until the bound.

    A FILESYSTEM THAT REFUSES THE LOCK CALL ITSELF (`_output.kernel_lock_refusal`
    reads `LOCK_REFUSED`, its explicit set of unsupported-lock errnos) RUNS THE
    BODY WITHOUT IT, and the `with` target is then the sentence saying so - None
    when the mutex is held. Such a mount has no lock for any taker, so refusing
    there would leave the project with no claim at all where it had one before
    the mutex existed; the body runs as it did then, unserialised, and the
    caller puts the sentence in its answer. Every other errno (`LOCK_FAILED`)
    raises, naming the descriptor's mode, and so does a refusal arriving after
    this wait saw the mutex held: that lock exists, and somebody has it.

    The mutex file is opened for writing and, where this user may not write it
    (a clone two OS users share), for reading: `flock` and `msvcrt.locking`
    take a read-only descriptor, while an NFS mount emulating `flock` with
    byte-range locks wants a writable one for an exclusive lock, so writing is
    asked first. It is created 0666 for the umask to narrow.
    """
    fcntl, msvcrt = primitives if primitives is not None else _kernel_primitives()
    if fcntl is None and msvcrt is None:
        raise OSError(errno.ENOLCK, "no kernel lock for the claim mutex in %s: "
                      "this interpreter has neither fcntl.flock nor "
                      "msvcrt.locking, so no claim is changed here"
                      % (ld,))
    mutex = os.path.join(ld, MUTEX_NAME)
    fd, mode = _open_mutex(mutex)
    try:
        deadline = time.monotonic() + MUTEX_SECONDS
        answer, exc = _try_lock(fd, fcntl, msvcrt)
        seen_held = False
        while answer == _output.LOCK_HELD:
            seen_held = True
            if time.monotonic() >= deadline:
                raise OSError(errno.EBUSY, "the claim mutex %s stayed held for "
                              "%.1f s; nothing was changed" % (mutex,
                                                                MUTEX_SECONDS))
            time.sleep(MUTEX_POLL_SECONDS)
            answer, exc = _try_lock(fd, fcntl, msvcrt)
        if answer == _output.LOCK_REFUSED and not seen_held:
            yield _unmutexed(mutex, exc)
            return
        if answer != LOCK_TAKEN:
            raise _lock_call_failed(mutex, mode, exc, seen_held)
        try:
            yield None
        finally:
            _unlock(fd, fcntl, msvcrt)
    finally:
        os.close(fd)


def _open_mutex(mutex):
    """A descriptor on the mutex file -> `(fd, mode)`: read-write, or read-only
    where this user may not write it (`_dir_mutex` says why both); `mode` names
    which, for an error the lock call raises on it."""
    try:
        return os.open(mutex, os.O_RDWR | os.O_CREAT, 0o666), "read-write"
    except PermissionError:
        return os.open(mutex, os.O_RDONLY | os.O_CREAT, 0o666), "read-only"


def _lock_call_failed(mutex, mode, exc, seen_held):
    """The OSError for a lock call `_dir_mutex` may not go on without: one the
    filesystem did not refuse as unsupported, or a refusal after this wait saw
    the mutex held. It keeps the call's errno and names the descriptor mode."""
    if seen_held:
        why = ("the lock call was refused after this wait saw the mutex held, "
               "so the lock exists and somebody has it")
    elif exc.errno == errno.EBADF and mode == "read-only":
        why = ("the descriptor is read-only, and a filesystem emulating flock "
               "with byte-range locks (NFS) takes an exclusive lock only on a "
               "writable one")
    else:
        why = "that is no filesystem declining kernel locks"
    return OSError(exc.errno, "the claim mutex %s could not be locked on a %s "
                   "descriptor (%s): %s; nothing was changed"
                   % (mutex, mode, exc, why))


def _unmutexed(mutex, exc):
    """The sentence an answer carries for a change made without the mutex."""
    return ("no kernel lock on %s - the filesystem refused the lock call "
            "(%s), so this change was made without the claim mutex, as every "
            "claim was before it existed: a second taker at the same moment "
            "is not serialised" % (mutex, exc))


def _link_into_place(tmp, path, link, info):
    """Give the finished claim its real name, or write it where links cannot.

    Raises FileExistsError when that name is already claimed -- that IS the
    exclusivity test, so the caller's contention path runs exactly as it did
    when the create was the test.

    THE NAME BEING TAKEN IS A FACT ABOUT THE FILESYSTEM, NOT ABOUT AN
    EXCEPTION'S TYPE. `link()` reports a name already occupied as
    `FileExistsError` when the occupant is an ordinary file; a name occupied
    by a DIRECTORY reaches a permission refusal on at least one platform this
    project ships on instead -- the identical fact, worded two ways by two
    platforms. Asking the filesystem directly, once, is the check that reads
    the same on both: it is what makes the fallback below reachable only for
    an occupant NEITHER wording can be blamed on, rather than raising a
    platform-specific exception the caller has to have anticipated by name.

    The fallback exists because hard links are not universal, and a filesystem
    without them would otherwise leave a project with no lock rather than a
    weaker one. It reopens the window between the create and the write; what
    lands in that window is an empty claim, which `judge` reads for what it is.
    """
    try:
        link(tmp, path)
    except FileExistsError:
        raise
    except OSError:
        if os.path.exists(path):
            raise FileExistsError("already exists: %s" % (path,))
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(info, fh)


def _claim(path, info, link=os.link):
    """Put a COMPLETE record at `path` -> `{"taken", "exists", "error"}`.

    Exactly one of the three is set. `taken`: this call created the claim.
    `exists`: somebody already has that name, and who they are is the caller's
    next question. `error`: the sentence naming what could not be done, which is
    a different fact from either of the other two and must be reported as one.
    A fourth key, `mutex`, appears only where the filesystem refused the
    directory mutex, carrying `_dir_mutex`'s sentence for the answer.

    THE RECORD LANDS WITH THE CLAIM OR THE FILE IS NOT THERE. A create followed
    by a write is two steps, and a run killed between them leaves a claim naming
    nobody on a lock every run on this machine consults. So the record goes into
    a sibling first and is linked into place, and the LINK is what refuses a name
    already taken -- the same no-window test the exclusive create was, with the
    write moved in front of it instead of behind.

    `link` IS AN ARGUMENT BECAUSE ITS FAILING BRANCH HAS TO BE REACHABLE. The
    fallback under it cannot be reached wherever hard links work, and no suite
    can take them away from the machine it is running on -- so the seam is how
    that branch gets driven at all, and a branch no case can drive is a branch
    nothing proves.
    """
    if os.path.exists(path):
        # ASKED BEFORE THE SIBLING IS BUILT, and not to save the work: a
        # directory can refuse a new file while still holding a live claim, and
        # a taker that reported "could not write" there would send its reader
        # after a permission problem instead of the run that holds the lock.
        return {"taken": False, "exists": True, "error": None}
    try:
        with _dir_mutex(os.path.dirname(path) or ".") as unheld:
            res = _place_claim(path, info, link)
    except OSError as exc:
        if _output.sharing_denied(exc):
            raise               # contention, for `_claim_shared` to wait out
        return {"taken": False, "exists": False, "error": "%s" % (exc,)}
    return dict(res, mutex=unheld) if unheld else res


def _place_claim(path, info, link):
    """`_claim`'s body, for a caller already holding the directory mutex ->
    `_claim`'s three answers; a sharing denial is raised for the caller to wait
    out."""
    tmp = None                  # allocated inside the try, so the removal below
                                # can tell "never created" from "created"
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".",
                                   prefix=".claim-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(info, fh)
        # mkstemp is private to its creator; a lock the whole machine consults
        # has to be readable by whoever else is about to ask about it.
        os.chmod(tmp, 0o644)
        _link_into_place(tmp, path, link, info)
    except FileExistsError:
        return {"taken": False, "exists": True, "error": None}
    except OSError as exc:
        if _output.sharing_denied(exc):
            raise               # contention, for `_claim_shared` to wait out
        return {"taken": False, "exists": False, "error": "%s" % (exc,)}
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass            # a sibling left behind is litter, not a lock:
                                # `collect` reads `.lock` names and nothing else
    return {"taken": True, "exists": False, "error": None}


def _claim_shared(path, info, deadline=None, link=os.link):
    """`_claim`, with a name another process holds open waited out until
    `deadline` (a `time.monotonic()` moment) -> `_claim`'s three answers.

    A denial still there at the deadline is the `error` answer, naming it: the
    claim could not be written, which is not a report that anybody holds it."""
    try:
        return _output.while_shared(lambda: _claim(path, info, link=link),
                                    deadline)
    except OSError as exc:
        return {"taken": False, "exists": False, "error": "%s" % (exc,)}


def _claim_stamp(path):
    """A claim file's identity and its bytes, to tell it from its replacement.

    The question is whether the file judged a moment ago is still the file about
    to be removed. The inode, size and mtime answer it where the filesystem keeps
    them apart; the bytes answer it where it does not - an inode reused at once,
    or a clock too coarse to tell two writes apart - since every claim this
    module writes carries a token of its own. None when there is nothing to stamp.
    """
    try:
        st = os.stat(path)
        with open(path, "rb") as fh:
            body = fh.read()
    except OSError:
        return None
    return (st.st_ino, st.st_size, st.st_mtime_ns, body)


def _read_stamped(path):
    """`(claim, stamp)` - the claim at `path` and the stamp of the very file
    those bytes came from, or `(claim, None)` when the file kept changing.

    A stamp taken after the read can belong to a claim that landed in between:
    the verdict is then reached on the old bytes and handed to `_take_over`
    with the new file's stamp, which matches, and a live claim is removed on a
    dead claim's verdict. So the file is stamped on both sides of the read and
    read again until the two agree, a bounded number of times. A None stamp
    removes nothing (`_take_over`), so a file that never holds still is never
    taken over.
    """
    for _ in range(REVISIT_LIMIT + 1):
        before = _claim_stamp(path)
        current = read_lock(path)
        if _claim_stamp(path) == before:
            return current, before
    return current, None


def _take_over(path, info, stamp, record, link=os.link):
    """Replace the claim `stamp` names -> `_claim`'s answers (`mutex` among
    them), plus `displaced`.

    THE CREATE IS THE TEST HERE TOO, and that is the whole repair. Judging a claim
    and then writing over it is a read followed by a write, so two takers could
    pass one judgement and both write -- and the later one replaced a claim that
    was by then live, which is the state the lock exists to prevent, reached
    through the door built for recovery. So the judged claim is removed only while
    it is still the file that was judged, the name is then taken with the same
    exclusive create a free lock is taken with, and whoever loses that create is
    told it lost instead of overwriting the winner.

    `record` is merged in ONLY where this call removed the claim it judged. A
    holder that let go by itself was displaced by nobody, and a row saying
    otherwise carries a basis for an event no one observed -- which is worse than
    carrying none, because it outlives every reader who could have contradicted it.

    THE CHECK, THE REMOVAL AND THE CREATE ARE ONE HOLD OF THE DIRECTORY MUTEX.
    Checked and removed as two steps, a second taker could pass the same check,
    remove the claim and land its own between them - and the first then removed
    that live claim on its stale check. Under the mutex no other taker changes the
    name between the three.
    """
    try:
        with _dir_mutex(os.path.dirname(path) or ".") as unheld:
            res = _swap_claim(path, info, stamp, record, link)
    except OSError as exc:
        return {"taken": False, "exists": False, "error": "%s" % (exc,),
                "displaced": False}
    return dict(res, mutex=unheld) if unheld else res


def _swap_claim(path, info, stamp, record, link):
    """`_take_over`'s body, for a caller holding the directory mutex."""
    displaced = False
    if stamp is not None and _claim_stamp(path) == stamp:
        try:
            _output.while_shared(lambda: os.unlink(path))
            displaced = True
        except FileNotFoundError:
            pass                # removed by something that does not take the
                                # mutex: the name is free and nothing was taken
                                # from anybody
        except OSError as exc:
            return {"taken": False, "exists": False, "error": "%s" % (exc,),
                    "displaced": False}
    if displaced:
        info = dict(info)
        info.update(record)
    try:
        res = _output.while_shared(lambda: _place_claim(path, info, link))
    except OSError as exc:
        res = {"taken": False, "exists": False, "error": "%s" % (exc,)}
    res["displaced"] = bool(displaced and res["taken"])
    return res


def _displaced_record(info):
    """The identity a takeover row may name, or {} when the claim named nobody."""
    return {k: info.get(k) for k in
            ("sessionId", "hostname", "pid", "startedAt", "note")
            if info.get(k) is not None}


def _unattributed_claim(info, path):
    """What was replaced, for a claim that named nobody -- as a sentence.

    THE ROW MAY NOT CALL THESE ONE THING. A claim with nothing in it is a take
    that never recorded itself; a claim carrying bytes that will not parse is
    something a writer wrote, which is why one reads dead here and the other stays
    live. An empty mapping under a key meaning "the run this was taken from" says
    neither, and reads to a later reader as a run to go looking for.
    """
    if _interrupted_take(info, path):
        return "a take that did not finish recording itself"
    return "a claim that could not be read, so its holder was never named"


# --- taking and giving back ----------------------------------------------------
# `acquire` and `release` take plain arguments rather than an argparse Namespace,
# and that is the whole reason they could move. They were `cmd_acquire(args, out)`
# and `cmd_release(args, out)` in `audit-lock.py`, which meant the only way for
# another module to TAKE a lock was to build an argv and call that command's
# `main()` through the panel's read-side accessor. `_deps` could not see that
# edge (the literal sat in `_panel_state`, so the graph blamed the panel) and it
# was real all the same: a hidden dependency is not a retired one.
#
# AND IT WAS WORSE THAN HIDDEN ON ONE SIDE. That accessor answers with THIS
# module, which has no `main` and never did, so the panel's own write path asked
# for an entry point that does not exist here and fell into a bare handler on
# every save -- a wrong module reaching a caller wearing contention's clothes,
# while the working-tree fallback underneath it went on guarding a clone the
# command line was not using.
#
# SO THE RULE IS NOW A PROPERTY OF THE CALL AND NOT OF THE CALLER'S CARE. Both
# are functions here, `audit-lock.py` wraps them for the CLI, and every caller
# that needs to acquire says so in an import the layer lint can read. A missing
# attribute cannot be reached that way, and a caller that still wraps the call
# owes its handler the distinction the fallback used to swallow: a lock that
# refused and a call that could not be made are different answers, and only one
# of them is about another run.
def held(code):
    """True when an `acquire` return value means the lock IS held.

    `acquire` returns an INT on every path - 0 held, `E_ERR` / `E_USAGE` /
    `E_LIVE` / `E_STALE` otherwise - and two callers tested it with
    `isinstance(handle, dict)`, which is never true of an int. Both defects follow
    from that one misreading and the `try/finally` around it made the first look
    handled: the release never ran, so every proposal write left the index lock on
    disk; and the status was never read, so a refused acquire fell straight into
    the write and changed the manifest with NO LOCK HELD - the exact case the lock
    exists for.

    Published as a function rather than left as `code == 0` at each call site
    because what went wrong was a caller inventing its own reading of this
    contract. There is one reading now and it lives with the contract.

    `E_OURS` IS HELD AND IS NOT `0`. A caller that already had the lock may
    proceed exactly as one that has just taken it; what it may not do is give the
    lock back, and `took()` is the question that separates those. A caller that
    released on this answer would drop the claim out from under the hold that was
    still using it -- the failure the panel's borrowed handle exists to avoid.
    """
    return code in (0, E_OURS)


def took(code):
    """True when THIS call created the claim -- the caller that must release it.

    Published beside `held()` for `held()`'s own reason, one question later. The
    two were one question while there was a single way to hold a lock, and an
    answer for re-entry made them two: proceeding and releasing stopped having
    the same precondition, and a call site left deciding that for itself is
    exactly what put a lock on disk after every write the last time.
    """
    return code == 0


def available(project):
    """True when this project has a lock scheme at all.

    THE THIRD ANSWER, and leaving it out re-broke the panel. `acquire` returns
    `E_ERR` both for "not a git repository" - where there is no lock to take and
    never was - and for a directory or a claim it could not write. A caller that
    refuses to write on every non-zero code therefore refuses in a project with no
    `.git`, which is a case the panel has a documented fallback for: it drops to a
    working-tree lockfile and proceeds under the weaker guarantee.

    So the question is asked BEFORE acquiring, where it has an unambiguous answer,
    rather than inferred afterwards from a code that means two things. Found by the
    browser gate: `held()`'s int-vs-dict repair, correct for a contended lock,
    made every proposal write in a non-git fixture refuse.
    """
    return bool(lock_dir(project))


def refusal(code, name):
    """One line for a caller that could not take `name`, safe to put in a payload.

    THE TERMINAL LINES ARE NOT THIS. `acquire` writes a verdict plus indented
    detail through `out`, and that detail names the HOST the live pid runs on and,
    on two paths, an absolute project directory. Those lines are for a terminal
    the operator is already sitting at. A caller that hands them to a structured
    `findings` list publishes them: the panel paints proposal findings, so the
    first draft of `held()`'s int-vs-dict repair moved a hostname onto an HTTP
    response - the
    same class of leak the machine-identity release existed to close.

    So the caller gets a sentence with no host and no path, and the detail stays
    where it was already going. `/audit:lock status` is the door for "who holds
    it", and it names itself here rather than leaving the reader to look.
    """
    if code == E_LIVE:
        return ("the %s lock is held by a live run -- wait for it, or ask its "
                "owner; `audit-lock.py status` says who and since when" % (name,))
    if code == E_STALE:
        return ("the %s lock is STALE -- its run is gone. Confirm that, then "
                "retake it with --takeover" % (name,))
    if code == E_USAGE:
        return "the %s lock was asked for by a name it does not have" % (name,)
    return ("the %s lock could not be taken (exit %s) -- run `audit-lock.py "
            "status` for the reason" % (name, code))


def release_refusal(code, name):
    """One line for a caller whose RELEASE was declined, safe to put in a payload.

    A DECLINED RELEASE IS THE ONLY NEWS OF A TAKEOVER THE LOSER EVER GETS. The
    lock refuses to let a run give back what is no longer its own, and callers
    silenced that refusal into a no-op printer and then dropped the code -- so a
    session that had been displaced finished its work, cleaned up, and reported
    success, while the sentence saying another run had been writing beside it
    went nowhere. The repair is that the refusal is a value somebody reads.

    `refusal`'s rule about hosts and absolute paths holds here for the same
    reason: this sentence is built for a structured payload, and the terminal
    lines stay where they were already going.
    """
    if code == E_LIVE:
        return ("the %s lock was NOT released -- it is no longer this run's, so "
                "another session took it over while this work was running. "
                "Re-read anything written since before trusting it; "
                "`audit-lock.py status` says who holds it now" % (name,))
    if code == E_USAGE:
        return "the %s lock was asked for by a name it does not have" % (name,)
    return ("the %s lock could not be released (exit %s) -- run `audit-lock.py "
            "status` for the reason" % (name, code))


def _replace_own(path, info, stamp, record, name, out):
    """Write `info` over this session's own claim `stamp` names -> None when it
    landed, else the exit code, with the line saying why already printed.

    Through `_take_over`, so the replacement is decided by the same exclusive
    create a takeover is: a claim that changed hands since it was read is not
    written over, and the caller is told it lost."""
    try:
        res = _take_over(path, info, stamp, record)
    except Exception as exc:
        out("[audit-lock] could not rewrite %s: %s" % (name, exc))
        return E_ERR
    if res["error"]:
        out("[audit-lock] could not rewrite %s: %s" % (name, res["error"]))
        return E_ERR
    if not res["taken"]:
        out("[audit-lock] %s went to another run while it was being rewritten "
            "-- it is NOT yours" % (name,))
        out("             `audit-lock.py status` says who holds it now.")
        return E_LIVE
    _say_unmutexed(res.get("mutex"), out)
    return None


def _rerecord(path, current, stamp, live_pid, name, out, taken=False):
    """Re-record this session's hand-off claim under `live_pid` -> `E_OURS`, `0`
    when `taken`, or the code `_replace_own` refused with.

    THE HOLD IS THE SAME HOLD: its note, session, token and any takeover record
    are kept, so whatever releases it by note or by session still finds it. Only
    the process it names changes, to one that is running, and `refreshedFrom`
    keeps the pid it replaced.

    `taken` IS A HAND-OFF ACQUIRE OVER A HOLD WHOSE PROCESS IS GONE. Nothing that
    took that hold is still running to give it back, so the run asking - a
    resumed session under a new process - is the one that must: the answer is
    `0`, the claim's token is carried, and the line says the hold is this call's.
    Answered `E_OURS` there, the resumed run left the lock on disk at its end,
    naming a process with no release coming. Every other caller gets `E_OURS`:
    the claim is still the hold's to give back, not this call's.
    """
    info = dict(current)
    info.update({"pid": live_pid, "hostname": platform.node(),
                 "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "refreshedFrom": current.get("pid")})
    code = _replace_own(path, info, stamp, {}, name, out)
    if code is not None:
        return code
    if taken:
        if current.get("token") and not current.get("perCall"):
            _carry(current["token"], True)
        out("[audit-lock] acquired %s -- this session's own claim, re-recorded "
            "under pid %s, the run asking, from pid %s, which is gone"
            % (name, live_pid, current.get("pid")))
        out("             Nothing that took it is running to give it back, so "
            "the hold is this call's now: release it at the end of the run.")
        return 0
    out("[audit-lock] %s is this session's -- re-recorded under pid %s, the "
        "run asking, in place of pid %s" % (name, live_pid, current.get("pid")))
    out("             The hold is otherwise unchanged and still not this call's "
        "to give back.")
    return E_OURS


def refresh(project, name, session=None, pid=None, out=print):
    """Make this session's hand-off claim on `name` name the run asking -> code.

    `E_OURS` when the claim is this run's: re-recorded under `pid` (or
    `$CLAUDE_PID`), already naming it, with no pid to name, naming a process that
    is not gone, or not a hand-off claim - whose pid is the process that took
    it, not a run to re-name - each said in its line. `E_LIVE` when the claim is
    not this run's at all; `E_ERR`/`E_USAGE` as `acquire` answers them.

    ONLY A HOLDER THAT IS GONE, OR NONE RECORDED, IS RE-RECORDED. A live recorded
    pid is the process whose release gives the hold back, and `release` compares
    the pid it records: moving the claim onto a second live process of the same
    session made that release read as a takeover and refused it.

    For a caller that already holds the lock through `acquire`'s re-entry answer
    and must not leave it naming a process other than the one running the work:
    a resumed session, or the same session under a second process.
    """
    ld = lock_dir(project)
    if not ld:
        out("[audit-lock] not a git repository: %s" % project)
        return E_ERR
    if not valid_name(name):
        out(name_refusal(name))
        return E_USAGE
    path = os.path.join(ld, name + ".lock")
    current, stamp = _read_stamped(path)
    mine = held_by_us(current, session=session, pid=pid)
    if not mine["ours"]:
        out("[audit-lock] %s is not this run's (%s) -- nothing re-recorded"
            % (name, mine["why"]))
        return E_LIVE
    if not current.get("handedOff"):
        out("[audit-lock] %s is this run's and not a hand-off claim, so the pid "
            "it records is the process that took it -- left as it is" % (name,))
        return E_OURS
    if current.get("pid") and not holder_gone(current, path):
        _live, basis = judge(current, path)
        out("[audit-lock] %s is this session's and its recorded holder is not "
            "gone (%s) -- left as it is" % (name, basis))
        return E_OURS
    live_pid = _holder_pid(pid, True)
    if not live_pid:
        out("[audit-lock] %s is this session's; no pid names the run asking, so "
            "it keeps pid %s" % (name, current.get("pid")))
        return E_OURS
    if str(current.get("pid")) == str(live_pid):
        out("[audit-lock] %s is this session's and already names pid %s"
            % (name, live_pid))
        return E_OURS
    return _rerecord(path, current, stamp, live_pid, name, out)


def taken_from(info, session=None):
    """True when the claim `info` records taking over from THIS session.

    The one fact that tells a run whose lock was taken from it apart from a run
    that never held the lock: both meet a claim naming somebody else, and only
    the first was displaced. A session on both sides, or the answer is None
    compared with None.
    """
    sid, _pid = _identity(session, None)
    if not sid or not isinstance(info, dict):
        return False
    return (info.get("takenOverFrom") or {}).get("sessionId") == sid


def acquire(project, name, note=None, takeover=False, session=None, pid=None,
            out=print, wait=None, handed_off=False, per_call=False, yields=False,
            reclaim=False):
    """Take `name` for this project -> an exit code, which `held()` reads.

    `wait` is how long a LIVE holder is waited out before the refusal is printed,
    defaulting to `default_wait(name)`; zero refuses the moment the name exists. Three
    answers are never waited for, because waiting cannot change any of them: a
    holder that is not alive will not become any more gone, a claim this run
    already holds is this run's, and a claim that could not be written names a
    directory rather than a holder.

    `handed_off` says the lock outlives this process -- a command that exits with
    it still held. `_holder_pid` is where that changes what the claim records,
    and why the default is the other way round.

    `per_call` says the claim belongs to one CALL rather than to this process -
    a server serving requests on threads - so its token is not carried and no
    other call re-enters it (`held_by_us`).

    `yields` marks a claim its OWN session's later hand-off acquire takes over:
    a hold taken for a verb's bookkeeping that a longer hold of the same session
    supersedes, re-taken under that hold's note and no longer yielding, so the
    verb that releases the yielding claim by its note leaves the longer hold in
    place. Another session's acquire meets it as any live claim.

    A claim this session holds whose pid is gone (`held_by_us`'s `refresh`) is
    re-recorded under the run asking (`_rerecord`) rather than answered as
    already held; with no pid to record it is judged like any other claim. A
    `handed_off` acquire that re-records it holds it from then on and answers
    `0` - the resumed run that asked is the one to give it back; any other
    caller is answered `E_OURS`.

    `reclaim` takes over a claim `judge` reads as NOT live - a gone holder, an
    empty claim, one past the age bound - where the default answers `E_STALE`
    for a human to confirm, and refuses a live one exactly as the default does.
    It is not `takeover`: the verdict is the one reached on the claim the
    takeover then removes only while it is still that claim (`_take_over`), so
    a run that took the name in between is refused, never displaced. Asking
    `E_STALE` first and then calling again with `takeover` judges twice, and
    the second call takes over whatever it finds, a live run included.

    Superseding a yielding claim needs the caller to NAME the claim's session:
    a caller with no session id and the holder's `$CLAUDE_PID` is "ours" to
    `held_by_us`'s tie, and that tie is for answering re-entry, not for taking
    a claim over.
    """
    ld = lock_dir(project)
    if not ld:
        out("[audit-lock] not a git repository: %s" % project)
        return E_ERR
    if not valid_name(name):
        out(name_refusal(name))
        return E_USAGE
    try:
        os.makedirs(ld, exist_ok=True)
    except OSError as exc:
        out("[audit-lock] cannot create %s: %s" % (ld, exc))
        return E_ERR
    variant = case_variant(ld, name)
    if variant:
        out("[audit-lock] %s is refused: a lock named %s already exists -- the two differ "
            "only in case, and a case-folding filesystem stores them as one file"
            % (name, variant))
        out("             Refused on every platform, so two runs cannot hold one "
            "claim on Linux that they would share on macOS or Windows.")
        return E_LIVE

    sid, _own = _identity(session, pid)
    holder = _holder_pid(pid, handed_off)
    # `token` is what re-entry is decided by for a claim a process takes for its
    # own write; `handedOff` marks the claim a command exits holding, which its
    # session goes on working under (`held_by_us`).
    info = {"hostname": platform.node(), "note": note or name,
            "token": os.urandom(12).hex(), "handedOff": bool(handed_off)}
    if per_call:
        info["perCall"] = True
    if yields:
        info["yields"] = True
    if holder:
        info["pid"] = holder
    if sid:
        info["sessionId"] = sid

    path = os.path.join(ld, name + ".lock")
    deadline = time.monotonic() + (default_wait(name) if wait is None
                                   else float(wait))
    revisits = 0
    while True:
        # STAMPED EACH TIME ROUND, so the claim dates from when it landed rather
        # than from when the first attempt was refused. The age rule reads this
        # field, and a wait that pre-aged its own claim would shorten the
        # threshold by however long the caller spent waiting.
        info["startedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        claim = _claim_shared(path, info, deadline)
        if claim["taken"]:
            if not per_call:
                _carry(info["token"], True)
            out("[audit-lock] acquired %s%s" % (name, "" if holder else
                                                " (no pid recorded -- age rule applies)"))
            _say_unmutexed(claim.get("mutex"), out)
            return 0
        if claim["error"]:
            # FAIL OPEN, AND SAY WHICH QUESTION WENT UNANSWERED. This lock is a
            # coordination advisory rather than a guard, and an advisory that
            # cannot be written must not stop the work it was advising about --
            # nor reach its caller as an exception, which costs a run rather than
            # a lock. What it must never do is borrow the sentence for a lock
            # that is HELD: nobody was found and nobody was probed, so an
            # operator sent to wait for a live run would be waiting for a run
            # that was never there.
            out("[audit-lock] could not take %s: %s" % (name, claim["error"]))
            out("             NOT a report that %s is held -- the claim could not be "
                "written, so nothing was established about who, if anyone, has it."
                % (name,))
            out("             The lock is advisory: this refuses the LOCK, not the "
                "work. Fall back to whatever guard you have, or fix %s." % (ld,))
            return E_ERR

        current, stamp = _read_stamped(path)
        mine = held_by_us(current, session=session, pid=pid)
        if mine["ours"] and not is_user_name(name):
            same_session = (bool(sid) and str(current.get("sessionId") or "")
                            == str(sid))
            if (handed_off and current.get("yields") and not yields
                    and same_session):
                code = _replace_own(path, info, stamp,
                                    {"supersededNote": current.get("note")},
                                    name, out)
                if code is not None:
                    return code
                if not per_call:
                    _carry(info["token"], True)
                out("[audit-lock] acquired %s from this session's own yielding "
                    "claim (%s) -- the hold is this call's now"
                    % (name, current.get("note") or name))
                return 0
            live_pid = _holder_pid(pid, True) if mine.get("refresh") else None
            if live_pid:
                return _rerecord(path, current, stamp, live_pid, name, out,
                                 taken=handed_off)
            if not mine.get("refresh"):
                # RE-ENTRY IS ANSWERED BEFORE ANYTHING IS WAITED FOR. A command
                # that holds this lock and calls another command that takes it
                # would otherwise spend the whole bound waiting for itself and
                # then be refused by its own claim.
                out("[audit-lock] %s is already yours (%s) -- nothing was taken"
                    % (name, mine["why"]))
                out("             Whatever took it still needs it, so this is "
                    "not yours to give back: proceed, and leave the release to "
                    "the hold that owns it.")
                return E_OURS
            # A claim of this session naming a gone process, with no live pid
            # to re-record it under: judged below like any other claim, which
            # reads it dead.
        live, basis = judge(current, path)
        if not live and not takeover:
            revisits += 1
            if revisits <= REVISIT_LIMIT and (stamp is None
                                              or _claim_stamp(path) != stamp):
                # THE CLAIM JUDGED DEAD IS NOT THE ONE ON DISK NOW. A holder that
                # releases and exits between the read and the verdict reads gone,
                # and a refusal over a claim that no longer stands sends a human
                # to confirm an abandonment nobody left. Ask the name again
                # instead -- a bounded number of times, because this skips the
                # deadline and the sleep: past the bound the refusal below is
                # printed over whatever is on disk then.
                continue
        if takeover or not live or time.monotonic() >= deadline:
            break
        time.sleep(POLL_SECONDS)

    who = _claim_holder(current, path)
    what = current.get("note") or name
    if live and not takeover:
        earlier = _own_earlier_session(current, session, pid)
        if earlier:
            out("[audit-lock] %s is HELD by your own process under an earlier "
                "session id -- %s" % (name, earlier))
            out("             doing: %s" % what)
            out("             basis: %s" % basis)
            for line in _own_release_lines(name, project, earlier,
                                           current.get("pid")):
                out(line)
            return E_LIVE
        out("[audit-lock] %s is HELD by a live run -- %s" % (name, who))
        out("             doing: %s" % what)
        out("             basis: %s" % basis)
        out("             Stop. Do not take this over; wait for it or ask its owner.")
        return E_LIVE
    if not live and not takeover and not reclaim:
        out("[audit-lock] %s looks abandoned -- %s" % (name, who))
        out("             doing: %s" % what)
        out("             basis: %s" % basis)
        out("             Confirm with the human, then rerun with --takeover.")
        return E_STALE

    # THE ROW SAYS WHAT WAS THERE AND NOT WHAT A KEY IMPLIES. A claim that named
    # somebody is named; one that named nobody is described instead, because an
    # empty mapping under `takenOverFrom` reads as a run to go and find and says
    # the same thing for a take that never finished and for bytes nothing could
    # parse -- a distinction this module keeps apart everywhere else.
    record = {"takenOverBasis": basis}
    seized = _displaced_record(current)
    if seized:
        record["takenOverFrom"] = seized
    else:
        record["takenOverFound"] = _unattributed_claim(current, path)
    try:
        res = _take_over(path, info, stamp, record)
    except Exception as exc:
        out("[audit-lock] takeover failed: %s" % exc)
        return E_ERR
    if res["error"]:
        out("[audit-lock] takeover failed: %s" % res["error"])
        return E_ERR
    if not res["taken"]:
        out("[audit-lock] %s went to another run while this takeover was being "
            "decided -- it is NOT yours" % (name,))
        out("             Nothing here was replaced. `audit-lock.py status` "
            "says who holds it now.")
        return E_LIVE
    if not per_call:
        _carry(info["token"], True)
    if not res["displaced"]:
        out("[audit-lock] acquired %s -- the claim this was to take over from "
            "was already gone, so nothing was displaced" % (name,))
        _say_unmutexed(res.get("mutex"), out)
        return 0
    out("[audit-lock] took over %s from %s" % (name, who))
    out("             basis: %s" % basis)
    _say_unmutexed(res.get("mutex"), out)
    if live:
        out("             WARNING: that run looked LIVE. Both sessions may now write.")
    return 0


def _release_conflict(held, session, pid):
    """`{"mismatch", "who"}` -- does the WHOLE identity a claim recorded rule
    this caller out from releasing it?

    A take records a session id AND a pid; comparing the session alone left
    the pid recorded and never read, so two processes sharing one session --
    each a real taker with its own pid -- could not be told apart, and the
    second one's release succeeded against a claim the first still holds.
    Both fields are compared now, and a mismatch on EITHER is enough to
    refuse: an unrecorded field proves nothing, the same rule the age
    fallback already applies when no identity was written at all, so only a
    field that IS recorded on the claim and DOES differ counts.

    THE CANDIDATE SET HAS TWO MEMBERS, NOT ONE, and that is what keeps an
    ordinary same-process round trip from refusing itself. A caller that took
    the lock and means to give it back before it returns recorded
    `os.getpid()` at acquire time (`_holder_pid`'s reason); a caller that took
    it through a command that then exited recorded `$CLAUDE_PID` instead.
    Release cannot know which shape produced the claim it is reading, so both
    of this call's own spellings are offered and either is accepted -- which
    is what stops the ordinary in-process pattern (acquire, then release,
    with no pid ever handed to either call) from reading `$CLAUDE_PID` as a
    stranger's pid and refusing a caller its own claim.
    """
    if not isinstance(held, dict) or not held:
        return {"mismatch": False, "who": "someone else"}
    # A HOLDER THAT IS DEAD ON THIS HOST is displaced by nobody: its run is gone,
    # so releasing its claim takes the lock from no one. Refusing it made the
    # recovery line the panel prints for a crashed panel a command that always
    # failed. A holder on another host, or one with no pid, is not known dead and
    # keeps the identity rule below.
    if holder_gone(held):
        return {"mismatch": False, "who": "a run that is gone"}
    sid, ident = _identity(session, pid)
    owner = held.get("sessionId")
    session_mismatch = bool(owner) and bool(sid) and str(owner) != str(sid)
    candidates = set(str(c) for c in (os.getpid(), ident) if c is not None)
    holder_pid = held.get("pid")
    pid_mismatch = (holder_pid is not None
                    and str(holder_pid) not in candidates)
    if session_mismatch:
        who = owner
    elif pid_mismatch:
        who = "pid %s" % (holder_pid,)
    else:
        who = owner or holder_pid or held.get("hostname") or "someone else"
    return {"mismatch": session_mismatch or pid_mismatch, "who": who}


def release(project, name, session=None, pid=None, force=False, out=print):
    ld = lock_dir(project)
    if not ld:
        out("[audit-lock] not a git repository: %s" % project)
        return E_ERR
    if not valid_name(name):
        out(name_refusal(name))
        return E_USAGE
    # REFUSED ONLY WHERE THE UNLINK WOULD HIT THE OTHER SPELLING: the exact name
    # is not in the directory, a variant is, so the filesystem folds case and
    # `path` IS that variant's file. With the exact name listed the two are two
    # files, and this one - `--force` included - is released like any other.
    variant = case_variant(ld, name)
    if variant and not _listed(ld, name):
        out("[audit-lock] %s differs only in case from the lock %s, which this "
            "case-folding filesystem stores as the same file -- refused so that "
            "releasing one spelling cannot remove the other" % (name, variant))
        return E_USAGE
    path = os.path.join(ld, name + ".lock")
    if not os.path.exists(path):
        out("[audit-lock] %s was not held -- nothing to release" % name)
        return 0
    held, stamp = _read_stamped(path)
    conflict = _release_conflict(held, session, pid)
    # Releasing a lock that is no longer yours is how a session that was taken
    # over finds out -- today it deletes the winner's lock and neither ever knows.
    if conflict["mismatch"] and not force:
        earlier = _own_earlier_session(held, session, pid)
        if earlier:
            # Not a takeover: nobody displaced this caller. The holder is its
            # own process under the session id it had before.
            out("[audit-lock] %s is NOT released -- held by your own process "
                "under an earlier session id (%s)" % (name, earlier))
            for line in _own_release_lines(name, project, earlier,
                                           held.get("pid")):
                out(line)
            return E_LIVE
        out("[audit-lock] %s is NOT yours to release -- held by %s"
            % (name, conflict["who"]))
        out("             You were taken over. Anything you wrote since may have")
        out("             raced that session. Re-read the shard before trusting it.")
        if taken_from(held, session):
            out("             (this lock records taking over from you)")
        return E_LIVE
    try:
        removed, unheld = _remove_claim(path, stamp)
    except OSError as exc:
        out("[audit-lock] cannot remove %s: %s" % (path, exc))
        return E_ERR
    if removed == "changed":
        out("[audit-lock] %s is NOT released -- it changed hands while this "
            "release was being decided, and nothing was removed" % (name,))
        out("             `audit-lock.py status` says who holds it now.")
        return E_LIVE
    if held.get("token"):
        _carry(held["token"], False)
    out("[audit-lock] released %s" % name if removed == "removed" else
        "[audit-lock] %s was let go while this release was being decided -- "
        "nothing to release" % (name,))
    _say_unmutexed(unheld, out)
    return 0


def _say_unmutexed(unheld, out):
    """Put a change made without the directory mutex into the answer."""
    if unheld:
        out("             mutex: %s" % (unheld,))


def _remove_claim(path, stamp):
    """Remove the claim at `path` while it is still the one `stamp` names ->
    `(verdict, unheld)`: "removed", "gone" when no claim is there, or "changed"
    when another one is (a None stamp is never the one there), beside the
    `_dir_mutex` sentence for a removal made without the mutex, else None. The
    re-check and the removal are one hold of the directory mutex, so a claim
    landed since the release judged the old one is never the one removed."""
    with _dir_mutex(os.path.dirname(path) or ".") as unheld:
        now = _claim_stamp(path)
        if now is None:
            return "gone", unheld
        if stamp is None or now != stamp:
            return "changed", unheld
        _output.while_shared(lambda: os.unlink(path))
        return "removed", unheld


def collect(project):
    """[{name, live, basis, info}] for every lock held, newest note first."""
    ld = lock_dir(project)
    rows = []
    if not ld or not os.path.isdir(ld):
        return rows
    try:
        names = sorted(n for n in os.listdir(ld) if n.endswith(".lock"))
    except OSError:
        return rows
    for n in names:
        path = os.path.join(ld, n)
        info = read_lock(path)
        live, basis = judge(info, path)
        rows.append({"name": n[:-len(".lock")], "live": live,
                     "basis": basis, "info": info})
    return rows


# --- resource locks -----------------------------------------------------------
# A gate step naming a machine resource (`executor.gateResources`) holds one
# kernel lock per resource for as long as the step runs. The file sits in
# `lock_dir`, so every worktree of one repository asks the same lock, and the
# kernel frees it when its holder dies, so no claim is ever left to judge.
RESOURCE_POLL_SECONDS = 0.2
UNNAMED_HOLDER = "a holder that has not named itself"
# Between a waiter and a thread ident in a wait record's name; `_resource_slug`
# never keeps it, so no waiter's records start with another waiter's name.
WAIT_THREAD_MARK = "@"


def _resource_slug(resource):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in resource)


def resource_paths(ld, resource):
    """`(lock, holder)`: the file the kernel lock is taken on, and the file
    naming who holds it, for `resource` in the lock directory `ld`."""
    stem = os.path.join(ld, "resource-%s" % (_resource_slug(resource),))
    return stem + ".lock", stem + ".holder"


def resource_wait_path(ld, waiter, thread=None):
    """The record one thread of a run keeps while it waits for a resource,
    named by `waiter` - the launch token a drive handed the run, else its pid
    - and by `thread`, the waiting thread's ident (the calling thread's when
    None). Threads of one run wait under one `waiter`, so a record named by
    the waiter alone would be emptied by whichever thread acquired first
    while another still waited. A record is emptied (`_drop`), never removed,
    so the directory holds one small file per thread that ever waited."""
    thread = threading.get_ident() if thread is None else thread
    return os.path.join(ld, "resource-waits", "%s%s%s.json" % (
        _resource_slug(str(waiter)), WAIT_THREAD_MARK, thread))


def resource_wait_records(ld, waiter):
    """The paths of every wait record `waiter` keeps in `ld`, one per thread
    that ever waited under it, in name order."""
    prefix = _resource_slug(str(waiter)) + WAIT_THREAD_MARK
    folder = os.path.join(ld, "resource-waits")
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names
            if n.startswith(prefix) and n.endswith(".json")]


def _read_text(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _drop(path):
    """Empty `path`, which every reader takes as nothing recorded; never an
    unlink, which is a claim-file mutation reserved for the directory mutex."""
    try:
        with open(path, "w", encoding="utf-8", newline="\n"):
            pass
    except OSError:
        pass


def _live_wait(path):
    """The wait record at `path` - `{resource, holder, since, pid}` - while
    the process that wrote it is alive, else None."""
    text = _read_text(path)
    if not text:
        return None
    try:
        got = json.loads(text)
    except ValueError:
        return None
    if not (isinstance(got, dict) and got.get("resource")):
        return None
    pid = got.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool):
        return None
    return got if pid_alive(pid) is True else None


def resource_wait_of(project, waiter):
    """The wait `waiter` (a launch token or a pid) is in - `{resource, holder,
    since, pid}`, from the first record in name order of any of its threads
    whose writer is alive and still waiting for a resource - else None."""
    ld = lock_dir(project)
    if ld is None or waiter is None or isinstance(waiter, bool):
        return None
    for path in resource_wait_records(ld, waiter):
        got = _live_wait(path)
        if got is not None:
            return got
    return None


def _take_resource(fd, ld, resource, holder, on_wait, poll, waiter):
    """Poll the kernel lock on `fd` until it is held; `None` when it was free,
    else `{resource, seconds, holder}` naming whom it waited behind. A refusal
    that is not "held by another" is raised, never waited on."""
    fcntl, msvcrt = _kernel_primitives()
    _lock_path, holder_path = resource_paths(ld, resource)
    wait_path = resource_wait_path(
        ld, os.getpid() if waiter is None else waiter)
    asked, behind = time.monotonic(), None
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        while True:
            answer, exc = _try_lock(fd, fcntl, msvcrt)
            if answer == LOCK_TAKEN:
                break
            if answer != _output.LOCK_HELD:
                raise exc
            # The holder names itself just after it takes the lock, so a
            # blank name is asked again on the next poll.
            named = _read_text(holder_path)
            if behind is None or (named and behind == UNNAMED_HOLDER):
                first = behind is None
                behind = named or UNNAMED_HOLDER
                _write_text(wait_path, json.dumps({
                    "resource": resource, "holder": behind, "since": since,
                    "pid": os.getpid()}))
                if first and on_wait is not None:
                    on_wait(resource, behind)
            time.sleep(poll)
    finally:
        if behind is not None:
            _drop(wait_path)
    _write_text(holder_path, holder)
    if behind is None:
        return None
    return {"resource": resource, "holder": behind,
            "seconds": round(time.monotonic() - asked, 3)}


@contextlib.contextmanager
def resource_lock(project, resource, holder, on_wait=None,
                  poll=RESOURCE_POLL_SECONDS, waiter=None):
    """Hold `resource` of `project`'s repository for the body of a `with`,
    waiting while another process holds it. Yields `_take_resource`'s answer:
    None when it was free, else the wait. `holder` is the text a waiter reads
    back; `waiter` names the wait records (`resource_wait_path`) a drive reads
    the wait from, the process's pid when None. Raises OSError when the
    repository has no git common dir."""
    ld = lock_dir(project)
    if ld is None:
        raise OSError("no git common dir at %s to hold resource %r in"
                      % (project, resource))
    os.makedirs(ld, exist_ok=True)
    lock_path, holder_path = resource_paths(ld, resource)
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        waited = _take_resource(fd, ld, resource, holder, on_wait, poll,
                                waiter)
        try:
            yield waited
        finally:
            # Dropped while still held, so it never deletes the next holder's.
            _drop(holder_path)
            fcntl, msvcrt = _kernel_primitives()
            _unlock(fd, fcntl, msvcrt)
    finally:
        os.close(fd)


# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
