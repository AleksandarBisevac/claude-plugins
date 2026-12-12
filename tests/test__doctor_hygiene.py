#!/usr/bin/env python3
"""
The cases for `_doctor_hygiene.py` — what is HELD, and what is LEAKING.

`check_locks` is asserted through REAL lock files rather than a stubbed `_locks`,
because the thing worth pinning is that this check has no opinion of its own: it
prints whatever `_locks.judge` decided, basis and all. The two fixtures are a
lock held by THIS process (alive, by construction) and one naming a pid that
cannot be running — the pair is what tells "reports the live ones" from
"reports the dead ones", which a single lock cannot.

`check_local_artifacts` is graded WARNING throughout on purpose: a tracked
ledger is a privacy leak, not evidence of forgery. The journal is deliberately
absent from the list it checks, and that absence has its own case — it is the
opposite kind of artifact and must stay tracked.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _doctor_hygiene as M                        # noqa: E402
import _doctor_report as base                      # noqa: E402  (the collector)
import _locks                                      # noqa: E402
import _loader                                     # noqa: E402


def _levels(rep, name):
    return [r["level"] for r in rep.rows if r["check"] == name]


def _detail(rep, name):
    return " ".join(r["detail"] for r in rep.rows if r["check"] == name)


# --- cases --------------------------------------------------------------------
def _cases(check):
    import platform

    cfgmod = _loader.load_hooks_config()
    have_git = bool(shutil.which("git"))
    if not have_git:
        print("SKIP git-dependent cases (git is not on PATH)")

    tmp = _harness.fixture_root("doctor-hygiene-")
    try:
        mrel = "docs/audit/audit-plan.json"

        # ------------------------------------------------------- check_locks
        rep = base.Report()
        M.check_locks(rep, None, tmp, mrel)
        check("dh1 with no git root the answer is 'no audit locks held' rather "
              "than silence - locks live in the git dir, so no repo really does "
              "mean no locks: %r" % (_detail(rep, "locks"),),
              _levels(rep, "locks") == ["OK"]
              and "no audit locks held" in _detail(rep, "locks"))

        rep = base.Report()
        M.check_local_artifacts(rep, tmp, {}, cfgmod, None, None)
        check("dh2 ...and hygiene says the same kind of thing: not a git "
              "repository means local artifacts cannot reach version control, "
              "which is an answer and not an absence: %r"
              % (_detail(rep, "hygiene"),),
              _levels(rep, "hygiene") == ["OK"]
              and "cannot reach version control" in _detail(rep, "hygiene"))

        if have_git:
            _harness.git(None, "init", "-q", tmp, prefix=("git",))
            for k, v in (("user.email", "p@example.com"), ("user.name", "P")):
                _harness.git(None, "-C", tmp, "config", k, v, prefix=("git",))
            with open(os.path.join(tmp, "a.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 1\n")
            _harness.git(None, "-C", tmp, "add", "-A", prefix=("git",))
            _harness.git(None, "-C", tmp, "-c", "commit.gpgsign=false",
                         "commit", "-q", "-m", "i", prefix=("git",))

            rep = base.Report()
            M.check_locks(rep, tmp, tmp, mrel)
            check("dh3 a real repo holding no lock is still the ok line, not an "
                  "empty report: %r" % (_detail(rep, "locks"),),
                  _levels(rep, "locks") == ["OK"]
                  and "no audit locks held" in _detail(rep, "locks"))

            ldir = _locks.lock_dir(tmp)
            os.makedirs(ldir, exist_ok=True)
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

            def lock(name, pid):
                with open(os.path.join(ldir, name + ".lock"), "w",
                          encoding="utf-8") as fh:
                    json.dump({"pid": pid, "hostname": platform.node(),
                               "startedAt": now, "command": "/audit:phase"}, fh)

            lock("index", os.getpid())
            rep = base.Report()
            M.check_locks(rep, tmp, tmp, mrel)
            check("dh4 a lock held by a LIVE pid is an OK line that carries the "
                  "basis - 'another session holds this' is a claim the human is "
                  "about to act on: %r" % (_detail(rep, "locks"),),
                  _levels(rep, "locks") == ["OK"]
                  and "1 lock(s) held by a live run" in _detail(rep, "locks")
                  and "is running on this host" in _detail(rep, "locks"))

            lock("index", 999999)
            rep = base.Report()
            M.check_locks(rep, tmp, tmp, mrel)
            check("dh5 ...and one whose holder is gone is a WARNING offering "
                  "takeover. The pair is what separates 'reports the dead ones' "
                  "from 'reports the live ones' - one lock could not: %r"
                  % (_detail(rep, "locks"),),
                  _levels(rep, "locks") == ["WARNING"]
                  and "no live holder" in _detail(rep, "locks"))

            lock("index", os.getpid())
            lock("phase-P1", 999999)
            rep = base.Report()
            M.check_locks(rep, tmp, tmp, mrel)
            check("dh6 ...and with one of each, only the abandoned one is named. "
                  "Counted rather than found: a version reporting whichever it "
                  "saw last names the wrong lock: %r" % (_detail(rep, "locks"),),
                  _levels(rep, "locks") == ["WARNING"]
                  and "phase-P1" in _detail(rep, "locks")
                  and "index" not in _detail(rep, "locks"))

            lock("user-e2e", 999999)
            rep = base.Report()
            M.check_locks(rep, tmp, tmp, mrel)
            _advice = " ".join(str(r.get("fix") or r.get("remedy") or r.get("hint")
                                   or "") for r in rep.rows
                               if r["check"] == "locks")
            _split = M.abandoned_advice(["phase-P1", "user-e2e"])
            check("dh6b an abandoned USER lock is advised by its own namespace - "
                  "no /audit command takes one over, so the advice names the "
                  "owning tool's --takeover path and does not promise an /audit "
                  "command will offer one: %r" % (_split,),
                  "user-e2e: user tooling's" in _split
                  and "--takeover" in _split.split("user-e2e:")[1]
                  and "offer to take over" not in _split.split("user-e2e:")[1]
                  and "phase-P1: a mutating /audit command" in _split
                  and "user-e2e" in _detail(rep, "locks") + _advice)
            check("dh6c ...and a plugin-only set is advised exactly as before, "
                  "with no user-tooling clause invented",
                  "user tooling" not in M.abandoned_advice(["index"])
                  and "offer to take over" in M.abandoned_advice(["index"]))
            _base = "base-P1.P1.1.2026-11-13T09-00-00Z-0a1b2c3d"
            _mixed = M.abandoned_advice([_base, "index"])
            _base_part = _mixed.split("%s:" % (_base,))[-1].split("; index:")[0]
            check("dh6d an abandoned base-run claim is advised by what clears "
                  "it - the next base-run of that launch reclaims it, otherwise "
                  "it may be deleted - and is never promised to a mutating "
                  "/audit command, which takes no base-run claim over; THE "
                  "TWIN, a plugin lock beside it keeps its own advice: %r"
                  % (_mixed,),
                  _mixed.count(_base) == 1
                  and "next base-run" in _base_part
                  and "deleted" in _base_part
                  and "offer to take over" not in _base_part
                  and "index: a mutating /audit command" in _mixed)
            _lead = "it may be deleted once no base-run of it is live"
            _cond = "only if its launch is still the current one"
            check("dh6e ...and the advice LEADS with the deletion that is "
                  "always true once no base-run of it is live, and gives the "
                  "reclaim only on the condition that makes it true - a "
                  "replaced launch is never run again, so nothing reclaims "
                  "its claim: %r" % (_base_part,),
                  _base_part.strip().startswith(
                      "a background base launch's claim - " + _lead)
                  and _cond in _base_part
                  and _base_part.index(_lead) < _base_part.index(_cond)
                  < _base_part.index("reclaim"))
            shutil.rmtree(ldir, ignore_errors=True)

            # --------------------------------------- check_local_artifacts
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            check("dh7 a repo with none of the artifacts yet says exactly "
                  "that, naming each one so the reader knows what was looked "
                  "for: %r" % (_detail(rep, "hygiene"),),
                  _levels(rep, "hygiene") == ["OK"]
                  and "no local artifacts yet" in _detail(rep, "hygiene"))

            ledger = os.path.join(tmp, ".claude", "usage")
            os.makedirs(ledger)
            with open(os.path.join(ledger, "2026-01.jsonl"), "w",
                      encoding="utf-8") as fh:
                fh.write("{}\n")
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            check("dh8 an untracked-but-unignored local dir is a WARNING that "
                  "names it and says a hook run makes it self-ignore: %r"
                  % (_detail(rep, "hygiene"),),
                  _levels(rep, "hygiene") == ["WARNING"]
                  and "not ignored yet: ledger" in _detail(rep, "hygiene"))

            with open(os.path.join(ledger, ".gitignore"), "w",
                      encoding="utf-8") as fh:
                fh.write("*\n")
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            check("dh9 ...and once it self-ignores, the row flips to the ok line "
                  "NAMING the artifacts it saw. THE OTHER-DIRECTION CASE: it is "
                  "what fails if the unprotected warning becomes unconditional: "
                  "%r" % (_detail(rep, "hygiene"),),
                  _levels(rep, "hygiene") == ["OK"]
                  and "stay out of git (ledger)" in _detail(rep, "hygiene"))

            _harness.git(None, "-C", tmp, "add", "-f", ".claude/usage",
                         prefix=("git",))
            _harness.git(None, "-C", tmp, "-c", "commit.gpgsign=false",
                         "commit", "-q", "-m", "leak", prefix=("git",))
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            check("dh10 a ledger COMMITTED before the marker existed is what an "
                  "ignore cannot reach, so it is reported here - counted, and "
                  "with one example named: %r" % (_detail(rep, "hygiene"),),
                  _levels(rep, "hygiene") == ["WARNING"]
                  and "local file(s) tracked in git" in _detail(rep, "hygiene"))

            pidfile = os.path.join(tmp, ".claude", "audit-panel.json")
            with open(pidfile, "w", encoding="utf-8") as fh:
                json.dump({"port": 1, "token": "t"}, fh)
            _harness.git(None, "-C", tmp, "add", "-f",
                         ".claude/audit-panel.json", prefix=("git",))
            _harness.git(None, "-C", tmp, "-c", "commit.gpgsign=false",
                         "commit", "-q", "-m", "pid", prefix=("git",))
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            check("dh11 the panel pidfile gets its OWN row, because its repair "
                  "is different: it holds a LIVE session token, so the fix is "
                  "rm --cached AND a restart to rotate it: %r"
                  % (_detail(rep, "hygiene"),),
                  "audit-panel.json) is TRACKED" in _detail(rep, "hygiene")
                  and "session token" in _detail(rep, "hygiene"))
            others = [r for r in rep.rows if r["check"] == "hygiene"
                      and "local file(s) tracked" in r["detail"]]
            check("dh12 ...and it is NOT also counted in the other row. The two "
                  "are partitioned rather than overlapping, which a presence "
                  "assertion on either alone would not catch: %r"
                  % ([r["detail"] for r in others],),
                  len(others) == 1
                  and "audit-panel.json" not in others[0]["detail"])

            journal = os.path.join(tmp, "docs", "audit", "journal")
            os.makedirs(journal)
            with open(os.path.join(journal, "2026-01.a.jsonl"), "w",
                      encoding="utf-8") as fh:
                fh.write("{}\n")
            _harness.git(None, "-C", tmp, "add", "-A", prefix=("git",))
            _harness.git(None, "-C", tmp, "-c", "commit.gpgsign=false",
                         "commit", "-q", "-m", "j", prefix=("git",))
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            check("dh13 a TRACKED journal is never reported here. It is the "
                  "opposite kind of artifact and must stay in git - "
                  "`_doctor_trail` warns about the reverse - so its absence "
                  "from this list is a decision with a case on it: %r"
                  % (_detail(rep, "hygiene"),),
                  "journal" not in _detail(rep, "hygiene"))

            meta_led = {"meta": {"usage": {"ledgerDir": "custom/led"}}}
            os.makedirs(os.path.join(tmp, "custom", "led"))
            with open(os.path.join(tmp, "custom", "led", "x.jsonl"), "w",
                      encoding="utf-8") as fh:
                fh.write("{}\n")
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, meta_led, tmp)
            check("dh14 the ledger path comes from `meta.usage.ledgerDir` when "
                  "the manifest sets one, so a relocated ledger is still "
                  "checked rather than silently skipped: %r"
                  % (_detail(rep, "hygiene"),),
                  "not ignored yet" in _detail(rep, "hygiene")
                  and "ledger" in _detail(rep, "hygiene"))

            # ------------------------------ the panel's launch log -----------
            # It leaks the MACHINE where the pidfile leaks a CREDENTIAL: the
            # log is a dead launch's stderr, so what lands in it is a
            # traceback spelling absolute paths, and a home directory is a
            # person's name on most of them.
            logfile = os.path.join(tmp, ".claude", "audit-panel.log")
            with open(logfile, "w", encoding="utf-8") as fh:
                fh.write("Traceback (most recent call last):\n"
                         "  File \"/Users/somebody/proj/x.py\", line 1\n")
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            _log_rows = [r for r in rep.rows if r["check"] == "hygiene"
                         and "audit-panel.log" in r["detail"]]
            # THE SECOND DIRECTION, and it looks vacuous on purpose: it is the
            # only case that fails if the log's row becomes unconditional,
            # which a tracked-file assertion alone could never notice.
            check("dh15 a launch log sitting UNTRACKED draws no row of its "
                  "own, which is what fails if the new warning stops reading "
                  "git: %r" % ([r["detail"] for r in _log_rows],),
                  _log_rows == [])

            _harness.git(None, "-C", tmp, "add", "-f",
                         ".claude/audit-panel.log", prefix=("git",))
            _harness.git(None, "-C", tmp, "-c", "commit.gpgsign=false",
                         "commit", "-q", "-m", "log", prefix=("git",))
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            _log_rows = [r for r in rep.rows if r["check"] == "hygiene"
                         and "audit-panel.log" in r["detail"]]
            _pid_rows = [r for r in rep.rows if r["check"] == "hygiene"
                         and "audit-panel.json" in r["detail"]]
            check("dh16 ...and a TRACKED one gets a row of its own that names "
                  "what leaks - absolute machine paths, which is exactly what "
                  "the committed-PII backstop exists for. Counted, because "
                  "one row per panel file is the shape: %r"
                  % ([r["detail"] for r in _log_rows],),
                  len(_log_rows) == 1
                  and "audit-panel.log) is TRACKED" in _log_rows[0]["detail"]
                  and "absolute paths" in _log_rows[0]["detail"])
            check("dh17 ...carrying a DIFFERENT repair from the pidfile's, "
                  "because they are different acts: a leaked token is rotated "
                  "by a restart and a leaked traceback cannot be. Compared "
                  "against the pidfile's rather than merely non-empty, which "
                  "one shared sentence would pass: %r"
                  % ([r["fix"] for r in _log_rows + _pid_rows],),
                  len(_pid_rows) == 1 and len(_log_rows) == 1
                  and _log_rows[0]["fix"] != _pid_rows[0]["fix"]
                  and "rotate" in (_pid_rows[0]["fix"] or "")
                  and "rotate" not in (_log_rows[0]["fix"] or ""))
            _others = [r for r in rep.rows if r["check"] == "hygiene"
                       and "local file(s) tracked" in r["detail"]]
            # COUNTED AGAINST A SECOND, INDEPENDENT COUNT, not read off the
            # one example the row names: the example is whichever path sorts
            # first, so a panel file folded into this row leaves it unchanged
            # and only the number moves.
            _led = subprocess.run(["git", "-C", tmp, "ls-files", "--",
                                   ".claude/usage"],
                                  capture_output=True, text=True)
            _led_n = len([ln for ln in _led.stdout.splitlines() if ln.strip()])
            check("dh18 ...and neither panel file is ALSO counted in the "
                  "ledger/state/logs row, which counts %d here: the two are a "
                  "partition, and a presence assertion on either alone would "
                  "not catch a double count: %r"
                  % (_led_n, [r["detail"] for r in _others],),
                  _led_n > 0 and len(_others) == 1
                  and _others[0]["detail"].startswith("%d local file(s)"
                                                      % (_led_n,))
                  and "audit-panel" not in _others[0]["detail"])

            # ------------------------- the pidfile's temp sibling (a glob row)
            # A launch killed between writing the pidfile's temp sibling and
            # renaming it leaves `audit-panel.json.tmp-<hex>` behind with that
            # launch's token in it. Its row is a PATTERN, so the check has to
            # match it as one - git fed a glob, the basename fnmatched.
            stale = os.path.join(tmp, ".claude", "audit-panel.json.tmp-abc")
            with open(stale, "w", encoding="utf-8") as fh:
                json.dump({"url": "http://127.0.0.1:1/?t=dead"}, fh)
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            _tmp_rows = [r for r in rep.rows if r["check"] == "hygiene"
                         and "tmp-abc" in r["detail"]]
            # THE SECOND DIRECTION: what fails if the pattern row reports
            # whatever sits on disk instead of what git tracks.
            check("dh32 an UNTRACKED pidfile temp draws no row: %r"
                  % ([r["detail"] for r in _tmp_rows],), _tmp_rows == [])

            _harness.git(None, "-C", tmp, "add", "-f",
                         ".claude/audit-panel.json.tmp-abc", prefix=("git",))
            _harness.git(None, "-C", tmp, "-c", "commit.gpgsign=false",
                         "commit", "-q", "-m", "tmp", prefix=("git",))
            rep = base.Report()
            M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
            _tmp_rows = [r for r in rep.rows if r["check"] == "hygiene"
                         and "tmp-abc" in r["detail"]]
            _others = [r for r in rep.rows if r["check"] == "hygiene"
                       and "local file(s) tracked" in r["detail"]]
            check("dh33 a TRACKED pidfile temp is found through its glob row "
                  "and NAMED - one row, saying it is the pidfile's temp file "
                  "and carrying a repair: %r"
                  % ([(r["detail"], r["fix"]) for r in _tmp_rows],),
                  len(_tmp_rows) == 1
                  and ".claude/audit-panel.json.tmp-abc" in _tmp_rows[0]["detail"]
                  and "TRACKED" in _tmp_rows[0]["detail"]
                  and "temp" in _tmp_rows[0]["detail"]
                  and (_tmp_rows[0]["fix"] or "").startswith("git rm --cached"))
            check("dh33b ...and is not ALSO counted in the ledger/state/logs "
                  "row, which still counts the ledger alone: %r"
                  % ([r["detail"] for r in _others],),
                  len(_others) == 1
                  and _others[0]["detail"].startswith("%d local file(s)"
                                                      % (_led_n,))
                  and "audit-panel" not in _others[0]["detail"])
            _lit = [r for r in rep.rows if r["check"] == "hygiene"
                    and ("audit-panel.json) is TRACKED" in r["detail"]
                         or "audit-panel.log) is TRACKED" in r["detail"])]
            check("dh33c ...while the literal rows behave as before: the "
                  "pidfile and the log each still get exactly one row of their "
                  "own: %r" % ([r["detail"] for r in _lit],),
                  len(_lit) == 2)

        # Outside the git gate: this compares two tables and shells out to
        # nothing. The names live in TWO homes - here for the git check, and in
        # `panel-server.py` to write their ignore rules. That is a DECISION and
        # its argument is written out above `_PANEL_FILES` in
        # `_doctor_hygiene.py`; the failure text below carries the short form,
        # so whoever meets this red is told the merge was weighed rather than
        # left to rediscover the question.
        _ps = _loader.load_script("panel-server.py",
                                  modname="panel_server_hygiene")
        _mine = sorted(row[0] for row in M._PANEL_FILES)
        _theirs = sorted(row[0] for row in _ps._PANEL_PRIVATE_FILES)
        check("dh19 the panel files this check looks for are the same set "
              "panel-server writes ignore rules for - %r vs %r. Add the missing "
              "row rather than merging the tables: two homes is the recorded "
              "answer (argued above `_PANEL_FILES` in _doctor_hygiene.py), "
              "because the tables share only their keys and a shared key list "
              "would leave this very case standing. A file in one table and not "
              "the other either self-ignores and is never reported, or is "
              "reported and never ignored"
              % (_mine, _theirs),
              _mine and _mine == _theirs)
    finally:
        _harness.remove_tree(tmp)

    # --- check_worktrees: what was LEFT BEHIND --------------------------------
    # Driven through a REAL git repository, because the whole check is a question
    # put to git twice — `worktree list` and `merge-base --is-ancestor` — and a
    # stubbed answer would assert the stub.
    if shutil.which("git"):
        wt = _harness.fixture_root("dhwt")
        try:
            repo = os.path.join(wt, "repo")
            os.makedirs(repo)
            env = dict(os.environ, GIT_CONFIG_GLOBAL=os.path.join(wt, "gc"),
                       GIT_CONFIG_SYSTEM=os.devnull)

            def git(*args, **kw):
                cwd = kw.pop("cwd", repo)
                return subprocess.run(["git"] + list(args), cwd=cwd, env=env,
                                      stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE)

            git("init", "-q", "-b", "dev", ".")
            git("config", "user.email", "t@example.com")
            git("config", "user.name", "T T")
            with open(os.path.join(repo, "a.txt"), "w") as fh:
                fh.write("base\n")
            git("add", "-A")
            git("commit", "-qm", "base")

            plan = {"meta": {"developmentBranch": "dev"},
                    "phases": [{"id": "P2", "branch": "audit/p2"},
                               {"id": "P3", "branch": "audit/p3"}]}

            def own(name):
                """Mark a worktree as the plugin's, the way `add` does.

                Written into the worktree's OWN admin directory, which is where the
                product reads it from - a fixture that stubbed the read would be
                asserting the stub, and this check's whole job is to tell a worktree
                the plugin made from one it did not.
                """
                res = subprocess.run(["git", "rev-parse", "--git-dir"],
                                     cwd=os.path.join(wt, name), env=env,
                                     stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE)
                adm = res.stdout.decode().strip()
                with open(os.path.join(adm, "audit-worktree.json"), "w") as fh:
                    fh.write('{"createdBy": "audit"}')

            rep = base.Report()
            M.check_worktrees(rep, repo, plan)
            check("dh20 a repository with no linked worktree reports OK and says "
                  "there was nothing to have been left behind - NOT silence, and "
                  "not a warning about an empty set",
                  _levels(rep, "worktrees") == ["OK"]
                  and "nothing to have been left behind" in _detail(rep,
                                                                   "worktrees"),
                  _detail(rep, "worktrees")[:70])

            # A worktree whose branch has NOT landed: the check must leave it alone.
            git("worktree", "add", "-q", os.path.join(wt, "p3"), "-b",
                "audit/p3", "dev")
            own("p3")
            with open(os.path.join(wt, "p3", "b.txt"), "w") as fh:
                fh.write("work\n")
            git("add", "-A", cwd=os.path.join(wt, "p3"))
            git("commit", "-qm", "work", cwd=os.path.join(wt, "p3"))
            rep = base.Report()
            M.check_worktrees(rep, repo, plan)
            check("dh21 a worktree whose branch has NOT reached its parent is not "
                  "reported as residue - it is work in progress, and a diagnostic "
                  "that called it leftover would be telling the human to delete "
                  "the thing they are working on",
                  _levels(rep, "worktrees") == ["OK"],
                  "%r %s" % (_levels(rep, "worktrees"),
                             _detail(rep, "worktrees")[:50]))

            # ...and one whose branch HAS landed: the whole point of the check.
            git("worktree", "add", "-q", os.path.join(wt, "p2"), "-b",
                "audit/p2", "dev")
            own("p2")
            rep = base.Report()
            M.check_worktrees(rep, repo, plan)
            check("dh22 a worktree holding a branch that already reached its "
                  "parent IS reported, with the path, the branch and the parent - "
                  "this is the residue nothing in the plugin ever looked for, and "
                  "the reason a repository accumulates worktrees for ever",
                  "WARNING" in _levels(rep, "worktrees")
                  and "audit/p2" in _detail(rep, "worktrees")
                  and "dev" in _detail(rep, "worktrees"),
                  _detail(rep, "worktrees")[:90])
            _fix = " ".join(r["fix"] or "" for r in rep.rows
                            if r["check"] == "worktrees")
            check("dh23 ...and the remedy names the READ-ONLY command and says so "
                  "- the doctor reports and never reaps, so a remedy that handed "
                  "over `--apply` would be a diagnostic recommending an "
                  "irreversible act it had not measured",
                  "sweep" in _fix and "read-only" in _fix,
                  _fix[:90])

            # A phase whose declared parent does not exist in this clone. The
            # answer is UNKNOWN, and the whole point is that it is not silence and
            # not an accusation.
            ghost = {"meta": {"developmentBranch": "dev"},
                     "phases": [{"id": "P2", "branch": "audit/p2",
                                 "parentBranch": "no/such/branch"}]}
            rep = base.Report()
            M.check_worktrees(rep, repo, ghost)
            check("dh24 a parent branch this clone does not have is reported as "
                  "COULD-NOT-COMPARE, not as 'already landed' and not as silence "
                  "- `git merge-base --is-ancestor` exits 128 there, and the "
                  "boolean that read it as 'not contained' is the bug this check "
                  "was written beside",
                  "WARNING" in _levels(rep, "worktrees")
                  and "could not be compared" in _detail(rep, "worktrees"),
                  _detail(rep, "worktrees")[:90])
            check("dh25 ...and it is NOT reported as residue on that path: a "
                  "question git refused is never an answer that something may be "
                  "deleted",
                  "already reached its parent" not in _detail(rep, "worktrees"),
                  _detail(rep, "worktrees")[:60])

            # A worktree the plugin did not create, alongside two that it did.
            git("worktree", "add", "-q", os.path.join(wt, "byhand"), "-b",
                "mine/own", "dev")
            rep = base.Report()
            M.check_worktrees(rep, repo, plan)
            _fixfor = " ".join(r["fix"] or "" for r in rep.rows
                               if r["check"] == "worktrees")
            check("dh26 a worktree the plugin did NOT create is reported "
                  "separately and its remedy is a HAND command - `sweep` will "
                  "decline to touch it, and a diagnostic that pointed there would "
                  "send the reader to a command that does nothing, which teaches "
                  "them the tool is broken",
                  "did not create" in _detail(rep, "worktrees")
                  and "remove --path" in _fixfor,
                  _detail(rep, "worktrees")[:80])
            check("dh27 ...and it is NOT counted among the ones that may be swept: "
                  "the residue row is about worktrees this plugin owns, and mixing "
                  "the two would put a number in front of a remedy that cannot "
                  "reach all of them",
                  "mine/own" not in _detail(rep, "worktrees").split(
                      "did not create")[-1].split("reached its parent")[-1],
                  "foreign is not in the landed row")
        finally:
            _harness.remove_tree(wt)
    else:
        _harness.skip(check, "dh20 check_worktrees against a real repository",
                      "git", "git is not on PATH")

    # ------------------------------------------------- check_gate_feed
    # An empty record is good news or it is no record at all, and nothing about
    # the file separates the two. Measured in the field: both files stayed empty
    # for a whole program and that was read as a clean run. Every case below is a
    # PAIR against the same file contents, differing only in whether a hook has
    # ever written state here - which is the basis, and the only thing that moves.
    feed_tmp = _harness.fixture_root("doctor-feed-")
    try:
        gcfg = cfgmod._deep_merge(cfgmod.DEFAULTS, {})
        logs = os.path.join(feed_tmp, ".claude", "logs")
        state = os.path.join(feed_tmp, ".claude", "state")
        os.makedirs(logs)

        def _feed_rep():
            rep = base.Report()
            M.check_gate_feed(rep, feed_tmp, gcfg, cfgmod)
            return rep

        rep = _feed_rep()
        check("dh28 an empty record with NO hook evidence is not established - "
              "and it says so in this product's own word rather than reading as "
              "a clean run",
              _levels(rep, "gate events") == ["WARNING"]
              and "NOT ESTABLISHED" in _detail(rep, "gate events")
              and _levels(rep, "bypass log") == ["WARNING"],
              _detail(rep, "gate events")[:100])
        os.makedirs(state)
        with open(os.path.join(state, "bash-writes-s.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{}")
        rep = _feed_rep()
        check("dh29 ...and the IDENTICAL empty record with hook state beside it "
              "is good news, which is the whole distinction: one file, two "
              "facts, told apart by evidence outside it",
              _levels(rep, "gate events") == ["OK"]
              and _levels(rep, "bypass log") == ["OK"]
              and "NOT ESTABLISHED" not in _detail(rep, "gate events"),
              _detail(rep, "gate events")[:100])
        with open(os.path.join(logs, cfgmod.GATE_EVENTS_FILE), "w",
                  encoding="utf-8") as fh:
            fh.write('{"event":"deny"}\n\n{"event":"warn"}\n')
        rep = _feed_rep()
        check("dh30 a record with rows counts them and never asks the question - "
              "blank lines are not rows, so a file of newlines is still empty",
              _levels(rep, "gate events") == ["OK"]
              and "2 row(s)" in _detail(rep, "gate events"),
              _detail(rep, "gate events")[:100])
        # UNAVAILABLE IS THE THIRD ANSWER. A directory where the file should be
        # cannot be read and cannot be counted, and calling that empty would be
        # the same defect one layer down.
        os.remove(os.path.join(logs, cfgmod.GATE_EVENTS_FILE))
        os.makedirs(os.path.join(logs, cfgmod.GATE_EVENTS_FILE))
        rep = _feed_rep()
        check("dh31 ...while a record that cannot be READ is unavailable rather "
              "than empty, and neither answer above is given for it",
              _levels(rep, "gate events") == ["WARNING"]
              and "unavailable rather than empty" in _detail(rep, "gate events"),
              _detail(rep, "gate events")[:100])
    finally:
        _harness.remove_tree(feed_tmp)


def _stray_cases(check):
    """The record directory a gate took for the project, named by the doctor."""
    cfgmod = _loader.load_hooks_config()
    tmp = _harness.fixture_root("doctor-stray-")
    try:
        audit = os.path.join(tmp, "docs", "audit")
        os.makedirs(audit)
        rep = base.Report()
        M.check_local_artifacts(rep, tmp, {}, cfgmod, None, None)
        check("sr1 ALLOW: a plan with nothing beside it says so, and names the "
              "plan it looked beside: %r" % (_detail(rep, "record dirs"),),
              _levels(rep, "record dirs") == ["OK"]
              and "docs/audit/audit-plan.json" in _detail(rep, "record dirs"))
        os.makedirs(os.path.join(audit, ".claude", "logs"))
        os.makedirs(os.path.join(audit, "docs", "audit", "evidence"))
        rep = base.Report()
        M.check_local_artifacts(rep, tmp, {}, cfgmod, None, None)
        said = _detail(rep, "record dirs")
        check("sr2 RED-FIRST: a .claude/ in docs/audit and a docs/audit/docs "
              "are each a WARNING naming the path - and asked even with no git "
              "root, where the rest of the hygiene row answers nothing: %r"
              % (said,),
              _levels(rep, "record dirs") == ["WARNING", "WARNING"]
              and "docs/audit/.claude" in said and "docs/audit/docs" in said)
        flat = _harness.fixture_root("doctor-stray-flat-")
        try:
            os.makedirs(os.path.join(flat, ".claude"))
            rep = base.Report()
            M.check_local_artifacts(rep, flat, {"manifestPath": "plan.json"},
                                    cfgmod, None, None)
            check("sr3 ALLOW: a plan kept at the project root shares the "
                  "project's own .claude/, and that is not a stray: %r"
                  % (_detail(rep, "record dirs"),),
                  _levels(rep, "record dirs") == ["OK"])
        finally:
            _harness.remove_tree(flat)
    finally:
        _harness.remove_tree(tmp)


# --- the README's team route, as the doctor sees it ------------------------------
_TRACKING_COMMAND = re.compile(r"git\s+(?:add|update-index)\b|merge=union")


def _team_paragraph(readme):
    """The README's Privacy paragraph - the one that tells a team how to share
    per-person usage - whitespace-collapsed so a command wrapped across two
    lines reads as one. Empty when either end is missing, so a renamed heading
    is a red case and not an empty paragraph that names no command."""
    head, tail = "**Privacy.**", "**Who spent it"
    if head not in readme or tail not in readme.split(head, 1)[1]:
        return ""
    return " ".join(readme.split(head, 1)[1].split(tail, 1)[0].split())


def _tracking_commands(paragraph):
    """Every command in `paragraph` that puts a file under version control or
    makes a tracked one merge as appended rows."""
    return _TRACKING_COMMAND.findall(paragraph)


def _team_route_cases(check):
    """A repo that follows the README's team route - journal tracked, ledger
    local - is what the doctor calls clean, and the README names no command
    that leaves it any other way."""
    import _output
    cfgmod = _loader.load_hooks_config()
    tmp = _harness.fixture_root("doctor-team-route-")
    try:
        _harness.git(None, "init", "-q", tmp, prefix=("git",))
        for k, v in (("user.email", "p@example.com"), ("user.name", "P")):
            _harness.git(None, "-C", tmp, "config", k, v, prefix=("git",))
        journal = os.path.join(tmp, "docs", "audit", "journal")
        ledger = os.path.join(tmp, ".claude", "usage")
        for d, name in ((journal, "2026-01.a.jsonl"), (ledger, "2026-01.jsonl")):
            os.makedirs(d)
            with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
                fh.write("{}\n")
        with open(os.path.join(ledger, ".gitignore"), "w", encoding="utf-8") as fh:
            fh.write("*\n")                  # what every ledger writer drops
        _harness.git(None, "-C", tmp, "add", "-A", prefix=("git",))
        _harness.git(None, "-C", tmp, "-c", "commit.gpgsign=false",
                     "commit", "-q", "-m", "team route", prefix=("git",))
        tracked = _harness.git(None, "-C", tmp, "ls-files", prefix=("git",))
        rep = base.Report()
        M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
        check("tr1 a repo whose journal is tracked and whose ledger is not - "
              "the state the README's team route leaves - draws no hygiene "
              "warning, and says the ledger stays out of git. The fixture is "
              "proven to hold that state first, since a fixture that tracked "
              "nothing would be quiet for the wrong reason: %r %r"
              % (tracked, _detail(rep, "hygiene")),
              "docs/audit/journal/2026-01.a.jsonl" in tracked.split()
              and ".claude/usage/2026-01.jsonl" not in tracked.split()
              and _levels(rep, "hygiene") == ["OK"]
              and "stay out of git (ledger)" in _detail(rep, "hygiene"))

        # THE OTHER DIRECTION: the state the old route produced is the one the
        # doctor warns about, so tr1's silence is read off git and not
        # unconditional.
        _harness.git(None, "-C", tmp, "add", "-f", ".claude/usage/2026-01.jsonl",
                     prefix=("git",))
        _harness.git(None, "-C", tmp, "-c", "commit.gpgsign=false",
                     "commit", "-q", "-m", "old route", prefix=("git",))
        rep = base.Report()
        M.check_local_artifacts(rep, tmp, {}, cfgmod, None, tmp)
        check("tr2 ...and the same repo with one monthly ledger file forced in "
              "- what `git add -f` leaves - is the WARNING, which is what "
              "keeps tr1 from passing on a doctor that never looks: %r"
              % (_detail(rep, "hygiene"),),
              _levels(rep, "hygiene") == ["WARNING"]
              and "2026-01.jsonl" in _detail(rep, "hygiene"))
    finally:
        _harness.remove_tree(tmp)

    with open(os.path.join(_output.PLUGIN_ROOT, "README.md"),
              encoding="utf-8") as fh:
        readme = fh.read()
    paragraph = _team_paragraph(readme)
    check("tr3 the README's team paragraph is found, and names no command that "
          "tracks a ledger file or merges one: %r"
          % (_tracking_commands(paragraph),),
          "journal" in paragraph and not _tracking_commands(paragraph))
    old = ("**Privacy.** To share it across a team, `git add -f` the\n"
           "monthly `*.jsonl` files once and add\n"
           "`*.jsonl merge=union` to `.gitattributes`.\n\n**Who spent it")
    check("tr4 ...and the reader is not blind: the old route's wording yields "
          "both commands, counted rather than found, and a missing heading is "
          "the empty paragraph: %r"
          % (_tracking_commands(_team_paragraph(old)),),
          len(_tracking_commands(_team_paragraph(old))) == 2
          and _team_paragraph("no headings here") == "")


# --- the lint a docstring names -----------------------------------------------
# A shipped module's prose that names a lint as a call on `_output` sends its
# reader to a function the anchor module does not hold once that lint moved to
# the source repository's tools/lints/. These are the shipped modules whose
# prose names the number lint; each must name it on the module that holds it, and
# name no `_output` function the anchor lacks. The pinned path preamble is taken
# out first: its sentence is a byte-for-byte contract the preamble lint reads, not
# this module's prose.
_NUMBER_LINT_NAMERS = (
    os.path.join("status", "_doctor_hygiene.py"),
    os.path.join("status", "audit-status.py"),
    os.path.join("governance", "propose-gates.py"),
)
_CALLED_ON = r"(?<![A-Za-z0-9_])%s\.([A-Za-z_][A-Za-z0-9_]*)\("


def _named_on(module_name, text):
    """Every name `text` writes as a call on `module_name`, in order, the module
    name read as a whole word."""
    return re.findall(_CALLED_ON % re.escape(module_name), text)


def _lint_home_cases(check):
    """Each shipped module whose prose names the number lint names it where it
    lives."""
    import _output
    import _output_lints
    rows = []
    for rel in _NUMBER_LINT_NAMERS:
        with open(os.path.join(_harness.SCRIPTS_DIR, rel), encoding="utf-8") as fh:
            prose = fh.read().replace(_output_lints.PATH_PREAMBLE, "", 1)
        lints = _named_on("_output_lints", prose)
        rows.append({
            "file": rel,
            "notInOutput": sorted(set(n for n in _named_on("_output", prose)
                                      if not hasattr(_output, n))),
            "notInLints": sorted(set(n for n in lints
                                     if not hasattr(_output_lints, n))),
            "namesTheLint": "prose_number_claims" in lints,
        })
    bad = [r for r in rows if r["notInOutput"] or r["notInLints"]
           or not r["namesTheLint"]]
    check("lh1 each shipped module whose prose names the number lint names it "
          "on _output_lints, the module that holds it, and names no _output "
          "function the anchor lacks: %r" % (bad,),
          len(rows) == len(_NUMBER_LINT_NAMERS) and not bad)

    # The reader must take the module name as a whole word: a grep for the bare
    # shape reads a call on a module whose name ENDS in it as one of its own.
    trap = "%s.plain_text(x) and %s.posix_rel(y)" % ("_runner" + "_output",
                                                     "_output")
    check("lh2 ...and the reader takes a call on _output only where _output is "
          "the whole module name, so a module whose name ends in it is not "
          "read as the anchor: %r" % (_named_on("_output", trap),),
          _named_on("_output", trap) == ["posix_rel"])


def _selftest():
    def body(check):
        _cases(check)
        _stray_cases(check)
        _team_route_cases(check)
        _lint_home_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__doctor_hygiene.py --selftest\n")
    raise SystemExit(2)
