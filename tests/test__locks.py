#!/usr/bin/env python3
"""
The cases for `_locks.py` — the lock library, and the boundary that made it one.

`audit-lock.py`'s own cases live in `test_audit_lock.py` and run over these
same functions through that command's aliases; they are not repeated here. What
this file asserts is the thing that suite structurally cannot: that there is ONE
implementation, that `audit-lock.py` re-exports it rather than keeping a copy,
and that the module is reachable and self-sufficient at layer 1 — which is the
whole reason four callers could stop loading a command to ask about a lock.

WHY THAT IS WORTH ITS OWN FILE. A split leaves two ways to be wrong and only one
of them shows up in behaviour. The first — the extraction broke something — is
what the cases next door catch, and they caught a real one (`audit-task`'s
acquire path). The second is silent: someone pastes a helper back into
`audit-lock.py`, both files work, both suites stay green, and the two drift for
months. Only an identity assertion fails on that, and only if something makes it.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import errno
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (SCRIPTS_DIR, HOOKS_DIR, py_files: the private-name scan)
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _locks as M                                 # noqa: E402

_CMD = _loader.load_script("audit-lock.py", modname="audit_lock_boundary")


# --- cases --------------------------------------------------------------------
def _table_state(pid):
    """The process-table state letters of `pid` ("Z..." is a zombie), "" if unreadable.

    Read here from the table itself - /proc where it exists, `ps` elsewhere - and
    not through the module under test, so the fixture's claim to be a zombie does
    not come from the code whose reading of it is being judged.
    """
    try:
        with open(os.path.join(os.sep, "proc", str(pid), "stat")) as fh:
            return fh.read().rpartition(")")[2].split()[0]
    except (OSError, IndexError):
        pass
    try:
        return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              universal_newlines=True).stdout.strip()
    except OSError:
        return ""


def _bare_signal_sees(pid):
    """Whether `kill(pid, 0)` succeeds - the probe this module's rule replaced.

    A function of its own, away from the case that kills the fixture: the suite
    that forbids reading a killed process's liveness with signal 0 after a kill in
    the same function (test_run_test_gate.py) is right about every case but this
    one, where the signal read IS the evidence that the fixture is a zombie.
    """
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


# --- an exited process nobody has reaped yet reads dead -----------------------
def _zombie_cases(check):
    """A killed child is a zombie until its parent calls wait, and a zombie still
    answers `kill(pid, 0)`: the bare signal probe called it alive, to every
    caller that is not the parent (only the parent can reap it, so waitpid is no
    answer for a pid we do not own - it raises ECHILD). The fixture is confirmed
    to BE a zombie from the process table and from the signal probe before the
    answer is read, so a platform where the child is reaped early fails loudly
    rather than passing for the wrong reason. Windows keeps no zombies: pl1 is
    that platform's case.

    A table nobody here may read is the one other way the fixture cannot be
    confirmed, and that is a skip carrying the refusal `_harness.state_refusal`
    read on its own - never a red over a zombie this run cannot see. A table
    that IS readable keeps both cases asserting, so a product that answers
    wrongly while `ps` works is still red.
    """
    if os.name == "nt":
        print("SKIP pz* (Windows has no unreaped-zombie state)")
        return
    _zomb = subprocess.Popen([sys.executable, "-c",
                              "import time; time.sleep(120)"])
    _live = subprocess.Popen([sys.executable, "-c",
                              "import time; time.sleep(120)"])
    try:
        _zomb.kill()                      # SIGKILL; deliberately NOT waited for
        _refused = _harness.state_refusal()
        _state = ""
        _deadline = time.time() + 10
        while _refused is None and time.time() < _deadline:
            _state = _table_state(_zomb.pid)
            if _state.startswith("Z"):
                break
            time.sleep(0.05)
        _signal_ok = _bare_signal_sees(_zomb.pid)
        if _refused is not None:
            for _label in ("pz0 the fixture is an unreaped zombie",
                           "pz0b pid_alive reads an unreaped zombie as gone"):
                _harness.skip(check, _label,
                              "the process table is unreadable here: %s"
                              % (_refused,), True)
        else:
            check("pz0 the fixture is an unreaped zombie the bare signal probe "
                  "still sees (state %r, kill(pid, 0) answered: %s)"
                  % (_state, "success" if _signal_ok else "an error"),
                  _state.startswith("Z") and _signal_ok)
            _zomb_answer = M.pid_alive(_zomb.pid)
            _live_answer = M.pid_alive(_live.pid)
            check("pz0b pid_alive reads an unreaped zombie as gone and a live "
                  "process as alive",
                  _zomb_answer is False and _live_answer is True,
                  "zombie answered %r, live answered %r"
                  % (_zomb_answer, _live_answer))
        _zomb.wait()
        _reaped = M.pid_alive(_zomb.pid)
        check("pz1 the same pid still reads gone once it is reaped, so the "
              "zombie reading and the missing-pid reading agree: %r"
              % (_reaped,), _reaped is False)
    finally:
        for _p in (_zomb, _live):
            try:
                _p.kill()
            except OSError:
                pass
            _p.wait()


# --- a process table `ps` is refused for ----------------------------------------
def _refused_ps_cases(check):
    """Where `ps` is the only reader of a process's state and it is refused, the
    pid is present and its state is unknown - neither the zombie a gone holder
    leaves nor a process proven running. The product answers that third reading
    with its basis, counts it as live (an unknown state must not let a live
    holder older than the stale bound be taken over), and the zombie cases skip
    by the refusal instead of going red. The refusal is injected with a `ps` of
    the suite's own on PATH, as a sandbox's exit 71 or an unstartable binary.
    """
    if os.name == "nt":
        _harness.skip(check, "zr1 a refused ps is a third liveness answer",
                      "no unreaped-zombie state, so no state letter is read",
                      os.name == "nt")
        return
    sleeper = subprocess.Popen([sys.executable, "-c",
                                "import time; time.sleep(120)"])
    proj = tempfile.mkdtemp(prefix="audit-locks-refused-ps-")
    try:
        pid = sleeper.pid
        # On a host with /proc the state is read there and `ps` is never asked,
        # so the stub changes nothing: the expectation follows the reader.
        proc_reads = os.path.isfile(os.path.join(os.sep, "proc", str(pid), "stat"))

        refused = _harness.with_stub_ps(lambda: M._is_zombie(pid), "exit 71")
        check("zr1 with ps refused (exit 71) the zombie reading is None - "
              "unknown, not the False that read a zombie alive - with a reason "
              "naming the refusal: %r" % (refused,),
              (refused[0] is False if proc_reads else
               isinstance(refused, tuple) and refused[0] is None
               and "exited 71" in refused[1]))
        unstartable = _harness.with_stub_ps(lambda: M._is_zombie(pid), None)
        check("zr2 ...and the same for a ps that cannot be started at all, the "
              "reason naming the error the start raised: %r" % (unstartable,),
              (unstartable[0] is False if proc_reads else
               isinstance(unstartable, tuple) and unstartable[0] is None
               and "EACCES" in unstartable[1]))

        seen = _harness.with_stub_ps(
            lambda: (M.liveness(pid), M.pid_alive(pid)), "exit 71")
        check("zr3 a present pid whose state ps was refused for reads LIVE with "
              "the basis said - present, state unverified, and why - never gone "
              "and never the unknown that falls back to age: %r" % (seen,),
              seen[1] is True and seen[0].get("alive") is True
              and (proc_reads or (seen[0].get("state") == "unverified"
                                  and "exited 71" in seen[0].get("basis", ""))))

        # SECOND DIRECTION: a ps that RUNS is read for its answer. A product
        # answering "unknown" for every ps would pass zr1-zr3; these fail it.
        zombie = _harness.with_stub_ps(
            lambda: (M._is_zombie(pid), M.liveness(pid), M.pid_alive(pid)),
            "echo Z; exit 0")
        running = _harness.with_stub_ps(
            lambda: (M._is_zombie(pid), M.liveness(pid), M.pid_alive(pid)),
            "echo Ss; exit 0")
        check("zr4 SECOND DIRECTION: a ps that runs and prints `Z` reads the pid "
              "as a zombie, gone; one printing `Ss` reads it running - so the "
              "reading follows ps's answer, and unknown is only for a refusal: "
              "%r" % ((zombie, running),),
              proc_reads or (
                  zombie[0][0] is True and zombie[2] is False
                  and zombie[1].get("state") == "zombie"
                  and running[0][0] is False and running[2] is True
                  and running[1].get("state") == "running"))

        if not shutil.which("git"):
            _harness.skip(check, "zr5 a holder whose state is unverified is not "
                          "taken over", "git provides the shared directory a "
                          "lock lives in", True)
        else:
            subprocess.call(["git", "init", "-q", proj])
            path = os.path.join(M.lock_dir(proj), "index.lock")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            # Older than the stale bound, so an unknown verdict that fell back
            # to age would take it.
            old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(
                time.time() - (M.STALE_MINUTES * 2 + 5) * 60))
            held = {"sessionId": "s-HOLD", "pid": pid,
                    "hostname": platform.node(), "handedOff": False,
                    "token": "t-hold", "note": "a long run", "startedAt": old}
            M._write_lock(path, held)
            lines = []
            verdict = _harness.with_stub_ps(lambda: M.judge(held, path),
                                            "exit 71")
            code = _harness.with_stub_ps(
                lambda: M.acquire(proj, "index", note="n", session="s-NEW",
                                  pid=os.getpid(), wait=0, out=lines.append),
                "exit 71")
            check("zr5 a holder present past the stale bound whose state ps was "
                  "refused for is judged live with the refusal said, and the "
                  "lock is refused as held - not taken, not called abandoned: "
                  "%r" % ((verdict, code, lines),),
                  verdict[0] is True and code == M.E_LIVE
                  and M.read_lock(path) == held
                  and (proc_reads or ("exited 71" in verdict[1]
                                      and any("exited 71" in x for x in lines))))

        # The zombie cases, run with ps refused: where /proc does not answer
        # they skip naming the refusal and fail nothing; where it does they run.
        got = _harness.with_stub_ps(lambda: _harness.recorded(_zombie_cases),
                                    "exit 71")
        skipped = [c for c in got if "SKIPPED HERE" in c[0]]
        failed = [c for c in got if not c[1]]
        check("zr6 with ps refused the zombie cases skip by the refusal - "
              "pz0 and pz0b each named, the reason carrying ps's exit - and "
              "fail nothing: %r" % (got,),
              not failed and len(got) == 3
              and (proc_reads and not skipped
                   or sorted(c[0].split()[0] for c in skipped) == ["pz0", "pz0b"]
                   and all("exited 71" in c[0] for c in skipped)))
    finally:
        sleeper.kill()
        sleeper.wait()
        shutil.rmtree(proj, ignore_errors=True)


def _cases(check):
    # --- the boundary ---------------------------------------------------------
    # Every name `audit-lock.py` spells must BE this module's object. A copy
    # pasted back there passes every behavioural case in both suites and fails
    # only here.
    # Public names only: a private helper is this module's own business, and
    # `hg4` holds that no other module reaches one.
    _shared = ("STALE_MINUTES", "pid_alive", "judge", "lock_dir",
               "valid_name", "read_lock", "collect", "acquire", "release")
    _forked = sorted(n for n in _shared
                     if getattr(_CMD, n, None) is not getattr(M, n))
    check("b1 audit-lock.py re-exports all %d shared names as THIS module's own "
          "objects - not one is a second implementation: %r"
          % (len(_shared), _forked),
          _forked == [])
    # The second direction, and it reads vacuous next to b1 on purpose: b1 also
    # passes if a name is simply missing from `audit-lock.py`, because
    # `getattr(..., None) is getattr(M, n)` would then compare None to a function
    # and... would fail. So this is not that. What b2 catches is the opposite
    # mutation: `_shared` shrinking. A future edit that stops re-exporting
    # `judge` would make b1 vacuously true over a shorter list unless the list is
    # itself checked against what the command actually carries.
    _missing = sorted(n for n in _shared if not hasattr(_CMD, n))
    check("b2 ...and every one of them is actually PRESENT on audit-lock.py, so "
          "b1 cannot pass over a list that quietly got shorter: %r" % (_missing,),
          _missing == [])
    check("b3 the exit codes are this module's, not the command's - "
          "`audit-task.py` branches on E_LIVE/E_STALE and must not import a CLI "
          "to learn what they mean",
          (M.E_LIVE, M.E_STALE, M.E_USAGE, M.E_ERR) == (3, 4, 2, 1)
          and (_CMD.E_LIVE, _CMD.E_STALE) == (M.E_LIVE, M.E_STALE))
    check("b4 `main` stayed with the command - the half that is genuinely a CLI "
          "did NOT come down here, which is what keeps this module cheap enough "
          "for hooks/_config.py to load on every tool call",
          callable(getattr(_CMD, "main", None)) and not hasattr(M, "main"))
    check("b5 ...and neither did argparse. A hook resolves this file by path on "
          "every Edit; an argument parser it never calls is pure startup cost",
          not hasattr(M, "argparse") and hasattr(_CMD, "argparse"))

    # --- liveness -------------------------------------------------------------
    tmp = tempfile.mkdtemp(prefix="audit-locks-")
    try:
        path = os.path.join(tmp, "index.lock")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"pid": os.getpid(), "hostname": "thishost"}, fh)

        live, basis = M.judge({"pid": os.getpid(), "hostname": "thishost"},
                              path, host="thishost")
        check("j1 a running pid on THIS host is live at any age, and the basis "
              "names the pid rather than asserting it",
              live is True and str(os.getpid()) in basis, basis)

        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        live, basis = M.judge({"pid": dead.pid, "hostname": "thishost"}, path,
                              host="thishost")
        check("j2 a dead pid on this host is stale AT ONCE - no waiting for an "
              "age threshold, which is the whole point of liveness over age",
              live is False and "gone" in basis, basis)

        live, basis = M.judge({"pid": 1, "hostname": "elsewhere"}, path,
                              host="thishost")
        check("j3 another host falls back to the age rule and SAYS SO - the "
              "verdict is only as good as the basis printed beside it",
              "not this host" in basis and "threshold" in basis, basis)

        live, basis = M.judge({}, path, host="thishost")
        check("j4 no pid at all is not an error and not a crash: it is the age "
              "rule, named", "no pid recorded" in basis, basis)
        check("j5 a fresh no-pid lock reads LIVE, because every uncertainty "
              "resolves toward refusing - a false 'dead' costs two writers and a "
              "corrupted shard, a false 'alive' costs one deleted file",
              live is True)
        check("j6 a non-dict info does not raise - `read_lock` returns {} for a "
              "corrupt file and `judge` has to survive being handed it",
              M.judge("not a dict", path, host="h")[0] in (True, False))

        # --- names ------------------------------------------------------------
        # EVERY FIXED NAME IS LEGAL, AND THE LIST IS THE SUBJECT rather than a
        # copy of it: a name added to `FIXED_NAMES` and not to `valid_name` is a
        # taker the library would refuse, which is how a lock comes to be taken
        # some other way.
        _illegal = [n for n in M.FIXED_NAMES if not M.valid_name(n)]
        check("n1 every name this library issues under a fixed spelling is a "
              "name it accepts, and a per-phase one is too: %r" % (_illegal,),
              _illegal == [] and M.valid_name("phase-P1") and M.FIXED_NAMES)
        _escapes = [n for n in ("..", "a/b", "phase-../x", "phase-a/b", "",
                                "phase-", "Index", "phase")
                    if M.valid_name(n)]
        check("n2 ...and nothing that could escape the lock directory is: %r"
              % (_escapes,), _escapes == [])
        # THE BACKFILL'S NAME IS ONE OF THEM, and this is the case that goes red
        # if the ledger lock is taken back out of the shared library: `acquire`
        # refuses a name it does not know, so a taker outside this list has to
        # write its own claim - which is a lock nothing else can be refused by.
        check("n3 the usage backfill's lock is a name this library issues, so "
              "the rewrite of the monthly ledger files is coordinated by the "
              "same claim every other writer here takes: %r" % (M.FIXED_NAMES,),
              M.valid_name("usage") and "usage" in M.FIXED_NAMES)
        _nm_proj = tempfile.mkdtemp(prefix="audit-locks-name-")
        try:
            subprocess.call(["git", "init", "-q", _nm_proj])
            _bad_out = []
            _bad_code = M.acquire(_nm_proj, "ledger", out=_bad_out.append)
            _bad_said = " ".join(_bad_out)
            check("n4 ...and a name it does NOT issue is a usage error listing "
                  "what it would have accepted, rather than a lock taken under "
                  "a spelling nobody else asks about: %r" % (_bad_said,),
                  _bad_code == M.E_USAGE
                  and all(n in _bad_said for n in M.FIXED_NAMES)
                  and not os.path.exists(os.path.join(M.lock_dir(_nm_proj),
                                                      "ledger.lock")))
        finally:
            shutil.rmtree(_nm_proj, ignore_errors=True)

        # --- the user namespace -----------------------------------------------
        # A name user tooling takes is `user-<name>`. The prefix is what keeps it
        # out of the plugin's vocabulary, and the rules on the rest are what keep
        # two spellings from being one file on a case-folding filesystem.
        _user_ok = ("user-e2e", "user-e2e-backend", "user-db_1", "user-a",
                    "user-" + "a" * M.USER_NAME_MAX)
        _user_refused = [n for n in _user_ok if not M.valid_name(n)]
        check("u1 a namespaced user lock is a name this library accepts, so "
              "worktree tooling can share the plugin's cross-worktree lock: %r"
              % (_user_refused,), _user_refused == [])
        _user_bad = ("user-", "user-E2E", "user-a/b", "user-..", "user-.x",
                     "user-x.lock", "user--x", "user-x-", "user-_x",
                     "user-" + "a" * (M.USER_NAME_MAX + 1), "User-e2e",
                     "user-e 2e")
        _user_admitted = [n for n in _user_bad if M.valid_name(n)]
        check("u2 ...and a user name outside the stated rules is refused - an "
              "upper-case letter, a dot, a separator, an edge punctuation mark "
              "or an overlong name: %r" % (_user_admitted,),
              _user_admitted == [])
        # SPOOFING IS THE SECOND HALF. A user lock can never EQUAL a plugin name
        # because of its prefix; this is the case for one that would READ as one
        # in `audit-lock.py status`, and for one nested inside another user name.
        _spoofs = ["user-index", "user-usage", "user-phase-p1",
                   "user-user-e2e"] + ["user-" + n for n in M.FIXED_NAMES]
        _spoofed = [n for n in _spoofs if M.valid_name(n)]
        check("u3 ...and a user name whose own part is a plugin lock name is "
              "refused, so no user lock reads as the index, the ledger or a "
              "phase: %r" % (_spoofed,), _spoofed == [])
        _crossed = [n for n in _user_ok
                    if M.is_plugin_name(n) or n in M.FIXED_NAMES
                    or n.startswith("phase-")]
        check("u4 ...and no user name is a plugin name under any of the three "
              "shapes the plugin's own readers key on: %r" % (_crossed,),
              _crossed == [] and M.is_plugin_name("index")
              and M.is_plugin_name("phase-P1")
              and not M.is_plugin_name("user-e2e"))
        _u_proj = tempfile.mkdtemp(prefix="audit-locks-user-")
        try:
            subprocess.call(["git", "init", "-q", _u_proj])
            _u_out = []
            _u_code = M.acquire(_u_proj, "user-e2e", out=_u_out.append,
                                session="s-user", pid=os.getpid())
            check("u5 acquire takes a user lock in the shared lock directory: "
                  "%r" % (" ".join(_u_out),),
                  _u_code == 0 and os.path.isfile(os.path.join(
                      M.lock_dir(_u_proj), "user-e2e.lock")))
            _u_bad_out = []
            _u_bad = M.acquire(_u_proj, "user-E2E", out=_u_bad_out.append)
            _u_said = " ".join(_u_bad_out)
            check("u6 ...and a refused user name is a usage error whose message "
                  "states the user-name rules, not only the plugin's names: %r"
                  % (_u_said,),
                  _u_bad == M.E_USAGE and "user-<name>" in _u_said
                  and M.USER_NAME_RULES in _u_said)
            _rel_out = []
            _rel = M.release(_u_proj, "user-E2E", out=_rel_out.append)
            check("u7 a malformed user name is refused by RELEASE with the same "
                  "sentence acquire prints, rules included: %r"
                  % (" ".join(_rel_out),),
                  _rel == M.E_USAGE and M.USER_NAME_RULES in " ".join(_rel_out))
            # EXCLUSION BY HOLDER. `u5` holds user-e2e as (s-user, this pid); the
            # same identity asking again is what parallel subagents of one
            # session look like, and it must be refused, not told "yours".
            _again_out = []
            _again = M.acquire(_u_proj, "user-e2e", out=_again_out.append,
                               session="s-user", pid=os.getpid(), wait=0)
            check("u8 a second acquire of a user lock by the SAME session and pid "
                  "is refused as held, never answered as re-entry: %r"
                  % (" ".join(_again_out)[:120],),
                  _again == M.E_LIVE and "already yours" not in " ".join(_again_out))
            _idx = M.acquire(_u_proj, "index", out=lambda _l: None,
                             session="s-user", pid=os.getpid())
            _idx2 = M.acquire(_u_proj, "index", out=lambda _l: None,
                              session="s-user", pid=os.getpid(), wait=0)
            check("u9 ...while the plugin's own names keep their re-entry answer "
                  "- the case that fails if the exclusion is widened to every "
                  "name: %r" % ((_idx, _idx2),),
                  _idx == 0 and _idx2 == M.E_OURS)
            # PHASE IDS: ASCII, and one spelling per folded name.
            _ascii = [n for n in ("phase-P\u00e91", "phase-\u0661", "phase-P\u212a")
                      if M.valid_name(n)]
            check("u10 a phase lock name is ASCII only - `isalnum()` admitted "
                  "letters and digits of every script: %r" % (_ascii,),
                  _ascii == [] and M.valid_name("phase-P1-k7m.2"))
            _p_out = []
            M.acquire(_u_proj, "phase-P1", out=lambda _l: None, session="s-a",
                      pid=os.getpid())
            _p_code = M.acquire(_u_proj, "phase-p1", out=_p_out.append,
                                session="s-b", pid=os.getppid(), wait=0)
            _r_out = []
            _r_code = M.release(_u_proj, "phase-p1", out=_r_out.append,
                                session="s-a", pid=os.getpid())
            check("u11 a phase lock that differs only in case from a held one is "
                  "refused on every platform, and releasing that spelling does "
                  "not remove the held claim: %r / %r"
                  % (" ".join(_p_out)[:100], " ".join(_r_out)[:100]),
                  _p_code == M.E_LIVE and "differ" in " ".join(_p_out)
                  and _r_code == M.E_USAGE
                  and os.path.isfile(os.path.join(M.lock_dir(_u_proj),
                                                  "phase-P1.lock")))
            # BOTH SPELLINGS AS TWO FILES - a case-sensitive filesystem holding
            # legacy state. The exact name is listed, so its release (`force`
            # included) removes that file and nothing else. The variant is
            # supplied by hand because a folding filesystem cannot hold both.
            _ld = M.lock_dir(_u_proj)
            _real_variant = M.case_variant
            M.case_variant = lambda _d, _n: "phase-p1"
            try:
                _f_out = []
                _f_code = M.release(_u_proj, "phase-P1", force=True,
                                    out=_f_out.append)
            finally:
                M.case_variant = _real_variant
            check("u12 an explicit --force release of an exact name that exists "
                  "is not blocked by another spelling beside it - there the two "
                  "are two files: %r" % (" ".join(_f_out),),
                  _f_code == 0 and not os.path.exists(os.path.join(
                      _ld, "phase-P1.lock")))
        finally:
            shutil.rmtree(_u_proj, ignore_errors=True)

        # --- reading ----------------------------------------------------------
        check("r1 read_lock returns the dict it read", M.read_lock(path).get("pid")
              == os.getpid())
        bad = os.path.join(tmp, "bad.lock")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        check("r2 an unreadable or corrupt lock is {} rather than a raise - the "
              "panel badges a lock it cannot parse instead of 500ing",
              M.read_lock(bad) == {} and M.read_lock(os.path.join(tmp, "no")) == {})

        # --- an interrupted take ----------------------------------------------
        # A claim file with nothing in it names no session, no pid and no start,
        # so every identity rule falls through to the age rule - which answers
        # LIVE, and holds a lock the whole machine consults on behalf of a run
        # that never recorded itself.
        empty = os.path.join(tmp, "empty.lock")
        open(empty, "w").close()
        live, basis = M.judge(M.read_lock(empty), empty, host="thishost")
        check("e1 a claim file with nothing in it is NOT live: there is no "
              "holder here for the refusing bias to protect", live is False,
              basis)
        check("e2 ...and the basis says a take was interrupted rather than "
              "naming a session to go and wait for",
              "interrupted" in basis and "empty" in basis, basis)
        check("e3 ...while a claim that HAS content and cannot be parsed stays "
              "LIVE, because something wrote it - this is the one uncertainty "
              "that resolves away from refusing, and it must not widen",
              M.judge(M.read_lock(bad), bad, host="thishost")[0] is True)

        # --- the claim is written in one step ---------------------------------
        # A create and then a write is two steps, and a run killed between them
        # is what `e1` has to clean up after. The record goes into a sibling and
        # is linked onto the name, so the file either carries it or is not there.
        fresh = os.path.join(tmp, "fresh.lock")
        res = M._claim(fresh, {"sessionId": "s-1", "pid": 4242})
        check("e4 _claim answers in exactly one of three ways and a free name "
              "is `taken`: %r" % (res,),
              res == {"taken": True, "exists": False, "error": None})
        check("e5 ...and the record is IN the file the claim created, so there "
              "is no moment when the name exists carrying nothing",
              M.read_lock(fresh).get("sessionId") == "s-1"
              and os.path.getsize(fresh) > 0)
        res2 = M._claim(fresh, {"sessionId": "s-2"})
        check("e6 ...a name already claimed is `exists`, which is the caller's "
              "contention path and NOT an error - the two are different facts "
              "and are reported as two: %r" % (res2,),
              res2 == {"taken": False, "exists": True, "error": None})
        check("e6b ...and nothing of the refused taker reached the file",
              M.read_lock(fresh).get("sessionId") == "s-1")

        def _no_hard_links(_src, _dst):
            raise OSError(errno.EPERM, "this filesystem has no hard links")

        fallback = os.path.join(tmp, "fallback.lock")
        res3 = M._claim(fallback, {"sessionId": "s-3"}, link=_no_hard_links)
        check("e7 where hard links do not exist the claim still lands whole - a "
              "weaker lock beats the no lock at all that raising here would "
              "leave: %r" % (res3,),
              res3["taken"] is True
              and M.read_lock(fallback).get("sessionId") == "s-3")
        check("e8 the sibling the record was written in is gone afterwards. It "
              "is not a `.lock`, so nothing would ever have read it as one - a "
              "lock directory filling up with them is the bug: %r"
              % (sorted(n for n in os.listdir(tmp) if n.startswith(".claim-")),),
              [n for n in os.listdir(tmp) if n.startswith(".claim-")] == [])

        # --- a name occupied by a DIRECTORY, not a file -----------------------
        # A real race lands a file at the name `link()` was refused for, which
        # is what `e6`/`e7` already drive. This drives the OTHER occupant a
        # race can leave: a directory. `link()` reports a file occupying the
        # name as `FileExistsError` on every platform this ships on; a
        # DIRECTORY occupying it reaches a permission refusal on at least one
        # of them instead - the identical fact, worded two ways. THIS CASE IS
        # WRAPPED IN `_harness.attempt` FOR THE REASON IT EXISTS: a fixture
        # that only recognises one of those two wordings is exactly what lets
        # the other one escape uncaught, taking every case after it out of
        # the run on the platform that spells it differently.
        def _dir_appears(src, dst):
            os.makedirs(dst)
            return os.link(src, dst)

        dirclash = os.path.join(tmp, "dirclash.lock")
        _ok, res4 = _harness.attempt(M._claim, dirclash, {"sessionId": "s-4"},
                                     link=_dir_appears)
        check("e11 a name that becomes a DIRECTORY mid-claim reads `exists`, "
              "whichever errno this platform spells that with - the two "
              "wordings collapse to one meaning before `_claim` returns "
              "rather than being left for a caller that only recognises "
              "one of them: %r" % ((_ok, res4),),
              _ok is True
              and res4 == {"taken": False, "exists": True, "error": None},
              repr((_ok, res4)))

        # THE OTHER WORDING, DRIVEN DIRECTLY rather than trusted to this host's
        # own platform: `e11` proves the outcome on whichever errno THIS
        # machine's `link()` happens to give for a directory, and on a POSIX
        # host the fallback's OWN `os.open()` reaches the identical EEXIST for
        # the same reason - so nothing here would go red if the check this
        # case is about were deleted outright. `os.open` is replaced for the
        # duration of this one call so that CAN be told apart: if the
        # existence check runs first, as it must, the replacement beneath it
        # is never reached at all.
        def _dir_appears_as_permission_refusal(src, dst):
            os.makedirs(dst)
            raise PermissionError("simulating the wording the other platform "
                                  "gives for the identical fact")

        permclash = os.path.join(tmp, "permclash.lock")
        _real_open = os.open

        def _open_must_not_be_reached(path_arg, *a, **k):
            # NOT a blanket replacement: `_claim` reaches this same function
            # through `tempfile.mkstemp` for its OWN sibling temp file first,
            # and that call has nothing to do with what this case is proving.
            # Only the fallback's create, of the name this case clashed with,
            # is the one that must never run.
            if path_arg == permclash:
                raise AssertionError("the fallback's own create ran, so the "
                                     "existence check this case is about "
                                     "did not")
            return _real_open(path_arg, *a, **k)

        os.open = _open_must_not_be_reached
        try:
            _ok2, res5 = _harness.attempt(
                M._claim, permclash, {"sessionId": "s-5"},
                link=_dir_appears_as_permission_refusal)
        finally:
            os.open = _real_open
        check("e12 ...and a permission refusal over a name a DIRECTORY "
              "occupies reads the SAME `exists`, not the `error` a permission "
              "refusal over an unrelated problem correctly stays (`e7` is "
              "that allow case, over a name nothing occupies yet) - proved "
              "by never reaching the fallback's own create at all: %r"
              % ((_ok2, res5),),
              _ok2 is True
              and res5 == {"taken": False, "exists": True, "error": None},
              repr((_ok2, res5)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # --- an exited process reads dead, on every OS ------------------------------
    # The child is waited for but its Popen object stays referenced, so on Windows
    # the exited process's kernel object is still open and OpenProcess alone would
    # succeed: only the exit code says it ended. The mutation that fails this case
    # is "a successful open is alive".
    _child = subprocess.Popen([sys.executable, "-c", "pass"])
    _child.wait()
    _after = M.pid_alive(_child.pid)
    check("pl1 pid_alive answers False for a child that has exited and been "
          "waited for, handle still held (this OS: %s): %r" % (os.name, _after),
          _after is False)
    check("pl2 ...while this very process answers True, so pl1 is not a probe "
          "that says False to everything", M.pid_alive(os.getpid()) is True)

    _zombie_cases(check)

    # --- a holder that lets go between the read and the judgement -----------------
    # The claim is read, THEN its holder is judged: a holder that releases and
    # exits in between reads dead, and the claim it left is already gone. That is
    # a free name, not an abandoned lock a human must confirm -- the refusal is
    # only for a claim still standing when the verdict arrives. The judge is
    # replaced by one that lets go of the claim at the moment it is asked, which
    # is that interleaving made deterministic.
    if not shutil.which("git"):
        print("SKIP pz2/pz3 (git not installed)")
    else:
        _rproj = tempfile.mkdtemp(prefix="audit-locks-letgo-")
        _real_judge = M.judge
        try:
            subprocess.call(["git", "init", "-q", _rproj])
            _claim_path = os.path.join(M.lock_dir(_rproj), "index.lock")
            M.acquire(_rproj, "index", note="n", session="s-A", pid=os.getppid(),
                      out=lambda _l: None)
            _asked = []

            def _lets_go_when_asked(info, path, host=None):
                _asked.append(path)
                if len(_asked) == 1:
                    os.unlink(_claim_path)
                return False, "pid %s is gone on this host" % (info.get("pid"),)
            M.judge = _lets_go_when_asked
            _lines = []
            _code = M.acquire(_rproj, "index", note="n2", session="s-B",
                              pid=os.getpid(), wait=0, out=_lines.append)
            check("pz2 a holder that lets go between the read and the judgement "
                  "leaves a free name, which is taken - not a lock reported "
                  "abandoned", _code == 0 and os.path.exists(_claim_path),
                  "code %r, judged %d time(s), said %r" % (_code, len(_asked),
                                                          _lines))
            M.judge = _real_judge
            _lines = []
            _gone = subprocess.Popen([sys.executable, "-c", "pass"])
            _gone.wait()
            M.release(_rproj, "index", session="s-B", pid=os.getpid(),
                      out=lambda _l: None)
            M.acquire(_rproj, "index", note="n3", session="s-C", pid=_gone.pid,
                      out=lambda _l: None)
            # COUNTED, NOT ONLY ANSWERED. A retry that fired on every dead verdict
            # is capped, so it ends in the same refusal; the answer alone cannot
            # tell it from the real thing, the number of times the claim was
            # judged can.
            _judged = []

            def _counting_judge(info, path, host=None):
                _judged.append(path)
                return _real_judge(info, path, host)
            M.judge = _counting_judge
            _code = M.acquire(_rproj, "index", note="n4", session="s-D",
                              pid=os.getpid(), wait=0, out=_lines.append)
            M.judge = _real_judge
            check("pz3 SECOND DIRECTION: a claim that is still standing when its "
                  "holder is judged gone is still refused as abandoned - the "
                  "retry is for a claim that vanished, not for every dead "
                  "verdict",
                  _code == M.E_STALE and any("looks abandoned" in x for x in _lines)
                  and len(_judged) == 1,
                  "code %r, judged %d time(s), said %r" % (_code, len(_judged),
                                                          _lines))

            # A claim REPLACED on every ask never settles, so the retry has to end
            # by count. The judge stops replacing it after 50 asks only so that a
            # missing cap shows as a number instead of as a hang.
            _swaps = []

            def _replacing_judge(info, path, host=None):
                _swaps.append(path)
                if len(_swaps) <= 50:
                    _tmp = path + ".swap"
                    with open(_tmp, "w") as _fh:
                        _fh.write(json.dumps(dict(info, n=len(_swaps))))
                    os.replace(_tmp, path)
                return False, "pid %s is gone on this host" % (info.get("pid"),)
            M.judge = _replacing_judge
            _lines = []
            _code = M.acquire(_rproj, "index", note="n5", session="s-E",
                              pid=os.getpid(), wait=0, out=_lines.append)
            M.judge = _real_judge
            check("Bound the retry so a mutation fails by assertion: count retries "
                  "(a small cap, e.g",
                  _code == M.E_STALE and 1 < len(_swaps) <= 10,
                  "code %r, judged %d time(s), said %r" % (_code, len(_swaps),
                                                          _lines))
        finally:
            M.judge = _real_judge
            shutil.rmtree(_rproj, ignore_errors=True)

    # --- acquire / release, the half that moved last --------------------------
    proj = tempfile.mkdtemp(prefix="audit-locks-proj-")
    try:
        if not shutil.which("git"):
            print("SKIP a* (git not installed)")
        else:
            subprocess.call(["git", "init", "-q", proj])
            # THE HOLDER'S PID IS THIS PROCESS, not 1. `a2` needs the holder to
            # be LIVE, and pid 1 is only live on POSIX -- on Windows it does not
            # exist, so `_pid_alive_windows` correctly answered "gone" and the
            # second session was told the lock looked ABANDONED instead of held.
            # That failed only on windows-latest, after green on ubuntu and here.
            # `os.getpid()` is alive by definition on every platform this runs on,
            # which is the property the case actually needs.
            live = os.getpid()
            lines = []
            code = M.acquire(proj, "index", note="n", session="s-A", pid=live,
                             out=lines.append)
            check("a1 acquire on a free lock returns 0 and says what it did",
                  code == 0 and any("acquired index" in x for x in lines), lines)
            lines = []
            # AND ITS IDENTITY IS ITS OWN. The second session used to be handed
            # the same pid as the holder, which was invisible while `acquire`
            # never asked whose lock it was looking at; now that it asks, a
            # caller carrying the holder's pid IS the holder, and the case would
            # have been reading the re-entry answer while claiming to read a
            # refusal. `os.getppid()` is a live pid that is not this run's.
            code = M.acquire(proj, "index", note="n2", session="s-B",
                             pid=os.getppid(), wait=0, out=lines.append)
            check("a2 a second session is refused with E_LIVE and told WHO holds "
                  "it - a refusal with no holder is a dead end",
                  code == M.E_LIVE and any("s-A" in x for x in lines), lines)
            lines = []
            code = M.release(proj, "index", session="s-B", out=lines.append)
            check("a3 releasing someone else's lock is refused, which is how a "
                  "session that was taken over finds out at all",
                  code == M.E_LIVE and any("NOT yours" in x for x in lines), lines)
            check("a4 ...and the lock is still there afterwards. This is the case "
                  "that fails if the refusal ever becomes advisory",
                  os.path.exists(os.path.join(M.lock_dir(proj), "index.lock")))
            lines = []
            code = M.release(proj, "index", session="s-A", out=lines.append)
            check("a5 the owner releases it", code == 0
                  and not os.path.exists(os.path.join(M.lock_dir(proj),
                                                      "index.lock")))
            lines = []
            code = M.release(proj, "index", session="s-A", out=lines.append)
            check("a6 releasing what is not held is 0, not an error: a cleanup "
                  "path must be idempotent or every failure becomes two",
                  code == 0 and any("not held" in x for x in lines), lines)
            # --- release reads the WHOLE identity a claim recorded ------------
            # `a2`/`a3` proved a DIFFERENT session is refused; this proves the
            # narrower case the session check alone could not see - a SECOND
            # process of the SAME session, which is what two parallel takers
            # look like from here. `os.getppid()` is the taker's pid and
            # `os.getpid()` is a live pid that is not it, mirroring `a2`'s own
            # convention in the other direction.
            usage_lock = os.path.join(M.lock_dir(proj), "usage.lock")
            lines = []
            code = M.acquire(proj, "usage", note="two takers, one session",
                             session="s-SAME", pid=os.getppid(),
                             out=lines.append)
            check("a6a acquire records the taker's OWN pid, not just its "
                  "session",
                  code == 0 and M.read_lock(usage_lock).get("pid")
                  == os.getppid())
            lines = []
            code = M.release(proj, "usage", session="s-SAME", pid=os.getpid(),
                             out=lines.append)
            check("a6b THE ALLOW CASE'S MIRROR: a second process of the SAME "
                  "session is refused - session alone used to be enough, and "
                  "this release would have dropped the first taker's lock "
                  "out from under a run that still holds it",
                  code == M.E_LIVE and any("NOT yours" in x for x in lines),
                  lines)
            check("a6c ...and the claim is still there, which is the property "
                  "that must never move",
                  os.path.exists(usage_lock))
            lines = []
            code = M.release(proj, "usage", session="s-SAME",
                             pid=os.getppid(), out=lines.append)
            check("a6d ...while the SAME taker - matching session AND pid - "
                  "releases it cleanly",
                  code == 0 and not os.path.exists(usage_lock))

            lines = []
            code = M.acquire(proj, "../escape", out=lines.append)
            check("a7 a bad name is refused before anything is created",
                  code == M.E_USAGE)
            check("a8 collect() over an empty dir is [] and does not raise",
                  M.collect(proj) == [])

            # THE DOCUMENTED ESCAPE HAS TO CLEAR WHAT AN INTERRUPTED TAKE LEAVES.
            # An empty claim read as a fresh lock with no pid, which is LIVE: the
            # refusal told the operator to stop rather than offering the takeover,
            # so deleting a file by hand was the only way on - and this lock is
            # machine-wide, so every gate on the machine waited with it.
            stranded = os.path.join(M.lock_dir(proj), "phase-P7.lock")
            open(stranded, "w").close()
            lines = []
            code = M.acquire(proj, "phase-P7", session="s-C", pid=live,
                             out=lines.append)
            check("e9 acquiring over an empty claim OFFERS the takeover instead "
                  "of refusing as live - the escape a refusal names has to be "
                  "one that can clear what it found",
                  code == M.E_STALE and any("--takeover" in x for x in lines),
                  lines)
            check("e9b ...and no line invents a session to go looking for, "
                  "because an empty claim names nobody",
                  not any("an unknown session" in x for x in lines), lines)
            lines = []
            code = M.acquire(proj, "phase-P7", session="s-C", pid=live,
                             takeover=True, out=lines.append)
            check("e10 ...and the takeover clears it, which is the whole point: "
                  "a repair that needs a hand-deleted file is the class of "
                  "repair this plugin exists to remove",
                  code == 0
                  and M.read_lock(stranded).get("sessionId") == "s-C", lines)
            M.release(proj, "phase-P7", session="s-C", out=lambda *_a: None)
    finally:
        shutil.rmtree(proj, ignore_errors=True)

    check("a9 outside a git repo lock_dir is None and acquire says so rather "
          "than writing somewhere arbitrary",
          M.lock_dir("/nonexistent-audit-locks-xyz") is None
          and M.acquire("/nonexistent-audit-locks-xyz", "index",
                        out=lambda *_a: None) == M.E_ERR)

    names = ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PID")
    held_env = dict((k, os.environ.pop(k, None)) for k in names)
    try:
        bare = M.anonymous_caller()
        named = (M.anonymous_caller(session="sess-1"),
                 M.anonymous_caller(pid=4242))
        os.environ["CLAUDE_PID"] = "4242"
        by_env = M.anonymous_caller()
    finally:
        for k, v in held_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
    check("an1 a run with no session id and no $CLAUDE_PID is anonymous, and one "
          "naming either - by argument or by the environment - is not: %r"
          % ((bare, named, by_env),),
          bare is True and named == (False, False) and by_env is False)

    # `set-priority.py` refused with exit 3 and `pid N is running on this
    # host` — and that pid was the operator, mid take-lock / write / write /
    # release, which is the flow the lock exists for. `release` has always asked
    # whose it is; only `acquire` never did.
    check("o1 a lock carrying THIS session's id is ours",
          M.held_by_us({"sessionId": "sess-1", "pid": 4242},
                       session="sess-1", pid=None)["ours"] is True,
          repr(M.held_by_us({"sessionId": "sess-1"}, session="sess-1")))
    check("o2 ...and so is one carrying this session's PID, because a lock taken "
          "from Bash records $CLAUDE_CODE_SESSION_ID while a hook is handed "
          "session_id and $CLAUDE_PID is a third name for the same run - "
          "measured as three different values in one live session",
          M.held_by_us({"pid": 4242}, session="sess-1", pid=4242)["ours"] is True,
          repr(M.held_by_us({"pid": 4242}, session="sess-1", pid=4242)))
    check("o3 ...while a stranger's lock is NOT ours, which is what keeps o1 and "
          "o2 from being a rule that adopts every lock it finds",
          M.held_by_us({"sessionId": "somebody-else", "pid": 999},
                       session="sess-1", pid=4242)["ours"] is False,
          repr(M.held_by_us({"sessionId": "somebody-else", "pid": 999},
                            session="sess-1", pid=4242)))
    check("o4 ...and an empty or unreadable lock is not ours either - an "
          "unattributable lock must never be adopted, which is the same "
          "direction `release` refuses in",
          M.held_by_us({}, session="sess-1")["ours"] is False
          and M.held_by_us(None, session="sess-1")["ours"] is False,
          repr(M.held_by_us({}, session="sess-1")))
    check("o5 ...and the answer carries WHY, so the caller can print which of "
          "the two identities matched rather than asserting ownership bare",
          "sessionId" in M.held_by_us({"sessionId": "s"}, session="s")["why"]
          and "pid" in M.held_by_us({"pid": 7}, pid=7)["why"],
          repr([M.held_by_us({"sessionId": "s"}, session="s")["why"],
                M.held_by_us({"pid": 7}, pid=7)["why"]]))

    # Each of these builds its own fixtures and cleans them up, and each runs
    # through `stage` so a block whose fixture raises costs one named line
    # rather than every case after it. They are ordered cheapest first only for
    # the report; nothing in one is a fixture for another.
    #
    # THE BLOCK LABELS ARE NOT CASE IDS, deliberately. `stage` prints its label
    # on a FAIL line when a fixture raises, and a label spelled like the first
    # case inside it would let a reader - and anything grading this report by
    # name - take "the block never ran" for "that case went red", which are
    # opposite facts.
    _harness.stage(check, "q-block", _answer_cases)
    _harness.stage(check, "rr-block", _refusal_cases)
    _harness.stage(check, "hp-block", _holder_cases)
    _harness.stage(check, "tk-block", _takeover_cases)
    _harness.stage(check, "dd-block", _death_cases)
    _harness.stage(check, "rw-block", _row_cases)
    _harness.stage(check, "rc-block", _reclaim_cases)
    _harness.stage(check, "re-block", _reentry_cases)
    _harness.stage(check, "wt-block", _wait_cases)
    _harness.stage(check, "rk-block", _token_cases)
    _harness.stage(check, "hg-block", _gone_cases)
    _harness.stage(check, "rf-block", _refresh_cases)
    _harness.stage(check, "sd-block", _sharing_cases)
    _harness.stage(check, "iw-block", _index_wait_cases)
    _harness.stage(check, "ap-block", _ancestor_cases)
    _harness.stage(check, "zr-block", _refused_ps_cases)
    _harness.stage(check, "mx-block", _mutex_cases)
    _harness.stage(check, "rt-block", _resource_wait_cases)


# --- every claim mutation under one kernel-held directory mutex -----------------
# The scanner below is the invariant: a call that removes, links, renames or
# exclusively creates a file in `_locks.py` stands lexically inside a
# `with _dir_mutex(...)` block, or inside a private function every call of which
# does. It reads the AST, so a comment naming those calls is not a call.
_MUTATING_OS = ("unlink", "remove", "link", "rename", "replace")


def _claim_op(call):
    """The name of the claim-file mutation `call` makes, else None."""
    f = call.func
    if isinstance(f, ast.Name) and f.id == "link":
        return "link (the seam)"
    if not (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
            and f.value.id == "os"):
        return None
    if f.attr in _MUTATING_OS:
        return "os.%s" % (f.attr,)
    if f.attr == "open" and any(
            isinstance(n, ast.Attribute) and n.attr == "O_EXCL"
            for a in call.args[1:2] for n in ast.walk(a)):
        return "os.open(O_EXCL)"
    return None


def _is_mutex_with(node, helper):
    return isinstance(node, ast.With) and any(
        isinstance(i.context_expr, ast.Call)
        and isinstance(i.context_expr.func, ast.Name)
        and i.context_expr.func.id == helper for i in node.items)


def _mutex_reading(source, helper="_dir_mutex"):
    """`{"ops", "calls", "defs"}` - every claim mutation as (function, line,
    what, guarded), every call of a module function as (callee, caller,
    guarded), and the module's top-level function names."""
    tree = ast.parse(source)
    defs = set(n.name for n in tree.body if isinstance(n, ast.FunctionDef))
    ops, calls = [], []

    def walk(node, owner, guarded):
        for child in ast.iter_child_nodes(node):
            inside = guarded or _is_mutex_with(child, helper)
            if isinstance(child, ast.Call):
                what = _claim_op(child)
                if what:
                    ops.append((owner, child.lineno, what, guarded))
                if (isinstance(child.func, ast.Name) and child.func.id in defs
                        and child.func.id != owner):
                    calls.append((child.func.id, owner, guarded))
            walk(child, owner, inside)

    for fn in tree.body:
        if isinstance(fn, ast.FunctionDef) and fn.name != helper:
            walk(fn, fn.name, False)
    return {"ops": ops, "calls": calls, "defs": defs}


def unguarded_claim_ops(source, helper="_dir_mutex"):
    """`[(line, function, what)]` - every claim mutation not held under the
    directory mutex. A function's unguarded call is excused only where the
    function is private and called, and every call of it is guarded or made
    from a function that is itself excused; a function nothing calls excuses
    nothing."""
    got = _mutex_reading(source, helper)
    callers = {}
    for callee, caller, guarded in got["calls"]:
        callers.setdefault(callee, []).append((caller, guarded))

    def excused(fn, seen):
        if fn in seen or not fn.startswith("_") or not callers.get(fn):
            return False
        return all(g or excused(c, seen | {fn}) for c, g in callers[fn])

    return sorted((line, fn, what) for fn, line, what, guarded in got["ops"]
                  if not guarded and not excused(fn, frozenset()))


# The fixture modules the scanner is proven against: each plants one shape.
_MX_PLANTED = {
    "bare": ("import os\n\n\ndef _dir_mutex(ld):\n    pass\n\n\n"
             "def bad(p):\n    os.unlink(p)\n"),
    "excl": ("import os\n\n\ndef _dir_mutex(ld):\n    pass\n\n\n"
             "def bad(p):\n    os.open(p, os.O_CREAT | os.O_EXCL, 0o644)\n"),
    "leaky": ("import os\n\n\ndef _dir_mutex(ld):\n    pass\n\n\n"
              "def _inner(a, p):\n    os.replace(a, p)\n\n\n"
              "def outer(a, p):\n    with _dir_mutex('d'):\n        _inner(a, p)\n\n\n"
              "def leaky(a, p):\n    _inner(a, p)\n"),
    "held": ("import os\n\n\ndef _dir_mutex(ld):\n    pass\n\n\n"
             "def _inner(a, p, link=os.link):\n    link(a, p)\n\n\n"
             "def outer(a, p):\n    with _dir_mutex('d'):\n"
             "        go = lambda: os.unlink(p)\n        go()\n"
             "        _inner(a, p)\n"),
}


# A racer: one process taking (`acquire` with `reclaim`) or giving back
# (`release`) the claim at `name`. A `paused` racer stops at its removal of the
# claim file - its check already passed, its act not yet made - writing
# `<gate>.checked` and waiting for `<gate>.go`; a plain one writes `<gate>.r2at`
# when it reaches the directory mutex, the critical section the race is about,
# so the bound the second racer is held to starts there and not at its launch,
# which a loaded machine can stretch past the bound. Each prints
# `[code, lines]`.
_MX_CHILD = r'''
import json, os, sys, time
args = json.loads(sys.argv[1])
sys.path.insert(0, args["tests"])
import _harness  # noqa: F401  (sys.path for scripts/ and hooks/)
import _locks as M
gate, claim = args["gate"], args["claim"]
if args["paused"]:
    real = os.unlink
    seen = []

    def paused(p, *a, **k):
        if os.fspath(p) == claim and not seen:
            seen.append(p)
            open(gate + ".checked", "w").close()
            deadline = time.time() + 60
            while not os.path.exists(gate + ".go") and time.time() < deadline:
                time.sleep(0.01)
        return real(p, *a, **k)
    os.unlink = paused
else:
    reach = M._dir_mutex

    def reached(*a, **k):
        if not os.path.exists(gate + ".r2at"):
            open(gate + ".r2at", "w").close()
        return reach(*a, **k)
    M._dir_mutex = reached
said = []
if args["verb"] == "release":
    code = M.release(args["proj"], args["name"], session=args["who"],
                     out=said.append)
else:
    code = M.acquire(args["proj"], args["name"], session=args["who"], wait=0,
                     reclaim=True, out=said.append)
sys.stdout.write(json.dumps([code, said]))
'''


def _mx_racer(proj, name, claim, gate, who, verb, paused):
    args = {"tests": os.path.dirname(os.path.abspath(__file__)), "proj": proj,
            "name": name, "claim": claim, "gate": gate, "who": who,
            "verb": verb, "paused": paused}
    return subprocess.Popen([sys.executable, "-c", _MX_CHILD, json.dumps(args)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _mx_wait_for(path, proc, seconds):
    deadline = time.time() + seconds
    while (not os.path.exists(path) and proc.poll() is None
           and time.time() < deadline):
        time.sleep(0.01)
    return os.path.exists(path)


def _mx_answer(proc):
    try:
        out, err = proc.communicate(timeout=90)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
    try:
        return json.loads(out.decode("utf-8", "replace"))
    except ValueError:
        return ["no answer", err.decode("utf-8", "replace")[-400:]]


def _mx_race(proj, first_verb, first_who, second_who):
    """Two real processes over one dead claim: the first stops between its
    check and its removal, the second is started then, and is given
    `_MX_BLOCKED_SECONDS`, from the moment it reaches the mutex, to finish
    before the first is let go.
    -> `{"first", "second", "second_early", "on_disk", "checked", "reached"}`."""
    name = "index"
    ld = M.lock_dir(proj)
    os.makedirs(ld, exist_ok=True)
    claim = os.path.join(ld, name + ".lock")
    M._write_lock(claim, {"sessionId": "s-DEAD", "pid": _gone_pid(),
                          "hostname": platform.node(), "note": "dead",
                          "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                     time.gmtime())})
    gate = os.path.join(tempfile.mkdtemp(prefix="audit-locks-mx-gate-"), "g")
    first = _mx_racer(proj, name, claim, gate, first_who, first_verb, True)
    second = None
    try:
        checked = _mx_wait_for(gate + ".checked", first, 60)
        second = _mx_racer(proj, name, claim, gate, second_who, "acquire",
                           False)
        reached = _mx_wait_for(gate + ".r2at", second, 60)
        deadline = time.time() + _MX_BLOCKED_SECONDS
        while second.poll() is None and time.time() < deadline:
            time.sleep(0.02)
        second_early = second.poll() is not None
    finally:
        open(gate + ".go", "w").close()
    got = {"first": _mx_answer(first),
           "second": _mx_answer(second) if second is not None else None,
           "second_early": second_early, "checked": checked,
           "reached": reached,
           "on_disk": M.read_lock(claim).get("sessionId")
           if os.path.exists(claim) else None}
    shutil.rmtree(os.path.dirname(gate), ignore_errors=True)
    _unlink_quietly(claim)
    return got


# How long the second racer is given to finish while the first holds its
# check: long enough that a second racer under NO mutex has finished its whole
# takeover, which is what a mutation that empties the mutex is caught by.
_MX_BLOCKED_SECONDS = 2.0


class _FakeMsvcrt(object):
    """`msvcrt.locking` as Windows answers it: a byte already locked refuses
    with OSError, `refusals` times, then is granted. Records every call."""
    LK_NBLCK, LK_UNLCK, LK_LOCK = 2, 0, 1

    def __init__(self, refusals):
        self.refusals, self.calls = refusals, []

    def locking(self, fd, mode, nbytes):
        self.calls.append((mode, nbytes, os.lseek(fd, 0, os.SEEK_CUR)))
        if mode == self.LK_NBLCK and self.refusals > 0:
            self.refusals -= 1
            raise OSError(errno.EACCES, "Permission denied")


_MX_HOLDER = r'''
import json, os, sys, time
args = json.loads(sys.argv[1])
sys.path.insert(0, args["tests"])
import _harness  # noqa: F401
import _locks as M
with M._dir_mutex(args["dir"]):
    open(args["gate"] + ".held", "w").close()
    deadline = time.time() + 60
    while not os.path.exists(args["gate"] + ".go") and time.time() < deadline:
        time.sleep(0.01)
'''


def _mutex_cases(check):
    """One kernel-held mutex per lock directory serialises every claim
    mutation: the AST says none is made outside it, two real processes over one
    dead claim end with exactly one holder, and the shim refuses clearly where
    the kernel offers neither primitive."""
    src_path = M.__file__
    with open(src_path, "r", encoding="utf-8") as fh:
        source = fh.read()
    has_helper = callable(getattr(M, "_dir_mutex", None))
    unguarded = unguarded_claim_ops(source)
    seen = _mutex_reading(source)
    check("mx1 no claim-file mutation in _locks.py - an unlink, a link, a "
          "rename or replace, an O_EXCL create - is made outside the directory "
          "mutex: each sits in a `with _dir_mutex(...)` block, or in a private "
          "function every call of which does: %r" % (unguarded,),
          has_helper and unguarded == [])
    found = sorted(set(what for _f, _l, what, _g in seen["ops"]))
    check("mx2 ...and that answer is about a scan that found the mutations: "
          "the unlink, the link seam and the replace are all among them, so the "
          "empty list above is not a scan that read nothing: %r" % (found,),
          set(["os.unlink", "link (the seam)", "os.replace"]) <= set(found))
    planted = dict((k, unguarded_claim_ops(v)) for k, v in _MX_PLANTED.items())
    check("mx3 the scanner reports a planted unguarded unlink, an unguarded "
          "O_EXCL create, and a private function called once under the mutex "
          "and once outside it - while the allow case, every op under the "
          "mutex directly, through a lambda or through a private function only "
          "ever called under it, is quiet: %r" % (planted,),
          [w for _l, _f, w in planted["bare"]] == ["os.unlink"]
          and [w for _l, _f, w in planted["excl"]] == ["os.open(O_EXCL)"]
          and [(f, w) for _l, f, w in planted["leaky"]]
          == [("_inner", "os.replace")]
          and planted["held"] == [])
    excused = sorted(set(f for f, _l, _w, g in seen["ops"] if not g)
                     - set(f for _l, f, _w in unguarded))
    texts = [_mx_text(p) for p in _mx_product()]
    leaked = [n for n in excused
              if any(("_locks.%s(" % (n,)) in t for t in texts)]
    check("mx4 ...and no module outside _locks.py calls a private function the "
          "scanner excuses by its callers, which would make a mutation it "
          "judged guarded reachable without the mutex: %r of %r"
          % (leaked, excused), texts and leaked == [])

    if not shutil.which("git"):
        _harness.skip(check, "mx5 two real processes race over one dead claim",
                      "git provides the shared directory a lock lives in", True)
        return
    proj = tempfile.mkdtemp(prefix="audit-locks-mx-")
    try:
        subprocess.call(["git", "init", "-q", proj])
        race = _mx_race(proj, "acquire", "s-FIRST", "s-SECOND")
        codes = [race["first"][0], race["second"][0]]
        check("mx5 two takers in two processes over one dead claim, the second "
              "started while the first stands between its check and its "
              "removal: exactly ONE takes the lock, and the claim on disk names "
              "it - the first, whose check was made under the mutex the second "
              "then waited on: %r" % (race,),
              race["checked"] and codes.count(0) == 1
              and race["first"][0] == 0 and race["second"][0] == M.E_LIVE
              and race["on_disk"] == "s-FIRST")
        check("mx6 ...and the second did not finish while the first held its "
              "check: it reached the mutex and waited on it, which is the whole "
              "of what makes the check and the removal one step - a second that "
              "never reached the mutex inside the bound proves nothing: %r"
              % (race,),
              race["checked"] and race["reached"]
              and race["second_early"] is False)
        race = _mx_race(proj, "release", "s-DEAD", "s-TAKER")
        check("mx7 a release and a takeover in two processes over one dead "
              "claim, the taker started while the release stands between its "
              "check and its removal: the release removes the claim it judged "
              "and never the taker's, so the taker that was told it holds the "
              "lock is the one the claim on disk names: %r" % (race,),
              race["checked"] and race["reached"] and race["first"][0] == 0
              and race["second"][0] == 0 and race["on_disk"] == "s-TAKER"
              and race["second_early"] is False)

        ld = M.lock_dir(proj)
        gate = os.path.join(tempfile.mkdtemp(prefix="audit-locks-mx-hold-"), "g")
        holder = subprocess.Popen(
            [sys.executable, "-c", _MX_HOLDER, json.dumps(
                {"tests": os.path.dirname(os.path.abspath(__file__)),
                 "dir": ld, "gate": gate})],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        had = M.MUTEX_SECONDS if has_helper else None
        try:
            _mx_wait_for(gate + ".held", holder, 60)
            if has_helper:
                M.MUTEX_SECONDS = 0.3
            started = time.monotonic()
            res = M._claim(os.path.join(ld, "usage.lock"), {"sessionId": "s"})
            spent = time.monotonic() - started
        finally:
            if has_helper:
                M.MUTEX_SECONDS = had
            open(gate + ".go", "w").close()
            _mx_answer(holder)
            shutil.rmtree(os.path.dirname(gate), ignore_errors=True)
        check("mx8 a mutex another process holds past the bound refuses the "
              "claim AT the bound and as the error answer naming the mutex - "
              "not as a lock somebody holds, and with no claim written: %r"
              % ((res, round(spent, 3)),),
              res["taken"] is False and res["exists"] is False
              and "mutex" in (res["error"] or "") and 0.25 <= spent < 5.0
              and not os.path.exists(os.path.join(ld, "usage.lock")))

        for code in _mx_refusing_errnos():
            got = _mx_refused(proj, code)
            check("mx13 a filesystem that refuses the lock call itself (%s) "
                  "still takes and gives back a claim, without the mutex, as "
                  "before the mutex existed: acquire and release answer 0, the "
                  "claim lands and is removed, the refused lock is never "
                  "unlocked, and each of the two answers names the missing "
                  "mutex once, with the errno: %r"
                  % (errno.errorcode.get(code, code), got),
                  got["acquired"] == 0 and got["released"] == 0
                  and got["held"] == "s-NOLOCK" and got["after"] is False
                  and got["asked"] > 0 and got["unlocked"] == 0
                  and len(got["unmutexed"]) == 2
                  and all(os.strerror(code) in line
                          for line in got["unmutexed"]))
        said = []
        took = M.acquire(proj, "index", session="s-KERNEL", wait=0,
                         out=said.append)
        gave = M.release(proj, "index", session="s-KERNEL", out=said.append)
        # The second direction: a lock reading every refusal as "no mutex here"
        # turns this red, since the real kernel's lock is taken.
        check("mx14 ...and where the kernel lock is taken, neither answer says "
              "a mutex is missing: %r" % ((took, gave, said),),
              took == 0 and gave == 0 and said
              and not [line for line in said if _MX_UNMUTEXED in line])
    finally:
        shutil.rmtree(proj, ignore_errors=True)

    tmp = tempfile.mkdtemp(prefix="audit-locks-mx-shim-")
    try:
        try:
            with M._dir_mutex(tmp, primitives=(None, None)):
                refused = None
        except OSError as exc:
            refused = "%s" % (exc,)
        check("mx9 a kernel offering neither flock nor msvcrt.locking is "
              "refused, naming both, rather than run without a mutex: %r"
              % (refused,),
              refused is not None and "fcntl" in refused
              and "msvcrt" in refused)
        real_prims = M._kernel_primitives
        M._kernel_primitives = lambda: (None, None)
        try:
            res = M._claim(os.path.join(tmp, "index.lock"), {"sessionId": "s"})
        finally:
            M._kernel_primitives = real_prims
        check("mx10 ...and a claim taken there is the error answer, not taken "
              "and not held, with nothing written: %r" % (res,),
              res["taken"] is False and res["exists"] is False
              and "msvcrt" in (res["error"] or "")
              and not os.path.exists(os.path.join(tmp, "index.lock")))
        fake = _FakeMsvcrt(2)
        with M._dir_mutex(tmp, primitives=(None, fake)):
            inside = list(fake.calls)
        check("mx11 the Windows half: byte 0 of the mutex file is locked with "
              "the non-blocking mode, a refusal is asked again until granted, "
              "and the same byte is unlocked on the way out: %r" % (fake.calls,),
              [c[0] for c in inside] == [fake.LK_NBLCK] * 3
              and [c[0] for c in fake.calls] == [fake.LK_NBLCK] * 3
              + [fake.LK_UNLCK]
              and all(c[1] == 1 and c[2] == 0 for c in fake.calls))
        listed = sorted(os.listdir(tmp))
        check("mx12 the mutex file is no lock: nothing that lists the lock "
              "directory's `.lock` names sees it: %r" % (listed,),
              listed and not any(n.endswith(".lock") for n in listed))

        held = _FakeFlock(errno.EWOULDBLOCK)
        had = M.MUTEX_SECONDS
        M.MUTEX_SECONDS = 0.3
        started = time.monotonic()
        try:
            with M._dir_mutex(tmp, primitives=(held, None)):
                waited = "entered"
        except OSError as exc:
            waited = exc.errno
        finally:
            M.MUTEX_SECONDS = had
        spent = time.monotonic() - started
        # The other direction from mx13: a reading that took every refusal for
        # an unlockable filesystem would enter here at once.
        check("mx15 ...while a lock somebody HOLDS is still waited out to the "
              "bound and then refused as busy, never entered without the "
              "mutex: %r" % ((waited, round(spent, 3), len(held.ops)),),
              waited == errno.EBUSY and 0.25 <= spent < 5.0
              and len(held.ops) > 1)
        _mx_read_only_cases(check, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _mx_errno_cases(check)


# What every answer made without the directory mutex says; `_mx_refused`
# counts the lines carrying it.
_MX_UNMUTEXED = "without the claim mutex"


def _mx_refusing_errnos():
    """The errnos a filesystem refuses the lock call itself with: ENOLCK (NFS
    with no lock daemon) and EOPNOTSUPP, plus ENOTSUP where the platform keeps
    it apart (a FUSE or SMB mount says either)."""
    codes = [errno.ENOLCK, errno.EOPNOTSUPP]
    if getattr(errno, "ENOTSUP", errno.EOPNOTSUPP) not in codes:
        codes.append(errno.ENOTSUP)
    return codes


class _FakeFlock(object):
    """`fcntl` on a filesystem answering every exclusive `flock` with `code`.
    Records every operation asked for."""
    LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8

    def __init__(self, code):
        self.code, self.ops = code, []

    def flock(self, fd, op):
        self.ops.append(op)
        if op & self.LOCK_EX:
            raise OSError(self.code, os.strerror(self.code))


class _SequencedFlock(_FakeFlock):
    """`fcntl` whose exclusive `flock` answers each errno of `codes` in turn,
    the last one for every call after it."""

    def __init__(self, codes):
        _FakeFlock.__init__(self, codes[0])
        self.codes = list(codes)

    def flock(self, fd, op):
        if op & self.LOCK_EX:
            self.code = self.codes.pop(0) if len(self.codes) > 1 \
                else self.codes[0]
        _FakeFlock.flock(self, fd, op)


class _RefusingMsvcrt(object):
    """`msvcrt.locking` answering every non-blocking lock with `code`."""
    LK_NBLCK, LK_UNLCK, LK_LOCK = 2, 0, 1

    def __init__(self, code):
        self.code, self.calls = code, []

    def locking(self, _fd, mode, _nbytes):
        self.calls.append(mode)
        if mode == self.LK_NBLCK:
            raise OSError(self.code, os.strerror(self.code))


def _mx_enter(ld, prims):
    """Open `_dir_mutex` once with `prims` -> ("entered", its target) when the
    body ran, or ("raised", errno, message) when it refused."""
    try:
        with M._dir_mutex(ld, primitives=prims) as unheld:
            return ("entered", unheld)
    except OSError as exc:
        return ("raised", exc.errno, "%s" % (exc,))


def _mx_claim_with(ld, prims):
    """`_claim` an index lock in `ld` while the interpreter's primitives are
    `prims` -> its answer, and whether a claim file was left."""
    real = M._kernel_primitives
    M._kernel_primitives = lambda: prims
    path = os.path.join(ld, "index.lock")
    try:
        res = M._claim(path, {"sessionId": "s-ERRNO"})
    finally:
        M._kernel_primitives = real
    left = os.path.exists(path)
    _unlink_quietly(path)
    return res, left


def _mx_errno_cases(check):
    """Only a filesystem that refuses kernel locks skips the mutex: every other
    errno the lock call raises is the error answer, and a refusal arriving in a
    wait that already saw the mutex held is one too."""
    tmp = tempfile.mkdtemp(prefix="audit-locks-mx-errno-")
    try:
        # EBADF on a descriptor this user could only open for reading - the
        # shape an NFS mount emulating flock with byte-range locks gives.
        ro = os.path.join(tmp, "ro")
        os.mkdir(ro)
        with M._dir_mutex(ro):
            pass
        os.chmod(os.path.join(ro, M.MUTEX_NAME), 0o444)
        try:
            if os.access(os.path.join(ro, M.MUTEX_NAME), os.W_OK):
                _harness.skip(check, "mx18 EBADF on a read-only mutex "
                              "descriptor raises", "this user may write a "
                              "0444 file (root), so the descriptor is not "
                              "read-only here", True)
            else:
                got = _mx_enter(ro, (_FakeFlock(errno.EBADF), None))
                res, left = _mx_claim_with(ro, (_FakeFlock(errno.EBADF), None))
                check("mx18 EBADF from the lock call on a read-only mutex "
                      "descriptor raises rather than skipping the mutex, naming "
                      "the descriptor's mode as the cause - and a claim taken "
                      "there is the error answer with no claim written: "
                      "%r %r left=%r" % (got, res, left),
                      got[0] == "raised" and got[1] == errno.EBADF
                      and "read-only" in got[2]
                      and res["taken"] is False and res["exists"] is False
                      and "read-only" in (res["error"] or "")
                      and "mutex" not in res and left is False)
        finally:
            os.chmod(os.path.join(ro, M.MUTEX_NAME), 0o644)

        failed = dict((errno.errorcode.get(c, c),
                       (_mx_enter(tmp, (_FakeFlock(c), None)),
                        _mx_claim_with(tmp, (_FakeFlock(c), None))))
                      for c in (errno.EIO, errno.EBADF, errno.EINVAL))
        check("mx19 EIO, EBADF on a read-write descriptor and EINVAL from "
              "flock are no filesystem refusing locks: each raises with its "
              "errno, the read-write EBADF naming that mode, and a claim taken "
              "under each is the error answer with no claim written and no "
              "`mutex` sentence: %r" % (failed,),
              all(got[0] == "raised" and got[1] == getattr(errno, name)
                  and res["taken"] is False and res["error"]
                  and "mutex" not in res and left is False
                  for name, (got, (res, left)) in failed.items())
              and "read-write" in failed["EBADF"][0][2])

        seq = _SequencedFlock([errno.EWOULDBLOCK, errno.EWOULDBLOCK,
                               errno.ENOLCK])
        late = _mx_enter(tmp, (seq, None))
        check("mx20 a refusal arriving in a wait that already saw the mutex "
              "held is an error, never a skip - the lock exists and somebody "
              "has it: %r after %d attempts"
              % (late, len([op for op in seq.ops if op & seq.LOCK_EX])),
              late[0] == "raised" and late[1] == errno.ENOLCK
              and "held" in late[2]
              and len([op for op in seq.ops if op & seq.LOCK_EX]) == 3)

        win = dict((errno.errorcode.get(c, c),
                    _mx_enter(tmp, (None, _RefusingMsvcrt(c))))
                   for c in (errno.EINVAL, errno.EIO))
        degraded = dict((errno.errorcode.get(c, c),
                         _mx_enter(tmp, (_FakeFlock(c), None)))
                        for c in _mx_refusing_errnos() + [errno.ENOSYS])
        # Both directions: a reading that skipped on every errno turns the
        # EIO halves red; one that skipped on none turns the degraded half red.
        check("mx21 ENOLCK, EOPNOTSUPP, ENOTSUP and ENOSYS from flock still "
              "run the body without the mutex and say so, and so does EINVAL "
              "from msvcrt.locking, which is how the Windows runtime spells "
              "an unsupported lock - while EIO from msvcrt raises: "
              "flock=%r msvcrt=%r" % (degraded, win),
              all(got[0] == "entered" and _MX_UNMUTEXED in (got[1] or "")
                  for got in degraded.values())
              and win["EINVAL"][0] == "entered"
              and _MX_UNMUTEXED in (win["EINVAL"][1] or "")
              and win["EIO"][0] == "raised" and win["EIO"][1] == errno.EIO)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    reading = _output.kernel_lock_refusal
    # Keyed by name: EAGAIN and EWOULDBLOCK share a value on Linux, as do
    # ENOTSUP and EOPNOTSUPP.
    table = dict((n, reading(OSError(getattr(errno, n), "x")))
                 for n in ("EWOULDBLOCK", "EAGAIN", "EACCES", "ENOLCK",
                           "EOPNOTSUPP", "ENOSYS", "EBADF", "EIO", "EINVAL"))
    table["EINVAL/msvcrt"] = reading(OSError(errno.EINVAL, "x"),
                                     msvcrt_call=True)
    check("mx22 one reading of a lock call's errno, in the anchor both lock "
          "users import: contention is held, the explicit unsupported set is "
          "refused, EINVAL is refused only from msvcrt, and anything else is "
          "a failure: %r" % (table,),
          [table[n] for n in ("EWOULDBLOCK", "EAGAIN", "EACCES")]
          == [_output.LOCK_HELD] * 3
          and [table[n] for n in ("ENOLCK", "EOPNOTSUPP", "ENOSYS",
                                  "EINVAL/msvcrt")]
          == [_output.LOCK_REFUSED] * 4
          and [table[n] for n in ("EBADF", "EIO", "EINVAL")]
          == [_output.LOCK_FAILED] * 3
          and not hasattr(M, "_HELD_ERRNOS")
          and not hasattr(M, "kernel_lock_refusal"))


def _mx_refused(proj, code):
    """Acquire and release `index` while every lock call is refused with
    `code` -> the two answers, who the claim named, whether it outlived the
    release, how often the lock was asked and unlocked, and the answer lines
    naming the missing mutex."""
    fake = _FakeFlock(code)
    real = M._kernel_primitives
    M._kernel_primitives = lambda: (fake, None)
    said = []
    path = os.path.join(M.lock_dir(proj), "index.lock")
    try:
        took = M.acquire(proj, "index", session="s-NOLOCK", wait=0,
                         out=said.append)
        held = (M.read_lock(path).get("sessionId")
                if os.path.exists(path) else None)
        gave = M.release(proj, "index", session="s-NOLOCK", out=said.append)
    finally:
        M._kernel_primitives = real
    after = os.path.exists(path)
    _unlink_quietly(path)
    return {"acquired": took, "released": gave, "held": held, "after": after,
            "asked": len([op for op in fake.ops if op & fake.LOCK_EX]),
            "unlocked": len([op for op in fake.ops if op & fake.LOCK_UN]),
            "unmutexed": [line for line in said if _MX_UNMUTEXED in line],
            "said": said}


def _mx_read_only_cases(check, tmp):
    """The mutex file is opened for reading when writing it is refused, so a
    clone two OS users share keeps locking; and it is created for the umask to
    narrow, not narrowed here."""
    mutex = os.path.join(tmp, M.MUTEX_NAME)
    os.chmod(mutex, 0o444)
    try:
        if os.access(mutex, os.W_OK):
            _harness.skip(check, "mx16 a read-only mutex file still locks",
                          "this user may write a 0444 file (root), so the "
                          "refusal the case is about cannot be made here", True)
        else:
            had = M.MUTEX_SECONDS
            try:
                with M._dir_mutex(tmp) as unheld:
                    M.MUTEX_SECONDS = 0.3
                    try:
                        with M._dir_mutex(tmp):
                            second = "entered"
                    except OSError as exc:
                        second = exc.errno
                first = unheld
            except OSError as exc:
                first, second = "refused: %s" % (exc,), None
            finally:
                M.MUTEX_SECONDS = had
            check("mx16 a mutex file this user may not write still locks: the "
                  "holder takes the kernel lock on a read-only descriptor, and "
                  "a second taker meanwhile waits out the bound and is refused "
                  "as busy: holder=%r second=%r" % (first, second),
                  first is None and second == errno.EBUSY)
    finally:
        os.chmod(mutex, 0o644)
    if os.name == "nt":
        _harness.skip(check, "mx17 the mutex file is created for the umask",
                      "Windows keeps no group or other permission bits", True)
        return
    fresh = tempfile.mkdtemp(prefix="audit-locks-mx-umask-")
    was = os.umask(0o002)
    try:
        with M._dir_mutex(fresh):
            pass
        mode = os.stat(os.path.join(fresh, M.MUTEX_NAME)).st_mode & 0o777
    finally:
        os.umask(was)
        shutil.rmtree(fresh, ignore_errors=True)
    check("mx17 the mutex file is created 0666 for the umask to narrow, so a "
          "group-shared clone's umask leaves it group-writable: umask 002 "
          "gives %o" % (mode,), mode == 0o664)


def _mx_product():
    """Every `.py` of the product but `_locks.py` itself."""
    out = []
    for d, _s, names in os.walk(_output.PLUGIN_ROOT):
        out.extend(os.path.join(d, n) for n in names
                   if n.endswith(".py") and n != "_locks.py")
    return out


def _mx_text(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except (OSError, ValueError):
        return ""


# --- a claim held by the caller's own process under an earlier session --------
def _ancestor_cases(check):
    """A conversation that continues under a new session id keeps its process:
    the claim the earlier id took names a pid that is this caller's ancestor,
    and that is said - with the release that lets go - instead of a bare HELD."""
    if not shutil.which("git"):
        _harness.skip(check, "ap1 an ancestor's claim is named as the caller's own",
                      "git provides the shared directory a lock lives in", True)
        return
    here = platform.node()
    # A child of this process is live and is NOT in its ancestry: the stranger.
    sleeper = subprocess.Popen([sys.executable, "-c",
                                "import time; time.sleep(120)"])
    proj = tempfile.mkdtemp(prefix="audit-locks-ancestor-")
    pid_was = os.environ.pop("CLAUDE_PID", None)
    try:
        subprocess.call(["git", "init", "-q", proj])
        ld = M.lock_dir(proj)
        os.makedirs(ld, exist_ok=True)
        path = os.path.join(ld, "phase-P1.lock")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        holder = os.getppid()

        def plant(pid, session):
            info = {"sessionId": session, "pid": pid, "hostname": here,
                    "handedOff": True, "token": "not-carried",
                    "note": "a phase run", "startedAt": stamp}
            M._write_lock(path, info)
            return info

        before = plant(holder, "s-EARLIER")
        offer = "--session s-EARLIER --pid %d" % holder
        lines = []
        code = M.acquire(proj, "phase-P1", note="a start", session="s-LATER",
                         pid=os.getpid(), handed_off=True, wait=0,
                         out=lines.append)
        check("ap1 RED-FIRST: a claim whose pid is an ANCESTOR of the caller, "
              "under an earlier session id, is reported as the caller's own "
              "process and the release that lets go is offered by name - not "
              "a bare HELD by a live run that nothing short of the right flags "
              "ends. The pid argument is this process, so only the ancestry "
              "can tell: %r" % ((code, lines),),
              code == M.E_LIVE and not M.took(code)
              and any("your own" in x for x in lines)
              and any(offer in x and "release phase-P1" in x for x in lines))
        check("ap1b ...and the claim is left exactly as it was: naming the holder "
              "is not adopting it, so the earlier session's hold is not quietly "
              "re-labelled as this one's: %r" % (M.read_lock(path),),
              M.read_lock(path) == before)

        lines = []
        code = M.acquire(proj, "phase-P1", note="a start", session="s-LATER",
                         pid=holder, handed_off=True, wait=0, out=lines.append)
        check("ap1c ...and the same when the caller's $CLAUDE_PID IS the holder's "
              "pid - the shape a continued conversation actually has: %r"
              % ((code, lines),),
              code == M.E_LIVE and any("your own" in x for x in lines)
              and any(offer in x for x in lines))

        lines = []
        code = M.release(proj, "phase-P1", session="s-LATER", pid=os.getpid(),
                         out=lines.append)
        check("ap1e ...and a RELEASE asked under the later session id is refused "
              "with the same naming and the same offer, not told it was taken "
              "over - nobody displaced it, the holder is its own process: %r"
              % ((code, lines),),
              code == M.E_LIVE and os.path.exists(path)
              and any("your own" in x for x in lines)
              and any(offer in x for x in lines)
              and not any("taken over" in x for x in lines))

        code = M.release(proj, "phase-P1", session="s-EARLIER", pid=holder,
                         out=lambda *_a, **_k: None)
        check("ap1d ...and the release it offers is a route that works: it lets "
              "the claim go: %r" % ((code, os.path.exists(path)),),
              code == 0 and not os.path.exists(path))

        # THE OTHER DIRECTION: an ancestry test widened until every live holder
        # reads as the caller's own is two runs on one phase.
        plant(sleeper.pid, "s-STRANGER")
        lines = []
        code = M.acquire(proj, "phase-P1", note="a start", session="s-LATER",
                         pid=os.getpid(), handed_off=True, wait=0,
                         out=lines.append)
        check("ap2 ALLOW: a claim held by an UNRELATED live pid under another "
              "session still refuses as live, and is neither called the "
              "caller's own nor handed a release under its session: %r"
              % ((code, lines),),
              code == M.E_LIVE and M.read_lock(path).get("sessionId")
              == "s-STRANGER"
              and not any("your own" in x for x in lines)
              and not any("--session s-STRANGER" in x for x in lines))

        # An ancestor's claim for its OWN write is a parent mid-write: the child
        # waits for it, and is not handed a release of it.
        own_write = dict(plant(holder, "s-PARENT"), handedOff=False)
        M._write_lock(path, own_write)
        lines = []
        code = M.acquire(proj, "phase-P1", note="a start", session="s-LATER",
                         pid=os.getpid(), handed_off=True, wait=0,
                         out=lines.append)
        check("ap2b ALLOW: an ancestor's claim taken for its own write (not "
              "handed off) is refused as a live run and is not offered for "
              "release - the parent is still writing under it: %r"
              % ((code, lines),),
              code == M.E_LIVE and M.read_lock(path) == own_write
              and not any("your own" in x for x in lines)
              and not any("--session s-PARENT" in x for x in lines))

        # Sessions of one process share its pid, so a session that SEIZED the
        # caller's claim is in the caller's ancestry as well: that caller was
        # displaced, and must be told so rather than offered a release.
        seized = dict(plant(holder, "s-WINNER"),
                      takenOverFrom={"sessionId": "s-LATER", "pid": holder})
        M._write_lock(path, seized)
        lines = []
        code = M.release(proj, "phase-P1", session="s-LATER", pid=os.getpid(),
                         out=lines.append)
        check("ap2c ALLOW: a claim recording a takeover FROM the caller's "
              "session, held by an ancestor pid, is still reported as a "
              "takeover on release - not as the caller's own earlier session: "
              "%r" % ((code, lines),),
              code == M.E_LIVE and os.path.exists(path)
              and any("taken over" in x for x in lines)
              and not any("your own" in x for x in lines))

        # THE WALK GOES PAST THE PARENT. A drive's lock is asked from a command
        # several processes below the one the claim records (the conversation,
        # its shell, the drive, the lock command), so a walk stopping at the
        # parent would miss the very holder it exists to find.
        probe = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, sys.argv[1]); import _locks; "
             "print(' '.join(str(p) for p in _locks._ancestry()))",
             os.path.dirname(os.path.abspath(M.__file__))],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True)
        chain = [int(p) for p in probe.stdout.split() if p.isdigit()]
        # Past the parent the walk reads the process table, and where `ps` is
        # its only reader and is refused there is no table to walk; the child
        # inherits this process's sandbox, so the refusal read here is its own.
        _walk_refused = _harness.state_refusal()
        if _walk_refused is not None:
            _harness.skip(check, "ap3 the ancestry reaches past its parent",
                          "the process table is unreadable here: %s"
                          % (_walk_refused,), True)
        else:
            check("ap3 the ancestry a command reads reaches past its parent: a "
                  "child of this process lists this process AND this process's "
                  "parent, nearest first: %r"
                  % ((chain, os.getpid(), holder, probe.stderr[-300:]),),
                  chain[:2] == [os.getpid(), holder])
    finally:
        if pid_was is not None:
            os.environ["CLAUDE_PID"] = pid_was
        if sleeper.poll() is None:
            sleeper.kill()
        sleeper.wait()
        shutil.rmtree(proj, ignore_errors=True)


# --- a name another process holds open ------------------------------------------
# Windows refuses a create, unlink, rename or replace of a name another process
# holds open with a permission error, where POSIX would have let it through. The
# denial is simulated here on any platform by a seam that refuses the name a set
# number of times and then lets go, which is what a holder closing its handle
# looks like from the writer's side.
def _denied(real, times, refusal=None):
    """`real`, refused `times` times first; `calls` counts every attempt."""
    calls = {"n": 0}

    def seam(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] <= times:
            raise refusal or PermissionError(errno.EACCES, "Permission denied")
        return real(*args, **kwargs)
    return seam, calls


def _unlink_denied_at(real_unlink, target, times):
    """`real_unlink`, refusing `target` alone `times` times; `calls` counts
    only the attempts on `target`, so a temp file a claim writes beside it
    neither spends a denial nor moves the count."""
    seam, calls = _denied(real_unlink, times)

    def picky(p, *a, **k):
        if os.fspath(p) == target:
            return seam(p, *a, **k)
        return real_unlink(p, *a, **k)
    return picky, calls


def _index_wait_cases(check):
    """A writer meeting the index lock held by a live run's structural write.
    `WAIT_SECONDS` is shrunk so the holder's hold sits between it and the index
    bound: a waiter stopping at `WAIT_SECONDS` is refused, one waiting the index
    bound out takes the lock."""
    if not shutil.which("git"):
        _harness.skip(check, "iw1 a writer waits a live index holder out",
                      "git provides the shared directory a lock lives in", True)
        return
    proj = tempfile.mkdtemp(prefix="audit-locks-iw-")
    quiet = lambda *_a, **_k: None                          # noqa: E731
    had = M.WAIT_SECONDS
    try:
        subprocess.call(["git", "init", "-q", proj])
        M.WAIT_SECONDS = 0.2
        hold_for = 0.7                    # past WAIT_SECONDS, inside the index bound

        def hold(name):
            took = M.acquire(proj, name, note="task add", session="s-HOLDER",
                             pid=os.getppid(), wait=0, out=quiet)
            return took

        def release_after(name, seconds):
            time.sleep(seconds)
            M.release(proj, name, session="s-HOLDER", pid=os.getppid(),
                      out=quiet)

        held = hold("index")
        releaser = threading.Thread(target=release_after,
                                    args=("index", hold_for))
        started = time.monotonic()
        releaser.start()
        lines = []
        code = M.acquire(proj, "index", note="task note", session="s-DRIVE",
                         pid=os.getpid(), out=lines.append)
        spent = time.monotonic() - started
        releaser.join()
        check("iw1 a drive write meeting the index lock held by a live run's "
              "structural write takes the lock once the holder releases, past "
              "WAIT_SECONDS and inside default_wait('index'): %r"
              % ((held, code, round(spent, 3), M.default_wait("index"), lines),),
              held == 0 and code == 0 and hold_for - 0.1 <= spent
              < M.default_wait("index"))
        M.release(proj, "index", session="s-DRIVE", pid=os.getpid(), out=quiet)

        held = hold("index")
        lines = []
        started = time.monotonic()
        code = M.acquire(proj, "index", note="task note", session="s-DRIVE",
                         pid=os.getpid(), out=lines.append)
        spent = time.monotonic() - started
        said = "\n".join(lines)
        check("iw2 ...while an index holder still live past that bound is "
              "refused at the bound, naming the holder and what it is doing: %r"
              % ((held, code, round(spent, 3), said),),
              held == 0 and code == M.E_LIVE
              and M.default_wait("index") - 0.1 <= spent
              < M.default_wait("index") + 2.0
              and said.count("task add") >= 1 and "HELD" in said)
        M.release(proj, "index", session="s-HOLDER", pid=os.getppid(),
                  out=quiet)

        held = hold("usage")
        releaser = threading.Thread(target=release_after,
                                    args=("usage", hold_for))
        started = time.monotonic()
        releaser.start()
        code = M.acquire(proj, "usage", session="s-DRIVE", pid=os.getpid(),
                         out=quiet)
        spent = time.monotonic() - started
        releaser.join()
        check("iw3 ...and any other name keeps WAIT_SECONDS: the same hold on "
              "`usage` is refused before its holder lets go: %r"
              % ((held, code, round(spent, 3)),),
              held == 0 and code == M.E_LIVE and spent < hold_for)
    finally:
        M.WAIT_SECONDS = had
        shutil.rmtree(proj, ignore_errors=True)


def _sharing_cases(check):
    if not shutil.which("git"):
        _harness.skip(check, "sd1 a denied claim is measured against a real lock",
                      "git provides the shared directory a lock lives in", True)
        return
    import _manifest_io
    proj = tempfile.mkdtemp(prefix="audit-locks-share-")
    quiet = lambda *_a, **_k: None                          # noqa: E731
    real_link, real_unlink, real_replace = M._link_into_place, os.unlink, os.replace
    try:
        subprocess.call(["git", "init", "-q", proj])
        path = os.path.join(M.lock_dir(proj), "index.lock")

        M._link_into_place, calls = _denied(real_link, 2)
        try:
            code = M.acquire(proj, "index", session="s-SD", pid=os.getpid(),
                             wait=2.0, out=quiet)
        finally:
            M._link_into_place = real_link
        check("sd1 an acquire whose claim meets a sharing denial on the lock name "
              "retries inside its deadline and takes the lock once the holder "
              "lets go, rather than reading the denial as a refusal: %r"
              % ((code, calls["n"], os.path.exists(path)),),
              code == 0 and calls["n"] == 3 and os.path.exists(path))

        if not os.path.exists(path):
            # sd2 stands on its own: a red sd1 must not decide it.
            M.acquire(proj, "index", session="s-SD", pid=os.getpid(), out=quiet)
        os.unlink, calls = _unlink_denied_at(real_unlink, path, 2)
        try:
            code = M.release(proj, "index", session="s-SD", pid=os.getpid(),
                             out=quiet)
        finally:
            os.unlink = real_unlink
        check("sd2 ...and a release whose unlink is denied while a waiter has the "
              "claim open still gives the lock back once the reader closes it, "
              "so the waiter is not left behind a lock nobody holds: %r"
              % ((code, calls["n"], os.path.exists(path)),),
              code == 0 and calls["n"] == 3 and not os.path.exists(path))

        _unlink_quietly(path)           # sd3 and sd4 each start from a free name
        M._link_into_place, calls = _denied(real_link, 10 ** 6)
        started = time.monotonic()
        try:
            code = M.acquire(proj, "index", session="s-SD", pid=os.getpid(),
                             wait=0.2, out=quiet)
        finally:
            M._link_into_place = real_link
        spent = time.monotonic() - started
        check("sd3 a denial that outlives the deadline is refused AT the deadline "
              "and as an answer, not before it and not as an exception: %r"
              % ((code, calls["n"], round(spent, 3)),),
              code == M.E_ERR and calls["n"] > 1 and 0.15 <= spent < 2.0
              and not os.path.exists(path))

        _unlink_quietly(path)
        M._link_into_place, calls = _denied(
            real_link, 10 ** 6, OSError(errno.ENOSPC, "No space left on device"))
        started = time.monotonic()
        try:
            code = M.acquire(proj, "index", session="s-SD", pid=os.getpid(),
                             wait=2.0, out=quiet)
        finally:
            M._link_into_place = real_link
        spent = time.monotonic() - started
        check("sd4 ...while a refusal that is NOT a sharing denial is not "
              "retried: one attempt, refused at once: %r"
              % ((code, calls["n"], round(spent, 3)),),
              code == M.E_ERR and calls["n"] == 1 and spent < 1.0)

        target = os.path.join(proj, "plan.json")
        _manifest_io.atomic_write_text(target, "old\n")

        def replace_onto(times):
            seam, calls = _denied(real_replace, times)

            def picky(src, dst, *a, **k):
                if os.fspath(dst) == target:
                    return seam(src, dst, *a, **k)
                return real_replace(src, dst, *a, **k)
            return picky, calls
        os.replace, calls = replace_onto(2)
        try:
            _manifest_io.atomic_write_text(target, "new\n")
            raised = None
        except OSError as exc:
            raised = exc.errno
        finally:
            os.replace = real_replace
        with open(target, encoding="utf-8") as fh:
            landed = fh.read()
        litter = [n for n in os.listdir(proj) if n.endswith(".tmp")]
        check("sd5 an atomic replace whose target is held open by a reader "
              "retries and lands once the reader lets go, leaving no temp file: "
              "%r" % ((raised, calls["n"], landed, litter),),
              raised is None and calls["n"] == 3 and landed == "new\n"
              and litter == [])

        with open(target, encoding="utf-8") as fh:
            before = fh.read()
        had = getattr(_output, "SHARING_WAIT_SECONDS", None)
        _output.SHARING_WAIT_SECONDS = 0.1
        os.replace, calls = replace_onto(10 ** 6)
        try:
            _manifest_io.atomic_write_text(target, "never\n")
            raised = None
        except OSError as exc:
            raised = exc.errno
        finally:
            os.replace = real_replace
            if had is None:
                del _output.SHARING_WAIT_SECONDS
            else:
                _output.SHARING_WAIT_SECONDS = had
        with open(target, encoding="utf-8") as fh:
            kept = fh.read()
        litter = [n for n in os.listdir(proj) if n.endswith(".tmp")]
        check("sd6 ...and one held past the bound is raised as the denial it is, "
              "the old file standing and no temp file beside it: %r"
              % ((raised, kept, litter),),
              raised == errno.EACCES and kept == before and litter == [])
    finally:
        M._link_into_place, os.unlink, os.replace = real_link, real_unlink, real_replace
        shutil.rmtree(proj, ignore_errors=True)


# --- one predicate for "the holder is gone" -----------------------------------
def _private_reaches():
    """Every `_locks._<name>` attribute read outside `_locks.py`, as path:line."""
    import ast
    found = []
    for root in (_output.SCRIPTS_DIR, _output.HOOKS_DIR):
        for _rel, path in _output.py_files(root):
            if os.path.basename(path) == "_locks.py":
                continue
            with open(path, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=path)
            found.extend("%s:%s %s" % (os.path.relpath(path, _output.PLUGIN_ROOT),
                                       node.lineno, node.attr)
                         for node in ast.walk(tree)
                         if isinstance(node, ast.Attribute)
                         and isinstance(node.value, ast.Name)
                         and node.value.id == "_locks"
                         and node.attr.startswith("_")
                         and not node.attr.startswith("__"))
    return sorted(found)


def _gone_cases(check):
    """`holder_gone` is public, and the three readers that decide by it ask it."""
    gone = getattr(M, "holder_gone", None)
    here = platform.node()
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    tmp = tempfile.mkdtemp(prefix="audit-locks-gone-")
    try:
        empty = os.path.join(tmp, "empty.lock")
        open(empty, "w").close()
        junk = os.path.join(tmp, "junk.lock")
        with open(junk, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        check("hg1 `holder_gone` is public and says GONE for the two ends this "
              "module observes: a pid gone on this host, and an empty claim",
              callable(gone)
              and gone({"pid": dead.pid, "hostname": here}) is True
              and gone({}, empty) is True, repr(gone))
        check("hg2 ALLOW: a live pid here, a dead pid on another host, no pid at "
              "all, and bytes that will not parse are NOT gone - each is an "
              "uncertainty or a live run, and those resolve to live",
              callable(gone)
              and gone({"pid": os.getpid(), "hostname": here}) is False
              and gone({"pid": dead.pid, "hostname": "not-" + here}) is False
              and gone({"hostname": here}) is False
              and gone({}, junk) is False, repr(gone))
        live_info = {"pid": os.getpid(), "hostname": here, "sessionId": "s-HOLD"}
        had = hasattr(M, "holder_gone")
        M.holder_gone = lambda *_a, **_k: True
        try:
            j_live, _j_basis = M.judge(live_info, empty, host=here)
            conflict = M._release_conflict(live_info, "s-OTHER", 1)
        finally:
            if had:
                M.holder_gone = gone
            else:
                del M.holder_gone
        check("hg3 `judge` and the release conflict decide through "
              "`holder_gone`: forced true, a live holder reads dead to both",
              j_live is False and conflict["mismatch"] is False,
              repr((j_live, conflict)))
        reaches = _private_reaches()
        check("hg4 no module under scripts/ or hooks/ other than `_locks.py` reads "
              "a private `_locks` name: %r" % (reaches,), reaches == [])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- a hand-off hold re-recorded under the live process -----------------------
def _refresh_cases(check):
    """A same-session claim naming a dead process is refreshed, never answered
    as already held; a start's lock yields to its own session's hold."""
    if not shutil.which("git"):
        _harness.skip(check, "rf1 the refresh is read back off disk",
                      "git provides the shared directory a lock lives in", True)
        return
    here = platform.node()
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    sleeper = subprocess.Popen([sys.executable, "-c",
                                "import time; time.sleep(120)"])
    proj = tempfile.mkdtemp(prefix="audit-locks-refresh-")
    pid_was = os.environ.pop("CLAUDE_PID", None)
    tokens_was = os.environ.get(M.TOKEN_ENV)
    try:
        subprocess.call(["git", "init", "-q", proj])
        ld = M.lock_dir(proj)
        os.makedirs(ld, exist_ok=True)
        path = os.path.join(ld, "phase-P1.lock")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        def plant(pid, extra=None):
            info = {"sessionId": "s-A", "pid": pid, "hostname": here,
                    "handedOff": True, "token": "not-carried",
                    "note": "a phase run", "startedAt": stamp}
            info.update(extra or {})
            M._write_lock(path, info)
            return info

        check("rf1 `held_by_us` flags a same-session hand-off claim whose pid is "
              "gone for refreshing, and not one whose pid runs",
              M.held_by_us(plant(dead.pid), session="s-A").get("refresh") is True
              and not M.held_by_us(plant(sleeper.pid),
                                   session="s-A").get("refresh"),
              repr(M.held_by_us(plant(dead.pid), session="s-A")))

        plant(dead.pid)
        os.environ.pop(M.TOKEN_ENV, None)
        lines = []
        code = M.acquire(proj, "phase-P1", note="a start", session="s-A",
                         pid=sleeper.pid, handed_off=True, wait=0,
                         out=lines.append)
        got = M.read_lock(path)
        check("rf2 a HAND-OFF acquire by the same session over its own claim "
              "naming a dead pid re-records it under the live pid - the hold "
              "kept, its note kept - and the hold is THIS call's: exit 0, the "
              "claim's token carried, and a line saying the pid it replaced is "
              "gone, so the resumed run releases it at the end: %r"
              % ((code, got, lines),),
              code == 0 and M.took(code) and got.get("pid") == sleeper.pid
              and got.get("sessionId") == "s-A"
              and got.get("note") == "a phase run"
              and "not-carried" in M.carried_tokens()
              and any("gone" in x for x in lines)
              and not any("already yours" in x or "not this call's" in x
                          for x in lines))

        # The twin: a caller that is not handed off gives the lock back before
        # it returns, so a re-recorded hold it did not take stays not its own.
        plant(dead.pid)
        os.environ.pop(M.TOKEN_ENV, None)
        code = M.acquire(proj, "phase-P1", note="a write", session="s-A",
                         pid=sleeper.pid, wait=0, out=lambda *_a, **_k: None)
        got = M.read_lock(path)
        check("rf2b ALLOW: the same re-record by a caller that is NOT handed "
              "off still answers already held (E_OURS), carrying no token: %r"
              % ((code, got),),
              code == M.E_OURS and got.get("pid") == sleeper.pid
              and "not-carried" not in M.carried_tokens())

        before = plant(sleeper.pid)
        before_stamp = M._claim_stamp(path)
        code = M.acquire(proj, "phase-P1", note="a start", session="s-A",
                         pid=sleeper.pid, handed_off=True, wait=0,
                         out=lambda *_a, **_k: None)
        check("rf3 ALLOW: the same acquire over its own claim naming a LIVE pid "
              "is answered as already held and leaves the claim file as it was",
              code == M.E_OURS and M._claim_stamp(path) == before_stamp
              and M.read_lock(path) == before, repr(M.read_lock(path)))

        plant(dead.pid)
        lines = []
        code = M.acquire(proj, "phase-P1", session="s-A", handed_off=True,
                         wait=0, out=lines.append)
        check("rf4 with no live process to name the dead claim is NOT answered "
              "as already held: the caller is told it looks abandoned: %r"
              % ((code, lines),),
              code == M.E_STALE and not any("already yours" in x for x in lines))

        plant(sleeper.pid, {"yields": True, "note": "a start"})
        code = M.acquire(proj, "phase-P1", note="phase run", session="s-A",
                         pid=sleeper.pid, handed_off=True, wait=0,
                         out=lambda *_a, **_k: None)
        got = M.read_lock(path)
        check("rf5 a hand-off acquire by the same session over its own claim "
              "marked `yields` re-takes it under ITS note and no longer "
              "yielding, so a verb that releases by the start's note leaves "
              "it: %r" % ((code, got),),
              code == 0 and got.get("note") == "phase run"
              and not got.get("yields") and got.get("sessionId") == "s-A")

        before = plant(sleeper.pid, {"yields": True, "note": "a start"})
        code = M.acquire(proj, "phase-P1", note="one write", session="s-A",
                         pid=sleeper.pid, wait=0, out=lambda *_a, **_k: None)
        check("rf6 ALLOW: an in-process take by the same session - one that "
              "gives the lock back before it returns - does not supersede the "
              "yielding claim; it is answered as already held",
              code == M.E_OURS and M.read_lock(path) == before,
              repr((code, M.read_lock(path))))
        code = M.acquire(proj, "phase-P1", note="phase run", session="s-B",
                         pid=os.getpid(), handed_off=True, wait=0,
                         out=lambda *_a, **_k: None)
        check("rf7 ALLOW: another session's hand-off acquire over the yielding "
              "claim is refused like any live claim - yielding is to its own "
              "session only",
              code == M.E_LIVE and M.read_lock(path) == before,
              repr((code, M.read_lock(path))))

        # `refresh` RE-RECORDS ONLY A HOLDER THAT IS GONE OR UNNAMED: a live
        # recorded pid is the process whose release gives the hold back, and
        # moving the claim off it refuses that release as a takeover.
        before = plant(sleeper.pid)
        before_stamp = M._claim_stamp(path)
        lines = []
        code = M.refresh(proj, "phase-P1", session="s-A", pid=os.getpid(),
                         out=lines.append)
        check("rf8 `refresh` over a LIVE recorded pid leaves the claim as it "
              "is and says so: %r" % ((code, M.read_lock(path), lines),),
              code == M.E_OURS and M.read_lock(path) == before
              and M._claim_stamp(path) == before_stamp
              and any("running" in x for x in lines))
        plant(dead.pid)
        code = M.refresh(proj, "phase-P1", session="s-A", pid=os.getpid(),
                         out=lambda *_a, **_k: None)
        got_dead = M.read_lock(path)
        nopid = plant(None)
        nopid.pop("pid", None)
        M._write_lock(path, nopid)
        code2 = M.refresh(proj, "phase-P1", session="s-A", pid=os.getpid(),
                          out=lambda *_a, **_k: None)
        got_none = M.read_lock(path)
        check("rf9 ALLOW: `refresh` over a recorded pid that is gone, or a "
              "claim recording none, re-records it under the run asking: %r"
              % ((code, got_dead, code2, got_none),),
              code == M.E_OURS and got_dead.get("pid") == os.getpid()
              and code2 == M.E_OURS and got_none.get("pid") == os.getpid())

        # A claim that lands between refresh's read of this session's dead
        # claim and its stamp is another run's, and is not written over.
        plant(dead.pid)
        real_read = M.read_lock
        swapped = []

        def _other_lands_after_read(p):
            got = real_read(p)
            if p == path and not swapped:
                swapped.append(got.get("sessionId"))
                os.unlink(path)
                M._write_lock(path, {"sessionId": "s-OTHER-RACED",
                                     "pid": sleeper.pid, "hostname": here,
                                     "note": "another run", "startedAt": stamp})
            return got
        M.read_lock = _other_lands_after_read
        try:
            code = M.refresh(proj, "phase-P1", session="s-A", pid=os.getpid(),
                             out=lambda *_a, **_k: None)
        finally:
            M.read_lock = real_read
        check("rf9b a claim that replaced this session's between refresh's "
              "read and its stamp is left as it landed, not re-recorded under "
              "the run asking: %r" % ((swapped, code, M.read_lock(path)),),
              swapped == ["s-A"] and code != M.E_OURS
              and M.read_lock(path).get("sessionId") == "s-OTHER-RACED")

        # THE $CLAUDE_PID RULE excludes another session, as the token rule does.
        shared = {"sessionId": "s-A", "pid": sleeper.pid, "hostname": here,
                  "handedOff": True, "token": "not-carried", "startedAt": stamp}
        check("rf10 another session sharing the holder's pid is NOT the holder",
              M.held_by_us(shared, session="s-B", pid=sleeper.pid)["ours"]
              is False, repr(M.held_by_us(shared, session="s-B",
                                          pid=sleeper.pid)))
        check("rf11 ALLOW: the holder's own session with that pid is the "
              "holder, and so is the pid alone where no session is named",
              M.held_by_us(shared, session="s-A", pid=sleeper.pid)["ours"]
              is True
              and M.held_by_us({"pid": sleeper.pid, "hostname": here,
                                "handedOff": True, "token": "not-carried",
                                "startedAt": stamp},
                               session="s-B", pid=sleeper.pid)["ours"] is True,
              repr(M.held_by_us(shared, session="s-A", pid=sleeper.pid)))
    finally:
        if pid_was is not None:
            os.environ["CLAUDE_PID"] = pid_was
        if tokens_was is None:
            os.environ.pop(M.TOKEN_ENV, None)
        else:
            os.environ[M.TOKEN_ENV] = tokens_was
        if sleeper.poll() is None:
            sleeper.kill()
        sleeper.wait()
        shutil.rmtree(proj, ignore_errors=True)


# --- what a caller may do with the answer -------------------------------------
def _answer_cases(check):
    """`held` and `took`: proceeding and giving back stopped being one question."""
    check("q1 `held` covers BOTH ways of having the lock. A run that has just "
          "taken it and a run that already had it may write exactly alike, "
          "which is the point of answering re-entry instead of refusing it",
          M.held(0) is True and M.held(M.E_OURS) is True)
    check("q2 ...while `took` covers only the first. They were one question "
          "while there was a single way to hold a lock; an answer for re-entry "
          "made them two, and a call site left to decide that for itself is "
          "what put a lock on disk after every write the last time",
          M.took(0) is True and M.took(M.E_OURS) is False)
    check("q3 ...and neither reads a refusal as a hold, which is the direction "
          "that costs a corrupted shard rather than a stranded lock",
          not M.held(M.E_LIVE) and not M.held(M.E_STALE) and not M.held(M.E_ERR)
          and not M.took(M.E_LIVE) and not M.took(M.E_STALE))
    check("q4 ...and the re-entry answer is distinguishable from every other, "
          "or `took` has nothing to read: a code that collapsed onto 0 would "
          "make proceeding and releasing one answer again",
          M.E_OURS not in (0, M.E_LIVE, M.E_STALE, M.E_USAGE, M.E_ERR))
    check("q5 ...and the bound is a real one. Zero is the OLD behaviour, "
          "reachable by asking for it, and shipping it as the default is what "
          "turned an overlap as long as a file write into a stopped command",
          isinstance(M.WAIT_SECONDS, float) and M.WAIT_SECONDS > 0
          and 0 < M.POLL_SECONDS < M.WAIT_SECONDS)


# --- the sentence a declined release becomes ----------------------------------
def _refusal_cases(check):
    """A refused release is a value somebody reads, not a line nobody printed."""
    said = M.release_refusal(M.E_LIVE, "index")
    check("rr1 a declined release becomes a SENTENCE, and it says the thing a "
          "status code cannot: another session took this lock over while the "
          "work was running, so what was written since may have raced it",
          "NOT released" in said and "took it over" in said
          and "Re-read anything written since" in said, said)
    check("rr2 ...and it names where to look next. A refusal with no route on "
          "is a dead end, which is the rule `refusal` is held to one function "
          "over", "audit-lock.py status" in said, said)
    check("rr3 ...and it is built for a PAYLOAD, so it carries no hostname and "
          "no absolute path - the terminal lines name the host a live pid runs "
          "on, and those stay on the terminal",
          platform.node() not in said and os.sep not in said, said)
    check("rr4 ...and a code that is NOT a takeover does not borrow that "
          "sentence: a name the lock does not have and an unexplained failure "
          "are different facts and read as two",
          "took it over" not in M.release_refusal(M.E_USAGE, "index")
          and "took it over" not in M.release_refusal(M.E_ERR, "index"),
          repr([M.release_refusal(M.E_USAGE, "index"),
                M.release_refusal(M.E_ERR, "index")]))


# --- which pid goes INTO a claim ----------------------------------------------
def _holder_cases(check):
    """`judge` probes the recorded pid, so recording the wrong run is a false verdict."""
    prev = os.environ.get("CLAUDE_PID")
    os.environ.pop("CLAUDE_PID", None)
    try:
        check("hp1 a caller that takes the lock and gives it back before it "
              "returns IS this process, so this process is what the claim "
              "records - a durable pid there answers 'still running' on behalf "
              "of work that stopped",
              M._holder_pid(None, False) == os.getpid())
        check("hp2 ...while a command that EXITS still holding it records the "
              "run that invoked it. Its own pid dies before the next command "
              "starts, so recording that would make every lock taken from a "
              "shell read dead at once",
              M._holder_pid("4242", True) == 4242
              and M._holder_pid(4242, True) == 4242)
        check("hp3 ...and with no durable identity to name, that shape records "
              "NO pid and leaves the age rule to answer - the fallback it has "
              "always had - rather than inventing a liveness nothing supports",
              M._holder_pid(None, True) is None)
        os.environ["CLAUDE_PID"] = "4243"
        check("hp4 ...which is where the environment is read, and only there: "
              "$CLAUDE_PID names the run a handed-off lock belongs to, and a "
              "lock this process hands back itself is not that run",
              M._holder_pid(None, True) == 4243
              and M._holder_pid(None, False) == os.getpid())
        os.environ["CLAUDE_PID"] = "not a pid"
        check("hp5 ...and junk there is not a pid. The age rule answers again, "
              "rather than a crash or a number that would probe as whatever "
              "unrelated process happens to hold it",
              M._holder_pid(None, True) is None)
    finally:
        if prev is None:
            os.environ.pop("CLAUDE_PID", None)
        else:
            os.environ["CLAUDE_PID"] = prev


# --- the takeover: who gets the name, and what the row may say ----------------
def _takeover_cases(check):
    """The create decides, and the row is bounded by what actually happened."""
    tmp = tempfile.mkdtemp(prefix="audit-locks-takeover-")
    try:
        path = os.path.join(tmp, "index.lock")
        check("tk0 a name with nothing at it has no stamp, which is how "
              "'there was no claim to displace' is told from 'the claim "
              "changed under me'", M._claim_stamp(path) is None)
        M._write_lock(path, {"sessionId": "s-OLD", "note": "old"})
        first = M._claim_stamp(path)
        M._write_lock(path, {"sessionId": "s-NEW", "note": "new"})
        check("tk0b ...and a claim that was REPLACED does not stamp as the one "
              "it replaced. That is the whole test: the file judged a moment "
              "ago has to be the file about to be removed",
              first is not None and M._claim_stamp(path) != first,
              repr([first, M._claim_stamp(path)]))

        os.unlink(path)
        M._write_lock(path, {"sessionId": "s-OLD", "note": "old"})
        stamp = M._claim_stamp(path)
        res = M._take_over(path, {"sessionId": "s-WIN"}, stamp,
                           {"takenOverBasis": "the holder is gone"})
        check("tk1 THE ALLOW CASE. A takeover whose claim is still the one that "
              "was judged goes through and says it displaced something - a test "
              "tightened until no takeover can ever land is a recovery door "
              "welded shut, which is the other half of this being right: %r"
              % (res,),
              res["taken"] is True and res["displaced"] is True
              and M.read_lock(path).get("sessionId") == "s-WIN"
              and M.read_lock(path).get("takenOverBasis") == "the holder is gone")

        os.unlink(path)
        M._write_lock(path, {"sessionId": "s-OLD", "note": "old"})
        stale = M._claim_stamp(path)
        M._write_lock(path, {"sessionId": "s-WINNER", "note": "got there first"})
        res = M._take_over(path, {"sessionId": "s-LOSER"}, stale,
                           {"takenOverBasis": "judged a moment ago"})
        check("tk2 ...while a claim that is no longer the one that was judged "
              "is neither removed nor written over. Read, judge, then write "
              "let both takers pass one judgement, and the later write replaced "
              "a claim that was by then LIVE - the state this lock exists to "
              "make impossible, reached through the door built for recovery: %r"
              % (res,),
              res["taken"] is False and res["exists"] is True
              and res["displaced"] is False
              and M.read_lock(path).get("sessionId") == "s-WINNER")

        os.unlink(path)
        M._write_lock(path, {"sessionId": "s-LEAVING"})
        stamp = M._claim_stamp(path)
        os.unlink(path)
        res = M._take_over(path, {"sessionId": "s-NEXT"}, stamp,
                           {"takenOverBasis": "the holder is gone",
                            "takenOverFrom": {"sessionId": "s-LEAVING"}})
        got = M.read_lock(path)
        check("tk3 ...and a holder that let go BY ITSELF was displaced by "
              "nobody, so the row carries none of it. A basis for an event no "
              "one observed is worse than no basis, because it outlives every "
              "reader who could have contradicted it: %r" % (res,),
              res["taken"] is True and res["displaced"] is False
              and "takenOverBasis" not in got and "takenOverFrom" not in got,
              repr(got))

        os.unlink(path)
        M._write_lock(path, {"sessionId": "s-HOLD"})
        res = M._take_over(path, {"sessionId": "s-LATE"}, None,
                           {"takenOverBasis": "b"})
        check("tk4 ...and a takeover with nothing stamped removes nothing. "
              "`None` says no claim was judged, and unlinking on it would be a "
              "delete decided by the absence of evidence: %r" % (res,),
              res["taken"] is False and res["displaced"] is False
              and M.read_lock(path).get("sessionId") == "s-HOLD")

        os.unlink(path)
        M._write_lock(path, {"sessionId": "s-STALE"})
        stamp = M._claim_stamp(path)

        def _sneak_in(src, dst):
            """A claim lands between the unlink and the link. No taker of this
            module can do that under the directory mutex, so it is written
            here the way only a writer outside the mutex could - plainly, and
            not through `_write_lock`, which would wait on the mutex this
            takeover holds."""
            with open(dst, "w", encoding="utf-8") as fh:
                json.dump({"sessionId": "s-FASTER"}, fh)
            return os.link(src, dst)

        res = M._take_over(path, {"sessionId": "s-LOSER"}, stamp,
                           {"takenOverBasis": "b"}, link=_sneak_in)
        check("tk5 ...and whoever loses the create is TOLD it lost instead of "
              "writing over the winner. The create is the exclusivity test here "
              "exactly as it is for a free name, which is what leaves no window "
              "to lose: %r" % (res,),
              res["taken"] is False and res["exists"] is True
              and res["displaced"] is False
              and M.read_lock(path).get("sessionId") == "s-FASTER")

        check("tk6 the row names a holder that was named, with the fields the "
              "claim actually carried and never a key it did not",
              M._displaced_record({"sessionId": "s", "note": "n", "junk": 1})
              == {"sessionId": "s", "note": "n"},
              repr(M._displaced_record({"sessionId": "s", "note": "n",
                                        "junk": 1})))
        empty = os.path.join(tmp, "empty.lock")
        open(empty, "w").close()
        bad = os.path.join(tmp, "bad.lock")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        check("tk7 ...and a claim that named NOBODY yields nothing to name, "
              "rather than an empty mapping under a key meaning 'the run this "
              "was taken from' - which reads to a later reader as a run to go "
              "and find", M._displaced_record({}) == {})
        check("tk8 ...so it is DESCRIBED instead, and the description keeps "
              "apart what the rest of this module refuses to collapse: a take "
              "that never recorded itself is not bytes that will not parse, "
              "which is why one of them reads dead and the other stays live",
              M._unattributed_claim({}, empty) != M._unattributed_claim({}, bad)
              and "did not finish" in M._unattributed_claim({}, empty)
              and "never named" in M._unattributed_claim({}, bad),
              repr([M._unattributed_claim({}, empty),
                    M._unattributed_claim({}, bad)]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- the claim stops being true when the run stops ----------------------------
def _death_cases(check):
    """A killed run's lock reads dead at once, because it recorded its own pid."""
    if not shutil.which("git"):
        _harness.skip(check, "dd1 a killed run's claim reads dead",
                      "git provides the shared directory a lock lives in", True)
        return
    proj = tempfile.mkdtemp(prefix="audit-locks-death-")
    try:
        subprocess.call(["git", "init", "-q", proj])
        source = ("import sys\n"
                  "sys.path.insert(0, %r)\n"
                  "import _locks\n"
                  "sys.exit(_locks.acquire(%r, 'phase-P9', note='a gate',\n"
                  "                        session='s-CHILD',\n"
                  "                        out=lambda *a, **k: None))\n"
                  % (os.path.dirname(os.path.abspath(M.__file__)), proj))
        child = subprocess.run([sys.executable, "-c", source],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        path = os.path.join(M.lock_dir(proj), "phase-P9.lock")
        info = M.read_lock(path)
        live, basis = M.judge(info, path)
        check("dd1 a run that took the lock through the library and then "
              "stopped leaves a claim that reads DEAD at once. The pid in a "
              "claim is the one whose death ends the hold; record one that "
              "outlives the gate and a stopped run holds every lock this "
              "machine consults until the age threshold runs out",
              child.returncode == 0 and live is False and "gone" in basis,
              "%r %r %r" % (child.returncode, info, basis))
        check("dd1b ...because the pid it recorded is its OWN - neither this "
              "process's nor none at all. The age rule is the answer for a "
              "claim that names nobody, and it was answering here for claims "
              "that named a run no probe could reach",
              info.get("pid") not in (None, os.getpid()), repr(info))
    finally:
        shutil.rmtree(proj, ignore_errors=True)


# --- what `--takeover` writes into the claim it replaces ----------------------
def _row_cases(check):
    """The row records what happened, and says which kind of nothing it found."""
    if not shutil.which("git"):
        _harness.skip(check, "rw1 the takeover row is read back off disk",
                      "git provides the shared directory a lock lives in", True)
        return
    proj = tempfile.mkdtemp(prefix="audit-locks-row-")
    try:
        subprocess.call(["git", "init", "-q", proj])
        quiet = lambda *_a, **_k: None                      # noqa: E731
        ld = M.lock_dir(proj)
        os.makedirs(ld, exist_ok=True)
        path = os.path.join(ld, "phase-P1.lock")
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        M._write_lock(path, {"sessionId": "s-DEAD", "hostname": platform.node(),
                             "pid": dead.pid, "note": "crashed",
                             "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                        time.gmtime())})
        code = M.acquire(proj, "phase-P1", session="s-NEXT", pid=os.getpid(),
                         takeover=True, out=quiet)
        got = M.read_lock(path)
        check("rw1 a takeover that displaced a NAMED holder names it, and "
              "carries the basis it was judged on - the sentence that makes the "
              "seizure checkable by whoever reads the claim next",
              code == 0 and got.get("takenOverFrom", {}).get("sessionId")
              == "s-DEAD" and got.get("takenOverBasis")
              and "takenOverFound" not in got, repr(got))

        os.unlink(path)
        open(path, "w").close()
        code = M.acquire(proj, "phase-P1", session="s-NEXT2", pid=os.getpid(),
                         takeover=True, out=quiet)
        got = M.read_lock(path)
        check("rw2 ...while a claim that named nobody is DESCRIBED, and the key "
              "meaning 'the run this was taken from' is absent rather than "
              "empty. An empty mapping there reads as a run to go and find",
              code == 0 and "takenOverFrom" not in got
              and "did not finish" in (got.get("takenOverFound") or ""),
              repr(got))

        os.unlink(path)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        code = M.acquire(proj, "phase-P1", session="s-NEXT3", pid=os.getpid(),
                         takeover=True, out=quiet)
        got = M.read_lock(path)
        check("rw3 ...and bytes that will not parse are described as THAT and "
              "not as the same thing. This module reads one of those dead and "
              "the other live, and one word for both would erase the "
              "difference it acts on",
              code == 0 and "never named" in (got.get("takenOverFound") or ""),
              repr(got))
    finally:
        shutil.rmtree(proj, ignore_errors=True)


# --- `reclaim`: a claim judged not live is taken over, a live one never -------
def _reclaim_cases(check):
    """`acquire(reclaim=True)` takes over what `judge` reads as not live in the
    one call that judged it, and refuses a live holder as the default does."""
    if not shutil.which("git"):
        _harness.skip(check, "rc1 a gone holder is reclaimed",
                      "git provides the shared directory a lock lives in", True)
        return
    proj = tempfile.mkdtemp(prefix="audit-locks-reclaim-")
    live = subprocess.Popen([sys.executable, "-c",
                             "import time; time.sleep(120)"])
    try:
        subprocess.call(["git", "init", "-q", proj])
        quiet = lambda *_a, **_k: None                      # noqa: E731
        ld = M.lock_dir(proj)
        os.makedirs(ld, exist_ok=True)
        name = "base-P1.P1.1.2026-11-13T09-00-00Z-0a1b2c3d"
        path = os.path.join(ld, name + ".lock")

        def _held_by(pid, sid):
            M._write_lock(path, {"sessionId": sid, "hostname": platform.node(),
                                 "pid": pid, "note": "a base run",
                                 "startedAt": time.strftime(
                                     "%Y-%m-%dT%H:%M:%SZ", time.gmtime())})

        _held_by(_gone_pid(), "s-KILLED")
        stale = M.acquire(proj, name, session="s-NEXT", wait=0, out=quiet)
        kept = M.read_lock(path).get("sessionId")
        code = M.acquire(proj, name, session="s-NEXT", wait=0, per_call=True,
                         reclaim=True, out=quiet)
        got = M.read_lock(path)
        check("rc1 a holder that is gone is taken over by a `reclaim` acquire "
              "in the call that judged it, and the claim names who it was taken "
              "from; THE TWIN, the same claim without `reclaim` is still "
              "answered E_STALE and left in place for a human to confirm: %r"
              % ((stale, kept, code, got),),
              stale == M.E_STALE and kept == "s-KILLED" and code == 0
              and got.get("sessionId") == "s-NEXT"
              and (got.get("takenOverFrom") or {}).get("sessionId") == "s-KILLED")

        os.unlink(path)
        _held_by(live.pid, "s-LIVE")
        said = []
        code = M.acquire(proj, name, session="s-NEXT", wait=0, per_call=True,
                         reclaim=True, out=said.append)
        check("rc2 ...and a holder that still runs is refused, not taken over: "
              "`reclaim` is not `takeover`, and a live claim stays its "
              "holder's: %r" % ((code, M.read_lock(path), said),),
              code == M.E_LIVE and M.read_lock(path).get("sessionId") == "s-LIVE"
              and ("pid %d" % (live.pid,)) in " ".join(said))

        # A RACING RECLAIMER LANDS BETWEEN THIS ONE'S READ AND ITS STAMP: the
        # read saw the dead claim, the winner then took the name and linked a
        # live claim of its own, and only then is the file stamped. The stamp
        # handed to the takeover has to belong to the bytes that were judged,
        # or the dead verdict removes the winner's live claim.
        os.unlink(path)
        _held_by(_gone_pid(), "s-KILLED")
        real_read = M.read_lock
        planted = []

        def _winner_lands_after_read(p):
            got = real_read(p)
            if p == path and not planted:
                planted.append(got.get("sessionId"))
                os.unlink(path)
                M._write_lock(path, {"sessionId": "s-WINNER-RACED",
                                     "hostname": platform.node(),
                                     "pid": live.pid, "note": "the winner",
                                     "startedAt": time.strftime(
                                         "%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            return got
        said = []
        M.read_lock = _winner_lands_after_read
        try:
            code = M.acquire(proj, name, session="s-RACER", wait=0,
                             per_call=True, reclaim=True, out=said.append)
        finally:
            M.read_lock = real_read
        check("rc5 a winner that took the name between a reclaimer's read of "
              "the dead claim and its stamp is never displaced: the reclaimer "
              "is refused and the winner keeps the claim: %r"
              % ((planted, code, M.read_lock(path), said),),
              planted == ["s-KILLED"] and code == M.E_LIVE
              and M.read_lock(path).get("sessionId") == "s-WINNER-RACED")

        os.unlink(path)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        young = M.acquire(proj, name, wait=0, per_call=True, reclaim=True,
                          out=quiet)
        aged = time.time() - (M.STALE_MINUTES + 30) * 60
        os.utime(path, (aged, aged))
        old = M.acquire(proj, name, wait=0, per_call=True, reclaim=True,
                        out=quiet)
        check("rc3 ...and a claim that will not parse keeps the age rule: young "
              "it counts as live and is refused, past the bound it is "
              "reclaimed: %r" % ((young, old, M.read_lock(path)),),
              young == M.E_LIVE and old == 0
              and "never named" in (M.read_lock(path).get("takenOverFound")
                                    or ""))

        _named = [n for n in (name, "base-x") if not M.valid_name(n)]
        _wrong = [n for n in ("base-", "base-a/b", "base-../x", "user-base-p1")
                  if M.valid_name(n)]
        check("rc4 a `base-<id>` is a name the library issues, under the ASCII "
              "id rule `phase-<id>` keeps, and a user name reading as one is "
              "refused: %r" % ((_named, _wrong),),
              _named == [] and _wrong == [])
    finally:
        live.kill()
        live.wait()
        shutil.rmtree(proj, ignore_errors=True)


def _gone_pid():
    """The pid of a process that has exited and been reaped."""
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    return dead.pid


# --- a lock this run already holds --------------------------------------------
def _reentry_cases(check):
    """Answered, never waited for - and never extended to a stranger's claim."""
    if not shutil.which("git"):
        _harness.skip(check, "re1 re-entry is answered rather than waited out",
                      "git provides the shared directory a lock lives in", True)
        return
    proj = tempfile.mkdtemp(prefix="audit-locks-reentry-")
    try:
        subprocess.call(["git", "init", "-q", proj])
        quiet = lambda *_a, **_k: None                      # noqa: E731
        M.acquire(proj, "index", note="outer hold", session="s-SAME",
                  pid=os.getppid(), out=quiet)
        path = os.path.join(M.lock_dir(proj), "index.lock")
        before = M._claim_stamp(path)

        lines = []
        started = time.monotonic()
        code = M.acquire(proj, "index", note="inner", session="s-SAME",
                         pid=os.getppid(), wait=9.0, out=lines.append)
        spent = time.monotonic() - started
        check("re1 a lock this run already holds is ANSWERED, and answered "
              "before anything is waited for. A command that takes a lock and "
              "calls another command that takes the same one would otherwise "
              "spend the whole bound waiting for itself and then be refused by "
              "its own claim",
              code == M.E_OURS and spent < 1.0,
              "exit %s after %.3fs" % (code, spent))
        check("re2 ...and nothing was taken: the claim on disk is still the one "
              "the outer hold wrote, down to the file it is",
              M._claim_stamp(path) == before
              and M.read_lock(path).get("note") == "outer hold",
              repr(M.read_lock(path)))
        check("re3 ...and the line carries the half a status cannot - that "
              "whatever took the lock still needs it, so this call has nothing "
              "to give back",
              any("already yours" in x for x in lines)
              and any("leave the release" in x for x in lines), repr(lines))

        lines = []
        code = M.acquire(proj, "index", session="s-OTHER", pid=os.getpid(),
                         wait=0, out=lines.append)
        check("re4 THE ALLOW CASE. A DIFFERENT run asking for the same lock is "
              "refused and told who has it. A re-entry answer widened until it "
              "adopts a stranger's claim is both runs believing they hold one "
              "lock, which is the single thing this module may never do",
              code == M.E_LIVE and any("s-SAME" in x for x in lines),
              "exit %s %r" % (code, lines))
        M.release(proj, "index", session="s-SAME", out=quiet)
    finally:
        shutil.rmtree(proj, ignore_errors=True)


# --- the bound a contended lock is waited out for -----------------------------
def _unlink_quietly(path):
    """Clears a lock name between cases, with nobody else reading it.

    Not a stand-in for a holder letting go while a waiter is reading the
    claim: a swallowed unlink there loses the one denial Windows gives a name
    another process holds open, and the claim outlives its holder."""
    try:
        os.unlink(path)
    except OSError:
        pass


def _holder_lets_go(proj, said):
    """A holder letting go, from a timer, the way a real one does - through
    `M.release`, which retries a sharing denial while the waiter has the claim
    open to read. The answer lands in `said`; a timer's return reaches nobody."""
    said["code"] = M.release(proj, "index", session="s-HOLD", pid=os.getppid(),
                             out=lambda *_a, **_k: None)


def _waited_out(proj, session):
    """(waiter's exit, seconds it spent, holder's release exit) for a holder
    that lets go inside the default bound while `session` waits on it."""
    said = {}
    letting_go = threading.Timer(0.3, _holder_lets_go, args=(proj, said))
    letting_go.start()
    started = time.monotonic()
    try:
        code = M.acquire(proj, "index", note="the waiter's own",
                         session=session, pid=os.getpid(),
                         out=lambda *_a, **_k: None)
    finally:
        letting_go.cancel()
        letting_go.join()
    return code, time.monotonic() - started, said.get("code")


def _wait_cases(check):
    """Ordinary overlap is absorbed; an answer waiting cannot change is immediate."""
    if not shutil.which("git"):
        _harness.skip(check, "wt1 the bound is measured against a real lock",
                      "git provides the shared directory a lock lives in", True)
        return
    proj = tempfile.mkdtemp(prefix="audit-locks-wait-")
    try:
        subprocess.call(["git", "init", "-q", proj])
        quiet = lambda *_a, **_k: None                      # noqa: E731
        path = os.path.join(M.lock_dir(proj), "index.lock")
        M.acquire(proj, "index", note="a structural write", session="s-HOLD",
                  pid=os.getppid(), out=quiet)

        started = time.monotonic()
        code = M.acquire(proj, "index", session="s-W1", pid=os.getpid(),
                         wait=0, out=quiet)
        instant = time.monotonic() - started
        check("wt1 zero asks for the answer the instant the name exists, and "
              "gets it. That is what this command did before executors ran side "
              "by side, and a caller that wants a refusal rather than a delay "
              "still says so",
              code == M.E_LIVE and instant < 1.0,
              "exit %s after %.3fs" % (code, instant))

        started = time.monotonic()
        code = M.acquire(proj, "index", session="s-W1", pid=os.getpid(),
                         wait=0.4, out=quiet)
        waited = time.monotonic() - started
        check("wt2 ...and a bound is PAID before the refusal is printed, which "
              "is the whole of the concession: refusing the moment the name "
              "exists is right on a machine running one command at a time, and "
              "this product spawns executors in parallel by design",
              code == M.E_LIVE and waited >= 0.35,
              "exit %s after %.3fs" % (code, waited))

        code, outlasted, let_go = _waited_out(proj, "s-W2")
        check("wt3 ...so a holder that lets go INSIDE the bound is waited out "
              "rather than refused, on the default this ships with. This is "
              "the case that goes red if the bound is taken back to zero, and "
              "the reason it does not pass a bound of its own",
              code == 0, "exit %s after %.3fs, holder's release %r"
              % (code, outlasted, let_go))
        M.release(proj, "index", session="s-W2", out=quiet)

        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        M._write_lock(path, {"hostname": platform.node(), "pid": dead.pid,
                             "note": "crashed",
                             "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                        time.gmtime())})
        started = time.monotonic()
        code = M.acquire(proj, "index", session="s-W3", pid=os.getpid(),
                         wait=9.0, out=quiet)
        gone = time.monotonic() - started
        check("wt4 ...while an answer no amount of waiting can change is given "
              "at once: a holder that is not alive will not become any more "
              "gone, and a bound spent on it is a delay bought for nothing",
              code == M.E_STALE and gone < 1.0,
              "exit %s after %.3fs" % (code, gone))

        # wt3 again, with the denial Windows gives the holder's unlink while
        # the waiter has the claim open to read, made to happen once on any
        # platform. A holder whose let-go swallows that denial leaves its
        # claim behind and the waiter refuses at the bound.
        _unlink_quietly(path)               # wt5 starts from a free name
        M.acquire(proj, "index", note="a structural write", session="s-HOLD",
                  pid=os.getppid(), out=quiet)
        real_unlink = os.unlink
        os.unlink, denied = _unlink_denied_at(real_unlink, path, 1)
        try:
            code, outlasted, let_go = _waited_out(proj, "s-W5")
        finally:
            os.unlink = real_unlink
        check("wt5 ...and the holder wt3 waits out lets go through the release "
              "a real holder runs, so an unlink refused once because the waiter "
              "is reading the claim is retried, not swallowed with the claim "
              "left standing. The count proves the refusal landed: one attempt "
              "is the denial swallowed, two is the retry that let go",
              code == 0 and let_go == 0 and denied["n"] == 2,
              "exit %s after %.3fs, holder's release %r, unlink attempts on "
              "the claim %d" % (code, outlasted, let_go, denied["n"]))
        M.release(proj, "index", session="s-W5", out=quiet)
    finally:
        shutil.rmtree(proj, ignore_errors=True)


# --- re-entry by the holder's token, not by the session ------------------------
# A child process run by the holder: it acquires the named lock with a zero wait,
# prints the answer, then - when told to hold - keeps the claim until its stdin
# closes. Spawned rather than simulated, because the question is what ANOTHER
# PROCESS of one session is told, and a claim written by hand is not one.
_CHILD = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
import _locks
code = _locks.acquire(sys.argv[2], "index", note="child", wait=0,
                      out=lambda _l: None)
sys.stdout.write("%d\n" % code)
sys.stdout.flush()
if sys.argv[3] == "hold":
    sys.stdin.read()
    if _locks.took(code):
        _locks.release(sys.argv[2], "index", out=lambda _l: None)
"""


# The variable a holder's token travels to its children in. Read off the module;
# the default is only what lets this block reach its asserts against a build that
# has no token at all, where rk1 must go red rather than the block raise.
_TOKEN_ENV = getattr(M, "TOKEN_ENV", "AUDIT_LOCK_TOKENS")


def _child(proj, env, hold):
    return subprocess.Popen(
        [sys.executable, "-c", _CHILD, os.path.dirname(os.path.abspath(M.__file__)),
         proj, "hold" if hold else "ask"],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL)


def _child_answer(proc):
    line = proc.stdout.readline().decode("utf-8", "replace").strip()
    return int(line) if line.lstrip("-").isdigit() else line


def _token_cases(check):
    """Another process of one session is serialised; only a carrier of the
    holder's token, or the session behind a HAND-HELD claim, is let back in."""
    if not shutil.which("git"):
        _harness.skip(check, "rk1 re-entry is decided against a real claim",
                      "git provides the shared directory a lock lives in", True)
        return
    proj = tempfile.mkdtemp(prefix="audit-locks-token-")
    quiet = lambda *_a, **_k: None                      # noqa: E731
    try:
        subprocess.call(["git", "init", "-q", proj])
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID="s-ONE",
                   CLAUDE_PID=str(os.getpid()))
        env.pop(_TOKEN_ENV, None)
        holder = _child(proj, env, hold=True)
        try:
            took = _child_answer(holder)
            lines = []
            code = M.acquire(proj, "index", session="s-ONE", pid=os.getpid(),
                             wait=0, out=lines.append)
            check("rk1 RED-FIRST: a claim another PROCESS of this session took for "
                  "its own write is not re-entered - it is waited for like any "
                  "holder, which is what keeps two parallel verbs of one session "
                  "from writing over each other: %r" % ((took, code, lines[:1]),),
                  took == 0 and code == M.E_LIVE)
            peer = _child(proj, env, hold=False)
            peer_code = _child_answer(peer)
            peer.communicate()
            check("rk1b ...and so is a second child of the same session that does "
                  "not carry the holder's token: %r" % (peer_code,),
                  peer_code == M.E_LIVE)
        finally:
            holder.communicate()

        mine = M.acquire(proj, "index", note="parent", session="s-TWO",
                         pid=os.getpid(), out=quiet)
        claim = M.read_lock(os.path.join(M.lock_dir(proj), "index.lock"))
        carried = dict(os.environ, CLAUDE_CODE_SESSION_ID="s-TWO")
        child = _child(proj, carried, hold=False)
        child_code = _child_answer(child)
        child.communicate()
        stripped = dict(carried)
        stripped.pop(_TOKEN_ENV, None)
        bare = _child(proj, stripped, hold=False)
        bare_code = _child_answer(bare)
        bare.communicate()
        check("rk2 ALLOW: a child of the holder CARRIES its token in the "
              "environment and is let back in - a verb's own subprocess still "
              "gets the lock its parent holds: %r" % ((mine, child_code),),
              mine == 0 and child_code == M.E_OURS and claim.get("token")
              and claim.get("token") in os.environ.get(_TOKEN_ENV, "").split())
        check("rk2b ...and the same child with the token stripped is refused, so "
              "it is the token and not the session that let it in: %r"
              % (bare_code,), bare_code == M.E_LIVE)
        M.release(proj, "index", session="s-TWO", pid=os.getpid(), out=quiet)
        check("rk3 releasing the claim takes its token out of the environment, so "
              "a child spawned afterwards carries nothing that names a gone hold",
              claim.get("token") not in os.environ.get(_TOKEN_ENV, "").split())

        hand = M.acquire(proj, "index", note="by hand", session="s-HAND",
                         pid=os.getppid(), handed_off=True, out=quiet)
        hand_env = dict(os.environ, CLAUDE_CODE_SESSION_ID="s-HAND")
        hand_env.pop(_TOKEN_ENV, None)
        later = _child(proj, hand_env, hold=False)
        later_code = _child_answer(later)
        later.communicate()
        check("rk4 ALLOW: a claim taken BY HAND (`audit-lock.py acquire`, which "
              "exits holding it) is still this session's to work under - the "
              "documented take-then-run-the-verbs flow - so a later process of "
              "that session is answered as its own: %r" % ((hand, later_code),),
              hand == 0 and later_code == M.E_OURS
              and M.read_lock(os.path.join(M.lock_dir(proj), "index.lock"))
              .get("handedOff") is True)
        M.release(proj, "index", session="s-HAND", pid=os.getppid(), out=quiet)

        # A CLAIM FOR ONE CALL - a server's request - is re-entered by nobody,
        # not even another call in the same process: its token is not put where
        # a thread beside it would find it.
        call = M.acquire(proj, "index", note="one request", session="s-CALL",
                         pid=os.getpid(), per_call=True, out=quiet)
        call_claim = M.read_lock(os.path.join(M.lock_dir(proj), "index.lock"))
        again = M.acquire(proj, "index", session="s-CALL", pid=os.getpid(),
                          per_call=True, wait=0, out=quiet)
        check("rk5 RED-FIRST: a per-call claim is refused to a second call of the "
              "SAME process and session, and its token never reaches the "
              "environment: %r" % ((call, again, call_claim.get("perCall")),),
              call == 0 and again == M.E_LIVE and call_claim.get("perCall") is True
              and call_claim.get("token")
              not in os.environ.get(_TOKEN_ENV, "").split())
        M.release(proj, "index", session="s-CALL", pid=os.getpid(), out=quiet)
        own = M.acquire(proj, "index", session="s-OWN", pid=os.getpid(), out=quiet)
        own2 = M.acquire(proj, "index", session="s-OWN", pid=os.getpid(), wait=0,
                         out=quiet)
        check("rk6 ALLOW: an ordinary claim is still this process's own - a second "
              "acquire in it is answered as re-entry: %r" % ((own, own2),),
              own == 0 and own2 == M.E_OURS)
        M.release(proj, "index", session="s-OWN", pid=os.getpid(), out=quiet)

        # THE TAKEOVER NOTE NEEDS A SESSION TO COMPARE. A claim recording a
        # takeover from a holder that named no session, released by a caller that
        # names none either, is not a takeover FROM this caller - None equals None.
        path = os.path.join(M.lock_dir(proj), "index.lock")
        M._write_lock(path, {"pid": os.getppid(), "hostname": platform.node(),
                             "sessionId": "s-HOLDER", "note": "took it over",
                             "takenOverFrom": {"pid": 12345}})
        env_sid = os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        try:
            lines = []
            code = M.release(proj, "index", pid=os.getpid(), out=lines.append)
        finally:
            if env_sid is not None:
                os.environ["CLAUDE_CODE_SESSION_ID"] = env_sid
        check("rk7 RED-FIRST: a refused release with no session on either side does "
              "not claim the lock records taking over FROM this caller: %r"
              % ((code, lines),),
              code == M.E_LIVE
              and not any("taking over from you" in x for x in lines))
        os.unlink(path)

        # A DEAD PID MEANS NOTHING ON ANOTHER HOST. The pid is probed here, where
        # the remote holder never ran, so the host check is the whole boundary
        # between releasing a crashed local holder and deleting a live remote one.
        reaped = subprocess.Popen([sys.executable, "-c", "pass"])
        reaped.wait()
        M._write_lock(path, {"pid": reaped.pid, "hostname": "another-host",
                             "sessionId": "s-REMOTE", "note": "remote write",
                             "token": "t-remote", "handedOff": False})
        lines = []
        code = M.release(proj, "index", session="s-ME", pid=os.getpid(),
                         out=lines.append)
        check("rk8 ALLOW: a claim recorded on ANOTHER host is refused on release "
              "even when its pid is not running here - liveness asked on the wrong "
              "machine is no answer, and the claim stays: %r" % ((code, lines[:1]),),
              code == M.E_LIVE and os.path.exists(path))
        os.unlink(path)
    finally:
        shutil.rmtree(proj, ignore_errors=True)


def _resource_wait_cases(check):
    """Threads of one run wait for a resource under one launch token, and each
    keeps a wait record of its own."""
    if not shutil.which("git"):
        _harness.skip(check, "rt1 resource waits are kept in a real lock directory",
                      "git provides the shared directory a lock lives in", True)
        return
    proj = tempfile.mkdtemp(prefix="audit-locks-resource-")
    token = "2026-01-01T00:00:00Z-gate"
    waiting = [threading.Event(), threading.Event()]
    acquired, let_go, finished = threading.Event(), threading.Event(), []

    def wait_behind(index):
        with M.resource_lock(proj, "emulator", "thread %d" % (index,),
                             waiter=token, poll=0.02,
                             on_wait=lambda r, h: waiting[index].set()):
            acquired.set()
            let_go.wait(15)
        finished.append(index)
    try:
        subprocess.call(["git", "init", "-q", proj])
        threads = [threading.Thread(target=wait_behind, args=(i,))
                   for i in range(2)]
        with M.resource_lock(proj, "emulator", "the first holder"):
            for thread in threads:
                thread.start()
            both = all(w.wait(15) for w in waiting)
            ld = M.lock_dir(proj)
            kept = [r for r in M.resource_wait_records(ld, token)
                    if M._read_text(r)]
            seen = M.resource_wait_of(proj, token)
        check("rt1 two threads waiting under one launch token keep two wait "
              "records, and the token's wait reads as the holder they wait "
              "behind: %r" % ((both, len(kept), seen),),
              both and len(kept) == 2 and len(set(kept)) == 2
              and (seen or {}).get("holder") == "the first holder")
        got = acquired.wait(15)
        # The thread that took the resource has emptied its own record; the
        # other still waits, and its record must still answer.
        still = M.resource_wait_of(proj, token)
        check("rt2 once the first thread holds the resource, the token's "
              "wait is the second thread's, which still waits: %r"
              % ((got, still),),
              got and (still or {}).get("resource") == "emulator"
              and len([r for r in M.resource_wait_records(ld, token)
                       if M._read_text(r)]) == 1)
        # Mutation this twin is for: a prefix match that ignores the name
        # separator would read this token's records as the shorter token's.
        check("rt3 THE TWIN: a token that is only the start of another's has "
              "no wait: %r" % (M.resource_wait_of(proj, token[:-2]),),
              M.resource_wait_of(proj, token[:-2]) is None)
        let_go.set()
        for thread in threads:
            thread.join(15)
        check("rt4 once every thread holds and lets go, no wait is left and "
              "each record is emptied, not removed: %r"
              % (M.resource_wait_of(proj, token),),
              sorted(finished) == [0, 1]
              and M.resource_wait_of(proj, token) is None
              and len(M.resource_wait_records(ld, token)) == 2
              and not [r for r in M.resource_wait_records(ld, token)
                       if M._read_text(r)])
    finally:
        let_go.set()
        shutil.rmtree(proj, ignore_errors=True)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__locks.py --selftest\n")
    raise SystemExit(2)
