#!/usr/bin/env python3
"""
The cases for `_doctor_setup.py` — the six checks everything else stands on.

`check_interpreter` is driven through a `shutil.which` seam rather than the
machine's real PATH, and that is not tidiness: the launcher tries three names
in ORDER, this machine carries one of them, and a suite that asked the real
PATH could not tell `found[0]` from `found[-1]` at all. The same reasoning runs
through the rest — every case here picks fixture values the two implementations
would disagree about.

The `git`-dependent cases are SKIPPED rather than failed when git is not on
PATH, the same rule `test_audit_doctor.py` follows: "git root resolves" going
red because git is not installed reports the wrong defect.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import json
import os
import shutil
import subprocess
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio, REPO_ROOT          # noqa: E402
import _doctor_setup as M                          # noqa: E402
import _doctor_report as base                      # noqa: E402  (the collector)


def _levels(rep, name):
    return [r["level"] for r in rep.rows if r["check"] == name]


def _detail(rep, name):
    return " ".join(r["detail"] for r in rep.rows if r["check"] == name)


def _manifest(**over):
    doc = {
        "meta": {"version": 2, "title": "t"},
        "phases": [{"id": "P1", "title": "one", "status": "done",
                    "tasks": [{"id": "P1.1", "title": "t", "status": "done",
                               "files": ["a.py"], "tests": {"mode": "regression"},
                               "risk": "low"}]}],
        "bugs": [], "fileIndex": {"a.py": ["P1.1"]},
    }
    doc.update(over)
    return doc


# --- cases --------------------------------------------------------------------
def _cases(check):
    import tempfile

    # ------------------------------------------------------- check_interpreter
    def interp_rep(present):
        rep = base.Report()
        saved = shutil.which

        def fake(name, *a, **k):
            return ("/usr/bin/" + name) if name in present else None
        shutil.which = fake
        try:
            M.check_interpreter(rep)
        finally:
            shutil.which = saved
        return rep

    rep = interp_rep(())
    check("ds1 no interpreter on PATH is a FINDING, because every guard hook "
          "then falls back to a manual-approval prompt and enforces nothing: %r"
          % (_detail(rep, "interpreter"),),
          _levels(rep, "interpreter") == ["FINDING"]
          and "enforces nothing" in _detail(rep, "interpreter"))
    check("ds1b ...and it lists the three names it LOOKED FOR, not the empty "
          "list of what it found. Every claim carries its basis, and 'none of "
          "  is on PATH' is a sentence with the basis deleted: %r"
          % (_detail(rep, "interpreter"),),
          "none of python3, python, py is on PATH"
          in _detail(rep, "interpreter"))

    rep = interp_rep(("python", "py"))
    check("ds2 the FIRST name that resolves is the one reported, not the last. "
          "The fixture deliberately omits python3, so `found[0]` and `found[-1]` "
          "give different answers - with all three present they would not: %r"
          % (_detail(rep, "interpreter"),),
          "will use python " in _detail(rep, "interpreter"))
    check("ds3 ...and the row still lists every candidate it saw, so the line "
          "carries the basis and not only the verdict: %r"
          % (_detail(rep, "interpreter"),),
          "python, py" in _detail(rep, "interpreter"))

    rep = interp_rep(("python3", "python", "py"))
    check("ds4 with all three present the answer is python3 - the launcher's own "
          "order, not PATH order", "will use python3 " in _detail(rep, "interpreter"))

    # ---------------------------------------------------------- check_sandbox
    # P0-S. The plugin's secret guards match the TEXT of a tool call and never
    # observe I/O; what actually contains a read is the harness sandbox plus the
    # permission deny rules. Neither is this plugin's, and until now neither was
    # checked - so a repo could run with both off, every guard green, and nothing
    # saying so. A live session did exactly that.
    #
    # THE FIXTURES PIN A THREE-VALUED ANSWER, which is the whole point: "declared
    # false", "declared true" and "nobody declared it" are three different facts,
    # and collapsing the third into the first would make this check assert
    # something it cannot observe. Managed policy and a `--settings` flag outrank
    # every file read here.
    def sandbox_rep(local=None, proj=None, user=None):
        box = tempfile.mkdtemp(prefix="doctor-sandbox-")
        home = os.path.join(box, "home")
        proj_dir = os.path.join(box, "proj")
        for base_dir, obj, name in (
                (proj_dir, local, "settings.local.json"),
                (proj_dir, proj, "settings.json"),
                (home, user, "settings.json")):
            if obj is None:
                continue
            os.makedirs(os.path.join(base_dir, ".claude"), exist_ok=True)
            with open(os.path.join(base_dir, ".claude", name), "w",
                      encoding="utf-8") as fh:
                fh.write(obj if isinstance(obj, str) else json.dumps(obj))
        rep = base.Report()
        M.check_sandbox(rep, proj_dir, home=home)
        _harness.remove_tree(box)
        return rep

    unattested = sandbox_rep()
    check("ds0a NO settings file at all: the sandbox is NOT ESTABLISHED, which "
          "is a warning and not a claim that it is off - no env var carries the "
          "state and a read-only doctor may not probe by writing: %r"
          % (_detail(unattested, "sandbox"),),
          _levels(unattested, "sandbox") == ["WARNING"]
          and "cannot be attested" in _detail(unattested, "sandbox"))
    check("ds0b ...and with NEITHER layer established the missing deny rule is a "
          "WARNING too, never a finding. A finding would assert the sandbox is "
          "ABSENT, and absence is the one thing this check cannot establish - "
          "managed policy and a --settings flag outrank every file it reads: %r"
          % (_detail(unattested, "secret rules"),),
          _levels(unattested, "secret rules") == ["WARNING"]
          and "could not be established" in _detail(unattested, "secret rules"))
    check("ds0b2 ...and the two warnings are not one generic line printed twice: "
          "each names ITS OWN layer, and they carry different bases - the "
          "deny-rule row says what it looked for and did not find, the sandbox "
          "row says it could not look at all: %r / %r"
          % (_detail(unattested, "sandbox"), _detail(unattested, "secret rules")),
          _detail(unattested, "sandbox") != _detail(unattested, "secret rules")
          and "no permission deny rule" in _detail(unattested, "secret rules")
          and "no permission deny rule" not in _detail(unattested, "sandbox")
          and "declares `sandbox`" in _detail(unattested, "sandbox"))

    # ds0c/ds0c2/ds0c3 ARE THE SECOND-DIRECTION CASES for ds0b, and they are the
    # reason ds0b could be softened at all: collapse the graded branch into one
    # unconditional warning and ds0b stays green forever while these go red. An
    # explicitly disabled sandbox IS established - by the file that says so - so
    # it keeps the finding and keeps failing the doctor.
    off = sandbox_rep(proj={"sandbox": {"enabled": False}})
    check("ds0c sandbox.enabled FALSE is a FINDING - broken now, not later, and "
          "read from a file rather than inferred from silence: %r"
          % (_detail(off, "sandbox"),),
          _levels(off, "sandbox") == ["FINDING"]
          and "project settings" in _detail(off, "sandbox"))
    check("ds0c2 ...and the missing deny rule BESIDE a disabled sandbox is a "
          "FINDING as well, naming the file that establishes it: both halves "
          "are observed, so neither is a claim without a basis: %r"
          % (_detail(off, "secret rules"),),
          _levels(off, "secret rules") == ["FINDING"]
          and "is false in project settings" in _detail(off, "secret rules"))
    check("ds0c3 ...so the two states diverge at the EXIT CODE, which is the "
          "user-visible half: a setup that cannot be attested does not fail the "
          "doctor, an explicitly disabled sandbox does. Asserted as one pair, "
          "because either half alone is green on a wrong implementation: %r vs %r"
          % (unattested.exit_code(), off.exit_code()),
          unattested.exit_code() == 0 and off.exit_code() == 1)

    # ds0d IS THE SECOND-DIRECTION MUTATION for ds0a/ds0c and it looks vacuous:
    # a check that reported "no sandbox" unconditionally passes ds0a and ds0c
    # forever and fails only here. It is also the case that fails if the
    # three-valued read is collapsed to a truthiness test, since `enabled: true`
    # and "no sandbox key" are both non-False.
    rep = sandbox_rep(proj={"sandbox": {"enabled": True},
                            "permissions": {"deny": ["Read(.env*)"]}})
    check("ds0d a declared, enabled sandbox with a deny rule is two OK rows and "
          "no warning anywhere - the guard must be able to say 'this is fine'",
          _levels(rep, "sandbox") == ["OK"]
          and _levels(rep, "secret rules") == ["OK"]
          and "Read(.env*)" in _detail(rep, "secret rules"))

    rep = sandbox_rep(proj={"sandbox": {"enabled": True}})
    check("ds0e a working sandbox DOWNGRADES the missing rule to a warning - one "
          "layer is established, so this will bite later rather than now: %r"
          % (_detail(rep, "secret rules"),),
          _levels(rep, "secret rules") == ["WARNING"])

    # PRECEDENCE, and it is picked so the two implementations disagree: a scalar
    # does not merge, so the LOCAL file must win over the project one. Reading
    # the lowest-precedence file (or the first found in path order) reports the
    # opposite verdict here.
    rep = sandbox_rep(local={"sandbox": {"enabled": False}},
                      proj={"sandbox": {"enabled": True}})
    check("ds0f settings.local.json outranks settings.json for a scalar - the "
          "highest-precedence file that DEFINES the key decides: %r"
          % (_detail(rep, "sandbox"),),
          _levels(rep, "sandbox") == ["FINDING"]
          and "project local settings" in _detail(rep, "sandbox"))

    # ...and rule LISTS merge instead of overriding, so a rule in the user scope
    # counts even when a project file also defines `permissions`. The fixture
    # gives the project file a deny list that does NOT cover .env, so an
    # implementation that stopped at the first `permissions` block reports a
    # FINDING here.
    rep = sandbox_rep(proj={"permissions": {"deny": ["Bash(rm:*)"]}},
                      user={"permissions": {"deny": ["Read(.env*)"]}})
    check("ds0g deny LISTS merge across scopes - a user-scope rule still counts "
          "when a project file defines its own: %r"
          % (_detail(rep, "secret rules"),),
          _levels(rep, "secret rules") == ["OK"]
          and "Read(.env*)" in _detail(rep, "secret rules"))

    check("ds0h `Edit(.env*)` alone does NOT count - it refuses a write, and "
          "the leak this is about is a read",
          M.env_deny_rules([("project", {"permissions": {
              "deny": ["Edit(.env*)"]}})]) == []
          and M.env_deny_rules([("project", {"permissions": {
              "deny": ["Read(./.env)"]}})]) == ["Read(./.env)"])

    # A `!` argument is a carve-out: it EXEMPTS a path from an earlier deny in the
    # same list and refuses nothing by itself. The fixture is the shipped
    # fragment's own carve-outs with the rule they carve from left out, so an
    # implementation that only asks "does the argument mention .env" counts
    # every one of them and grades a list that refuses nothing as OK. The
    # sandbox is declared on so that the two answers are OK and WARNING rather
    # than two warnings worded alike.
    carve_only = ["Read(!.env.example)", "Read(!.env.sample)",
                  "Read(!.env.template)"]
    check("ds0h2 a deny list holding ONLY `Read(!...)` carve-outs refuses no "
          "dotenv read, so none of them is counted: %r"
          % (M.env_deny_rules([("project", {"permissions": {
              "deny": carve_only}})]),),
          M.env_deny_rules([("project", {"permissions": {
              "deny": carve_only}})]) == [])
    rep = sandbox_rep(proj={"sandbox": {"enabled": True},
                            "permissions": {"deny": carve_only}})
    check("ds0h3 ...and the `secret rules` row does not pass on them - it is the "
          "same WARNING an empty list gets: %r" % (_detail(rep, "secret rules"),),
          _levels(rep, "secret rules") == ["WARNING"]
          and "no permission deny rule" in _detail(rep, "secret rules"))
    # ALLOW TWIN for ds0h2/ds0h3: the mutation it is here for is a fix that
    # rejects every argument mentioning `!` anywhere, or every rule once a
    # carve-out is present. The refusing rule beside the carve-outs must still
    # pass the row, and must be the ONLY rule named - counted, not found.
    rep = sandbox_rep(proj={"sandbox": {"enabled": True},
                            "permissions": {"deny": ["Read(.env.*)"]
                                            + carve_only}})
    check("ds0h4 ALLOW TWIN: the refusing rule beside those carve-outs passes "
          "the row, and is the one rule it names: %r"
          % (_detail(rep, "secret rules"),),
          _levels(rep, "secret rules") == ["OK"]
          and _detail(rep, "secret rules").count("Read(") == 1
          and "Read(.env.*)" in _detail(rep, "secret rules"))

    # The fix text is a recommendation, and the plugin ships exactly one: the
    # fragment file. A fix naming a single hand-written rule recommends a
    # second, smaller set that disagrees with it.
    template_rel = "plugins/audit/templates/permissions-deny.example.json"
    fixes = [r["fix"] or "" for r in sandbox_rep(
        proj={"sandbox": {"enabled": True}}).rows
        if r["check"] == "secret rules"]
    check("ds0h5 the `secret rules` row's fix names the shipped fragment file, "
          "and no single rule of its own: %r" % (fixes,),
          len(fixes) == 1 and template_rel in fixes[0]
          and "Read(.env" not in fixes[0])
    shipped = os.path.join(REPO_ROOT, *template_rel.split("/"))
    check("ds0h6 ...and that path is a file this checkout ships, so the fix "
          "does not point at nothing: %s" % (shipped,),
          os.path.isfile(shipped))

    rep = sandbox_rep(proj="{not json")
    check("ds0i an UNPARSEABLE settings file is reported as unreadable, not "
          "silently skipped - the harness is not applying its rules either, and "
          "'no rule found' would name the wrong cause: %r"
          % (_detail(rep, "settings"),),
          _levels(rep, "settings") == ["WARNING"]
          and "not applying" in _detail(rep, "settings"))

    # -------------------------------------------------- check_git_instructions
    # N4. A plugin cannot set includeGitInstructions or
    # CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS for its users (plugin.json carries
    # only `agent` and `subagentStatusLine`), so this is read-only: it reads
    # the effective value the same way `check_sandbox` already reads a scalar
    # - env var, then project local, then project, then user settings - and
    # names which one decided.
    def gitinst_rep(env=None, local=None, proj=None, user=None):
        box = tempfile.mkdtemp(prefix="doctor-gitinst-")
        home = os.path.join(box, "home")
        proj_dir = os.path.join(box, "proj")
        for base_dir, obj, name in (
                (proj_dir, local, "settings.local.json"),
                (proj_dir, proj, "settings.json"),
                (home, user, "settings.json")):
            if obj is None:
                continue
            os.makedirs(os.path.join(base_dir, ".claude"), exist_ok=True)
            with open(os.path.join(base_dir, ".claude", name), "w",
                      encoding="utf-8") as fh:
                fh.write(json.dumps(obj))
        rep = base.Report()
        saved = os.environ.get("CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS")
        if env is None:
            os.environ.pop("CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS", None)
        else:
            os.environ["CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS"] = env
        try:
            M.check_git_instructions(rep, proj_dir, home=home)
        finally:
            if saved is None:
                os.environ.pop("CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS", None)
            else:
                os.environ["CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS"] = saved
        _harness.remove_tree(box)
        return rep

    rep = gitinst_rep(env="1")
    check("dgi1 the env var set reports 'off (env)', outranking any settings "
          "file: %r" % (_detail(rep, "git instructions"),),
          "off (env)" in _detail(rep, "git instructions"))

    rep = gitinst_rep(proj={"includeGitInstructions": False})
    check("dgi2 a project settings.json includeGitInstructions false reports "
          "'off (project settings)': %r" % (_detail(rep, "git instructions"),),
          "off (project settings)" in _detail(rep, "git instructions"))

    rep = gitinst_rep()
    check("dgi3 neither the env var nor any settings file declares it, so it "
          "reports 'on (default)': %r" % (_detail(rep, "git instructions"),),
          "on (default)" in _detail(rep, "git instructions"))

    # -------------------------------------------------------------- check_git
    have_git = bool(shutil.which("git"))
    if not have_git:
        print("SKIP git-dependent cases (git is not on PATH)")
    tmp = tempfile.mkdtemp(prefix="doctor-setup-")
    try:
        if have_git:
            rep = base.Report()
            got = M.check_git(rep, tmp, {})
            check("ds5 a directory that is not a repository is a FINDING and the "
                  "fix names meta.gitRoot - every mutating /audit command stops "
                  "there: %r" % (_detail(rep, "git"),),
                  _levels(rep, "git") == ["FINDING"] and got is None)

            _harness.git(None, "init", "-q", tmp, prefix=("git",))
            rep = base.Report()
            got = M.check_git(rep, tmp, {})
            check("ds6 ...and a real repository resolves, RETURNING the toplevel "
                  "so the four checks that need a git root take it as an "
                  "argument rather than re-deriving it: %r" % (got,),
                  _levels(rep, "git") == ["OK"] and got
                  and os.path.realpath(got) == os.path.realpath(tmp))

            rep = base.Report()
            got = M.check_git(rep, tmp, {"gitRoot": "nowhere"})
            check("ds7 `gitRoot` is honoured and judged: a config pointing at a "
                  "subdirectory that is not a repo is the finding, not the "
                  "project directory that IS one: %r" % (_detail(rep, "git"),),
                  _levels(rep, "git") == ["FINDING"] and got is None)

        # ----------------------------------------------------- check_config
        cfg_path = os.path.join(tmp, ".claude", "audit.config.json")
        os.makedirs(os.path.dirname(cfg_path))

        rep = base.Report()
        cfg, cfg_mod = M.check_config(rep, tmp)
        check("ds8 an ABSENT config is OK, never a warning: safe defaults are "
              "the normal case and a doctor that nagged every default setup is "
              "a doctor people stop running: %r" % (_detail(rep, "config"),),
              _levels(rep, "config") == ["OK"]
              and "safe defaults" in _detail(rep, "config"))
        check("ds9 ...and it still returns the (cfg, cfg_mod) pair the rest of "
              "the doctor is called with", isinstance(cfg, dict)
              and hasattr(cfg_mod, "DEFAULTS"))

        with open(cfg_path, "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        rep = base.Report()
        cfg, cfg_mod = M.check_config(rep, tmp)
        check("ds10 a PRESENT but unreadable config is a FINDING, and the detail "
              "says the project's own patterns are NOT applied - the failure "
              "mode is silent otherwise: %r" % (_detail(rep, "config"),),
              _levels(rep, "config") == ["FINDING"]
              and "NOT applied" in _detail(rep, "config"))

        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"stateDir": ".claude/state"}, fh)
        rep = base.Report()
        cfg, cfg_mod = M.check_config(rep, tmp)
        check("ds11 a valid config is one OK row and nothing else. THE "
              "OTHER-DIRECTION CASE: it goes red if the warning arm ever becomes "
              "unconditional: %r" % (_levels(rep, "config"),),
              _levels(rep, "config") == ["OK"])

        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"wibble": 1, "wobble": 2}, fh)
        rep = base.Report()
        cfg, cfg_mod = M.check_config(rep, tmp)
        check("ds12 ...while unknown keys are WARNINGS beside the OK, one row "
              "each: they are ignored by the orchestrator, not fatal to it: %r"
              % (_levels(rep, "config"),),
              _levels(rep, "config").count("WARNING") == 2
              and "OK" in _levels(rep, "config"))

        # -------------------------------------------------- check_plan_gate
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({}, fh)
        cfg, cfg_mod = M.check_config(base.Report(), tmp)
        mrel = "docs/audit/audit-plan.json"
        mpath = os.path.join(tmp, mrel)
        os.makedirs(os.path.dirname(mpath))

        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        check("ds13 no manifest means the OBSERVE tier, and the row says how to "
              "get enforcement - the tier is the question people actually ask: "
              "%r" % (_detail(rep, "plan gate"),),
              _levels(rep, "plan gate") == ["OK"]
              and _detail(rep, "plan gate").startswith("observe"))

        empty = _manifest()
        empty["phases"] = []
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(empty, fh)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        check("ds14n a manifest holding NO phase is WARN, and the row says the "
              "plan holds none yet rather than that one is idle: %r"
              % (_detail(rep, "plan gate"),),
              _detail(rep, "plan gate").startswith("warn")
              and "holds no phase" in _detail(rep, "plan gate"))

        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(_manifest(), fh)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        _ds14_detail = _detail(rep, "plan gate")
        check("ds14 a plan holding phases with none in_progress is the deny step "
              "PAST THE FREE FILE, naming that step and the command that adds a "
              "phase - never the full deny of a phase holding work: %r"
              % (_ds14_detail,),
              _ds14_detail.startswith("deny past the free file")
              and "/audit:phase add" in _ds14_detail
              and "has work in progress" not in _ds14_detail)

        # A phase that merged but whose `status` never caught up to `done`
        # resolves to WARN (the fix), and the row NAMES the gap instead of
        # leaving a reader to notice the merge timestamp and the `in_progress`
        # status disagree on their own -- the same diagnosis `close-phase.py`
        # already prints, put where this reader is looking.
        stale = _manifest()
        stale["phases"][0]["status"] = "in_progress"
        stale["phases"][0]["mergedAt"] = "2026-01-01T00:00:00Z"
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(stale, fh)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        _ds14b_detail = _detail(rep, "plan gate")
        check("ds14b a merged-but-stale phase reads as nothing running - the "
              "deny step past the free file - not the deny a stale in_progress "
              "status would hold for ever: %r"
              % (_ds14b_detail,),
              _ds14b_detail.startswith("deny past the free file")
              and "has work in progress" not in _ds14b_detail)
        check("ds14c ...and the row names the stale phase and the reason, "
              "so the operator does not have to re-derive it: %r"
              % (_ds14b_detail,),
              "P1" in _ds14b_detail and "merged" in _ds14b_detail)
        check("ds14e ...and the repair it names is the verb that records the "
              "verdict, not a hand edit of `status` the derivation no longer "
              "needs: %r" % (_ds14b_detail,),
              "no sign-off" in _ds14b_detail
              and "/audit:phase signoff P1" in _ds14b_detail
              and "flipped" not in _ds14b_detail)
        check("ds14f ...and it names the gate run a `passed` verdict now needs, or "
              "the reason flag, ahead of the verb: %r" % (_ds14b_detail,),
              "--record" in _ds14b_detail
              and "--no-evidence-reason" in _ds14b_detail)
        check("ds14d SECOND-DIRECTION CASE: an ordinary idle plan (ds14, no stale "
              "phase at all) carries no such note - the case that fails if "
              "it becomes unconditional and every warn starts naming a "
              "phase that is not stale: %r" % (_ds14_detail,),
              "merged but" not in _ds14_detail)

        due = _manifest()
        due["phases"][0]["status"] = "in_progress"
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(due, fh)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        check("ds15s a phase in_progress whose every task is done and whose sign-off is "
              "not recorded reads as nothing running (the deny step past the free "
              "file), and the line says why - it names the phase as "
              "awaiting sign-off and the verb that records it, rather than claiming no "
              "phase is in_progress: %r" % (_detail(rep, "plan gate"),),
              _detail(rep, "plan gate").startswith("deny past the free file")
              and "P1" in _detail(rep, "plan gate")
              and "sign-off" in _detail(rep, "plan gate")
              and "signoff" in _detail(rep, "plan gate")
              and "no phase is in_progress" not in _detail(rep, "plan gate"))
        due["phases"][0]["status"] = "pending"
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(due, fh)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        check("ds15t a phase awaiting sign-off whose stored status is PENDING is named "
              "with that status - the line says only what is true of it, never that it "
              "is in_progress: %r" % (_detail(rep, "plan gate"),),
              _detail(rep, "plan gate").startswith("deny past the free file")
              and "P1 (pending)" in _detail(rep, "plan gate")
              and "in_progress" not in _detail(rep, "plan gate").split("Start a")[0])

        running = _manifest()
        running["phases"][0]["status"] = "in_progress"
        # An OPEN task: a phase whose tasks are all done only awaits sign-off, and
        # that no longer holds the denying tier - "running" means work left to do.
        running["phases"][0]["tasks"].append({"id": "P1.2", "title": "open",
                                              "status": "pending"})
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(running, fh)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        check("ds15 ...and a running phase is DENY, naming the phase that holds it: %r"
              % (_detail(rep, "plan gate"),),
              _detail(rep, "plan gate").startswith("deny")
              and "P1" in _detail(rep, "plan gate"))

        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"planGate": "observe"}, fh)
        cfg, cfg_mod = M.check_config(base.Report(), tmp)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        check("ds16 `planGate: observe` PINNED over a running phase is the one "
              "setting that lowers the gate below what the evidence would "
              "enforce, so it is a WARNING and names itself as the reason: %r"
              % (_detail(rep, "plan gate"),),
              _levels(rep, "plan gate") == ["WARNING"]
              and "BELOW what the" in _detail(rep, "plan gate"))

        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(_manifest(), fh)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        check("ds17 ...and the SAME pin with no phase running is an ok line. THE "
              "OTHER-DIRECTION CASE: it is what fails if the warning drops its "
              "`phaseRunning` half and starts firing on every pinned observe: %r"
              % (_levels(rep, "plan gate"),),
              _levels(rep, "plan gate") == ["OK"]
              and "is pinned" in _detail(rep, "plan gate"))

        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"enforce": True}, fh)
        cfg, cfg_mod = M.check_config(base.Report(), tmp)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        check("ds18 the legacy `enforce: true` still reports deny, and says it "
              "is legacy: %r" % (_detail(rep, "plan gate"),),
              "deny" in _detail(rep, "plan gate")
              and "legacy" in _detail(rep, "plan gate"))

        # --------------------------------------------------- check_manifest
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({}, fh)
        cfg, cfg_mod = M.check_config(base.Report(), tmp)

        rep = base.Report()
        rel, manifest = M.check_manifest(rep, tmp, cfg)
        check("ds19 a valid manifest counts phases and tasks THROUGH "
              "`iter_tasks` and returns the assembled document: %r"
              % (_detail(rep, "manifest"),),
              _levels(rep, "manifest") == ["OK"] and manifest is not None
              and "(1 phases, 1 tasks)" in _detail(rep, "manifest"))

        parked = _manifest()
        # TWO proposed against ONE materialized, deliberately: with one of each
        # the count is 1 whichever way the comparison is written, and the case
        # could not tell `== "proposed"` from `!= "proposed"` at all.
        parked["proposals"] = [
            {"id": "PROP-1", "name": "a", "status": "proposed",
             "payload": {"phase": {"id": "P9", "title": "p", "status": "pending",
                                   "tasks": []}}},
            {"id": "PROP-2", "name": "b", "status": "proposed",
             "payload": {"phase": {"id": "P8", "title": "q", "status": "pending",
                                   "tasks": []}}},
            {"id": "PROP-3", "name": "c", "status": "materialized",
             "payload": {"phase": {"id": "P7", "title": "r", "status": "pending",
                                   "tasks": []}}},
        ]
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(parked, fh)
        rep = base.Report()
        rel, manifest = M.check_manifest(rep, tmp, cfg)
        check("ds20 parked proposals are NAMED, because a park-all /audit:init "
              "leaves '0 phases, 0 tasks' and that reads as a dead plan. Two of "
              "the three are proposed and one is not, so the inverted "
              "comparison gives 1 where the right one gives 2: %r"
              % (_detail(rep, "manifest"),),
              "2 parked proposal(s)" in _detail(rep, "manifest"))

        # "Parked" is the RAW status alone, and this doctor line used to hold the
        # rule that was retired -- `proposed` AND a dict payload. The fixture is
        # built so the two readings disagree in BOTH directions: three entries
        # are proposed (one of them with nothing drafted yet) and one is not, so
        # the payload rule gives two, a predicate that answered True for
        # everything would give four, and only the raw-status rule gives three.
        payloadless = _manifest()
        payloadless["proposals"] = [
            {"id": "PROP-1", "name": "a", "status": "proposed",
             "payload": {"phase": {"id": "P9", "title": "p", "status": "pending",
                                   "tasks": []}}},
            {"id": "PROP-2", "name": "b", "status": "proposed",
             "payload": {"phase": {"id": "P8", "title": "q", "status": "pending",
                                   "tasks": []}}},
            # Proposed, nothing drafted: still a decision waiting on a human.
            {"id": "PROP-3", "name": "c", "status": "proposed"},
            {"id": "PROP-4", "name": "d", "status": "materialized",
             "payload": {"phase": {"id": "P7", "title": "r", "status": "pending",
                                   "tasks": []}}},
        ]
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(payloadless, fh)
        rep = base.Report()
        rel, manifest = M.check_manifest(rep, tmp, cfg)
        check("ds20d a PROPOSED entry with no payload yet is parked here too - "
              "requiring a payload counts what /audit:propose materialize can "
              "act on, which is a different question from what is waiting on a "
              "human: %r" % (_detail(rep, "manifest"),),
              "3 parked proposal(s)" in _detail(rep, "manifest"))
        # THE AGREEMENT, DRIVEN RATHER THAN ASSERTED IN A COMMENT. This is the
        # defect itself: one manifest, read by /audit:status and /audit:doctor,
        # answered "how many are waiting on a human" with two different numbers
        # under one word. Comparing the doctor's rendered line against the
        # rollup's key is what fails when either side grows a second opinion.
        _rolled = M._status_facts.rollup(manifest, [], [])["proposals"]["parked"]
        check("ds20e ...and it is the same number /audit:status prints, because "
              "both read `_status_facts.is_parked_proposal`: rollup says %r"
              % (_rolled,),
              "%d parked proposal(s)" % _rolled in _detail(rep, "manifest"))

        # This branch was believed to never execute, on the reading that the
        # validator makes every out-of-vocabulary proposal status a finding — and
        # a finding takes the OTHER arm, so the count could not print. Measured:
        # false. `_check_proposals` skips an entry whose `payload` is not a dict
        # (`continue  # legacy free-form entry — tolerated as-is`) BEFORE it looks
        # at status, and those entries are exactly what reaches `n_legacy`. The
        # branch is live; nothing covered it, which is why it was the single miss
        # in 42 planted mutations. An undetectable mutation was the question, and
        # "the code is dead" was the wrong answer to it.
        legacy = _manifest()
        legacy["proposals"] = [
            {"id": "PROP-1", "status": "parked-old"},   # status outside the vocabulary
            {"id": "PROP-2"},                           # no status at all
            {"id": "PROP-3", "status": "proposed",
             "payload": {"phase": {"id": "P9", "title": "s", "status": "pending",
                                   "tasks": []}}},
        ]
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(legacy, fh)
        rep = base.Report()
        rel, manifest = M.check_manifest(rep, tmp, cfg)
        check("ds20b legacy free-form proposals are counted and NAMED - two of "
              "the three carry no vocabulary status and the payload-bearing one "
              "does, so the line has to say 1 parked and 2 legacy: %r"
              % (_detail(rep, "manifest"),),
              "1 parked proposal(s)" in _detail(rep, "manifest")
              and "2 legacy proposal(s)" in _detail(rep, "manifest"))
        _mrows = [r for r in rep.rows if r["check"] == "manifest"]
        check("ds20c ...and it prints from the VALID arm, which is the half once "
              "believed impossible - a legacy entry is tolerated rather than a "
              "finding, so the manifest is valid and the count is reachable: %r"
              % ([r["level"] for r in _mrows],),
              any(r["level"] == "OK" and "valid" in r["detail"]
                  for r in _mrows))

        # THE VOCABULARY IS THE MANIFEST'S, NOT THIS CHECK'S. The words
        # were spelled here as a literal tuple while `_manifest_vocab` holds the
        # real one - and this line is the one that DECIDES what counts as out of
        # vocabulary, so the copy was not merely redundant, it was authoritative
        # and would have gone on reporting a newly added status as a legacy
        # free-form entry. Driven by widening the real tuple rather than asserted
        # in a comment: a literal cannot see the change, so it keeps saying two.
        # `_manifest_crossrefs` binds its own alias at import, so the validator
        # is untouched by this and the VALID arm still prints.
        _vocab_real = M._manifest_vocab.PROPOSAL_STATUS
        try:
            M._manifest_vocab.PROPOSAL_STATUS = _vocab_real + ("parked-old",)
            rep = base.Report()
            M.check_manifest(rep, tmp, cfg)
            _widened = _detail(rep, "manifest")
        finally:
            M._manifest_vocab.PROPOSAL_STATUS = _vocab_real
        check("ds20f a status ADDED to `_manifest_vocab.PROPOSAL_STATUS` stops "
              "being legacy here the moment it is added, because this check asks "
              "that tuple instead of holding a copy of what was in it: %r"
              % (_widened,),
              "1 legacy proposal(s)" in _widened
              and "2 legacy proposal(s)" not in _widened
              and "1 parked proposal(s)" in _widened)
        rep = base.Report()
        M.check_manifest(rep, tmp, cfg)
        check("ds20g SECOND-DIRECTION CASE: with the vocabulary back as it was, "
              "the same manifest is two legacy entries again - so ds20f measured "
              "the vocabulary rather than a widening that leaked into the rest "
              "of the suite, and a check that had quietly stopped counting could "
              "not pass both: %r" % (_detail(rep, "manifest"),),
              "2 legacy proposal(s)" in _detail(rep, "manifest"))
        with open(M.__file__, "r", encoding="utf-8") as fh:
            _ds_tree = ast.parse(fh.read(), filename=M.__file__)
        _spelled = sorted(n.value for n in ast.walk(_ds_tree)
                          if isinstance(n, ast.Constant)
                          and n.value in M._manifest_vocab.PROPOSAL_STATUS)
        check("ds20h ...and no word of the vocabulary is spelled in this file at "
              "all. The two cases above pass just as well against a private copy "
              "that happens to agree today, which is exactly the state this "
              "check was in: %r" % (_spelled,),
              _spelled == [])

        broken = _manifest()
        broken["meta"].pop("version")
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(broken, fh)
        rep = base.Report()
        rel, manifest = M.check_manifest(rep, tmp, cfg)
        check("ds21 validator findings are a FINDING here, counted and quoted: "
              "%r" % (_detail(rep, "manifest"),),
              _levels(rep, "manifest") == ["FINDING"]
              and "1 validator finding(s)" in _detail(rep, "manifest"))

        os.remove(mpath)
        rep = base.Report()
        rel, manifest = M.check_manifest(rep, tmp, cfg)
        check("ds22 an ABSENT manifest is a WARNING and returns None - the "
              "pipeline has nothing to run, which is not the same as broken: %r"
              % (_detail(rep, "manifest"),),
              _levels(rep, "manifest") == ["WARNING"] and manifest is None
              and rel == "docs/audit/audit-plan.json")

        # ---------------------------------------------------- _check_shards
        def shards(index, files):
            for name in os.listdir(os.path.dirname(mpath)):
                p = os.path.join(os.path.dirname(mpath), name)
                if os.path.isfile(p):
                    os.remove(p)
            with open(mpath, "w", encoding="utf-8") as fh:
                json.dump(index, fh)
            for name, body in files.items():
                with open(os.path.join(os.path.dirname(mpath), name), "w",
                          encoding="utf-8") as fh:
                    json.dump(body, fh)
            r = base.Report()
            M._check_shards(r, mpath, None)
            return r

        rep = shards({"meta": {"version": 2}, "phases": []}, {})
        check("ds23 a single-file layout is an ok line stating the layout AND "
              "its cost - not a warning about a layout nobody asked for: %r"
              % (_detail(rep, "layout"),),
              _levels(rep, "layout") == ["OK"]
              and "single-file layout" in _detail(rep, "layout")
              and "one phase loads them all" in _detail(rep, "layout"))
        # In one line: the line used to name /audit:migrate, which
        # turned a supported layout into a to-do. Absence is the assertion, and it
        # is checked for the PREFIX rather than one command name - renaming the
        # command must not be a way for the nudge to come back under a new spelling.
        check("ds23a ...and it names NO command: single-file is a choice, so a "
              "slash command in an OK line reads as a repair to relay: %r"
              % (_detail(rep, "layout"),),
              "/audit:" not in _detail(rep, "layout"))

        # THE CASE THAT FAILS ON THE OLD CODE. The layout is read from the phase
        # stubs (`_mio.is_sharded`), not from `meta.version`: a `meta.version != 3`
        # test called this index single-file while every writer in the tree was
        # already treating it as sharded. Fixture chosen so the two readings
        # disagree - a stamp of 2 with a real shard beside it.
        rep = shards({"meta": {"version": 2},
                      "phases": [{"id": "P1", "shard": "p1.json"}]},
                     {"p1.json": {"id": "P1", "tasks": []}})
        check("ds23b a shard ref decides the layout even when meta.version says "
              "2 - the stamp is not the layout, the stubs are: %r"
              % (_detail(rep, "layout"),),
              _levels(rep, "layout") == ["OK"]
              and "sharded layout intact" in _detail(rep, "layout"))

        rep = shards({"meta": {"version": 3},
                      "phases": [{"id": "P1", "shard": "p1.json"}]},
                     {"p1.json": {"id": "P1", "tasks": []}})
        check("ds24 an intact sharded layout counts the shards that assemble: %r"
              % (_detail(rep, "layout"),),
              _levels(rep, "layout") == ["OK"]
              and "1 shards assemble" in _detail(rep, "layout"))

        rep = shards({"meta": {"version": 3},
                      "phases": [{"id": "P1", "shard": "p1.json"}]}, {})
        check("ds25 a shard file that is not there is a FINDING naming it under "
              "`missing`, with `mismatched: none` - the two halves are reported "
              "separately because they have different repairs: %r"
              % (_detail(rep, "layout"),),
              _levels(rep, "layout") == ["FINDING"]
              and "missing: p1.json" in _detail(rep, "layout")
              and "mismatched: none" in _detail(rep, "layout"))

        rep = shards({"meta": {"version": 3},
                      "phases": [{"id": "P1", "shard": "p1.json"}]},
                     {"p1.json": {"id": "PX", "tasks": []}})
        check("ds26 ...while a shard whose id disagrees with its stub is "
              "MISMATCHED, not missing: %r" % (_detail(rep, "layout"),),
              "missing: none" in _detail(rep, "layout")
              and "mismatched: p1.json" in _detail(rep, "layout"))

        # MIXED on purpose. `is_sharded` is satisfied by ONE stub with a ref, so
        # this is the index where a ref-less stub is still reachable - and the case
        # that keeps the per-stub report alive after the layout stopped being read
        # off `meta.version`.
        rep = shards({"meta": {"version": 3},
                      "phases": [{"id": "P1", "shard": "p1.json"},
                                 {"id": "P2"}]},
                     {"p1.json": {"id": "P1", "tasks": []}})
        check("ds27 ...and a stub carrying NO shard ref is reported by phase id, "
              "which is the only name it has: %r" % (_detail(rep, "layout"),),
              _levels(rep, "layout") == ["FINDING"]
              and "P2 has no shard ref" in _detail(rep, "layout"))

        # The other direction of the same conditional: a stamp of 3 with NO ref
        # anywhere is not the single-file choice ds23 reports, it is an index whose
        # stubs lost their refs. Reporting it as a layout choice is the silent pass
        # - every reader is already assembling it as one file - so it is a FINDING
        # naming the disagreement, and the fix line says which side to trust.
        rep = shards({"meta": {"version": 3}, "phases": [{"id": "P1"}]}, {})
        _lrow = [r for r in rep.rows if r["check"] == "layout"]
        check("ds27a a version stamp of 3 with no shard ref ANYWHERE is a FINDING "
              "about the stamp disagreeing with the stubs, never the single-file "
              "OK line: %r" % (_detail(rep, "layout"),),
              _levels(rep, "layout") == ["FINDING"]
              and "meta.version says 3" in _detail(rep, "layout")
              and "single-file layout" not in _detail(rep, "layout")
              and len(_lrow) == 1 and "restore the shard refs" in (_lrow[0]["fix"] or ""))

        # -------------------------------------------------- check_submodules
        if have_git:
            rep = base.Report()
            M.check_submodules(rep, tmp, {}, _manifest(), tmp)
            check("ds28 no .gitmodules is SILENCE, not an ok line: a repo with "
                  "no submodules has no submodule question to answer: %r"
                  % (rep.rows,), rep.rows == [])

            with open(os.path.join(tmp, ".gitmodules"), "w",
                      encoding="utf-8") as fh:
                fh.write("[submodule \"vendor\"]\n\tpath = vendor\n"
                         "\turl = https://x/y\n")
            rep = base.Report()
            M.check_submodules(rep, tmp, {}, _manifest(), tmp)
            check("ds29 ...and with one declared, a task file OUTSIDE it is an "
                  "ok line counting the submodules, never a finding: %r"
                  % (_detail(rep, "submodules"),),
                  _levels(rep, "submodules") == ["OK"]
                  and "1 submodule(s)" in _detail(rep, "submodules"))

            inside = _manifest()
            inside["phases"][0]["tasks"][0]["files"] = ["vendor/a.py"]
            inside["fileIndex"] = {"vendor/a.py": ["P1.1"]}
            rep = base.Report()
            M.check_submodules(rep, tmp, {}, inside, tmp)
            check("ds30 ...while a task file INSIDE one is a FINDING that names "
                  "the pair - the parent repo cannot stage it, and the phase "
                  "dies at commit time rather than before: %r"
                  % (_detail(rep, "submodules"),),
                  _levels(rep, "submodules") == ["FINDING"]
                  and "P1.1 -> vendor/a.py" in _detail(rep, "submodules"))

            rep = base.Report()
            M.check_submodules(rep, tmp, {}, inside, None)
            check("ds31 ...and with no git root the check says NOTHING rather "
                  "than clearing the repo: an unanswerable question is not an "
                  "all-clear", rep.rows == [])
    finally:
        _harness.remove_tree(tmp)

    # ------------------------------------------------- the plugin's own files
    # This product installs hooks that run on every tool call, so whether those
    # files are the published ones is the first question a careful operator asks.
    # The row half is driven through injected verdicts, because what it has to
    # get right is that the four answers stay four answers - an installation that
    # cannot be verified must never render as a clean one.
    def _files_rep(state):
        rep = base.Report()
        M.check_plugin_files(rep, None, plugin_root="/nowhere",
                             integrity=state)
        return rep

    _clean = {"verdict": "clean", "detail": "", "modified": [],
              "commit": "abcdef123456"}
    _mod = {"verdict": "modified", "detail": "", "commit": "abcdef123456",
            "modified": ["plugins/audit/hooks/guard-edits.py"]}
    _unk = {"verdict": "unverifiable", "commit": None, "modified": [],
            "detail": "the installed copy is not inside a git checkout"}
    _dev = {"verdict": "dev", "commit": None, "modified": [],
            "detail": "the installed copy is this repository's own working tree"}
    check("ds32 a clean install is OK and names the commit it matched - a row "
          "that answered without a basis would be the defect this check exists "
          "to close",
          _levels(_files_rep(_clean), "plugin files") == ["OK"]
          and "abcdef123456" in _detail(_files_rep(_clean), "plugin files"),
          _detail(_files_rep(_clean), "plugin files"))
    _rm = _files_rep(_mod)
    check("ds33 a MODIFIED install says so and names the file, and says these "
          "files run on every tool call",
          "do NOT match" in _detail(_rm, "plugin files")
          and "guard-edits.py" in _detail(_rm, "plugin files")
          and "every tool call" in _detail(_rm, "plugin files"),
          _detail(_rm, "plugin files"))
    _ru = _files_rep(_unk)
    check("ds34 ...while an installation that cannot be verified is reported as "
          "NOT ESTABLISHED and never as clean - the same rule every other basis "
          "in this command follows",
          _levels(_ru, "plugin files") == ["WARNING"]
          and "NOT ESTABLISHED" in _detail(_ru, "plugin files")
          and "do NOT match" not in _detail(_ru, "plugin files"),
          _detail(_ru, "plugin files"))
    check("ds35 ...and the development case is its own answer rather than a "
          "quiet clean: a working tree is SUPPOSED to differ, and grading an "
          "author's own edits as tampering teaches the reader to skip the row",
          _levels(_files_rep(_dev), "plugin files") == ["OK"]
          and "not the question" in _detail(_files_rep(_dev), "plugin files"),
          _detail(_files_rep(_dev), "plugin files"))
    check("ds36 NO verdict is a FINDING - the doctor exits non-zero on one, a "
          "patched copy and a tampered one look identical from git, and failing "
          "a user's CI for the first is how a check gets switched off",
          all("FINDING" not in _levels(_files_rep(s), "plugin files")
              for s in (_clean, _mod, _unk, _dev)))

    # The reading itself, against a REAL checkout: the row cases above would pass
    # against a resolver that always answered `unverifiable`, and the two
    # directions here are what keep that from being true.
    if have_git:
        pin = tempfile.mkdtemp(prefix="doctor-integrity-")
        elsewhere = tempfile.mkdtemp(prefix="doctor-elsewhere-")
        try:
            def pgit(*args):
                subprocess.run(["git", "-C", pin] + list(args),
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, check=False)

            with open(os.path.join(pin, "hook.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 1\n")
            pgit("init", "-q")
            pgit("config", "user.email", "t@example.invalid")
            pgit("config", "user.name", "t")
            pgit("add", "hook.py")
            pgit("commit", "-qm", "seed")
            _got = M.plugin_integrity(pin, project=elsewhere)
            check("ds37 a checkout whose tracked files match its commit reads "
                  "clean, and the commit is carried so the answer has a basis",
                  _got["verdict"] == "clean" and _got["commit"], repr(_got))
            with open(os.path.join(pin, "hook.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 2\n")
            _got = M.plugin_integrity(pin, project=elsewhere)
            check("ds38 ...and one tracked byte later it reads MODIFIED, naming "
                  "the file - the direction that would go silent if the status "
                  "read were dropped",
                  _got["verdict"] == "modified"
                  and any("hook.py" in name for name in _got["modified"]),
                  repr(_got))
            _got = M.plugin_integrity(pin, project=pin)
            check("ds39 ...while the SAME modified checkout read as the project "
                  "being worked in is the development answer, which is the "
                  "carve-out `guard-edits` already makes for the same case",
                  _got["verdict"] == "dev", repr(_got))
            nogit = tempfile.mkdtemp(prefix="doctor-nogit-")
            try:
                _got = M.plugin_integrity(nogit, project=pin, home=nogit)
                check("ds40 ...and a copy in no checkout at all is unverifiable "
                      "with the reason said, never clean",
                      _got["verdict"] == "unverifiable" and _got["detail"],
                      repr(_got))
            finally:
                _harness.remove_tree(nogit)
        finally:
            _harness.remove_tree(pin)
            _harness.remove_tree(elsewhere)
    else:
        _harness.skip(check, "ds37-ds40 plugin_integrity against a real checkout",
                      "git", "git is not on PATH")

    if have_git:
        _harness.stage(check, "pc-cache", _cache_install_cases)
    else:
        _harness.skip(check, "pc1-pc8 a marketplace-cache install", "git",
                      "git is not on PATH")


def _cache_home(root):
    """A Claude home laid out the way `/plugin install` leaves it: the cache copy
    is a plain directory, the marketplace clone is a git repository, and the two
    undocumented records join them. Returns `(home, cache, clone, sha)`."""
    home = os.path.join(root, "claude-home")
    plugins = os.path.join(home, "plugins")
    clone = os.path.join(plugins, "marketplaces", "qg")
    src = os.path.join(clone, "plugins", "audit")
    for rel, text in (("hooks/guard.py", "x = 1\n"),
                      (".claude-plugin/plugin.json", '{"version": "1.0.0"}\n'),
                      ("README.md", "readme\n")):
        path = os.path.join(src, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    os.makedirs(os.path.join(clone, ".claude-plugin"))
    with open(os.path.join(clone, ".claude-plugin", "marketplace.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"name": "qg", "plugins": [{"name": "audit",
                                              "source": "./plugins/audit"}]}, fh)

    def cgit(*args):
        return subprocess.run(["git", "-C", clone, "-c", "user.email=t@t.invalid",
                               "-c", "user.name=t", "-c", "commit.gpgsign=false"]
                              + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, universal_newlines=True)
    cgit("init", "-q")
    cgit("add", "-A")
    cgit("commit", "-qm", "release")
    sha = cgit("rev-parse", "HEAD").stdout.strip()
    cache = os.path.join(plugins, "cache", "qg", "audit", "1.0.0")
    shutil.copytree(src, cache)
    # What a running install leaves beside the published files: bytecode and the
    # harness's own marker. Neither is a published file, so neither is a change.
    os.makedirs(os.path.join(cache, "hooks", "__pycache__"))
    with open(os.path.join(cache, "hooks", "__pycache__", "guard.pyc"), "wb") as fh:
        fh.write(b"\0")
    with open(os.path.join(cache, ".in_use"), "w", encoding="utf-8") as fh:
        fh.write("")
    with open(os.path.join(plugins, "installed_plugins.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"version": 2, "plugins": {"audit@qg": [
            {"scope": "user", "installPath": cache, "version": "1.0.0",
             "gitCommitSha": sha}]}}, fh)
    with open(os.path.join(plugins, "known_marketplaces.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"qg": {"installLocation": clone}}, fh)
    return home, cache, clone, sha


def _cache_install_cases(check):
    root = _harness.fixture_root("doctor-cache-install-")
    project = _harness.fixture_root("doctor-cache-project-")
    home, cache, clone, sha = _cache_home(root)

    got = M.plugin_integrity(cache, project=project, home=home)
    check("pc1 a marketplace-CACHE install is not a checkout, and is verified "
          "anyway: its files are compared with `git archive` of the commit "
          "installed_plugins.json records, from the marketplace clone that "
          "holds it - clean, carrying that commit. Bytecode and the harness's "
          "own marker beside the published files are not changes: %r" % (got,),
          got["verdict"] == "clean" and got["commit"] == sha[:12])
    rep = base.Report()
    M.check_plugin_files(rep, project, plugin_root=cache, integrity=got)
    said = _detail(rep, "plugin files")
    check("pc2 ...and the row says what the answer rests on: the two records, "
          "and that Claude Code does not document them - the fail-open basis "
          "`/audit:version` already states: %r" % (said,),
          _levels(rep, "plugin files") == ["OK"]
          and "installed_plugins.json" in said and "does not document" in said
          and sha[:12] in said)

    os.makedirs(os.path.join(cache, "scripts"))
    with open(os.path.join(cache, "scripts", "stray.py"), "w",
              encoding="utf-8") as fh:
        fh.write("print('not published')\n")
    got_x = M.plugin_integrity(cache, project=project, home=home)
    rep = base.Report()
    M.check_plugin_files(rep, project, plugin_root=cache, integrity=got_x)
    said_x = _detail(rep, "plugin files")
    check("pc5 files the commit does not publish under hooks/ and scripts/ are "
          "NAMED as extras - bytecode beside a published .py is what Python "
          "executes, so a clean verdict over them says so rather than calling "
          "them harmless; the harness's own marker outside those directories is "
          "not listed: %r %r" % (got_x.get("extras"), said_x),
          got_x["verdict"] == "clean"
          and got_x.get("extras") == ["hooks/__pycache__/guard.pyc",
                                      "scripts/stray.py"]
          and "hooks/__pycache__/guard.pyc" in said_x
          and "bytecode executes" in said_x)
    os.remove(os.path.join(cache, "scripts", "stray.py"))

    import py_compile
    fresh = os.path.join(cache, "hooks", "__pycache__",
                         "guard.%s.pyc" % (sys.implementation.cache_tag,))
    py_compile.compile(os.path.join(cache, "hooks", "guard.py"), cfile=fresh,
                       doraise=True)
    got_f = M.plugin_integrity(cache, project=project, home=home)
    rep = base.Report()
    M.check_plugin_files(rep, project, plugin_root=cache, integrity=got_f)
    said_f = _detail(rep, "plugin files")
    check("pc6 bytecode that MATCHES its published source - Python's own, written "
          "the first time a hook ran - is counted, not named: a line naming it on "
          "every install is read past. Bytecode that does not match is still "
          "named: %r %r" % (got_f.get("extras"), said_f),
          got_f.get("extras") == ["hooks/__pycache__/guard.pyc"]
          and got_f.get("freshBytecode") == 1
          and "body matches a fresh compile" in said_f)

    # A matching HEADER is the condition under which Python executes a .pyc; it
    # says nothing about the body. A restore inside one second at one size, or a
    # `cp -p` of an edited-then-restored hook, leaves exactly this.
    with open(fresh, "rb") as fh:
        header = fh.read(16)
    other = os.path.join(_harness.fixture_root("doctor-pyc-other-"), "guard.py")
    with open(other, "w", encoding="utf-8") as fh:
        fh.write("x = 'something else entirely'\n")
    swapped = os.path.join(os.path.dirname(other), "swapped.pyc")
    py_compile.compile(other, cfile=swapped, doraise=True)
    with open(swapped, "rb") as fh:
        body = fh.read()[16:]
    with open(fresh, "wb") as fh:
        fh.write(header + body)
    got_s = M.plugin_integrity(cache, project=project, home=home)
    check("pc7 a .pyc whose HEADER matches its source but whose BODY is another "
          "program's is NAMED, not counted - the header is what makes Python run "
          "it, so it is the bytecode this line exists to surface: %r"
          % (got_s.get("extras"),),
          fresh.replace(os.sep, "/").split(cache.replace(os.sep, "/") + "/")[-1]
          in (got_s.get("extras") or [])
          and got_s.get("freshBytecode") == 0)

    # A module a hook reaches through `hooks/../scripts/` is compiled under THAT
    # name; the body embeds it, so a fresh compile has to be given the same one.
    detour = os.path.join(cache, "hooks", "..", "hooks", "guard.py")
    py_compile.compile(os.path.join(cache, "hooks", "guard.py"), cfile=fresh,
                       dfile=detour, doraise=True)
    got_d = M.plugin_integrity(cache, project=project, home=home)
    check("pc8 bytecode compiled under the path it was IMPORTED by - not its plain "
          "path - is still Python's own and counted: the fresh compile is given "
          "the recorded name, or every module a hook reaches by a relative detour "
          "would be named on every install: %r" % (got_d.get("extras"),),
          got_d.get("freshBytecode") == 1
          and got_d.get("extras") == ["hooks/__pycache__/guard.pyc"])
    os.remove(fresh)

    with open(os.path.join(cache, "hooks", "guard.py"), "w",
              encoding="utf-8") as fh:
        fh.write("x = 2\n")
    os.remove(os.path.join(cache, "README.md"))
    got = M.plugin_integrity(cache, project=project, home=home)
    check("pc3 one changed byte and one deleted file are MODIFIED, each named - "
          "a published file missing from the install is as much a difference as "
          "one rewritten: %r" % (got,),
          got["verdict"] == "modified"
          and sorted(got["modified"]) == ["README.md", "hooks/guard.py"])

    records = os.path.join(home, "plugins", "installed_plugins.json")
    with open(records, "r", encoding="utf-8") as fh:
        held = fh.read()
    with open(records, "w", encoding="utf-8") as fh:
        json.dump({"version": 2, "plugins": {"audit@qg": [
            {"scope": "user", "installPath": cache, "version": "1.0.0",
             "gitCommitSha": "0" * 40}]}}, fh)
    got_sha = M.plugin_integrity(cache, project=project, home=home)
    os.remove(records)
    got_rec = M.plugin_integrity(cache, project=project, home=home)
    with open(records, "w", encoding="utf-8") as fh:
        fh.write(held)
    _harness.remove_tree(os.path.join(clone, ".git"))
    got_clone = M.plugin_integrity(cache, project=project, home=home)
    check("pc4 UNVERIFIABLE only when one side is missing, and each says which: "
          "a recorded commit the clone does not hold, no install record, and a "
          "clone that is not a repository - never clean: %r"
          % ([(g["verdict"], g["detail"][:80]) for g in (got_sha, got_rec,
                                                          got_clone)],),
          [g["verdict"] for g in (got_sha, got_rec, got_clone)]
          == ["unverifiable"] * 3
          and "0000000" in got_sha["detail"]
          and "installed_plugins.json" in got_rec["detail"]
          and clone in got_clone["detail"])


def _merge_driver_cases(check):
    """`_check_merge_driver` against REAL git: the install is `merge-manifest.py`'s
    own, so the doctor is graded against what the verb writes rather than against
    a hand-built imitation of it."""
    import tempfile
    import _loader

    if not shutil.which("git"):
        _harness.skip(check, "dsm1-dsm6 the merge-driver check against real git",
                      "git", "git is not on PATH")
        return
    mm = _loader.load_script("merge-manifest.py", modname="merge_manifest_doctor")
    tmp = tempfile.mkdtemp(prefix="doctor-merge-driver-")
    held = os.environ.copy()
    os.environ.update({"HOME": tmp, "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_CONFIG_GLOBAL": os.devnull})
    try:
        repo = os.path.join(tmp, "repo")
        mpath = os.path.join(repo, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(mpath))
        _harness.git(None, "init", "-q", repo, prefix=("git",))
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(_manifest(), fh)

        def run():
            r = base.Report()
            M._check_merge_driver(r, mpath)
            return r

        rep = run()
        check("dsm1 no driver anywhere is an OK line stating the fact, naming no "
              "command - installing it is a choice, like the layout: %r"
              % (_detail(rep, "merge driver"),),
              _levels(rep, "merge driver") == ["OK"]
              and "not installed" in _detail(rep, "merge driver")
              and "/audit:" not in _detail(rep, "merge driver"))

        with open(os.path.join(repo, ".gitattributes"), "w", encoding="utf-8") as fh:
            fh.write("docs/audit/audit-plan.json merge=audit-manifest\n"
                     "docs/audit/phases/*.json merge=audit-manifest\n")
        rep = run()
        check("dsm2 .gitattributes routes the manifest to the driver and THIS clone "
              "does not configure it - a WARNING naming the install, because the team "
              "chose it and this clone silently line-merges: %r"
              % (_detail(rep, "merge driver"),),
              _levels(rep, "merge driver") == ["WARNING"]
              and "does not configure" in _detail(rep, "merge driver")
              and any("merge-driver install" in (r["fix"] or "") for r in rep.rows
                      if r["check"] == "merge driver"))

        held_out = sys.stdout
        sys.stdout = open(os.devnull, "w")
        try:
            mm.install(mpath, mm._output.PLUGIN_ROOT)
        finally:
            sys.stdout.close()
            sys.stdout = held_out
        rep = run()
        check("dsm3 a full install is an OK line: %r" % (_detail(rep, "merge driver"),),
              _levels(rep, "merge driver") == ["OK"]
              and "installed" in _detail(rep, "merge driver")
              and "not installed" not in _detail(rep, "merge driver"))

        mm.install(mpath, os.path.join(tmp, "moved-plugin"))
        rep = run()
        check("dsm4 a shim whose plugin root is gone is a WARNING that says merges "
              "fall back to line merges: %r" % (_detail(rep, "merge driver"),),
              _levels(rep, "merge driver") == ["WARNING"]
              and "moved-plugin" in _detail(rep, "merge driver"))

        mm.install(mpath, mm._output.PLUGIN_ROOT)
        os.remove(os.path.join(repo, ".gitattributes"))
        rep = run()
        check("dsm5 a configured clone whose .gitattributes no longer names the driver "
              "is a WARNING - the driver is configured and never runs: %r"
              % (_detail(rep, "merge driver"),),
              _levels(rep, "merge driver") == ["WARNING"]
              and ".gitattributes" in _detail(rep, "merge driver"))

        # ---- the measured cost: a history holding one merge that stopped on the plan
        hist = os.path.join(tmp, "hist")
        hplan = os.path.join(hist, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(hplan))
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

        def hg(*a):
            return subprocess.run(["git", "-C", hist] + list(a), env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        def put(lines):
            with open(hplan, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        _harness.git(None, "init", "-q", "-b", "main", hist, prefix=("git",))
        put(["{", '  "a": 1', "}"])
        hg("add", "-A")
        hg("commit", "-qm", "base")
        hg("checkout", "-qb", "side")
        put(["{", '  "a": 1,', '  "side": 1', "}"])
        hg("commit", "-qam", "side")
        hg("checkout", "-q", "main")
        put(["{", '  "a": 1,', '  "main": 1', "}"])
        hg("commit", "-qam", "main")
        hg("merge", "-q", "side", "-m", "m")
        put(["{", '  "a": 1,', '  "main": 1,', '  "side": 1', "}"])
        hg("add", "-A")
        hg("commit", "-qm", "merged by hand")
        r = base.Report()
        M._check_merge_driver(r, hplan)
        check("dsm7 no driver, and the repository's own history holds a merge that "
              "stopped on the plan: a WARNING carrying the measured count and its basis, "
              "and the install as the fix: %r" % (_detail(r, "merge driver"),),
              _levels(r, "merge driver") == ["WARNING"]
              and "1 of the 1" in _detail(r, "merge driver")
              and "merge-tree" in _detail(r, "merge driver")
              and any("merge-driver install" in (row["fix"] or "") for row in r.rows
                      if row["check"] == "merge driver"))
        with open(os.devnull, "w") as _null:
            held_o = sys.stdout
            sys.stdout = _null
            try:
                mm.install(hplan, mm._output.PLUGIN_ROOT)
            finally:
                sys.stdout = held_o
        r = base.Report()
        M._check_merge_driver(r, hplan)
        check("dsm8 ...installed, the same history is an OK line that says what the "
              "driver is saving: %r" % (_detail(r, "merge driver"),),
              _levels(r, "merge driver") == ["OK"]
              and "1 of the 1" in _detail(r, "merge driver"))
        r = base.Report()
        M._check_merge_driver(r, mpath)
        check("dsm9 SECOND DIRECTION: a repository with no merge that changed the plan on "
              "both sides says there is nothing to measure - never 'no conflicts': %r"
              % (_detail(r, "merge driver"),),
              "nothing to measure" in _detail(r, "merge driver")
              and "none conflicted" not in _detail(r, "merge driver"))

        loose = os.path.join(tmp, "nogit", "plan.json")
        os.makedirs(os.path.dirname(loose))
        with open(loose, "w", encoding="utf-8") as fh:
            json.dump(_manifest(), fh)
        r = base.Report()
        M._check_merge_driver(r, loose)
        check("dsm6 outside a git work tree the check adds NO row - check_git already "
              "reports the missing repository", _levels(r, "merge driver") == [])
    finally:
        os.environ.clear()
        os.environ.update(held)
        _harness.remove_tree(tmp)


def _plugin_copy(root, binding=True, hooks=True):
    """A plugin root whose hooks do or do not carry the task-tree binding."""
    if not hooks:
        os.makedirs(root)
        return root
    os.makedirs(os.path.join(root, "hooks"))
    with open(os.path.join(root, "hooks", "_config.py"), "w") as fh:
        fh.write("def task_binding(tree, manifest_rel):\n    return {}\n"
                 if binding else "def in_progress_task_map(root, rel):\n    return {}\n")
    with open(os.path.join(root, "hooks", "require-plan.py"), "w") as fh:
        fh.write("binding = _config.task_binding(root, rel)\n" if binding
                 else "pass\n")
    return root


def _binding_cases(check):
    """`hooks_task_binding`: do the hooks Claude Code loads for this project -
    the copy `installed_plugins.json` records and the copies the hook run
    records name - carry the task-tree binding a wave's trees are judged by."""
    import pathlib
    import tempfile
    import time
    import _config as cfg_mod
    import _doctor_trail as trail
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="doctor-binding-"))
    try:
        project = os.path.join(tmp, "proj")
        os.makedirs(project)
        home = os.path.join(tmp, "home")

        def install(path, scope="user"):
            os.makedirs(os.path.join(home, "plugins"), exist_ok=True)
            with open(os.path.join(home, "plugins", "installed_plugins.json"),
                      "w") as fh:
                json.dump({"plugins": {"audit@quality-gates": [
                    {"scope": scope, "installPath": path, "version": "9.9.9"}]}}, fh)

        def stamp(session, root, age=0):
            state = cfg_mod.state_dir(pathlib.Path(project), {})
            cfg_mod.ensure_local_dir(state)
            path = os.path.join(str(state), cfg_mod.RUNNING_STAMP % session)
            with open(path, "w") as fh:
                json.dump({"root": root, "version": "9.9.9"}, fh)
            then = time.time() - age
            os.utime(path, (then, then))

        def ask(now=None):
            return M.hooks_task_binding(project, {}, cfg_mod, home=home, now=now)

        check("tbd1 the stale-stamp bound is the one the doctor's running-plugin "
              "row uses - two copies of a number, held by comparison: %r"
              % ((M.LIVE_STAMP_SECONDS, trail.IDLE_BOUND_SECONDS),),
              M.LIVE_STAMP_SECONDS == trail.IDLE_BOUND_SECONDS)
        got = ask()
        check("tbd2 with no install record and no hook run record the answer is "
              "'unestablished' and says what was looked for, never 'carries': %r"
              % (got,),
              got["verdict"] == "unestablished" and "installed_plugins.json" in got["why"]
              and "hook run" in got["why"])
        new = _plugin_copy(os.path.join(tmp, "new"))
        old = _plugin_copy(os.path.join(tmp, "old"), binding=False)
        install(new)
        got = ask()
        check("tbd3 an installed copy whose hooks hold the binding: carries, with "
              "the copy named: %r" % (got,),
              got["verdict"] == "carries" and got["roots"][0]["root"] == new
              and got["roots"][0]["source"] == "installed_plugins.json")
        install(old)
        got = ask()
        check("tbd4 an installed copy whose hooks predate it: lacks, naming the "
              "copy and the file that does not define the binding: %r" % (got,),
              got["verdict"] == "lacks" and old in got["why"]
              and "task_binding" in got["why"])
        install(new)
        stamp("s1", old, age=60)
        got = ask()
        check("tbd5 a live hook run record naming an older copy outranks the "
              "installed copy that carries it: %r" % (got,),
              got["verdict"] == "lacks" and old in got["why"]
              and "hook run" in got["why"])
        stamp("s1", old, age=trail.IDLE_BOUND_SECONDS + 600)
        got = ask()
        check("tbd6 ALLOW: the same record gone idle past the bound is history, "
              "not a copy that is loaded: %r" % (got,),
              got["verdict"] == "carries")
        stamp("s1", new, age=5)
        got = ask()
        check("tbd7 a live record naming the copy that carries it agrees with "
              "the install record, and the copy is listed once: %r" % (got,),
              got["verdict"] == "carries" and len(got["roots"]) == 1)
        gone = os.path.join(tmp, "gone")
        install(gone)
        got = ask()
        check("tbd8 an installed path with no hooks to read is 'unestablished', "
              "never read as carrying: %r" % (got,),
              got["verdict"] == "unestablished" and gone in got["why"])
        bare = _plugin_copy(os.path.join(tmp, "bare"), hooks=False)
        install(bare)
        got = ask()
        check("tbd9 a root with no hooks directory is the same: %r" % (got,),
              got["verdict"] == "unestablished")
        rep = base.Report()
        M.check_worktree_env(rep, {"executor": {"worktreeSetup": "npm ci"}}, "",
                             platform="linux")
        check("tbd10 the row that names the setup says beside it that a setup "
              "rewriting tracked files surfaces as an undeclared change: %r"
              % (_detail(rep, "worktree env"),),
              "npm ci" in _detail(rep, "worktree env")
              and "undeclared-change" in _detail(rep, "worktree env"))
        check("tbd10b ...and that the setup must run the code generation the "
              "gate needs as well as the install, and that it runs in base "
              "trees too: %r" % (_detail(rep, "worktree env"),),
              "code generation" in _detail(rep, "worktree env")
              and "base tree" in _detail(rep, "worktree env"))
    finally:
        _harness.remove_tree(tmp)


def _ci_cadence_cases(check):
    """`check_ci_cadence`: the effective cadence and where it came from - the
    config file's path when it set one, the absence said when it did not, the
    driver's own refusal as a finding when it cannot be read."""
    path = os.path.join("proj", ".claude", "audit.config.json")

    def rows(raw):
        rep = base.Report()
        M.check_ci_cadence(rep, raw, path)
        return [r for r in rep.rows if r["check"] == "ci cadence"]

    both = rows({"ci": {"cadence": {"closes": 3, "hours": 6}, "workflow": "t.yml"}})
    check("ci1 a set cadence is reported OK with both triggers, the workflow and "
          "the file it came from: %r" % (both,),
          len(both) == 1 and both[0]["level"] == "OK"
          and "every 3 task closes" in both[0]["detail"]
          and "every 6 hours" in both[0]["detail"]
          and "t.yml" in both[0]["detail"] and path in both[0]["detail"])
    hours = rows({"ci": {"cadence": {"hours": 2.5}}})
    check("ci2 hours alone names no closes trigger, and the default workflow: %r"
          % (hours,),
          len(hours) == 1 and "every 2.5 hours" in hours[0]["detail"]
          and "task closes" not in hours[0]["detail"]
          and "ci.yml" in hours[0]["detail"])
    absent = rows({})
    check("ci3 SECOND DIRECTION: no ci key is SAID, as landing only, and is not a "
          "finding or a warning: %r" % (absent,),
          len(absent) == 1 and absent[0]["level"] == "OK"
          and "not set" in absent[0]["detail"]
          and "landing only" in absent[0]["detail"])
    bad = rows({"ci": {"cadence": {"closes": 0}}})
    check("ci4 a cadence the driver refuses is a finding carrying the driver's "
          "reason and the file, not 'not set': %r" % (bad,),
          len(bad) == 1 and bad[0]["level"] == "FINDING"
          and "closes is 0" in bad[0]["detail"] and path in bad[0]["detail"]
          and "not set" not in bad[0]["detail"])
    tmp = _harness.fixture_root("doctor-ci-")
    try:
        os.makedirs(os.path.join(tmp, ".claude"))
        with open(os.path.join(tmp, ".claude", "audit.config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"ci": {"cadence": {"closes": 4}}}, fh)
        rep = base.Report()
        M.check_config(rep, tmp)
        got = [r for r in rep.rows if r["check"] == "ci cadence"]
        check("ci5 check_config reaches the row from the file on disk, naming "
              "that file: %r" % (got,),
              len(got) == 1 and "every 4 task closes" in got[0]["detail"]
              and os.path.join(tmp, ".claude", "audit.config.json")
              in got[0]["detail"])
        os.remove(os.path.join(tmp, ".claude", "audit.config.json"))
        rep = base.Report()
        M.check_config(rep, tmp)
        got = [r for r in rep.rows if r["check"] == "ci cadence"]
        check("ci6 with no config file the absence is said, naming that there is "
              "no file: %r" % (got,),
              len(got) == 1 and "no config file" in got[0]["detail"])
        with open(os.path.join(tmp, ".claude", "audit.config.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{ not json")
        rep = base.Report()
        M.check_config(rep, tmp)
        check("ci7 an unreadable config makes no claim about the cadence: %r"
              % ([r["detail"] for r in rep.rows if r["check"] == "ci cadence"],),
              not [r for r in rep.rows if r["check"] == "ci cadence"])
    finally:
        _harness.remove_tree(tmp)


def _selftest():
    def body(check):
        _cases(check)
        _merge_driver_cases(check)
        _binding_cases(check)
        _ci_cadence_cases(check)
        _harness.stage(check, "ds-hd", _unborn_head_entry_cases)
        _harness.stage(check, "ds-ur", _unreadable_plan_cases)
    return _harness.run(body)


def _unreadable_plan_cases(check):
    """(ds) A plan that will not read is worded as one by the doctor: the
    plan-gate row names the file, the key and the hand repair - never "holds
    phases but none is in_progress ... Start a phase" - and the manifest
    row's hint follows the refusal's class."""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="doctor-unreadable-")
    try:
        os.makedirs(os.path.join(tmp, ".claude"))
        with open(os.path.join(tmp, ".claude", "audit.config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({}, fh)
        cfg, cfg_mod = M.check_config(base.Report(), tmp)
        mrel = "docs/audit/audit-plan.json"
        mpath = os.path.join(tmp, mrel)
        os.makedirs(os.path.dirname(mpath))
        doc = _manifest()
        doc["phases"][0]["title"] = "One"
        text = json.dumps(doc, indent=2)
        twice = text.replace('"title": "One",',
                             '"title": "One",\n      "title": "Uno",', 1)
        assert twice != text
        with open(mpath, "w", encoding="utf-8") as fh:
            fh.write(twice)
        rep = base.Report()
        M.check_plan_gate(rep, tmp, cfg, cfg_mod, mrel)
        said = _detail(rep, "plan gate")
        fixes = " ".join(r["fix"] or "" for r in rep.rows)
        check("ds-ur1 RED-FIRST: the doctor's plan-gate row over a plan writing "
              "a key twice says the plan cannot be read, naming the key and the "
              "hand repair, as a WARNING - never 'holds phases but none is "
              "in_progress' or 'Start a phase': %r %r"
              % (_levels(rep, "plan gate"), said[:400]),
              _levels(rep, "plan gate") == ["WARNING"]
              and "cannot be read" in said and "/phases/0/title" in said
              and "by hand" in (said + fixes)
              and "none is in_progress" not in said
              and "Start a phase" not in said)
        rep = base.Report()
        M.check_manifest(rep, tmp, cfg)
        row = [r for r in rep.rows if r["check"] == "manifest"]
        check("ds-ur2 RED-FIRST: the manifest row's hint follows the refusal's "
              "class - for a key written twice it is the hand delete, with the "
              "validator named, never 'check the index's shard refs': %r"
              % ([(r["level"], r["fix"]) for r in row],),
              len(row) >= 1 and row[0]["level"] == "FINDING"
              and "delete by hand" in (row[0]["fix"] or "")
              and "validate-manifest.py" in (row[0]["fix"] or "")
              and "shard refs" not in (row[0]["fix"] or ""))
        # A PIN chooses the tier; it does not make the plan under it readable.
        for label, pin in (("planGate deny", {"planGate": "deny"}),
                           ("planGate warn", {"planGate": "warn"}),
                           ("planGate observe", {"planGate": "observe"}),
                           ("enforce", {"enforce": True})):
            rep = base.Report()
            M.check_plan_gate(rep, tmp, dict(cfg, **pin), cfg_mod, mrel)
            said = _detail(rep, "plan gate")
            check("ds-ur4 %s pinned over a plan that will not read names the "
                  "unreadable plan beside the pin, as a WARNING: %r %r"
                  % (label, _levels(rep, "plan gate"), said[:400]),
                  _levels(rep, "plan gate") == ["WARNING"]
                  and ("enforce:true" if "enforce" in pin
                       else "is pinned") in said
                  and "cannot be read" in said and mrel in said
                  and "/phases/0/title" in said)
        # THE OVER-FIRE: a plan that will not PARSE keeps the shard hint, and
        # a clean plan's rows are what they were.
        with open(mpath, "w", encoding="utf-8") as fh:
            fh.write(text.replace('"tasks": [', '<<<<<<< ours\n "tasks": [', 1))
        rep = base.Report()
        M.check_manifest(rep, tmp, cfg)
        row = [r for r in rep.rows if r["check"] == "manifest"]
        with open(mpath, "w", encoding="utf-8") as fh:
            fh.write(text)
        clean = base.Report()
        M.check_plan_gate(clean, tmp, cfg, cfg_mod, mrel)
        check("ds-ur3 ...a plan that will not parse keeps the shard hint, and a "
              "clean plan's gate row is the deny step it always was: %r %r"
              % ([r["fix"] for r in row], _detail(clean, "plan gate")[:200]),
              row and "shard refs" in (row[0]["fix"] or "")
              and _detail(clean, "plan gate").startswith(
                  "deny past the free file")
              and "cannot be read" not in _detail(clean, "plan gate"))
        pinned = base.Report()
        M.check_plan_gate(pinned, tmp, dict(cfg, planGate="deny"), cfg_mod,
                          mrel)
        check("ds-ur5 ...and a pin over a plan that reads stays the OK pinned "
              "line: %r %r" % (_levels(pinned, "plan gate"),
                               _detail(pinned, "plan gate")),
              _levels(pinned, "plan gate") == ["OK"]
              and "cannot be read" not in _detail(pinned, "plan gate"))
    finally:
        _harness.remove_tree(tmp)


def _unborn_head_entry_cases(check):
    """The commit a copy is carried at, for a checkout on an unborn branch whose
    tree holds an entry git can read as the path `HEAD`: a `HEAD` directory
    anywhere, a `head` file where the filesystem folds case. Plain
    `rev-parse HEAD` exits 0 there and prints the word, which names no commit."""
    if not shutil.which("git"):
        _harness.skip(check, "ds-hd1 an unborn checkout carries no commit", "git",
                      "git is not on PATH")
        return
    root = _harness.fixture_root("doctor-unborn-head-")
    elsewhere = os.path.join(root, "elsewhere")
    os.makedirs(elsewhere)
    try:
        named = os.path.join(root, "unborn-HEAD-dir")
        folded = os.path.join(root, "unborn-head-file")
        for repo in (named, folded):
            os.makedirs(repo)
            _harness.git(None, "init", "-q", repo)
        os.makedirs(os.path.join(named, "HEAD"))
        with open(os.path.join(folded, "head"), "w", encoding="utf-8") as fh:
            fh.write("not a ref\n")
        plain = subprocess.run(["git", "-C", named, "rev-parse", "HEAD"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        echoed = (plain.returncode, plain.stdout.decode("utf-8", "replace").strip())
        commits = [M.plugin_integrity(repo, project=elsewhere)["commit"]
                   for repo in (named, folded)]
        check("ds-hd1 a checkout on an unborn branch whose tree holds a `HEAD` "
              "directory or a `head` file carries no commit - plain "
              "`rev-parse HEAD` is shown to echo the word on that fixture: %r"
              % ((echoed, commits),),
              echoed == (0, "HEAD") and commits == [None, None])
        for key, value in (("user.email", "fixture@example.com"),
                           ("user.name", "Fixture"), ("commit.gpgsign", "false")):
            _harness.git(named, "config", key, value)
        with open(os.path.join(named, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("a\n")
        _harness.git(named, "add", "a.txt")
        _harness.git(named, "commit", "-q", "-m", "first")
        sha = _harness.git(named, "rev-parse", "--verify", "-q", "HEAD").strip()
        got = M.plugin_integrity(named, project=elsewhere)["commit"]
        check("ds-hd2 the other direction: once that checkout has a commit, the "
              "commit it carries is that commit's: %r" % ((got, sha),),
              len(sha) == 40 and got == sha[:12])
    finally:
        _harness.remove_tree(root)
    # The doctor asks HEAD's shape again because `_scoped_commit` sits above it;
    # the two shapes are held to one answer here, over every kind of answer git
    # or a stub could give.
    import _scoped_commit
    said = ["HEAD", "", "abc1234", "x" * 40, "a" * 40, "a" * 64, "A" * 40,
            "a" * 41, "a" * 40 + "\n", "a" * 39]
    pairs = [(bool(M._OBJECT_NAME.match(s)),
              bool(_scoped_commit._OBJECT_NAME.match(s))) for s in said]
    check("ds-hd3 the doctor's reading of a commit name is head_sha's, answer "
          "for answer: %r" % (pairs,),
          all(mine == theirs for mine, theirs in pairs)
          and [mine for mine, _theirs in pairs].count(True) == 2)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__doctor_setup.py --selftest\n")
    raise SystemExit(2)
