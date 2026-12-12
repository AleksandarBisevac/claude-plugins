#!/usr/bin/env python3
"""
The cases for `hooks/guard-bash-writes.py`, moved out of it - a hook, hyphenated.

The module comes through `_loader.load` by path out of `_harness.HOOKS_DIR`;
`_config` is imported directly, the way the hook imports it.

K1 STILL DRIVES THE REAL WRITER, AND THAT IS WHY IT NEEDED THE ONE PATH FIX. The
`k` group exists because the plugin's OWN journal append lands in `git status` and
used to be blamed on the next shell command; the fix is a sidecar written by
`journal-writes.py` and read here, and `k1` loads that hook and runs its real
`post_entries` + `record_plugin_write` so the two sides cannot drift about where the
sidecar lives. The inline form reached it through
`os.path.dirname(os.path.abspath(__file__))` - the third shape the guide forbids
carrying literally, meaning "the hooks directory" only while the case sat in one.
From `tests/` it names `tests/journal-writes.py`, which does not exist. It is now
`_loader.load(os.path.join(_harness.HOOKS_DIR, "journal-writes.py"), cache=False)`:
the same fresh module object, found where the subject actually lives.

The `getattr(_jw, "record_plugin_write", ...)` inside that group is NOT the
introspection hazard - it names the loaded SUBJECT module, not `sys.modules[__name__]`,
and its swallowing default is deliberate (it is what let the red run fail the case
rather than crash the suite). The rest of the AST scan came back empty: no `globals()`,
no `vars()`, no other `__file__`, no `split(a)[1].split(b)[0]`.

NO IMPORT EDGE MOVED WITH IT, measured per CALL SITE. Three loader names left this
hook's AST - `_config._load_journal_lib`, `_config._load_lock_lib` and the
`importlib` load above - and none of them was a graph edge: the first two are calls
ON `_config`, whose own loads stay where they are and are still reached in production
through `_config.manifest_lock_conflict()`, and `_deps` does not model `hooks/` as
graph nodes at all (only the static hooks->scripts import ban).

THE DOMAIN WRAPPER STAYS HERE, RENAMED. `check(name, expected, data, ...)` ran
`decide()` for the caller and printed `(expected X, got Y)` on every line; it is now
`_expect`, and that text is a harness DETAIL rendered only on failure. Eleven further
cases hand-rolled `results.append(ok)` + `print("%s <label>")` pairs; they call
`check` now. Every label is byte-identical, including `k1`'s interpolated
`(got silent for ...)` tail.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _config                                     # noqa: E402
import _panel_write                                # noqa: E402  (the (pw) group's REAL writer)

M = _loader.load(os.path.join(_harness.HOOKS_DIR, "guard-bash-writes.py"),
                 modname="guard_bash_writes")


# --- cases --------------------------------------------------------------------
# --- the tagged fixture tables ------------------------------------------------
# HOISTED SO THE TAGS ARE ADDRESSABLE DATA. Each tag names its fixture's
# construct so a mutation row can point at one case; an index would renumber
# every fixture below an inserted one and the row would still resolve, to a
# different construct. The tags therefore have to be distinct, and `tag1` below
# is what says so - the harness cannot: all fixtures in one loop share a single
# `check()` CALL SITE, which is exactly the shape `label_faults` is right to stay
# silent about, so a duplicated tag here would otherwise be caught only by
# `prove-gates.py` refusing a row that happened to name it.
DNP_CASES = (("stderr", "cat a.py 2>/dev/null", True),
             ("stdout", "ls -la 1>/dev/null", True),
             ("piped", "grep -rn x . 2>/dev/null | head -5", True),
             ("bare", "cat a.py >/dev/null", True),
             # separates "is /dev/null" from "starts with /dev/null"
             ("baksuffix", "cat a.py >/dev/null.bak", False),
             # a real destination must survive the /dev/null strip
             ("realdest", "grep x a.py > hits.txt 2>/dev/null", False),
             ("append", "echo x >> notes.md", False))

EXP_CASES = (("execcat", "find . -name x -exec cat {} +", True),
             ("execgrep", "find . -type f -exec grep -l foo {} \\;", True),
             ("execrm", "find . -type f -exec rm {} \\;", False),
             ("execsh", "find . -type f -exec sh -c 'cat x' \\;", False),
             ("execdir", "find . -type f -execdir chmod +x {} +", False),
             ("okrm", "find . -type f -ok rm {} \\;", False),
             # a clause with no command proves nothing
             ("execbare", "find . -name x -exec", False),
             ("delete", "find . -name x -delete", False))

RWP_CASES = (("gitstatus", "git status --porcelain", True),
             ("greppipe", "grep -rn x plugins | head -5", True),
             ("catpipe", "cat a.py | wc -l", True),
             ("gitadd", "git add .", False),
             ("redirect", "echo hi > f.txt", False),
             ("tee", "cat a | tee b", False),
             ("finddelete", "find . -name x -delete", False),
             ("npminstall", "npm install", False),
             # Leading VAR=value words are not the command, and nothing covered
             # that until the segment cut became shared: a mutation that dropped
             # the strip turned no case red, so `LC_ALL=C grep …` was read as a
             # command named `LC_ALL=C` and inherited the blame for whatever
             # appeared meanwhile.
             ("varassign", "FOO=1 cat a.py", True),
             ("empty", "", False))

# `cd` moves the shell and cannot touch a file, and its absence from the allowlist
# left every `cd <dir> && <read>` unproven - so the read inherited the blame for
# whatever appeared in the tree meanwhile. Observed live, twice in one session, on a
# `cd <other repo> && sed -n ...` while a long background job wrote in this one.
#
# BOTH DIRECTIONS, and the second half is the one that matters: the allow cases prove
# the fix, the deny cases prove it did not become "anything starting with cd is fine".
# A table of allow cases alone would pass equally against a guard that returned True
# unconditionally.
# KNOWN OPEN, named in SECURITY.md's paragraph that opens "It absorbs a command
# it reads as unable to write; it never proves one guilty." Each row names
# today's verdict as a decision, not an oversight -
# `want=True` means absorbed (read as read-only) though the command writes
# through the listed program's own arguments or script. Each sits beside its
# watched twin below (`rm -rf build`, `sed -i ...`) so the gap is what a fix
# would move, not an inert table.
KNOWN_OPEN_CASES = (("gitcheckout", "git -C /x checkout -- f.py", True),
                     ("gitreset", "git -C /x reset --hard", True),
                     ("envrm", "env rm -rf build", True),
                     ("awkprint", 'awk \'{print > "out.py"}\' in.txt', True),
                     ("sedw", "sed -n 's/a/b/w out.py' in.txt", True),
                     ("sorto", "sort -o out.py in.txt", True),
                     # the watched twins: the same two destructive operations,
                     # spelled without the absorbing wrapper
                     ("rmtwin", "rm -rf build", False),
                     ("sedtwin", "sed -i 's/a/b/' out.py", False))

CD_CASES = (("cdgrep", "cd /x/y && grep -n foo FILE", True),
            ("cdsed", "cd /x/y && sed -n '1,5p' FILE", True),
            ("cdbare", "cd /x/y", True),
            ("cdchain", "cd /a && cat f; cd /b && wc -l g", True),
            ("pushpop", "pushd /x && cat f; popd", True),
            # the deny half: `cd` must not launder the segment after it
            ("cdrm", "cd /x && rm -rf f", False),
            ("cdredirect", "cd /x && echo hi > f.txt", False),
            ("cdgitadd", "cd /x && git add .", False),
            ("cdsedinplace", "cd /x && sed -i.bak s/a/b/ f", False),
            ("cdnpm", "cd /x && npm install", False))


def _cases(check):
    tmp = Path(_harness.fixture_root("bash-writes-selftest-"))
    sd = tmp / "state"
    sd.mkdir(parents=True, exist_ok=True)
    cfg = _config._deep_merge(_config.DEFAULTS, {})
    # Pin repo_root regardless of the caller's session env (it checks
    # CLAUDE_PROJECT_DIR before stdin cwd).
    prev_env = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)

    def payload(tool, *, sid, file_path=None, command="x", background=False,
                agent=None):
        # `run_in_background` rides in `tool_input` beside `command` and `timeout` -
        # measured off a real transcript on 2026-08-26, not assumed, because the
        # whole background branch is dead if the key arrives somewhere else.
        #
        # `agent_id` / `agent_type` ride at the TOP level and only on a subagent's
        # payload; the main agent's carries neither key. Probed against the real
        # harness rather than assumed (Claude Code 2.1.250, 2026-08-28, a
        # PostToolUse hook dumping stdin under `claude -p`, one main-agent Bash
        # call and two parallel Task agents): `session_id` and `transcript_path`
        # were IDENTICAL across all of them and `agent_id` was the only field that
        # differed, stable across an agent's own calls. That is the whole of the
        # fixture below - the state file is keyed by session, so two agents share
        # one, and the peer-session evidence cannot see them.
        ti = {"command": command} if tool == "Bash" else {"file_path": file_path}
        if background:
            ti["run_in_background"] = True
        data = {"tool_name": tool, "tool_input": ti, "session_id": sid,
                "cwd": str(tmp)}
        if agent is not None:
            data["agent_id"] = agent
            data["agent_type"] = "general-purpose"
        return data

    def _expect(name, expected, data, dirty=None, use_cfg=None):
        """One case: run `decide` on `data` and compare its verdict to `expected`.

        Guarded through `_harness.attempt` rather than the hand-rolled
        `except Exception as exc: verdict = "EXC:%s"` the inline form carried, and
        the expected/got text that used to print on EVERY line is now a detail,
        rendered only when the case fails."""
        ok, got = _harness.attempt(M.decide, data, cfg=use_cfg or cfg,
                                   state_dir=sd, dirty=dirty)
        verdict = got[0] if ok else got
        check(name, verdict == expected,
              "expected %s, got %s" % (expected, verdict))

    def plant_plan(project_dir):
        """A manifest that exists and holds no phase — the warn rung.

        The plan-coverage class is graded on `plan_gate_mode`, so a fixture with
        no manifest is on the observe rung and reports nothing. The (f) and
        (h) fixtures below are about REAL git integration and nested-gitRoot path
        handling, and neither can be proven by a silence that the grading would
        produce whatever git did. They opt in, so their subject is still theirs.
        It holds NO phase because a plan holding phases with none running is
        the deny step, where a non-source file is graded too; the cases built
        on this rung are about the advisory notice.
        """
        d = Path(project_dir) / "docs" / "audit"
        d.mkdir(parents=True, exist_ok=True)
        (d / "audit-plan.json").write_text(json.dumps({
            "meta": {"version": 2}, "phases": [],
        }), encoding="utf-8")

    def seed(sid, *, use_cfg=None, state_dir=None, cwd=None, dirty=()):
        """Run the session's baseline pass (A2) with a known dirty set, so each
        case below tests ATTRIBUTION of new dirt, not the baseline itself
        (which the (m) group pins)."""
        data = payload("Bash", sid=sid)
        if cwd is not None:
            data["cwd"] = str(cwd)
        M.decide(data, cfg=use_cfg or cfg,
                 state_dir=state_dir if state_dir is not None else sd,
                 dirty=list(dirty))

    # (a) a bash-only new source file → warn once, then stays silent
    #
    # The plan is planted first because the plan-coverage class is graded: with
    # no manifest this fixture is on the observe rung and every case here would
    # pass through silence, testing nothing. The (gr) group owns that rung.
    plant_plan(tmp)
    s = "bw-a"
    seed(s)
    _expect("a1 new dirty source file warns", "warn",
          payload("Bash", sid=s), dirty=["src/shell.ts"])
    _expect("a2 same file again is silent", "silent",
          payload("Bash", sid=s), dirty=["src/shell.ts"])

    # (wn) A PATH THAT BECAME DIRTY BEFORE THIS COMMAND BEGAN IS NEVER THIS
    # COMMAND'S. A peer wrote src/peer.ts ten minutes ago, between this session's
    # previous Bash call and this one; this call is not a read-only command the
    # guard can prove harmless, but it began long after the file moved. The start
    # PreToolUse noted is the evidence, and the file's mtime is what it is
    # compared with.
    (tmp / "src").mkdir(parents=True, exist_ok=True)
    wn_old = tmp / "src" / "peer.ts"
    wn_old.write_text("x\n", encoding="utf-8")
    os.utime(str(wn_old), (time.time() - 600, time.time() - 600))
    wn_new = tmp / "src" / "mine.ts"
    wn_new.write_text("y\n", encoding="utf-8")
    s = "bw-wn"
    seed(s)
    _wn_call = payload("Bash", sid=s, command="make build")
    _config.record_call_start(tmp, cfg, _wn_call, now=time.time() - 5)
    _expect("wn1 a path dirty since before the command began is not blamed "
            "on it", "silent", _wn_call, dirty=["src/peer.ts"])
    _expect("wn2 a path that changed inside the command's window is still "
            "reported", "warn", _wn_call, dirty=["src/mine.ts"])
    s = "bw-wn0"
    seed(s)
    _expect("wn3 with no start recorded the snapshot rule stands, as it "
            "always did", "warn",
            payload("Bash", sid=s, command="make build"),
            dirty=["src/peer.ts"])

    # wn4/wn5: a manifest shard a live peer's lock governs, changed inside the
    # window. The command's text does not name the write, so it is not claimed
    # for the command and no stop is ordered; naming it in the command restores
    # the claim.
    import platform as _wn_pf
    wn_repo = Path(_harness.fixture_root("bash-writes-wnlock-"))
    (wn_repo / "audit" / "phases").mkdir(parents=True, exist_ok=True)
    os.environ["CLAUDE_PROJECT_DIR"] = str(wn_repo)
    wn_cfg = _config._deep_merge(_config.DEFAULTS,
                                 {"manifestPath": "audit/plan.json"})
    try:
        _harness.git(str(wn_repo), "init", "-q", prefix=("git",), timeout=10)
        wn_lockdir = _config._load_lock_lib().lock_dir(str(wn_repo))
        os.makedirs(wn_lockdir, exist_ok=True)
        with open(os.path.join(wn_lockdir, "phase-P1.lock"), "w",
                  encoding="utf-8") as fh:
            json.dump({"hostname": _wn_pf.node(), "pid": os.getpid(),
                       "sessionId": "sess-A", "note": "phase P1",
                       "startedAt": _config.utc_stamp()}, fh)
        wn_shard = wn_repo / "audit" / "phases" / "P1.json"
        wn_shard.write_text('{"id":"P1"}\n', encoding="utf-8")
        for _wn_cmd, _wn_sid, _wn_want in (
                ("make build", "wn-B", "non-blocking"),
                ("echo x > audit/phases/P1.json", "wn-B2", "ANOTHER LIVE SESSION")):
            _wn_data = {"tool_name": "Bash", "tool_input": {"command": _wn_cmd},
                        "session_id": _wn_sid, "cwd": str(wn_repo)}
            M.decide(_wn_data, cfg=wn_cfg, state_dir=sd, dirty=[])
            _config.record_call_start(wn_repo, wn_cfg, _wn_data,
                                      now=time.time() - 5)
            _wn_v, _wn_d = M.decide(_wn_data, cfg=wn_cfg, state_dir=sd,
                                    dirty=["audit/phases/P1.json"])
            check("wn4 %s: the shard's change is reported, and %r is what the "
                  "message says" % (_wn_cmd, _wn_want),
                  _wn_v == "warn" and _wn_want in _wn_d and "sess-A" in _wn_d
                  and (("this session or sess-A wrote it" in _wn_d)
                       == (_wn_want == "non-blocking")),
                  repr((_wn_v, _wn_d)))
    finally:
        os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
        shutil.rmtree(str(wn_repo), ignore_errors=True)

    # (ew) THE EDIT/WRITE STEER IS GONE FROM EVERY NOTICE TEMPLATE. The old
    # wording told a model stopped by this guard to reach for the Edit/Write
    # tools, which is the opposite of what auto mode tells the SAME model to do
    # with a tool it was just steered away from - a refusal naming a tool a
    # subagent has no authority to use anyway. Checked over all four templates
    # at once because the bug was the SAME sentence copy-pasted into each.
    _ew_templates = (M.WARN_TEMPLATE, M.NAMED_TEMPLATE, M.UNPROVEN_TEMPLATE,
                     M.LOCKED_TEMPLATE)
    check("ew1 no notice template names the Edit/Write tools as the remedy",
          all("Edit/Write" not in t for t in _ew_templates),
          repr([t for t in _ew_templates if "Edit/Write" in t]))
    check("ew2 the plan-coverage templates each name putting the file on an "
          "in_progress task instead",
          all("in_progress task" in t
              for t in (M.WARN_TEMPLATE, M.NAMED_TEMPLATE,
                        M.UNPROVEN_TEMPLATE)),
          repr((M.WARN_TEMPLATE, M.NAMED_TEMPLATE, M.UNPROVEN_TEMPLATE)))
    s = "bw-ew"
    seed(s)
    _v_ew, _d_ew = M.decide(payload("Bash", sid=s), cfg=cfg, state_dir=sd,
                            dirty=["src/ew.ts"])
    check("ew3 the live WARN notice names /audit:task scope and asking the "
          "operator, not the Edit/Write tools",
          _v_ew == "warn" and "Edit/Write" not in _d_ew
          and "/audit:task scope" in _d_ew and "ask the operator" in _d_ew,
          _d_ew)

    # (b) tool-edited files never warn (they went through the gates)
    s = "bw-b"
    seed(s)
    _expect("b1 Edit records", "record",
          payload("Edit", sid=s, file_path="src/tool.ts"))
    _expect("b2 dirty tool-edited file is silent", "silent",
          payload("Bash", sid=s), dirty=["src/tool.ts"])

    # (sc) THE EDIT BRANCH ONLY EVER SPEAKS ABOUT THE WATCHED TREE. An Edit to a
    # file outside it used to be appended to `toolEdited` under the `..`-escaped
    # spelling `rel_path` hands back for anything out of tree — a rel that can
    # never equal a `git status` line, so no verdict below ever read it. This
    # plugin references only the consuming repository, so a path with no answer
    # here is not recorded at all rather than recorded uselessly.
    #
    # The pair is deliberate: `sc1`/`sc2` are the out-of-tree half, `sc3` the
    # in-tree twin over the same session, and `sc4` proves the removal cost no
    # behaviour. sc2 counts OCCURRENCES in the state file rather than asserting
    # absence, because "not retained on disk" is the claim and a substring that
    # went from one to nought is the only thing that says it.
    outside = Path(_harness.fixture_root("bash-writes-outside-"))
    outside_file = outside / "probe.py"
    outside_rel = _config.rel_path(str(tmp), str(outside_file))
    s = "bw-sc"
    seed(s)
    # In-tree first, so the state file exists and holds content: an out-of-tree
    # Edit as the session's FIRST act writes no file at all, and "the path is
    # absent from a file that is not there" would be green against both versions.
    M.decide(payload("Edit", sid=s, file_path=str(tmp / "src" / "inside.ts")),
             cfg=cfg, state_dir=sd)
    _sc_ok, _sc_got = _harness.attempt(
        M.decide, payload("Edit", sid=s, file_path=str(outside_file)),
        cfg=cfg, state_dir=sd)
    _sc_verdict, _sc_detail = _sc_got if _sc_ok else ("EXC", str(_sc_got))
    check("sc1 an Edit to a file OUTSIDE the watched tree is silent, and the "
          "reason names the SCOPE rather than the path - a hook that reports "
          "out-of-tree work by quoting the path has displayed the one thing it "
          "is not allowed to keep: %r" % ((_sc_verdict, _sc_detail),),
          _sc_verdict == "silent" and _sc_detail.count(outside_rel) == 0
          and _sc_detail.count(str(outside_file)) == 0)
    _sc_state = (sd / ("bash-writes-%s.json" % s)).read_text(encoding="utf-8")
    check("sc2 ...and nothing about it is retained on disk: the escaped rel "
          "occurs 0 times in the session's state file, which held it once "
          "before: %r" % (outside_rel,),
          _sc_state.count(outside_rel) == 0)
    check("sc3 ...while the in-tree file edited by the SAME session in the SAME "
          "state file is still recorded exactly once - the negative above is a "
          "scope test, not the edit branch being switched off: %r" % (_sc_state,),
          _sc_state.count("src/inside.ts") == 1)
    _sc_ok2, _sc_got2 = _harness.attempt(
        M.decide, payload("Bash", sid=s), cfg=cfg, state_dir=sd,
        dirty=["src/after-scope.ts"])
    check("sc4 ...and the next Bash pass warns exactly as it would have without "
          "the out-of-tree Edit, which is what says the removed record carried "
          "no decision: %r" % (_sc_got2,),
          _sc_ok2 and _sc_got2[0] == "warn"
          and _sc_got2[1].count("src/after-scope.ts") == 1)

    # (c) exempt / non-source / manifest / lock → silent
    s = "bw-c"
    for _sid in (s, "bw-c2", "bw-c3", "bw-c4"):
        seed(_sid)
    _expect("c1 exempt .md silent", "silent",
          payload("Bash", sid=s), dirty=["NOTES.md"])
    _expect("c2 non-source ext silent", "silent",
          payload("Bash", sid="bw-c2"), dirty=["out.log"])
    _expect("c3 test file silent (exempt glob)", "silent",
          payload("Bash", sid="bw-c3"), dirty=["src/a.spec.ts"])
    _expect("c4 manifest + lock silent", "silent",
          payload("Bash", sid="bw-c4"),
          dirty=["docs/audit/audit-plan.json",
                 "docs/audit/audit-plan.json.lock"])

    # (d) in_progress-covered file → silent
    manifest_dir = tmp / "docs" / "audit"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    (manifest_dir / "audit-plan.json").write_text(json.dumps({
        "meta": {"version": 2},
        "phases": [{"id": "P0", "title": "p", "status": "in_progress", "tasks": [
            {"id": "P0.1", "title": "t", "status": "in_progress",
             "files": ["src/covered/mod.ts"], "tests": {"mode": "gate-only"}},
            {"id": "P0.2", "title": "d", "status": "in_progress",
             "files": ["src/dirdecl"], "tests": {"mode": "gate-only"}},
        ]}],
    }), encoding="utf-8")
    seed("bw-d")
    _expect("d1 in_progress-covered file silent", "silent",
          payload("Bash", sid="bw-d"), dirty=["src/covered/mod.ts"])
    seed("bw-d2")
    _expect("d2 a file under a slash-less directory entry is covered: silent",
          "silent", payload("Bash", sid="bw-d2"), dirty=["src/dirdecl/mod.ts"])
    seed("bw-d3")
    _expect("d3 ...a sibling sharing only the prefix is not covered: warned",
          "warn", payload("Bash", sid="bw-d3"),
          dirty=["src/dirdecl-old/mod.ts"])

    # (co) a file a shell command created outside every in_progress task's
    # scope, whatever its extension, while a phase runs: the Write/Edit tier,
    # not a notice. The testbed's `cp hero.webp public/` drew nothing at all.
    seed("bw-os1")
    _v_os, _d_os = M.decide(payload("Bash", sid="bw-os1",
                                    command="cp a.webp public/x.webp"),
                            cfg=cfg, state_dir=sd, dirty=["public/x.webp"])
    check("co1 RED-FIRST: a non-source file copied outside scope in the deny "
          "tier is refused, naming the path and the scope remedy: %r"
          % ((_v_os, _d_os),),
          _v_os == "block" and "public/x.webp" in _d_os
          and "/audit:task scope" in _d_os)
    _st_os = json.loads((Path(sd) / ("bash-writes-%s.json" % "bw-os1"))
                        .read_text(encoding="utf-8")) \
        if (Path(sd) / ("bash-writes-%s.json" % "bw-os1")).exists() else {}
    check("co1b ...and the refused path is recorded in the session state for "
          "the commit check to read: %r" % (_st_os.get("outOfScope"),),
          "public/x.webp" in (_st_os.get("outOfScope") or []))
    seed("bw-os2")
    _expect("co2 ALLOW: the same kind of file inside a declared directory is "
            "covered: silent", "silent",
            payload("Bash", sid="bw-os2", command="cp a.webp src/dirdecl/x.webp"),
            dirty=["src/dirdecl/x.webp"])
    seed("bw-os3")
    _expect("co3 ALLOW: an exempt path stays silent", "silent",
            payload("Bash", sid="bw-os3", command="cp a.md notes/x.md"),
            dirty=["notes/x.md"])
    seed("bw-os4")
    _expect("co4 ALLOW: a read-only command is not the author of new dirt",
            "silent", payload("Bash", sid="bw-os4", command="ls -la"),
            dirty=["public/y.webp"])

    # (e) two new files → one warn naming both; disabled config → silent
    s = "bw-e"
    seed(s)
    _e_ok, _e_got = _harness.attempt(M.decide, payload("Bash", sid=s), cfg=cfg,
                                     state_dir=sd,
                                     dirty=["src/one.py", "src/two.py"])
    verdict, detail = _e_got if _e_ok else ("EXC", str(_e_got))
    check("e1 one warning names every new file",
          verdict == "warn" and "src/one.py" in detail and "src/two.py" in detail,
          repr((verdict, detail)))
    cfg_off = _config._deep_merge(_config.DEFAULTS,
                                  {"bashWriteCheck": {"enabled": False}})
    _expect("e2 disabled config silent", "silent",
          payload("Bash", sid="bw-e2"), dirty=["src/x.ts"], use_cfg=cfg_off)

    # (m) A2 (v0.36): pre-existing dirt is the session's BASELINE, not the first
    # command's crime. On the first Bash pass of a session the guard cannot know
    # which dirty paths predate the command, so it seeds seenDirty silently and
    # only attributes dirt that appears AFTER that (live find: a real repo's
    # standing dirty files were all blamed on the session's first command).
    s = "bw-m1"
    _expect("m1 first pass: a pre-existing dirty source file is baseline, silent",
          "silent", payload("Bash", sid=s), dirty=["src/preexisting.ts"])
    _expect("m2 a NEW dirty file on a later pass is attributed and warned", "warn",
          payload("Bash", sid=s), dirty=["src/preexisting.ts", "src/fresh.ts"])
    s = "bw-m4"
    _expect("m4a an Edit-first session records through the edit branch", "record",
          payload("Edit", sid=s, file_path="src/tool-first.ts"))
    _expect("m4b ...and its first BASH pass still seeds the baseline silently - "
          "the flag lives in state, not in the state file's existence",
          "silent", payload("Bash", sid=s), dirty=["src/left-by-others.ts"])
    _expect("m4c ...while dirt after the baseline is still caught", "warn",
          payload("Bash", sid=s),
          dirty=["src/left-by-others.ts", "src/mine.ts"])

    # (j) the append-only journal. guard-edits REFUSES an edit tool here; a shell
    # write is the same act through the door that cannot be locked, so the only
    # honest thing left is to say it happened.
    for _sid in ("bw-j1", "bw-j4", "bw-j5"):
        seed(_sid)
    _j_ok, _j_got = _harness.attempt(
        M.decide, payload("Bash", sid="bw-j1"), cfg=cfg, state_dir=sd,
        dirty=["docs/audit/journal/2026-08.a.jsonl"])
    verdict, detail = _j_got if _j_ok else ("EXC", str(_j_got))
    check("j1 a shell write into the journal warns, and names the command that "
          "checks the chain",
          verdict == "warn" and "append-only audit journal" in detail
          and "audit-journal.py verify" in detail, repr((verdict, detail)))
    # The journal lives under docs/audit/, which is EXEMPT from the plan gate on
    # purpose — so a check that ran after the exempt globs would see nothing at all.
    check("j2 (and it really is inside an exempt path, which is what makes the "
          "order load-bearing)",
          _config.matches_exempt("docs/audit/journal/2026-08.a.jsonl",
                                 _config.DEFAULTS["exemptGlobs"]))
    _expect("j3 the same file again is silent - one warning per file per session",
          "silent", payload("Bash", sid="bw-j1"),
          dirty=["docs/audit/journal/2026-08.a.jsonl"])
    # Two classes at once are two facts, and reporting one would leave the other
    # to be found later by someone with no idea what caused it.
    _j4_ok, _j4_got = _harness.attempt(
        M.decide, payload("Bash", sid="bw-j4"), cfg=cfg, state_dir=sd,
        dirty=["docs/audit/journal/2026-08.a.jsonl", "src/two-at-once.py"])
    verdict, detail = _j4_got if _j4_ok else ("EXC", str(_j4_got))
    check("j4 a journal write and an unplanned source write are both reported",
          verdict == "warn" and "audit journal" in detail
          and "src/two-at-once.py" in detail, repr((verdict, detail)))
    _expect("j5 a neighbour whose name merely starts the same is ordinary work",
          "silent", payload("Bash", sid="bw-j5"),
          dirty=["docs/audit/journal-notes/why.md"])

    # (k) The plugin's OWN journal append lands in git status too, and it
    # used to be blamed on the next shell command -- journal-writes appends a
    # row at PostToolUse, the journal file goes dirty, and the next Bash pass
    # reported "That shell command wrote into the append-only audit journal"
    # about a write the plugin itself made. The fix is a sidecar with ONE
    # writer (journal-writes), read here; k1 drives the REAL writer so the two
    # sides cannot drift about where the sidecar lives.
    # `os.path.dirname(os.path.abspath(__file__))` meant "the hooks directory"
    # while this case sat inside a hook; from `tests/` it names `tests/`, and the
    # load would die on a file that is not there. Spelled off `_harness.HOOKS_DIR`
    # so it keeps driving the REAL writer - which is the whole point of k1: the
    # two sides must not be able to drift about where the sidecar lives.
    # `cache=False` keeps the fresh module object the importlib form built.
    _jw = _loader.load(os.path.join(_harness.HOOKS_DIR, "journal-writes.py"),
                       modname="journal_writes_for_k", cache=False)
    kproj = tmp / "ff3"
    (kproj / "docs" / "audit").mkdir(parents=True, exist_ok=True)
    (kproj / "docs" / "audit" / "audit-plan.json").write_text(
        '{"meta":{"version":3}}', encoding="utf-8")
    ksd = kproj / ".claude" / "state"
    kcfg = _config._deep_merge(_config.DEFAULTS, {})
    # k1 and k2 are about the hook's OWN append, which it makes only when the
    # project records each call. The guard itself is judged on the default.
    kcfg_rec = _config._deep_merge(kcfg, {"journal": {"enabled": True}})
    ksid = "bw-k1"
    kdata = {"tool_name": "Edit", "session_id": ksid,
             "tool_input": {"file_path": "docs/audit/audit-plan.json",
                            "new_string": "x"},
             "cwd": str(kproj)}
    os.environ["CLAUDE_PROJECT_DIR"] = str(kproj)
    try:
        for _sid in (ksid, "bw-k2", "bw-k4"):
            seed(_sid, use_cfg=kcfg, state_dir=ksd, cwd=kproj)
        _jmod = _config._load_journal_lib()
        _entries = _jw.post_entries(kdata, cfg=kcfg_rec, root=str(kproj))
        _written = []
        for _e in _entries:
            _p = _jmod.append(str(kproj), _e, config=kcfg_rec)
            if _p:
                # exactly the wiring journal-writes' main() performs after a
                # successful append; getattr so the RED run (before the
                # sidecar exists) fails the case instead of crashing the suite
                getattr(_jw, "record_plugin_write",
                        lambda *a: None)(str(kproj), kcfg_rec, kdata, _p)
                _written.append(_p)
        _jrel = (_config.rel_path(kproj, _written[0]) if _written
                 else "append-failed")
        _kpayload = {"tool_name": "Bash", "tool_input": {"command": "x"},
                     "session_id": ksid, "cwd": str(kproj)}
        _k_ok, _k_got = _harness.attempt(M.decide, _kpayload, cfg=kcfg,
                                         state_dir=ksd, dirty=[_jrel])
        _v = _k_got[0] if _k_ok else _k_got
        check("k1 the plugin's own journal append is SILENT on the next "
              "Bash pass - the sidecar names it, so the shell is not blamed "
              "for it (got %s for %s)" % (_v, _jrel),
              bool(_written) and _v == "silent")
        # A journal write the sidecar does NOT name is still the guard's
        # business: that is the sed-shaped write the template exists for.
        _v2, _d2 = M.decide({"tool_name": "Bash",
                             "tool_input": {"command": "x"},
                             "session_id": "bw-k2", "cwd": str(kproj)},
                            cfg=kcfg, state_dir=ksd, dirty=[_jrel])
        check("k2 a session WITHOUT a sidecar entry still warns about the "
              "same journal file - the guard's purpose survives the fix",
              _v2 == "warn" and "append-only audit journal" in _d2,
              repr((_v2, _d2)))
        check("k3 the journal warning tells the reader how to read a clean "
              "verify: a fresh chained row was likely the plugin itself",
              "likely the plugin itself" in M.JOURNAL_TEMPLATE)
        # The default twin: unset, the same edit appends one light row and
        # keeps no pre-image of the plan. That append dirties a journal file
        # too, so the hook has to claim it as it does a recorded one - the
        # session was seeded above, before the row existed.
        _k4 = {"tool_name": "Edit", "session_id": "bw-k4",
               "tool_input": dict(kdata["tool_input"]), "cwd": str(kproj)}
        _jw.pre_cache(_k4, cfg=kcfg, root=str(kproj))
        _k4_slot = "journal-preimage-%s." % _config.writer_key(_k4)
        _k4_slots = sorted(n for n in (os.listdir(str(ksd))
                                       if ksd.is_dir() else [])
                           if n.startswith(_k4_slot))
        _k4_rows = _jw.post_entries(_k4, cfg=kcfg, root=str(kproj))
        _k4_paths = [_jmod.append(str(kproj), _e, config=kcfg)
                     for _e in _k4_rows]
        for _p in _k4_paths:
            if _p:
                _jw.record_plugin_write(str(kproj), kcfg, _k4, _p)
        _k4_rels = [_config.rel_path(kproj, _p) for _p in _k4_paths if _p]
        _k4_shapes = [(_e.get("action"), (_e.get("details") or {}).get("mode"))
                      for _e in _k4_rows]
        _k4_got = M.decide({"tool_name": "Bash",
                            "tool_input": {"command": "x"},
                            "session_id": "bw-k4", "cwd": str(kproj)},
                           cfg=kcfg, state_dir=ksd, dirty=_k4_rels)
        check("k4 under the default configuration the same edit appends one "
              "light row and keeps no pre-image, and the claim on that append "
              "keeps the next Bash pass silent about it: %r / pre-images %r / "
              "%r / %r" % (_k4_shapes, _k4_slots, _k4_rels, _k4_got),
              _k4_shapes == [("manifest.edit", "light")] and _k4_slots == []
              and len(_k4_rels) == 1
              and M._plugin_wrote(ksd, "bw-k4") == set(_k4_rels)
              and _k4_got[0] == "silent")
    finally:
        os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)

    # (pw) THE PANEL IS THE PLUGIN'S OTHER JOURNAL WRITER, and the guard
    # could not name it. The panel server is a detached process this plugin
    # launched and invites every user to run; it appends rows of its own, and the
    # per-session sidecar the (k) group covers can never name them, because the
    # operator's session did not make them. So the guard reported the panel's row
    # as a shell write into the append-only audit trail - with a chain that
    # verified clean behind it, which is the worst shape of wrong answer: nothing
    # is broken and only a manual check can say so.
    #
    # DRIVEN THROUGH THE REAL PANEL WRITER, for (k)'s reason: the key the panel
    # writes and the key this guard reads are two literals in two files that a
    # hook may not share (no `scripts/` import), so a case that planted the
    # sidecar by hand would pin the guard against itself.
    pproj = tmp / "panelwriter"
    (pproj / "docs" / "audit").mkdir(parents=True, exist_ok=True)
    plant_plan(pproj)
    psd = pproj / ".claude" / "state"
    pcfg = _config._deep_merge(_config.DEFAULTS, {})
    os.environ["CLAUDE_PROJECT_DIR"] = str(pproj)
    _pw_detail = ""
    _pw_silent = _pw_other = _pw_both = False
    try:
        for _sid in ("bw-pw1", "bw-pw2"):
            seed(_sid, use_cfg=pcfg, state_dir=psd, cwd=pproj)
        _pres = _panel_write._journal(str(pproj), _panel_write.read_config(
            str(pproj)), "config.write", ".claude/audit.config.json",
            [{"target": "config", "field": "trivialLineThreshold",
              "from": 40, "to": 41}])
        _pjrows = _config._load_journal_lib().read_all(str(pproj), pcfg)
        _pjrel = ("docs/audit/journal/%s" % _pjrows[-1]["_file"]) if _pjrows else None
        _pdata = {"tool_name": "Bash", "tool_input": {"command": "x"},
                  "session_id": "bw-pw1", "cwd": str(pproj)}
        _pv, _pd = M.decide(_pdata, cfg=pcfg, state_dir=psd, dirty=[_pjrel])
        _pw_silent = (_pres.get("journaled") is True and _pjrel is not None
                      and _pv == "silent")
        _pw_detail = "journaled=%r rel=%r verdict=%r %r" % (
            _pres, _pjrel, _pv, _pd)
        # SECOND DIRECTION, and the one that disappears if the reader is loosened
        # into "anything in the journal directory came from the plugin": a journal
        # file NOTHING claims is the `sed`-shaped write the template exists for.
        # The claim file is sitting right there while this runs.
        _pother = "docs/audit/journal/2026-08.deadbeefdeadbeef.jsonl"
        _pv2, _pd2 = M.decide({"tool_name": "Bash", "tool_input": {"command": "x"},
                               "session_id": "bw-pw2", "cwd": str(pproj)},
                              cfg=pcfg, state_dir=psd, dirty=[_pother])
        _pw_other = _pv2 == "warn" and "append-only audit journal" in _pd2
        # BOTH SLOTS, not one instead of the other: a reader that swapped the
        # session's key for the panel's would pass every case above.
        _jw2 = _loader.load(os.path.join(_harness.HOOKS_DIR, "journal-writes.py"),
                            modname="journal_writes_for_pw", cache=False)
        _jw2.record_plugin_write(str(pproj), pcfg,
                                 {"session_id": "bw-pw1"}, _pother)
        _pset = M._plugin_wrote(psd, "bw-pw1")
        _pw_both = _pjrel in _pset and _pother in _pset
        _pw_detail += " | set=%r" % (sorted(_pset),)
    except Exception as exc:  # pragma: no cover
        _pw_detail = "panel-writer integration error: %s" % exc
    finally:
        os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
    check("pw1 a row the PANEL appended is silent on the next Bash pass of a "
          "session that never wrote it - the panel leaves its own claim and the "
          "guard subtracts it", _pw_silent, _pw_detail)
    check("pw2 ...while a journal file no writer claims still warns, with the "
          "panel's claim file present - the guard's purpose survives the fix",
          _pw_other, _pw_detail)
    check("pw3 ...and the session's slot and the panel's are BOTH read: one "
          "replacing the other would satisfy pw1 and pw2 and lose the case the "
          "(k) group is about", _pw_both, _pw_detail)

    # (cw) THE PLUGIN'S OWN CLI SCRIPTS ARE THE WRITER THIS GUARD WENT ON
    # FLAGGING. Reported from a live project: the state commit ran, the
    # journal file it appended to went dirty, and the NEXT Bash command drew "that
    # shell command wrote into the append-only audit journal ... an edit tool would
    # have been REFUSED here" - while `audit-journal.py verify` reported the chain
    # clean behind it. The plugin warned about itself, on a path it owns.
    #
    # NEITHER EXISTING SLOT COULD NAME IT. The session's slot is written by the
    # journal-writes HOOK under a session id, and a script invoked from Bash is
    # handed no session id at all; the panel's slot belongs to a detached server
    # that did not make this write. So the fix is a third fixed key and NOT a path
    # exemption - exempting the journal directory would delete the guard, which is
    # what cw2 is here to keep true.
    #
    # DRIVEN THROUGH THE REAL CLI, for (k)'s and (pw)'s reason: `CLI_WRITER` here
    # and `_journal_io.CLI_JOURNAL_WRITER` are two literals in two files a hook may
    # not share an import with, so a case that planted the sidecar by hand would
    # pin the guard against itself and go on passing after either side drifted.
    _ctw = _loader.load_script("commit-task-work.py",
                               modname="commit_task_work_for_cw", cache=False)
    cwproj = tmp / "cliwriter"
    (cwproj / "docs" / "audit").mkdir(parents=True, exist_ok=True)
    plant_plan(cwproj)
    cwsd = cwproj / ".claude" / "state"
    cwcfg = _config._deep_merge(_config.DEFAULTS, {})
    os.environ["CLAUDE_PROJECT_DIR"] = str(cwproj)
    _cw_detail = ""
    _cw_silent = _cw_other = _cw_every = False
    try:
        for _sid in ("bw-cw1", "bw-cw2"):
            seed(_sid, use_cfg=cwcfg, state_dir=cwsd, cwd=cwproj)
        _cwpath = _ctw.record_state_row(str(cwproj), "P1", "a" * 40,
                                        config=cwcfg)
        _cwrel = _config.rel_path(cwproj, _cwpath) if _cwpath else None
        _cwv, _cwd = M.decide({"tool_name": "Bash", "tool_input": {"command": "x"},
                               "session_id": "bw-cw1", "cwd": str(cwproj)},
                              cfg=cwcfg, state_dir=cwsd, dirty=[_cwrel])
        _cw_silent = bool(_cwpath) and _cwrel is not None and _cwv == "silent"
        _cw_detail = "wrote=%r rel=%r verdict=%r %r" % (_cwpath, _cwrel, _cwv, _cwd)
        # SECOND DIRECTION, and the one a path exemption would have destroyed: a
        # journal file NOTHING claims is the `sed`-shaped write this template
        # exists for. The CLI's claim file is sitting right there while this runs.
        _cwother = "docs/audit/journal/2026-08.0badc0de0badc0de.jsonl"
        _cwv2, _cwd2 = M.decide({"tool_name": "Bash",
                                 "tool_input": {"command": "x"},
                                 "session_id": "bw-cw2", "cwd": str(cwproj)},
                                cfg=cwcfg, state_dir=cwsd, dirty=[_cwother])
        _cw_other = _cwv2 == "warn" and "append-only audit journal" in _cwd2
        # EVERY SLOT, not one instead of another: a reader that swapped the panel's
        # key for the CLI's would satisfy cw1 and cw2 and silently drop the panel's
        # own claim, and one that swapped the session's key would drop the session
        # hook's sidecar claim. Each claim is left by the REAL function that files
        # it for that writer, on a path of its own, so the three cannot collapse
        # into one row's file.
        _jw3 = _loader.load(os.path.join(_harness.HOOKS_DIR, "journal-writes.py"),
                            modname="journal_writes_for_cw", cache=False)
        _cwsess = str(cwproj / "docs" / "audit" / "journal" / "2026-08.sess.jsonl")
        _cwpanel = str(cwproj / "docs" / "audit" / "journal" / "2026-08.pane.jsonl")
        _jw3.record_plugin_write(str(cwproj), cwcfg,
                                 {"session_id": "bw-cw1"}, _cwsess)
        _panel_write._claim_panel_write(_config._load_journal_lib(),
                                        str(cwproj), cwcfg, _cwpanel)
        _cwset = M._plugin_wrote(cwsd, "bw-cw1")
        _cw_every = (_cwrel in _cwset
                     and _config.rel_path(cwproj, _cwsess) in _cwset
                     and _config.rel_path(cwproj, _cwpanel) in _cwset)
        _cw_detail += " | set=%r" % (sorted(_cwset),)
    except Exception as exc:  # pragma: no cover
        _cw_detail = "cli-writer integration error: %s" % exc
    finally:
        os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
    check("cw1 a row a plugin CLI appended is SILENT on the next Bash pass - "
          "`commit-task-work.py --state` leaves its own claim through "
          "`_journal_io.append_from_cli`, and the guard subtracts it",
          _cw_silent, _cw_detail)
    check("cw2 ...while a journal file no writer claims still warns, with the "
          "CLI's claim file present - a path exemption would have passed cw1 by "
          "deleting the guard, and this is what says it did not",
          _cw_other, _cw_detail)
    check("cw3 ...and the session's slot, the panel's and the CLI's are ALL "
          "read: any one replacing another would satisfy cw1 and cw2 and lose a "
          "fault the (k) or (pw) group is about", _cw_every, _cw_detail)
    check("cw4 the journal notice offers the case that actually fired - a "
          "plugin script the reader ran via Bash - and not only a panel save",
          "a plugin script you ran via Bash" in M.JOURNAL_TEMPLATE,
          M.JOURNAL_TEMPLATE)

    # (f) REAL git integration: init a repo, dirty it, no `dirty` injection
    s = "bw-f"
    _detail_f = ""
    gitrepo = tmp / "repo"
    (gitrepo / "src").mkdir(parents=True, exist_ok=True)
    plant_plan(gitrepo)
    os.environ["CLAUDE_PROJECT_DIR"] = str(gitrepo)
    try:
        _harness.git(str(gitrepo), "init", "-q", prefix=("git",), timeout=10)
        # baseline pass BEFORE the shell write exists (real git, no injection)
        M.decide({"tool_name": "Bash", "tool_input": {"command": "x"},
                  "session_id": s, "cwd": str(gitrepo)}, cfg=cfg, state_dir=sd)
        (gitrepo / "src" / "made-by-shell.go").write_text("package x\n",
                                                          encoding="utf-8")
        data = {"tool_name": "Bash", "tool_input": {"command": "x"},
                "session_id": s, "cwd": str(gitrepo)}
        verdict, detail = M.decide(data, cfg=cfg, state_dir=sd)
        ok = verdict == "warn" and "src/made-by-shell.go" in detail
    except Exception as exc:  # pragma: no cover
        ok = False
        _detail_f = "git integration error: %s" % exc
    finally:
        os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
    check("f1 real git status detects the shell write", ok, _detail_f)

    # (fl) A shell write to a manifest path held by another LIVE session. Through
    # Edit this is denied by require-plan; through `sed -i` it lands, and the only
    # honest thing left is to say who it landed on top of. Previously invisible
    # twice over: manifest_rel was skipped outright, and .json is not a source ext.
    import platform as _pf
    _detail_l = ""
    lockrepo = tmp / "lockrepo"
    (lockrepo / "audit" / "phases").mkdir(parents=True, exist_ok=True)
    os.environ["CLAUDE_PROJECT_DIR"] = str(lockrepo)
    cfg_lock = _config._deep_merge(_config.DEFAULTS,
                                   {"manifestPath": "audit/plan.json"})
    try:
        _harness.git(str(lockrepo), "init", "-q", prefix=("git",), timeout=10)
        lockdir = _config._load_lock_lib().lock_dir(str(lockrepo))
        os.makedirs(lockdir, exist_ok=True)
        with open(os.path.join(lockdir, "phase-P1.lock"), "w",
                  encoding="utf-8") as fh:
            json.dump({"hostname": _pf.node(), "pid": os.getpid(),
                       "sessionId": "sess-A", "note": "phase P1",
                       "startedAt": _config.utc_stamp()}, fh)
        # baseline passes BEFORE the shard write exists (real git, no injection)
        for _sid in ("sess-B", "sess-B2"):
            M.decide({"tool_name": "Bash", "tool_input": {"command": "x"},
                      "session_id": _sid, "cwd": str(lockrepo)},
                     cfg=cfg_lock, state_dir=sd)
        (lockrepo / "audit" / "phases" / "P1.json").write_text(
            '{"id":"P1"}\n', encoding="utf-8")
        data = {"tool_name": "Bash", "tool_input": {"command": "sed -i ..."},
                "session_id": "sess-B", "cwd": str(lockrepo)}
        verdict, detail = M.decide(data, cfg=cfg_lock, state_dir=sd)
        ok_l = (verdict == "warn" and "audit/phases/P1.json" in detail
                and "sess-A" in detail and "ANOTHER LIVE SESSION" in detail)
        # And the same write by the HOLDER is not a warning.
        with open(os.path.join(lockdir, "phase-P1.lock"), "r+",
                  encoding="utf-8") as fh:
            info = json.load(fh)
            info["sessionId"] = "sess-B"
            fh.seek(0), fh.truncate()
            json.dump(info, fh)
        data2 = {"tool_name": "Bash", "tool_input": {"command": "sed -i ..."},
                 "session_id": "sess-B2", "cwd": str(lockrepo)}
        v2, _ = M.decide(data2, cfg=cfg_lock, state_dir=sd)
        ok_own = v2 == "warn"          # sess-B2 is not the holder either
        data3 = {"tool_name": "Bash", "tool_input": {"command": "sed -i ..."},
                 "session_id": "sess-B", "cwd": str(lockrepo)}
        v3, _ = M.decide(data3, cfg=cfg_lock, state_dir=sd)
        ok_own = ok_own and v3 == "silent"
    except Exception as exc:  # pragma: no cover
        ok_l = ok_own = False
        _detail_l = "lock integration error: %s" % exc
    finally:
        os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
    check("fl1 a shell write onto another live session's shard is surfaced",
          ok_l, _detail_l)
    check("fl2 and the lock's own holder is not warned about its own write",
          ok_own, _detail_l)
    check("fl3 the lock notice does not steer to the Edit/Write tools",
          ok_l and "Edit/Write" not in detail, detail if ok_l else _detail_l)

    # (g) non-git directory → silent
    _expect("g1 non-git dir silent", "silent",
          payload("Bash", sid="bw-g"))

    # (h) NESTED gitRoot: project dir is NOT git, git repo is in a subdir.
    # With gitRoot config the guard runs git there and reports project-relative.
    _detail_h = ""
    ok_h2 = False
    proj = tmp / "proj"
    sub = proj / "sub"
    (sub / "src").mkdir(parents=True, exist_ok=True)
    plant_plan(proj)
    os.environ["CLAUDE_PROJECT_DIR"] = str(proj)
    cfg_nested = _config._deep_merge(_config.DEFAULTS, {"gitRoot": "sub"})
    try:
        _harness.git(str(sub), "init", "-q", prefix=("git",), timeout=10)
        # baseline pass BEFORE the shell write exists (real git, no injection)
        M.decide({"tool_name": "Bash", "tool_input": {"command": "x"},
                  "session_id": "bw-h", "cwd": str(proj)},
                 cfg=cfg_nested, state_dir=sd)
        (sub / "src" / "shellmade.ts").write_text("export const x=1\n",
                                                  encoding="utf-8")
        data = {"tool_name": "Bash", "tool_input": {"command": "x"},
                "session_id": "bw-h", "cwd": str(proj)}
        verdict, detail = M.decide(data, cfg=cfg_nested, state_dir=sd)
        # project-relative path is gitRoot-prefixed: sub/src/shellmade.ts
        ok = verdict == "warn" and "sub/src/shellmade.ts" in detail
        # This asks git which tree a command ran in, from the command's own cwd,
        # and `gitRoot` is what that REFINES rather than replaces. h1 covers the
        # cwd git cannot answer for at all (the project dir is not a repo, so the
        # declaration stands); this covers the cwd it CAN answer for - a
        # subdirectory of the declared git root - where the answer must come back
        # as the watched tree and the monorepo write must still be reported.
        M.decide({"tool_name": "Bash", "tool_input": {"command": "x"},
                  "session_id": "bw-h2", "cwd": str(sub / "src")},
                 cfg=cfg_nested, state_dir=sd)
        (sub / "src" / "deeper.ts").write_text("export const d=1\n",
                                               encoding="utf-8")
        _vh2, _dh2 = M.decide({"tool_name": "Bash",
                               "tool_input": {"command": "x"},
                               "session_id": "bw-h2",
                               "cwd": str(sub / "src")},
                              cfg=cfg_nested, state_dir=sd)
        ok_h2 = _vh2 == "warn" and "sub/src/deeper.ts" in _dh2
    except Exception as exc:  # pragma: no cover
        ok = ok_h2 = False
        _detail_h = "nested git integration error: %s" % exc
    finally:
        os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
    check("h1 nested gitRoot: git runs in subdir, path project-relative",
          ok, _detail_h)
    check("h2 ...and a command run INSIDE that git root is recognised as the "
          "watched tree, so the monorepo write is still reported - gitRoot is "
          "refined by git's answer, never replaced by it", ok_h2, _detail_h)

    # (wt) WHICH TREE DID THE COMMAND RUN IN. `_config.repo_root` answers
    # where the CONFIG lives, and CLAUDE_PROJECT_DIR wins there on purpose - a
    # worktree should not need its own copy of the project's config. It stays
    # pinned to the primary checkout while an agent works inside a git worktree,
    # so `git status` ran in one tree while the command ran in another and that
    # tree's dirt was handed to this command. Reported live: a read-only sweep in
    # an agent worktree was told it had modified source files a parallel session
    # was editing in the primary checkout - clean in the worktree, dirty in the
    # primary tree.
    #
    # TWO REAL TREES, not an injected `dirty` list and not a stubbed
    # `command_tree`. The whole question is what git says about a linked worktree,
    # and a fake here would encode the assumption under test instead of checking
    # it. Paths are compared by BASENAME and by phrase, never byte for byte:
    # `--show-toplevel` answers with forward slashes on Windows while `str(Path)`
    # does not, and CI runs both platforms.
    _detail_wt = ""
    _wt_ok = _wt_named = _wt_own = _wt_once = _wt_ro = _wt_sep = False
    _cd_out = _cd_in = _cd_blind = _cd_sub = _cd_arg = False
    _cd_literal_ok = False
    _cd_literals = []
    wta = tmp / "wt-primary"
    (wta / "src").mkdir(parents=True, exist_ok=True)
    plant_plan(wta)
    wtb = tmp / "wt-linked"
    wtsep = tmp / "wt-separate"
    wtsd = wta / ".claude" / "state"
    os.environ["CLAUDE_PROJECT_DIR"] = str(wta)
    try:
        _harness.git(str(wta), "init", "-q", prefix=("git",), timeout=20)
        _harness.git(str(wta), "-c", "user.email=t@t.t", "-c", "user.name=t",
                     "commit", "-q", "--allow-empty", "-m", "base",
                     prefix=("git",), timeout=20)
        _harness.git(str(wta), "worktree", "add", "-q", str(wtb), "-b",
                     "wt-phase", prefix=("git",), timeout=30)
        wtsep.mkdir(parents=True, exist_ok=True)
        _harness.git(str(wtsep), "init", "-q", prefix=("git",), timeout=20)

        # THE `cd` TARGETS ARE RELATIVE, AND SPELLED WITH FORWARD SLASHES.
        # These cases used to paste the fixture's ABSOLUTE path into the command
        # text, which smuggled two properties of the machine's temp directory
        # into the thing under test, and on the windows leg both bit at once.
        # The guard tokenizes with `shlex(posix=True)`, where a backslash is an
        # ESCAPE - so a native windows path arrives with its separators eaten -
        # and that runner's temp directory is `...\RUNNER~1\...`, whose `~` is
        # one of `_UNRESOLVED_MARKS`. wt7 and wt9 therefore both took the
        # "cannot tell where to" branch: wt7 asserting the wrong withdrawal, wt9
        # asserting no withdrawal at all. wt10 went GREEN through that same
        # wrong branch, which is worse, because its assertion never named which
        # withdrawal it expected - it is tightened below for exactly that.
        #
        # A relative literal is a literal path, which is all the branch under
        # test asks for, and it is the same string on both platforms. Forward
        # slashes because the payload this hook reads carries a BASH command
        # line on every platform, and that is how one spells a path.
        _to_linked = os.path.relpath(str(wtb), str(wta)).replace(os.sep, "/")
        _to_inside = os.path.relpath(str(wta / "src"),
                                     str(wta)).replace(os.sep, "/")
        _cd_literals = [_to_linked, _to_inside]
        _cd_literal_ok = not any(
            mark in literal
            for literal in _cd_literals
            for mark in tuple(M._UNRESOLVED_MARKS) + ("\\",))

        def _wt(sid, cwd, command="python3 tools/gen.py"):
            return M.decide({"tool_name": "Bash",
                             "tool_input": {"command": command},
                             "session_id": sid, "cwd": str(cwd)},
                            cfg=cfg, state_dir=wtsd)

        # baseline from the watched tree, while it is still clean of source
        _wt("bw-wt", wta)
        # a parallel session dirties the WATCHED tree, and the linked worktree
        # stays clean - which is the shape that was verified in the report
        (wta / "src" / "theirs.ts").write_text("export const x=1\n",
                                               encoding="utf-8")
        _v, _d = _wt("bw-wt", wtb)
        # Counted, not merely absent: the pre-fix notice names the path exactly
        # once, so zero occurrences is the discriminating measurement.
        _wt_ok = (_v == "warn" and _d.count("src/theirs.ts") == 0
                  and "cannot say what the command wrote" in _d)
        _wt_named = (os.path.basename(str(wtb)) in _d
                     and "linked worktree of the same repository" in _d)
        _v1b, _d1b = _wt("bw-wt", wtb)
        # The REASON, not just the verdict: a repeat pass is silent on the
        # pre-fix hook too (the path had already been warned about), so
        # `== "silent"` alone passed with the fix removed.
        _wt_once = _v1b == "silent" and "already said" in _d1b
        # THE OTHER DIRECTION, and it is the one that looks vacuous: a fix that
        # decided EVERY command ran elsewhere would pass the three above and
        # retire the guard. The same dirt, seen from the watched tree, is still
        # reported by name.
        _wt("bw-wt2", wta)
        (wta / "src" / "mine.ts").write_text("export const y=1\n",
                                             encoding="utf-8")
        _v2, _d2 = _wt("bw-wt2", wta)
        _wt_own = _v2 == "warn" and "src/mine.ts" in _d2
        # A read-only command from another tree costs neither a notice nor the
        # `git rev-parse` behind one: the proof about the OPERATION answers first,
        # which is what keeps an ordinary sweep in a worktree quiet.
        _wt("bw-wt3", wta)
        (wta / "src" / "third.ts").write_text("export const z=1\n",
                                              encoding="utf-8")
        _v3, _d3 = _wt("bw-wt3", wtb, command="grep -rn theirs src")
        _wt_ro = _v3 == "silent" and "read-only command" in _d3
        # ...and a checkout that is not a worktree of this repository is named as
        # what it is. Without this the phrase could be hard-coded and nobody
        # would know which branch produced it.
        _wt("bw-wt4", wta)
        _v4, _d4 = _wt("bw-wt4", wtsep)
        _wt_sep = _v4 == "warn" and "separate git repository" in _d4
        # THE PAYLOAD'S cwd IS THE SESSION'S DIRECTORY, NOT THE SHELL'S.
        # `command_tree` reads it and short-circuits on an equal path without
        # asking git at all, so a command that walks into another tree INSIDE ONE
        # CALL - `cd <worktree> && <writer>` - is placed in the watched tree and
        # handed its dirt. Observed in this repository: an agent's Bash calls all
        # start in the primary checkout (the harness resets the shell's directory
        # between calls), and reaching a phase worktree therefore means a `cd` in
        # front of every command. wt1 above covers the session that IS in the
        # worktree; nothing covered the session that only goes there.
        _wt("bw-cd", wta)
        (wta / "src" / "walked.ts").write_text("export const w=1\n",
                                               encoding="utf-8")
        _v5, _d5 = _wt("bw-cd", wta,
                       command="cd %s && python3 tools/gen.py" % (_to_linked,))
        # The FINDING survives and only the AUTHORSHIP claim goes: the file is
        # still named, so this is not the guard going quiet. Counted rather than
        # found - the pre-fix notice names the path exactly once too, so presence
        # cannot tell the two versions apart, and the phrase is what does.
        _cd_out = (_v5 == "warn" and _d5.count("src/walked.ts") == 1
                   and "CANNOT say the command wrote them" in _d5
                   and "not the tree this guard watches" in _d5)
        # ...and a target the payload cannot resolve to a directory - an
        # expansion, a substitution, a bare `cd` - is not guessed at. Without
        # this case the resolvable branch alone could be shipped and every
        # `cd "$WT" && …` would keep inheriting the blame.
        _wt("bw-cdx", wta)
        (wta / "src" / "expanded.ts").write_text("export const e=1\n",
                                                 encoding="utf-8")
        _v6, _d6 = _wt("bw-cdx", wta,
                       command='cd "$PHASE_WT" && python3 tools/gen.py')
        _cd_blind = (_v6 == "warn" and _d6.count("src/expanded.ts") == 1
                     and "CANNOT say the command wrote them" in _d6
                     and "cannot tell where to" in _d6)
        # THE OTHER DIRECTION, and it is the one that looks vacuous: a fix that
        # withdrew the claim from every command carrying a `cd` would pass both
        # cases above and retire the guard for the commonest shape there is. A
        # `cd` INTO the watched tree leaves the shell in it, so the plain claim
        # stands.
        _wt("bw-cdin", wta)
        (wta / "src" / "stayed.ts").write_text("export const s=1\n",
                                               encoding="utf-8")
        _v7, _d7 = _wt("bw-cdin", wta,
                       command="cd %s && python3 tools/gen.py" % (_to_inside,))
        _cd_in = (_v7 == "warn" and "src/stayed.ts" in _d7
                  and "modified source file(s)" in _d7)
        # A subshell is the other spelling of the same walk, and the shell it
        # moves is the one the rest of the subshell runs in. The `(` has to leave
        # the segment with the assignments or the `cd` behind it is not the
        # command word and the walk goes unseen.
        _wt("bw-cdsub", wta)
        (wta / "src" / "subshell.ts").write_text("export const q=1\n",
                                                 encoding="utf-8")
        _v8, _d8 = _wt("bw-cdsub", wta,
                       command="(cd %s && python3 tools/gen.py)"
                               % (_to_linked,))
        # NAMES THE WITHDRAWAL, not merely that one happened. Without the second
        # phrase this case passed on the windows leg through the "cannot tell
        # where to" branch, which is the branch wt8 exists for - so the `(`
        # handling it is here to prove went untested on the platform that had
        # never seen it.
        _cd_sub = (_v8 == "warn" and _d8.count("src/subshell.ts") == 1
                   and "CANNOT say the command wrote them" in _d8
                   and "not the tree this guard watches" in _d8)
        # THE NARROW OVER-FIRE, which the two unconditional cases above miss: a
        # withdrawal that read EVERY command's first argument as a destination
        # would still be quiet for arguments inside the tree, so only a command
        # naming a path OUTSIDE it can tell that version apart. It carries no
        # `cd`, so the shell never moved and the plain claim stands.
        _wt("bw-cdarg", wta)
        (wta / "src" / "argonly.ts").write_text("export const a=1\n",
                                                encoding="utf-8")
        _v9, _d9 = _wt("bw-cdarg", wta,
                       command="python3 %s" % (wtb / "gen.py"))
        _cd_arg = (_v9 == "warn" and "src/argonly.ts" in _d9
                   and "modified source file(s)" in _d9)
    except Exception as exc:  # pragma: no cover
        _detail_wt = "worktree integration error: %s" % exc
    finally:
        os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
    check("wt1 THE REPORTED BUG: a command run in a linked worktree is not "
          "handed the watched tree's dirt - the notice names no path, because "
          "the guard never looked at the tree the command ran in",
          _wt_ok, _detail_wt)
    check("wt2 ...and it names BOTH trees plus how it knows, so the reader can "
          "act on it", _wt_named, _detail_wt)
    check("wt3 the plain claim survives for the tree the guard DOES watch - the "
          "second-direction case for wt1, which a fix that always cried "
          "'another tree' would fail", _wt_own, _detail_wt)
    check("wt4 the other-tree notice is said once per tree, not on every shell "
          "call from it", _wt_once, _detail_wt)
    check("wt5 a read-only command from another tree is absorbed by the "
          "operation proof before the tree question is ever asked",
          _wt_ro, _detail_wt)
    check("wt6 an unrelated checkout is called a separate repository, not a "
          "worktree - the branch `--git-common-dir` decides",
          _wt_sep, _detail_wt)
    check("wt7 a command that WALKS into another tree inside one call is "
          "not blamed for the watched tree's dirt either - the payload's cwd is "
          "the session's directory, not the shell's, so the `cd` is the evidence",
          _cd_out, _detail_wt)
    check("wt8 ...and a `cd` target the payload cannot resolve withdraws the "
          "claim rather than guessing a tree", _cd_blind, _detail_wt)
    check("wt9 the plain claim survives a `cd` INTO the watched tree - the "
          "second-direction case for wt7 and wt8, which a fix that withdrew on "
          "any `cd` would fail", _cd_in, _detail_wt)
    check("wt10 ...and a `cd` inside a SUBSHELL is the same walk - the `(` "
          "leaves the segment with the assignments, or the command word is a "
          "bracket and the walk goes unseen", _cd_sub, _detail_wt)
    check("wt11 a command that merely NAMES a path outside the watched tree "
          "moved no shell, so the plain claim stands - the case that separates "
          "the withdrawal from one that reads any argument as a destination",
          _cd_arg, _detail_wt)
    check("wt12 ...and the `cd` targets these cases hand the guard are literals "
          "it can actually RESOLVE: no `_UNRESOLVED_MARKS`, and no backslash for "
          "a posix tokenizer to read as an escape. THE CASE THAT NAMES THIS "
          "FAILURE INSTEAD OF LETTING wt7 AND wt9 CARRY IT - a fixture path is "
          "the machine's, not the subject's, and a `~` or a separator in one "
          "sends every case above down a branch none of them is about, where "
          "two go red for a reason no reader can see and one goes GREEN: %r"
          % (_cd_literals,), _cd_literal_ok, _detail_wt)

    # (ud) WHETHER A WORD NAMES A PLACE THIS PROCESS CAN FIND is one question,
    # and it now has one answer. `guard-secrets-read` asks it of a WRITE target
    # before grading plan coverage, this hook asks it of a `cd` target before
    # placing a command in a tree, and the secrets guard used to answer it by
    # resolving the word against the repository root - which put `$HOME/notes.py`
    # inside the tree and refused a file of that name. The set lives in `_config`
    # so the two cannot answer differently; these cases are what fails if a
    # future edit gives this file a private copy again.
    check("ur1 the marks come from `_config` and are not a second copy here - "
          "the identity, not an equal-looking tuple, because a copy that starts "
          "equal is exactly what drifts: %r"
          % (M._UNRESOLVED_MARKS,),
          M._UNRESOLVED_MARKS is _config.UNRESOLVED_MARKS)
    _ur_marked = ['cd "$PHASE_WT"', "cd ${PHASE_WT}", "cd $(cat where)",
                  "cd `cat where`", "cd ~/work", "cd /x/{a,b}", "cd /x/w*"]
    _ur_said = [cmd for cmd in _ur_marked
                if "cannot tell where to" not in (M.directory_change_basis(
                    cmd + " && python3 tools/gen.py", "/x", "/x") or "")]
    check("ur2 every spelling the SHELL resolves and the payload does not carry "
          "withdraws the claim rather than naming a tree - the brace and glob "
          "forms are the ones the old private set could not see: %r"
          % (_ur_said,), _ur_said == [])
    # THE OTHER DIRECTION, and it is the one a widening breaks: a predicate that
    # called every argument unresolvable would pass ud2 forever while retiring
    # wt7, wt9 and wt10 - the claim would be withdrawn from every command that
    # carries a `cd` at all, which is most of an agent's.
    check("ur3 ...while a literal target is still resolved and still placed: a "
          "`cd` OUT of the watched tree names where it went, and a `cd` INTO it "
          "withdraws nothing",
          "not the tree this guard watches" in (M.directory_change_basis(
              "cd /elsewhere && python3 tools/gen.py", "/x", "/x") or "")
          and M.directory_change_basis(
              "cd deeper && python3 tools/gen.py", "/x", "/x") is None)

    # (dn) `2>/dev/null` is the most ordinary read idiom there is, and the
    # blanket "any `>` is hostile" check read it as a write - which put
    # `cat x 2>/dev/null` back on the watched side and handed it the blame for a
    # second session's file. THIS IS THE CASE THE REPORT ASKED FOR: seed the
    # baseline, then let a file appear while `cat` runs, and expect nothing said.
    # It is spelled WITH the redirect on purpose - plain `cat` was already
    # covered by (rw), so a case without it would have been green from the start.
    s = "bw-dn"
    seed(s)
    _expect("dn1 `cat ... 2>/dev/null` is a read, so a file that appeared while "
            "it ran is not attributed to it", "silent",
            payload("Bash", sid=s, command="cat tools/where.py 2>/dev/null"),
            dirty=["src/second-session.ts"])
    # THE OTHER DIRECTION. Without it, deleting the `>` check entirely would pass
    # dn1: the exemption is for /dev/null, not for redirection.
    s = "bw-dn2"
    seed(s)
    _expect("dn2 ...while a redirect to a real FILE is still watched", "warn",
            payload("Bash", sid=s,
                    command="cat tools/where.py > src/second-session.ts"),
            dirty=["src/second-session.ts"])
    # A TAG PER FIXTURE, NAMING THE CONSTRUCT, not the loop index: an index
    # renumbers every fixture below an inserted one and a mutation row then still
    # resolves - to a different construct than it was written for. The family
    # carries a digit because `_harness.case_id()` is what makes an id
    # addressable at all, and a token with no digit is indistinguishable from an
    # English word.
    for _tag, _cmd, _want in DNP_CASES:
        check("dnp1-%s %r is %s" % (_tag, _cmd, "provably read-only" if _want
                                    else "watched"),
              M._command_is_read_only(_cmd) == _want)

    # (ex) `-exec` was a blanket write flag, so `find ... -exec cat {} +` - a
    # read - was unprovable and inherited the whole dirty set. What decides is
    # the command the clause runs.
    s = "bw-ex"
    seed(s)
    _expect("ex1 `find ... -exec cat {} +` is judged by the command it runs, "
            "which reads", "silent",
            payload("Bash", sid=s,
                    command="find plugins -name '*.py' -exec cat {} +"),
            dirty=["src/second-session.ts"])
    # THE OTHER DIRECTION: the same shape running a writer stays watched, so this
    # is not "-exec is fine now".
    s = "bw-ex2"
    seed(s)
    _expect("ex2 ...and the same shape running a WRITER is still watched",
            "warn",
            payload("Bash", sid=s,
                    command="find plugins -name '*.py' -exec cp {} /tmp +"),
            dirty=["src/second-session.ts"])
    for _tag, _cmd, _want in EXP_CASES:
        check("exp1-%s %r is %s" % (_tag, _cmd, "provably read-only" if _want
                                    else "watched"),
              M._command_is_read_only(_cmd) == _want)

    # (ko) KNOWN OPEN: a write spelled THROUGH a listed program's own
    # arguments or script, which `_command_is_read_only` absorbs rather than
    # watches - SECURITY.md names each of these as a decision, not an
    # oversight, and the watched twins alongside them are what keeps the gap
    # visible: closing one of these turns its row red without touching the
    # twin beside it.
    for _tag, _cmd, _want in KNOWN_OPEN_CASES:
        check("ko1-%s %r is %s" % (_tag, _cmd, "absorbed (KNOWN OPEN)" if _want
                                    else "watched"),
              M._command_is_read_only(_cmd) == _want)

    # (cd) THE STRUCTURAL HALF, not just the predicate: a `cd`-prefixed read must
    # stop inheriting dirt, and a `cd`-prefixed WRITE must keep being warned about.
    # Run through `decide` rather than the predicate alone, because the predicate
    # answering correctly and the verdict still landing is a real failure mode -
    # The absorb branch is what turns the answer into silence.
    s = "bw-cd"
    seed(s)
    _expect("cd1 `cd <dir> && grep` no longer inherits another writer's file",
            "silent",
            payload("Bash", sid=s, command="cd plugins && grep -rn foo ."),
            dirty=["src/second-session.ts"])
    s = "bw-cd2"
    seed(s)
    _expect("cd2 ...while `cd <dir> && rm` is still warned about", "warn",
            payload("Bash", sid=s, command="cd plugins && rm -rf src/gone.ts"),
            dirty=["src/second-session.ts"])
    for _tag, _cmd, _want in CD_CASES:
        check("cdp1-%s %r is %s" % (_tag, _cmd, "provably read-only" if _want
                                    else "watched"),
              M._command_is_read_only(_cmd) == _want)

    # (bg) A DETACHED JOB OF THIS SESSION. `_other_sessions` cannot see it - it skips
    # `mine` on purpose - so before this the dirt it made landed on whatever ran next.
    # The unit half first, because the recording rule has three branches and only one
    # of them is "note it".
    _bgs = {"bgLaunches": []}
    check("bg1 a backgrounded writer is recorded",
          M.record_background_launch(_bgs, {"command": "python3 tools/x.py",
                                            "run_in_background": True}, 1000.0)
          and len(_bgs["bgLaunches"]) == 1)
    # INDEXED THROUGH A SLICE, NOT `[0]`. Written with `[0]` this raised IndexError
    # under the mutation that stops recording, and a case that RAISES takes the whole
    # suite down before the later cases run - so the mutation read as survived by the
    # three cases that never executed. A case must be able to fail.
    check("bg2 ...by PROGRAM only, never the command text",
          [r["program"] for r in _bgs["bgLaunches"][:1]] == ["python3"]
          and "tools/x.py" not in json.dumps(_bgs["bgLaunches"]))
    # The two directions that must NOT record, so this is not "any Bash call".
    _fg = {"bgLaunches": []}
    check("bg3 a FOREGROUND writer is not recorded",
          M.record_background_launch(_fg, {"command": "python3 tools/x.py"}, 1000.0)
          is None and _fg["bgLaunches"] == [])
    _ro = {"bgLaunches": []}
    check("bg4 a backgrounded READ is not recorded - it cannot write later either",
          M.record_background_launch(_ro, {"command": "grep -rn x .",
                                           "run_in_background": True}, 1000.0)
          is None and _ro["bgLaunches"] == [])
    check("bg5 the basis is None with nothing recorded",
          M.background_basis({"bgLaunches": []}, 1000.0) is None)
    _basis = M.background_basis(_bgs, 1000.0 + 185)
    check("bg6 ...and names the count, the program and an age when there is one",
          _basis and "1 background job(s)" in _basis and "python3" in _basis
          and "3m ago" in _basis)
    # The cap keeps a long session's state bounded, and keeps the NEWEST.
    _many = {"bgLaunches": []}
    for _i in range(M._BG_LAUNCH_CAP + 5):
        M.record_background_launch(_many, {"command": "prog%d x" % _i,
                                           "run_in_background": True}, 1000.0 + _i)
    check("bg7 the launch list is capped and keeps the newest",
          len(_many["bgLaunches"]) == M._BG_LAUNCH_CAP
          and [r["program"] for r in _many["bgLaunches"][-1:]]
          == ["prog%d" % (M._BG_LAUNCH_CAP + 4)])

    # THE STRUCTURAL HALF: the verdict must drop the authorship claim, not go silent.
    s = "bw-bg"
    seed(s)
    _v_bg, _d_bg = M.decide(payload("Bash", sid=s,
                                    command="python3 tools/prove-gates.py",
                                    background=True),
                            cfg=cfg, state_dir=sd, dirty=[])
    _v_bg2, _d_bg2 = M.decide(payload("Bash", sid=s, command="python3 -c 'x'"),
                              cfg=cfg, state_dir=sd,
                              dirty=["src/second-session.ts"])
    check("bg8 after a background launch, a later command is still WARNED",
          _v_bg2 == "warn")
    check("bg9 ...but the authorship claim is dropped and the job is named",
          "CANNOT say the command wrote them" in _d_bg2
          and "background job(s)" in _d_bg2)
    # The other direction: no background launch -> the plain claim comes back. Without
    # this, deleting the whole feature would leave bg8/bg9 passing on a warn that was
    # always going to fire.
    s = "bw-bg2"
    seed(s)
    _v_p, _d_p = M.decide(payload("Bash", sid=s, command="python3 -c 'x'"),
                          cfg=cfg, state_dir=sd, dirty=["src/second-session.ts"])
    check("bg10 with no background launch the plain authorship claim is made",
          _v_p == "warn" and "background job(s)" not in _d_p
          and "modified source file(s)" in _d_p)

    # (bg11) A JOB THIS CALL JUST STARTED IS NOT THIS CALL'S ALIBI. The launch is
    # recorded before the tree is diffed - it has to be, because what it explains
    # is a LATER pass's dirt - and the same record was then read back into this
    # pass's own verdict. So a command that backgrounds a writer was told a
    # background job could not be ruled out, naming the job it had itself just
    # started. The `own` argument is what excludes it, and only it.
    _bg_own = {"bgLaunches": []}
    _row_own = M.record_background_launch(
        _bg_own, {"command": "python3 tools/x.py", "run_in_background": True},
        1000.0)
    check("bg11 the launch THIS call made is excluded from its own basis",
          _row_own is not None
          and M.background_basis(_bg_own, 1000.0, _row_own) is None
          and M.background_basis(_bg_own, 1000.0) is not None)
    _row_two = M.record_background_launch(
        _bg_own, {"command": "node build.js", "run_in_background": True},
        1000.0 + 60)
    _basis_own = M.background_basis(_bg_own, 1000.0 + 60, _row_two)
    check("bg12 ...while an EARLIER launch of the same session still counts - "
          "the exclusion is one row, not the feature",
          _basis_own and "python3" in _basis_own and "node" not in _basis_own,
          repr(_basis_own))

    # (bg13+) THE SUSPECT IN HAND. With any other-author clause available, the
    # authorship claim came off every path - including one the command's own text
    # names as its destination. The first pair drives the two verdicts against the
    # SAME state, so nothing but the command differs.
    s = "bw-named"
    seed(s)
    M.decide(payload("Bash", sid=s, command="python3 tools/prove-gates.py",
                     background=True), cfg=cfg, state_dir=sd, dirty=[])
    _v_n, _d_n = M.decide(payload("Bash", sid=s,
                                  command="sed -i 's/a/b/' src/named.ts"),
                          cfg=cfg, state_dir=sd, dirty=["src/named.ts"])
    check("bg13 a path the command's own `sed -i` names is attributed to that "
          "statement, background job or no background job",
          _v_n == "warn" and "its own text names the write" in _d_n
          and "src/named.ts" in _d_n and "sed -i" in _d_n
          and "CANNOT say the command wrote them" not in _d_n, repr(_d_n))
    _v_u, _d_u = M.decide(payload("Bash", sid=s, command="python3 -c 'x'"),
                          cfg=cfg, state_dir=sd, dirty=["src/named.ts",
                                                        "src/unnamed.ts"])
    check("bg14 ...while a path nothing in the command names still loses the "
          "claim and still names what could not be ruled out",
          _v_u == "warn" and "CANNOT say the command wrote them" in _d_u
          and "src/unnamed.ts" in _d_u and "background job(s)" in _d_u
          and "its own text names the write" not in _d_u, repr(_d_u))
    check("bg14b both the NAMED and the UNPROVEN notices name "
          "/audit:task scope and the operator, never the Edit/Write tools",
          "Edit/Write" not in _d_n and "Edit/Write" not in _d_u
          and "/audit:task scope" in _d_n and "/audit:task scope" in _d_u
          and "ask the operator" in _d_n and "ask the operator" in _d_u,
          repr((_d_n, _d_u)))
    # Both sentences in ONE verdict: a command that names one destination while
    # another path goes dirty beside it owes the right sentence about each, and a
    # repair that picked one template per pass would pass bg13 and bg14 and fail
    # here.
    s = "bw-named2"
    seed(s)
    M.decide(payload("Bash", sid=s, command="python3 tools/prove-gates.py",
                     background=True), cfg=cfg, state_dir=sd, dirty=[])
    _v_b, _d_b = M.decide(payload("Bash", sid=s,
                                  command="tee src/mine.ts < patch.txt"),
                          cfg=cfg, state_dir=sd, dirty=["src/mine.ts",
                                                        "src/theirs.ts"])
    check("bg15 one pass says both things when both are true, each about its "
          "own path",
          _v_b == "warn" and "its own text names the write" in _d_b
          and "CANNOT say the command wrote them" in _d_b
          and "src/mine.ts (" in _d_b and "src/theirs.ts" in _d_b, repr(_d_b))
    # THE WITHDRAWAL THAT OUTRANKS IT. A command that moved the shell somewhere
    # this guard cannot place has no established location, so a destination
    # resolved against the session's directory means nothing - the claim stays
    # off, which is the property this withdrawal buys.
    s = "bw-named3"
    seed(s)
    _v_m, _d_m = M.decide(payload("Bash", sid=s,
                                  command="cd $WT && sed -i 's/a/b/' "
                                          "src/named.ts"),
                          cfg=cfg, state_dir=sd, dirty=["src/named.ts"])
    check("bg16 an unplaceable `cd` keeps the claim off even for a path the "
          "command names - a resolved destination proves nothing once the tree "
          "is unknown",
          _v_m == "warn" and "CANNOT say the command wrote them" in _d_m
          and "its own text names the write" not in _d_m, repr(_d_m))
    # And the unit half, so the extraction is pinned apart from the verdict: the
    # three write grammars are read, and a `>` inside a quoted pattern is not one.
    check("bg17 the statement extractor reads tokens, not text",
          M.writing_statement("echo x > src/a.ts", str(tmp), str(tmp),
                              "src/a.ts")
          and M.writing_statement("sed -i.bak 's/a/b/' src/a.ts", str(tmp),
                                  str(tmp), "src/a.ts")
          and M.writing_statement("grep -n 'cost > 5' src/a.ts", str(tmp),
                                  str(tmp), "src/a.ts") is None
          and M.writing_statement("echo x > src/other.ts", str(tmp), str(tmp),
                                  "src/a.ts") is None,
          repr(M.writing_statement("grep -n 'cost > 5' src/a.ts", str(tmp),
                                   str(tmp), "src/a.ts")))

    # (ag) TWO AGENTS OF ONE SESSION - the third kind of other-author, and the one
    # every mechanism above is blind to BY CONSTRUCTION. The state file is named
    # `bash-writes-<session_id>.json` and a subagent's payload carries the SAME
    # session_id as the main agent (probed; see `payload` above), so every agent of
    # one session writes ONE file. `_other_sessions` skips `mine`, which is that
    # file, so a peer agent has no sibling to be found in - it is neither claimed
    # nor counted active, and the plain authorship claim is made against whichever
    # agent's command ran next.
    #
    # Driven in a scratch repository before it was fixed, through the real hook
    # process against a real `git status`: the SAME interleaving (B looks, A acts,
    # A's shell command writes while its own PostToolUse is still pending, B runs a
    # command that wrote nothing) withdraws the claim when A and B are two
    # SESSIONS and asserts it when they are two AGENTS of one.
    #
    # The unit half first, because the rule has three branches and only one of them
    # is "name a peer".
    check("ag1 the main agent carries no agent_id and is one writer under a "
          "fixed name", M.writer_id({}) == M.MAIN_WRITER
          and M.writer_id({"agent_id": "a6773d750dcfc821b"})
          == "a6773d750dcfc821b")
    # POSITIONS, NOT CLOCKS, and the fixtures below say so by their SHAPE: a
    # small ordinal reads as "which pass came first", which is the only question
    # this map is ever asked. Epoch-shaped floats here used to suggest the map
    # answered a "when", and answering it with a clock is the whole of the defect
    # ag15 pins.
    _agst = {}
    check("ag2 a pass records the writer's POSITION and reports NO previous look",
          M.record_agent_pass(_agst, "aaa") is None
          and _agst["agents"] == {"aaa": 1} and _agst["agentSeq"] == 1)
    check("ag3 ...and the next pass reports the previous one, then overwrites it",
          M.record_agent_pass(_agst, "aaa") == 1
          and _agst["agents"] == {"aaa": 2} and _agst["agentSeq"] == 2)
    check("ag4 a writer alone in the session has no peer to name",
          M.peer_agent_basis({"agents": {"aaa": 5}}, "aaa", 3) is None)
    check("ag5 a peer that acted since my previous look is named",
          "bbb" in (M.peer_agent_basis({"agents": {"aaa": 5, "bbb": 4}},
                                       "aaa", 3) or ""))
    # The window's own rule, and the direction that keeps the guard its voice: a
    # peer whose last pass predates my previous look cannot have acted inside it.
    # Without this the basis could be "any other agent, ever" and ag5 would not
    # notice.
    check("ag6 ...and one that acted BEFORE it is outside the window",
          M.peer_agent_basis({"agents": {"aaa": 5, "bbb": 2}}, "aaa", 3) is None)
    # THE BOUNDARY, WHICH IS THE OVER-FIRE ARM. `>` and `>=` differ in exactly one
    # place - a peer sitting ON my previous position - and that pass had already
    # happened when I last looked, so counting it withdraws the claim on evidence
    # from outside the window. ag14 cannot reach this: under positions its peer is
    # strictly earlier, so a `>=` would pass there and go red only here.
    check("ag6b ...and one sitting EXACTLY ON my previous look is outside it too",
          M.peer_agent_basis({"agents": {"aaa": 5, "bbb": 3}}, "aaa", 3) is None)
    # A writer's FIRST pass has no previous look to bound the window with, so it
    # cannot rule a peer out. Unbounded is the honest reading and it costs only the
    # authorship sentence: the finding is still reported.
    check("ag7 a writer with no previous look cannot bound the window at all",
          "bbb" in (M.peer_agent_basis({"agents": {"bbb": 2}}, "aaa", None)
                    or ""))
    _agmany = {}
    for _i in range(M._AGENT_CAP + 5):
        M.record_agent_pass(_agmany, "ag%d" % _i)
    check("ag8 the writer map is capped and keeps the newest",
          len(_agmany["agents"]) == M._AGENT_CAP
          and "ag%d" % (M._AGENT_CAP + 4) in _agmany["agents"]
          and "ag0" not in _agmany["agents"])
    # THE REGRESSION CASE, and the reason any of this is a sequence. The position
    # used to be `time.time()`, whose granularity on windows is the system timer
    # tick - so consecutive passes of one session landed on the SAME float, the
    # peer was not inside anybody's window, and the withdrawal fired or did not
    # by how fast the machine was. Asserted with no clock in reach at all:
    # `record_agent_pass` takes none, so two passes cannot tie however close
    # together they run.
    _agtick = {}
    M.record_agent_pass(_agtick, "aaa")
    M.record_agent_pass(_agtick, "bbb")
    _tick_since = M.record_agent_pass(_agtick, "aaa")
    check("ag15 two passes a wall clock could not tell apart are still ORDERED, "
          "and the peer between them is inside the window - the flake this "
          "replaced passed on a slow runner and failed on a fast one, which is "
          "worse than a rule that is simply wrong: %r"
          % (_agtick["agents"],),
          _agtick["agents"]["bbb"] > _tick_since
          and "bbb" in (M.peer_agent_basis(_agtick, "aaa", _tick_since) or ""))
    # A SESSION LIVE ACROSS AN UPGRADE. The map an older copy wrote holds epochs;
    # comparing one against a fresh position answers by which build wrote the
    # value, and one direction of that names a peer that did nothing. Renumbered
    # by their own order instead - and the ORDER is what is asserted here, not
    # the numbers, because the order is all the old values were good for.
    _aglegacy = {"agents": {"old-b": 1790000002.5, "old-a": 1790000001.5}}
    _leg_prev = M.record_agent_pass(_aglegacy, "old-a")
    check("ag16 a map an older copy stamped with CLOCKS is renumbered into "
          "positions, keeping the order it recorded, and the pass issued after "
          "all of them: %r" % (_aglegacy,),
          _leg_prev == 1 and _aglegacy["agents"]["old-b"] == 2
          and _aglegacy["agents"]["old-a"] == 3
          and _aglegacy["agentSeq"] == 3)
    # THE SECOND DIRECTION, and it is the one that looks vacuous: a renumbering
    # that ran on every pass would rewrite live positions into 1..N each time,
    # collapsing the distance between writers and making every peer look like it
    # acted in the same window as every other. Only this case fails on it.
    _agseq = {"agents": {"aaa": 7, "bbb": 3}, "agentSeq": 7}
    M.record_agent_pass(_agseq, "ccc")
    check("ag17 ...and a map that ALREADY holds positions is left exactly as it "
          "is, the new pass simply taking the next one: %r" % (_agseq,),
          _agseq["agents"] == {"aaa": 7, "bbb": 3, "ccc": 8}
          and _agseq["agentSeq"] == 8)
    # A clause that names some of the peers must say how many it did NOT, or the
    # count in front of the list and the list disagree about what the reader is
    # looking at. Counted rather than looked for: "a peer is named" is true both
    # of a clause that names one of many and of one that names them all.
    _crowd = {"agents": dict(("peer%d" % _i, 950.0)
                             for _i in range(M._PEERS_SHOWN + 3))}
    _crowd["agents"]["aaa"] = 1000.0
    _cbasis = M.peer_agent_basis(_crowd, "aaa", 900.0) or ""
    check("ag8b a clause that cuts its own evidence says how much it cut",
          _cbasis.count("peer") == M._PEERS_SHOWN
          and "and 3 more" in _cbasis
          and _cbasis.startswith("%d other agent(s)" % (M._PEERS_SHOWN + 3)),
          repr(_cbasis))

    # THE STRUCTURAL HALF, in the interleaving the scratch repository produced. An
    # ISOLATED state dir, because which writers are stamped in the one file IS the
    # fixture.
    agd = tmp / "state-ag"
    agd.mkdir(parents=True, exist_ok=True)

    # THE CLOCK IS HELD STILL FOR EVERY PASS BELOW, and that is the point rather
    # than a convenience. What these cases assert is an ORDER - who passed through
    # this hook between my previous look and this one - and while the order was
    # kept as `time.time()` they asserted it through the platform's timer instead.
    # On windows that clock advances on the system tick, so ag10, ag12 and ag13
    # each held or dropped according to how much work happened to fall between
    # two passes: green on a slow runner, red on a fast one. Freezing it removes
    # scheduling from the fixture entirely, so a verdict here can only come from
    # the pass order the product now keeps for itself. ag18 asserts the freeze
    # actually held, because a freeze that quietly stopped would put the flake
    # back and nothing else would notice.
    _ag_instant = M._now()
    _ag_seen = []
    _ag_calls = []

    def _ag(sid, agent, *, command="python3 tools/gen.py", dirty=(), tool="Bash",
            file_path=None, background=False):
        # Counted OUT HERE and recorded IN THERE, which is what ties ag18 to the
        # product rather than to the stub: `decide` reads the clock once per
        # pass, so the two tallies agree only while the frozen clock is the one
        # it actually read. A freeze that stopped being installed leaves this
        # list empty beside a positive call count.
        _ag_calls.append(sid)
        _real_now = M._now

        def _frozen():
            # Records the value it RETURNS, not the value it meant to: recording
            # one number and handing the product another is how a fixture ends up
            # verifying itself instead of the run.
            _ag_seen.append(_ag_instant)
            return _ag_seen[-1]

        M._now = _frozen
        try:
            return M.decide(payload(tool, sid=sid, command=command, agent=agent,
                                    file_path=file_path, background=background),
                            cfg=cfg, state_dir=agd, dirty=list(dirty))
        finally:
            M._now = _real_now

    s = "bw-ag"
    _ag(s, "agent-b", command="ls -la")               # B's previous look
    _ag(s, "agent-a", command="git log --oneline")    # A acts, inside B's window
    _v_ag, _d_ag = _ag(s, "agent-b", dirty=["src/peer-agent.ts"])
    check("ag9 a path that appeared while a PEER AGENT of this session was "
          "acting is still reported", _v_ag == "warn"
          and "src/peer-agent.ts" in _d_ag, repr((_v_ag, _d_ag)))
    check("ag10 ...with the authorship claim dropped and the peer agent named",
          "CANNOT say the command wrote them" in _d_ag and "agent-a" in _d_ag,
          repr(_d_ag))
    # The other direction, and it is the one that looks vacuous: with no peer
    # agent the plain claim must come back. Without it, a basis that fired
    # unconditionally - every agent silenced for ever - would leave ag9/ag10
    # passing on a withdrawal that was always going to happen.
    s = "bw-ag2"
    _ag(s, "agent-solo", command="ls -la")
    _v_solo, _d_solo = _ag(s, "agent-solo", dirty=["src/solo.ts"])
    check("ag11 an agent alone in its session still gets the plain authorship "
          "claim", _v_solo == "warn" and "modified source file(s)" in _d_solo
          and "CANNOT say the command wrote them" not in _d_solo,
          repr((_v_solo, _d_solo)))
    # An agent that spent the window in the EDIT tools is a live peer too, and its
    # shell write is exactly the one no `toolEdited` row can account for. The pass
    # that records it returns "record" and used to save nothing when the file was
    # already known, so this is also what pins that the writer is stamped there.
    s = "bw-ag3"
    _ag(s, "agent-b", command="ls -la")
    _ag(s, "agent-e", tool="Edit", file_path=str(tmp / "src" / "edited.ts"))
    _v_ed, _d_ed = _ag(s, "agent-b", dirty=["src/from-a-shell.ts"])
    check("ag12 an agent that acted through the EDIT tools counts as a live peer",
          _v_ed == "warn" and "CANNOT say the command wrote them" in _d_ed
          and "agent-e" in _d_ed, repr((_v_ed, _d_ed)))
    # The main agent is a writer with no agent_id, not a non-writer: it runs Bash
    # in the same tree and its writes reach the same state file.
    s = "bw-ag4"
    _ag(s, "agent-b", command="ls -la")
    _ag(s, None, command="git log --oneline")
    _v_main, _d_main = _ag(s, "agent-b", dirty=["src/from-the-main-agent.ts"])
    check("ag13 ...and so does the main agent, under its fixed name",
          _v_main == "warn" and "CANNOT say the command wrote them" in _d_main
          and M.MAIN_WRITER in _d_main, repr((_v_main, _d_main)))
    # The window's rule at the verdict, not only at the unit: a peer whose last
    # pass predates MY previous look cannot have acted inside the window this
    # dirt appeared in, and the plain claim stands. Ordered so the peer acts
    # BEFORE this writer's look rather than after it - which is the only
    # difference between this case and ag9.
    s = "bw-ag5"
    _ag(s, "agent-early", command="ls -la")
    _ag(s, "agent-b", command="git log --oneline")
    _v_out, _d_out = _ag(s, "agent-b", dirty=["src/mine-alone.ts"])
    check("ag14 a peer that acted BEFORE this writer's previous look does not "
          "take the claim away", _v_out == "warn"
          and "modified source file(s)" in _d_out
          and "CANNOT say the command wrote them" not in _d_out,
          repr((_v_out, _d_out)))
    # ...and the freeze is confirmed from the PRODUCT's side, not the stub's. A
    # backgrounded launch is the one path that makes `decide` write down the
    # clock value it read, so `at` in the state file is what the hook actually
    # received - a second place, independently arrived at. Comparing the stub's
    # own record with itself would be the circular verification that costs a
    # check its ability to fail, and it did: a stub rewritten to record one
    # number and return another survived until this was added.
    _ag("bw-ag6", "agent-clock", command="python3 tools/slow.py",
        background=True)
    with open(str(agd / "bash-writes-bw-ag6.json"), encoding="utf-8") as _fh:
        _ag_saved = [row.get("at") for row
                     in (json.load(_fh).get("bgLaunches") or [])]
    check("ag18 ...and every verdict in this block was reached with the clock "
          "HELD STILL, so the pass order is the only thing that moved. THE "
          "PRECONDITION CASE: without it a freeze that stopped happening would "
          "leave ag10, ag12 and ag13 deciding by scheduling again, which is how "
          "they reached CI green on one machine and red on another. Read off "
          "what the hook WROTE DOWN, so the fixture is not its own witness: %r"
          % ((len(_ag_calls), len(set(_ag_seen)), _ag_saved == [_ag_instant]),),
          _ag_calls and len(_ag_seen) == len(_ag_calls)
          and len(set(_ag_seen)) == 1 and _ag_saved == [_ag_instant])

    # (os) THE STRUCTURAL HALF. A command that is not provably read-only used to
    # inherit EVERY path that appeared since the last snapshot, and this product
    # advertises parallel phases - several sessions writing in one checkout. The
    # evidence was already on disk and unread: every session keeps its own
    # bash-writes-<sid>.json naming what it edited through the gated tools. An
    # ISOLATED state dir, because which sibling state files exist IS the fixture.
    osd = tmp / "state-os"
    osd.mkdir(parents=True, exist_ok=True)

    def _other(sid, *, tool_edited=(), warned=(), older_than=None, newer_than=None):
        """Write a sibling session's state file, with its mtime STATED.

        Both directions are set explicitly rather than left to write order, and the
        `newer_than` half is why: the guard counts a peer as active only when its
        state file is strictly newer than this session's, and an EQUAL timestamp is
        deliberately outside the window - a coarse-mtime filesystem then leaves the
        guard its voice instead of silencing it. Two consecutive writes land on
        distinguishable mtimes on APFS and ext4 and on the same one under NTFS, so a
        fixture that relied on write order was testing the filesystem's clock
        granularity rather than the rule. It passed here and failed on windows-latest.
        """
        p = osd / ("bash-writes-%s.json" % sid)
        with open(str(p), "w", encoding="utf-8") as fh:
            json.dump({"toolEdited": list(tool_edited), "seenDirty": [],
                       "warned": list(warned), "baselined": True}, fh)
        if older_than is not None:
            t = os.path.getmtime(str(older_than)) - 60
            os.utime(str(p), (t, t))
        return p

    def _age_session(sid):
        """Back-date THIS session's state file so a peer written after it is
        unambiguously newer.

        The guard counts a peer as active only when its file is strictly newer, and
        an EQUAL timestamp is deliberately outside the window - a coarse-mtime
        filesystem then leaves the guard its voice rather than silencing it. Two
        consecutive writes differ on APFS and ext4 and land on the same tick under
        NTFS, so a fixture that relied on write order was testing the filesystem's
        clock rather than the rule: it passed here and failed on windows-latest.

        Back-dating the session rather than forward-dating the peer, because these
        cases share one state directory: a peer pushed into the future stays newer
        than every LATER session's file too, and the first attempt at this turned
        `os4` red by leaving two peers permanently active.
        """
        f = osd / ("bash-writes-%s.json" % sid)
        t = os.path.getmtime(str(f)) - 60
        os.utime(str(f), (t, t))

    s = "bw-os"
    seed(s, state_dir=osd)
    _age_session(s)
    _other("sess-other", tool_edited=["src/theirs.ts"])
    _os_ok, _os_got = _harness.attempt(
        M.decide, payload("Bash", sid=s, command="python3 tools/gen.py"),
        cfg=cfg, state_dir=osd, dirty=["src/theirs.ts"])
    _osv, _osdet = _os_got if _os_ok else ("EXC", str(_os_got))
    check("os1 a file another session edited in this window is attributed to "
          "THAT session, not to this command, and the detail names it",
          _osv == "silent" and "sess-other" in _osdet, repr((_osv, _osdet)))

    s = "bw-os2"
    seed(s, state_dir=osd)
    _age_session(s)
    _other("sess-other2", tool_edited=["src/unrelated.ts"])
    _ok2, _got2 = _harness.attempt(
        M.decide, payload("Bash", sid=s, command="python3 tools/gen.py"),
        cfg=cfg, state_dir=osd, dirty=["src/nobody-claims.ts"])
    _v2, _d2 = _got2 if _ok2 else ("EXC", str(_got2))
    check("os2 ...while a file NOBODY claims is still reported, with the "
          "authorship claim dropped - which is what the evidence supports",
          _v2 == "warn" and "src/nobody-claims.ts" in _d2
          and "CANNOT say the command wrote them" in _d2
          and "sess-other2" in _d2,
          repr((_v2, _d2)))

    # os2b: the rule the two cases above were exercising by accident, asserted on
    # purpose. A peer whose state file carries the SAME mtime as this session's is
    # outside the window - equal is not newer - so its claim is not subtracted and
    # the plain warning stands. That is deliberate: it is the direction that leaves
    # the guard its voice on a filesystem whose clock cannot separate two writes.
    #
    # Until this existed the property was only ever reached through write ORDER, so
    # it read as tested on APFS and ext4 and silently reversed under NTFS, where the
    # two writes share a tick. That is what turned `os2` red on windows-latest while
    # every local run was green.
    s = "bw-os2b"
    seed(s, state_dir=osd)
    _same = _other("sess-tied", tool_edited=["src/tied.ts"])
    # TIED TO THIS WRITER'S OWN LAST LOOK, not to the file's mtime. Those
    # were the same value while the window came from the shared file; they are not
    # any more, and that difference IS the fix — the file's mtime moves when any
    # agent of this session passes, and the boundary must not. The property the
    # case pins is unchanged: equal is not newer.
    with open(str(osd / ("bash-writes-%s.json" % s)), "r") as _fh:
        _looks = (json.load(_fh).get("agentsAt") or {})
    _t = max([v for v in _looks.values() if isinstance(v, (int, float))]
             or [os.path.getmtime(str(osd / ("bash-writes-%s.json" % s)))])
    os.utime(str(_same), (_t, _t))
    _ok2b, _got2b = _harness.attempt(
        M.decide, payload("Bash", sid=s, command="python3 tools/gen.py"),
        cfg=cfg, state_dir=osd, dirty=["src/tied.ts"])
    _v2b, _d2b = _got2b if _ok2b else ("EXC", str(_got2b))
    check("os2b a peer whose state file ties this session's mtime is OUTSIDE the "
          "window - equal is not newer - so its claim is not subtracted and the "
          "plain claim stands. The guard keeps its voice where the clock cannot "
          "separate two writes",
          _v2b == "warn" and "src/tied.ts" in _d2b
          and "CANNOT say the command wrote them" not in _d2b,
          repr((_v2b, _d2b)))

    # --- A PEER AGENT's pass must not move a PEER SESSION's window --------------
    # The residue giving every writer its own position could not reach. Every
    # agent of one session rewrites the one state file, so while `since` came
    # from that file's mtime, one agent
    # passing moved the boundary for all of them: a sibling session that had
    # plainly acted inside the window fell outside it, its claim was dropped, and
    # the path was reported instead. The cost was noise rather than a false
    # accusation - the withdrawal still came off - but noise that arrives by
    # SCHEDULING is the kind nobody can reproduce, and this is the pair that
    # reproduces it.
    #
    # The two halves differ by ONE call. Anything else that told them apart would
    # be the fixture explaining the result rather than the product.
    def _peer_window(with_agent_pass):
        sid = "bw-f230-%s" % ("agent" if with_agent_pass else "solo",)
        seed(sid, state_dir=osd)
        _age_session(sid)
        _other("sess-f230-%s" % ("a" if with_agent_pass else "s",),
               tool_edited=["src/theirs.ts"])
        if with_agent_pass:
            # A PEER AGENT of MY session passes, rewriting the shared file. Under
            # the old rule this alone moved the far end of my window past the
            # sibling session's write.
            M.decide(payload("Bash", sid=sid, command="ls -la", agent="peer"),
                     cfg=cfg, state_dir=osd, dirty=[])
        ok, got = _harness.attempt(
            M.decide, payload("Bash", sid=sid, command="python3 tools/gen.py",
                              agent="mine"),
            cfg=cfg, state_dir=osd, dirty=["src/theirs.ts"])
        return got if ok else ("EXC", str(got))

    _f230_solo = _peer_window(False)
    _f230_peer = _peer_window(True)
    check("os2c a peer SESSION's claim is honoured whether or not a peer "
          "AGENT of my session passed in between. The two runs differ by one "
          "call, and under the shared-mtime window the second one reported the "
          "path instead - the boundary had moved because somebody else looked",
          _f230_solo[0] == "silent" and _f230_peer[0] == "silent",
          "solo=%r withAgentPass=%r" % (_f230_solo[0], _f230_peer[0]))
    check("os2d ...and both attribute it to the sibling session by name, so the "
          "pair is asserting the same ANSWER rather than merely the same verdict "
          "- 'silent' is also what a guard that had stopped looking would say",
          "sess-f230-s" in _f230_solo[1] and "sess-f230-a" in _f230_peer[1],
          repr((_f230_solo[1][:60], _f230_peer[1][:60])))

    s = "bw-os3"
    seed(s, state_dir=osd)
    _other("sess-stale", tool_edited=["src/stale-claim.ts"],
           older_than=osd / ("bash-writes-%s.json" % s))
    _ok3, _got3 = _harness.attempt(
        M.decide, payload("Bash", sid=s, command="python3 tools/gen.py"),
        cfg=cfg, state_dir=osd, dirty=["src/stale-claim.ts"])
    _v3, _d3 = _got3 if _ok3 else ("EXC", str(_got3))
    check("os3 a claim by a session that did nothing in this window does NOT "
          "exonerate - the evidence is bound to the window the dirt appeared in",
          _v3 == "warn" and "src/stale-claim.ts" in _d3, repr((_v3, _d3)))
    # THE OTHER DIRECTION for the hedge itself: with nobody else in the window
    # the guard still makes the plain authorship claim. A hedge that fired
    # unconditionally would pass os2 and fail here.
    check("os4 ...and with no other session in the window the plain claim is "
          "still made - the hedge is evidence-driven, not unconditional",
          "That shell command modified source file" in _d3, repr(_d3))
    # seenDirty is not authorship: every session records every dirty path it
    # SEES, so reading it as a claim would let two sessions exonerate each other
    # for a file neither wrote.
    s = "bw-os5"
    seed(s, state_dir=osd)
    _other("sess-seer", tool_edited=[])
    with open(str(osd / "bash-writes-sess-seer.json"), "r+",
              encoding="utf-8") as fh:
        _seer = json.load(fh)
        _seer["seenDirty"] = ["src/seen-only.ts"]
        fh.seek(0), fh.truncate()
        json.dump(_seer, fh)
    _ok5, _got5 = _harness.attempt(
        M.decide, payload("Bash", sid=s, command="python3 tools/gen.py"),
        cfg=cfg, state_dir=osd, dirty=["src/seen-only.ts"])
    _v5, _d5 = _got5 if _ok5 else ("EXC", str(_got5))
    check("os5 another session merely HAVING SEEN the path is not a claim to "
          "have written it", _v5 == "warn" and "src/seen-only.ts" in _d5,
          repr((_v5, _d5)))

    if prev_env is None:
        os.environ.pop("CLAUDE_PROJECT_DIR", None)
    else:
        os.environ["CLAUDE_PROJECT_DIR"] = prev_env

    # (sr) WHICH ROOT THE STATE DIRECTORY IS RESOLVED FROM, which is the coupling
    # the git-tree question above sits on. `stateDir` is the CONFIG question:
    # `_config.state_dir` is `root / cfg["stateDir"]`, the value comes out of
    # the project's config file, and the plugin tells consumers to gitignore it
    # at the project root. Two
    # features depend on every session in that directory resolving the SAME root:
    #
    #   * `_other_sessions` (the (os) group, 9b45c54) subtracts a peer's claim
    #     from THIS tree's dirt. Narrow the directory per tree and a same-checkout
    #     peer becomes invisible, so a write another session made comes back as
    #     this command's - and every worktree case still passes.
    #   * the session hook's sidecar (the (k) group) has ONE writer,
    #     `journal-writes`, which resolves the directory the same way. Move one
    #     and not the other and the guard reads an empty sidecar, which is
    #     indistinguishable from "the plugin appended nothing" - the same
    #     failure reopened in the quiet direction.
    #
    # NOTHING HERE INJECTS `state_dir`. Every other group in this file passes it,
    # so the resolution itself has never been under test; and in a fixture whose
    # git root IS the project dir the two candidate directories coincide and any
    # mutation is invisible. So the fixture is a monorepo: `gitRoot: "sub"` puts
    # `<proj>/.claude/state` and `<proj>/sub/.claude/state` in different places,
    # which is the one shape where resolving from the tree instead of the project
    # can be seen at all.
    _detail_sr = ""
    _sr_peer = _sr_plain = _sr_one_dir = False
    srp = tmp / "sr-proj"
    srsub = srp / "sub"
    (srsub / "src").mkdir(parents=True, exist_ok=True)
    plant_plan(srp)
    cfg_sr = _config._deep_merge(_config.DEFAULTS, {"gitRoot": "sub"})
    # sr3 drives the journal hook's own append, which it makes only when the
    # project records each call; sr1 and sr2 judge the guard on the default.
    cfg_sr_rec = _config._deep_merge(cfg_sr, {"journal": {"enabled": True}})
    _sr_real = srp / ".claude" / "state"
    _sr_narrowed = srsub / ".claude" / "state"
    os.environ["CLAUDE_PROJECT_DIR"] = str(srp)
    try:
        _harness.git(str(srsub), "init", "-q", prefix=("git",), timeout=20)

        def _sr(sid):
            return M.decide({"tool_name": "Bash",
                             "tool_input": {"command": "python3 tools/gen.py"},
                             "session_id": sid, "cwd": str(srp)}, cfg=cfg_sr)

        _sr("sr-a")
        (srsub / "src" / "theirs.ts").write_text("export const x=1\n",
                                                 encoding="utf-8")
        _peer = _sr_real / "bash-writes-sr-peer.json"
        _config.ensure_local_dir(_sr_real)
        with open(str(_peer), "w", encoding="utf-8") as fh:
            json.dump({"toolEdited": ["sub/src/theirs.ts"], "seenDirty": [],
                       "warned": [], "baselined": True}, fh)
        # Forward, not backward: the peer must have acted INSIDE the window this
        # pass covers, and a tie counts as outside on a coarse-mtime filesystem.
        _mine = _sr_real / "bash-writes-sr-a.json"
        _t = os.path.getmtime(str(_mine)) + 60
        os.utime(str(_peer), (_t, _t))
        _v, _d = _sr("sr-a")
        _sr_peer = _v == "silent" and "sr-peer" in _d
        # The second direction, and the one that would quietly disappear: with the
        # peer file exactly where it is, a path NOBODY claims is still reported.
        # Without it, a change that read every sibling as a claim on everything
        # would pass the case above.
        _sr("sr-b")
        (srsub / "src" / "nobody.ts").write_text("export const y=1\n",
                                                 encoding="utf-8")
        _v2, _d2 = _sr("sr-b")
        _sr_plain = _v2 == "warn" and "sub/src/nobody.ts" in _d2
        # That same coupling's one directory, driven through the REAL writer the
        # way (k) does - `_jw` is the module loaded there - and then read with
        # the guard's OWN reader out of the directory the guard actually wrote
        # its state into.
        # Asserted as a non-empty set naming the appended row, because "the
        # plugin's write was not blamed" is vacuously true of an empty sidecar.
        _srsid = "sr-ff3"
        _srdata = {"tool_name": "Edit", "session_id": _srsid,
                   "tool_input": {"file_path": "docs/audit/audit-plan.json",
                                  "new_string": "x"}, "cwd": str(srp)}
        _srjrel = None
        for _e in _jw.post_entries(_srdata, cfg=cfg_sr_rec, root=str(srp)):
            _p = _config._load_journal_lib().append(str(srp), _e,
                                                    config=cfg_sr_rec)
            if _p:
                _jw.record_plugin_write(str(srp), cfg_sr_rec, _srdata, _p)
                _srjrel = _config.rel_path(srp, _p)
        _sr(_srsid)
        _slots = [d / ("bash-writes-%s.json" % _srsid)
                  for d in (_sr_real, _sr_narrowed)]
        _landed = [s for s in _slots if s.exists()]
        _pw = M._plugin_wrote(_landed[0].parent, _srsid) if _landed else set()
        _sr_one_dir = (len(_landed) == 1 and _landed[0].parent == _sr_real
                       and _srjrel is not None and _srjrel in _pw)
    except Exception as exc:  # pragma: no cover
        _detail_sr = "state-root integration error: %s" % exc
    finally:
        os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
    check("sr1 a same-checkout peer's claim is found through the REAL state "
          "directory - resolved from the project dir, not from the git tree",
          _sr_peer, _detail_sr)
    check("sr2 ...while a path no peer claims is still reported from that same "
          "directory - the second-direction case for sr1",
          _sr_plain, _detail_sr)
    check("sr3 the guard's own state file and journal-writes' sidecar land "
          "in ONE directory, and the guard's reader finds a NON-EMPTY set there "
          "naming the row the plugin appended", _sr_one_dir, _detail_sr)

    # (i) session state lands in a self-ignoring dir
    import shutil as _sh
    tmp_i = Path(tempfile.mkdtemp(prefix="gbw-ignore-"))
    try:
        M._save_state(tmp_i / "state", "s-i",
                      {"toolEdited": [], "seenDirty": [], "warned": []})
        check("i1 _save_state's dir carries a `*` .gitignore",
              (tmp_i / "state" / ".gitignore").exists())
    finally:
        _sh.rmtree(tmp_i, ignore_errors=True)

    # (rw) a command that cannot write is not the author of new dirt.
    #
    # Reported twice in one session, both times for a pure `git ls-files` + `grep`
    # over a file a SECOND session had just created. The guard was diffing the tree
    # against its own last snapshot, so "new" meant "new to me", not "written by
    # this call" - and with two agents in one checkout that is a guaranteed false
    # accusation rather than an edge case.
    s = "bw-rw"
    seed(s)
    _expect("rw1 a read-only command is not blamed for a file that appeared "
            "beside it (the reported bug: git ls-files + grep)", "silent",
            payload("Bash", sid=s,
                    command="git ls-files --others | grep -n foo"),
            dirty=["src/other-session.ts"])
    # THE HALF THAT MATTERS. Without it, deleting the whole guard would pass rw1.
    s = "bw-rw2"
    seed(s)
    _expect("rw2 ...while the SAME new file still warns when the command could "
            "have written it - the fix removes an excuse, not the guard", "warn",
            payload("Bash", sid=s, command="python3 tools/gen.py"),
            dirty=["src/other-session.ts"])
    # And the sed spelling from the second report, which reads by default and
    # writes only with -i.
    s = "bw-rw3"
    seed(s)
    _expect("rw3 `sed -n` reads and is not blamed", "silent",
            payload("Bash", sid=s, command="sed -n '1,20p' tools/where.py"),
            dirty=["src/other-session.ts"])
    s = "bw-rw4"
    seed(s)
    _expect("rw4 ...but `sed -i` writes, so it is", "warn",
            payload("Bash", sid=s, command="sed -i 's/a/b/' src/other-session.ts"),
            dirty=["src/other-session.ts"])

    # (rwp) the predicate itself, so a spelling cannot quietly join either side.
    for _tag, _cmd, _want in RWP_CASES:
        check("rwp1-%s %r is %s" % (_tag, _cmd or "(empty)",
                                    "provably read-only" if _want else "watched"),
              M._command_is_read_only(_cmd) == _want)

    # (rwq) the predicate decided on RAW TEXT, so a shell metacharacter
    # sitting inside a quoted SEARCH PATTERN was read as shell syntax. Grepping
    # for `>` or `&&` or `${` is not a redirect, a background job or an expansion,
    # and this is a repo whose most ordinary command greps its own source.
    #
    # Several spellings, one cause, and the two directions fail at different
    # lines: the hostile scan runs over the whole string before anything is
    # split, and the splitter is a regex that cuts inside quotes. `xargs` is
    # simply absent from the allowlist with a reader on either side of it, and fd
    # duplication (`2>&1`) names no file at all - the old `/dev/null` regex could
    # not see it, so its `&` reached the hostile scan and every stderr-merging
    # read was watched.
    #
    # THE LAST PAIRS ARE THE OTHER DIRECTION, and they are why this group cannot
    # be judged by the read side alone: `sed` takes its suffix ATTACHED, so an
    # exact-token flag match sees `-i.bak` as an ordinary argument and calls a
    # real in-place write a read. On a BSD `sed` that is the only spelling that
    # works, so the form that goes unseen is the form anyone here would type.
    for _tag, _cmd, _want in (
            ("gtinpat", 'grep -n "cost > 5" f.py', True),
            ("andinpat", 'grep -n "a && b" f.py', True),
            ("expinpat", 'grep -n "${VAR}" f.py', True),
            ("subinpat", 'grep -n "$(date)" f.py', True),
            ("heredocinpat", 'grep -rn "<<EOF" f.py', True),
            ("altinpat", 'grep -n "READ_ONLY\\|read_only" f.py | head', True),
            ("xargswc", 'find . -name "*.py" | xargs wc -l', True),
            ("fdmerge", 'grep x f.py 2>&1', True),
            ("devnullmerge", 'ls >/dev/null 2>&1', True),
            ("fdtostderr", 'grep x f.py >&2', True),
            ("xargsgrep", 'ls | xargs -0 grep -l x', True),
            ("sedattached", 'sed -i.bak s/a/b/ f.py', False),
            ("sedlongform", 'sed --in-place=.bak s/a/b/ f.py', False),
            ("realredirect", 'echo hi > f.py', False),
            ("devnullprefix", 'cat a > /dev/null.bak', False),
            ("execsedi", 'find . -exec sed -i s/a/b/ {} +', False),
            ("unbalanced", 'grep -n "unbalanced f.py', False),
            # Putting `xargs` on the allowlist to fix the read side opened three
            # writes on the other: its command was never judged. Recursion, the
            # way `-exec` is judged — and these cases are the only reason the
            # regression was seen at all.
            ("xargsrm", 'find . -name "*.tmp" | xargs rm', False),
            ("xargsrmf", 'find . | xargs -n1 rm -f', False),
            ("xargsmv", 'ls | xargs -I{} mv {} /tmp', False),
            ("xargsbare", 'xargs', False)):
        check("rwq1-%s %r is %s" % (_tag, _cmd,
                               "provably read-only" if _want else "watched"),
              M._command_is_read_only(_cmd) == _want)

    # (gr) the plan-coverage class is GRADED, like the plan gate beside it.
    #
    # `require-plan.py` resolves evidence into a tier through
    # `_config.plan_gate_mode` so that installing the plugin does not start acting
    # in projects that never opted in — the README says so as a promise. This hook
    # never called it. It asked `in_progress_files`, which returns an empty set
    # both for "no manifest" and for "a manifest with nothing running", so a repo
    # with no plan read as a repo where nothing is covered and every shell write
    # in it was reported. With the raw-text read-only bug above also live, that
    # meant a stranger's first `grep`.
    _gr = tmp / "noplan"
    (_gr / "src").mkdir(parents=True, exist_ok=True)

    def _gr_decide(sid, dirty, use_cfg=None):
        data = {"tool_name": "Bash", "tool_input": {"command": "x"},
                "session_id": sid, "cwd": str(_gr)}
        M.decide(dict(data), cfg=use_cfg or cfg, state_dir=sd, dirty=[])
        return M.decide(data, cfg=use_cfg or cfg, state_dir=sd, dirty=list(dirty))

    _prev_gr = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(_gr)
    try:
        _v, _d = _gr_decide("bw-gr1", ["src/stranger.ts"])
        check("gr1 no manifest: the plan-coverage class says nothing, because "
              "there is no plan for it to be uncovered by", _v == "silent",
              repr((_v, _d)))
        # THE HALF THAT MATTERS. Without it, deleting the class would pass gr1.
        _v, _d = _gr_decide("bw-gr2", ["docs/audit/journal/2026-08.a.jsonl"])
        check("gr2 ...while the journal class in the SAME plan-less repo still "
              "reports - only plan coverage is graded, because only it needs a "
              "plan to mean anything",
              _v == "warn" and "audit journal" in _d, repr((_v, _d)))
        cfg_enforced = _config._deep_merge(_config.DEFAULTS, {"enforce": True})
        _v, _d = _gr_decide("bw-gr3", ["src/stranger.ts"], use_cfg=cfg_enforced)
        check("gr3 `enforce: true` reports with no manifest at all - the escape "
              "hatch someone chose, rather than a default that surprises them",
              _v == "warn" and "src/stranger.ts" in _d, repr((_v, _d)))
        plant_plan(_gr)
        _v, _d = _gr_decide("bw-gr4", ["src/stranger.ts"])
        check("gr4 ...and the same file in the same repo warns once it HAS a "
              "plan - the grading removes a claim, not the guard",
              _v == "warn" and "src/stranger.ts" in _d, repr((_v, _d)))
    finally:
        if _prev_gr is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = _prev_gr
    # THE GUARD FOR THE TAGS THEMSELVES, and it has to live here. Every fixture
    # in one of those tables goes through a single `check()` call site, so
    # `_harness.label_faults()` is right to say nothing about a repeated id
    # there - that is the legitimate family shape. A duplicated TAG would
    # therefore be invisible until `prove-gates.py` refused a row that happened
    # to name it, which is late and only if somebody wrote such a row.
    _tag_tables = (("dnp1", DNP_CASES), ("exp1", EXP_CASES), ("rwp1", RWP_CASES),
                   ("ko1", KNOWN_OPEN_CASES))
    _tag_ids = ["%s-%s" % (_fam, _row[0]) for _fam, _rows in _tag_tables
                for _row in _rows]
    _tag_dupes = sorted(set(_i for _i in _tag_ids if _tag_ids.count(_i) > 1))
    _tag_unaddressable = [_i for _i in _tag_ids if _harness.case_id(_i + " x") is None]
    check("tag1 every tagged fixture prints a distinct, addressable case id - the "
          "point of a tag over an index, and a property no shared rule can check "
          "for a one-call-site family: %r / %r"
          % (_tag_dupes, _tag_unaddressable),
          _tag_dupes == [] and _tag_unaddressable == []
          and all(_rows for _fam, _rows in _tag_tables))
    # (gt) the git call itself, pinned as data rather than spied on.
    #
    # `-uall` is LOAD-BEARING and measured: on a fixture of 4000 untracked,
    # unignored files it costs ~86 ms against ~19 ms for `-unormal`, and it is the
    # only spelling that names a new source file inside a NEW directory. `-unormal`
    # collapses that to `?? src/`, which `_is_source` does not recognise as source,
    # so the warning would simply vanish - speed bought with silence, which is the
    # one trade this repo does not make. The case says so, because the next person
    # to profile this hook will reach for the same flag.
    #
    # `--no-optional-locks` is NOT a speed change (measured: no difference). It
    # stops `git status` taking the index lock, which matters precisely because
    # this plugin's headline feature is phases running in parallel worktrees. It
    # must sit BEFORE the subcommand: after it, git exits with `unknown option`.
    _argv = list(M.GIT_STATUS_ARGV)
    check("gt1 `-uall` is still there - the flag that names a new source file "
          "inside a new directory",
          "-uall" in _argv and "-unormal" not in _argv and "-uno" not in _argv)
    check("gt2 `--no-optional-locks` precedes the subcommand, which is the only "
          "placement git accepts",
          "--no-optional-locks" in _argv
          and _argv.index("--no-optional-locks") < _argv.index("status"))

    # (to) a timeout is not "no git here".
    #
    # `_git_dirty` caught every failure into one `return None`, and `decide` read
    # that as "not a git repo / git unusable" and went SILENT. A repo big enough to
    # blow the 5 s budget therefore ran with the guard permanently off and was never
    # told - the exact shape `no-silent-pass` calls a filter narrowing to nothing and
    # reading as all clear. The two outcomes need distinct sentinels.
    _real_git_dirty = M._git_dirty
    try:
        M._git_dirty = lambda root: (None, "timeout")
        s = "bw-to"
        _ok_to, _got_to = _harness.attempt(
            M.decide, payload("Bash", sid=s, command="python3 tools/gen.py"),
            cfg=cfg, state_dir=sd)
        # Asserted on substance, not wording: it must say the guard is off, and it
        # must name a way out. A notice that reports a failure without either is
        # the thing this repo calls a claim with no basis.
        check("to1 a git-status timeout is reported, not swallowed as 'no repo', "
              "and the notice says the guard is off and how to restore it",
              _ok_to and _got_to[0] == "warn"
              and "NOT being detected" in _got_to[1]
              and ".gitignore" in _got_to[1]
              and "bashWriteCheck.enabled" in _got_to[1],
              repr(_got_to))
        # The other direction: a real "not a git repo" must STAY silent. Without
        # this, making every git failure warn would pass to1 and flood any
        # non-git project with a notice it can do nothing about.
        M._git_dirty = lambda root: (None, "no-repo")
        _ok_ng, _got_ng = _harness.attempt(
            M.decide, payload("Bash", sid="bw-to2", command="python3 tools/gen.py"),
            cfg=cfg, state_dir=sd)
        check("to2 ...while a genuine non-git directory stays silent - the "
              "second-direction case for to1",
              _ok_ng and _got_ng[0] == "silent", repr(_got_ng))
        # And the timeout notice fires ONCE: a hook that repeats it on every shell
        # call in a big repo is a hook people turn off.
        M._git_dirty = lambda root: (None, "timeout")
        _ok_2, _got_2 = _harness.attempt(
            M.decide, payload("Bash", sid=s, command="python3 tools/gen2.py"),
            cfg=cfg, state_dir=sd)
        check("to3 ...and it is said once per session, not on every shell call",
              _ok_2 and _got_2[0] == "silent", repr(_got_2))
    finally:
        M._git_dirty = _real_git_dirty

    # The import weight of this hook - the Edit lane returns at "record" without
    # ever reaching git, so `subprocess` must not be imported at module scope - is
    # NOT asserted here. It has ONE home, and it is the per-hook budget in
    # `tools/bench-hooks.py --gate`, which asks the same question of every hook
    # instead of this one: run that after touching the imports at the top of
    # guard-bash-writes.py.

    # --- the slot's SHAPE is public, because something outside reads it -------
    # `/audit:doctor` dates the plugin copy that wrote a slot here by which of
    # these keys it carries - the evidence a stale cached copy was actually
    # identified by, mechanised. That only works while `default_state()` really is
    # what `_save_state` writes, so the two are held together here rather than by
    # the comment that says so.
    shape_dir = Path(tempfile.mkdtemp(prefix="bw-shape-"))
    try:
        # Deliberately NOT `_load_state(absent) == default_state()`: the miss
        # path RETURNS that function, so the two sides are one call compared
        # with itself and no mutation can separate them. What is worth pinning
        # is the VALUES - a truthy default here has a fresh session skip its
        # baseline, or inherit dirt it never saw.
        fresh = M._load_state(shape_dir, "absent")
        check("ds1 a session that has written nothing starts empty on every "
              "key - no list seeded, no flag pre-set: %r" % (fresh,),
              fresh["baselined"] is False and fresh["gitTimeout"] is False
              and [k for k, v in fresh.items() if isinstance(v, list) and v] == [])
        saved = M.default_state()
        saved["toolEdited"] = ["src/a.ts"]
        M._save_state(shape_dir, "written", saved)
        with open(str(M._state_file(shape_dir, "written")), "r",
                  encoding="utf-8") as fh:
            on_disk = json.load(fh)
        # NOT `on_disk` against `default_state()`, which is the same function
        # compared with itself: the fixture was BUILT from it, so dropping a key
        # there drops it from both sides and the case cannot fail. The second,
        # independent statement of this file's shape is `_load_state`'s HIT
        # branch, which names every key again with its own coercion - so that is
        # what the round trip is held against, and either enumeration losing a
        # key now separates them.
        round_trip = M._load_state(shape_dir, "written")
        check("ds3 a slot written and read back carries exactly the keys "
              "`default_state()` names. The comparison is disk against the LOAD "
              "path, not against the function the fixture came from - the two "
              "enumerations in this file are what can actually disagree: %r"
              % (sorted(on_disk),),
              sorted(on_disk) == sorted(round_trip)
              and sorted(round_trip) == sorted(M.default_state()))
        check("ds4 the two file-name templates are what tells a session slot "
              "from a plugin sidecar, and the sidecar's name STARTS WITH the "
              "session prefix - which is why a reader has to test it first, and "
              "why both templates are public rather than inlined twice: %r"
              % (M.PLUGIN_SIDECAR,),
              M.PLUGIN_SIDECAR.split("%s")[0].startswith(
                  M.STATE_FILE.split("%s")[0])
              and M._state_file(shape_dir, "s").name == M.STATE_FILE % "s")
    finally:
        import shutil as _sh_shape
        _sh_shape.rmtree(str(shape_dir), ignore_errors=True)

    _journal_origin_cases(check)
    _slot_size_cases(check)
    _installer_block_cases(check)
    _copy_outcome_cases(check)


def _journal_origin_cases(check):
    """(ja) WHO MOVED THE JOURNAL IS READ FROM THE ROWS, not from who claims it.

    The guard blamed a shell command for every journal file that went dirty
    without a claim in this session's sidecar - a peer session's hook rows, a
    CLI script's rows filed under another state directory, a merge. Reading a
    peer's sidecar would let a real tampering pass (k2), so the evidence is the
    CONTENT: rows that chain onto the committed tail, carry a hash that
    verifies, say the plugin wrote them and are fresh are the plugin's own; a
    file byte-identical to the version a merge brought in is the merge's;
    anything else keeps the tamper notice. Every allow-shaped verdict below
    stands beside the tamper case that proves it did not open a hole.
    """
    root = Path(_harness.fixture_root("bash-writes-journal-origin-"))
    repo = root / "repo"
    (repo / "docs" / "audit").mkdir(parents=True)
    (repo / "docs" / "audit" / "audit-plan.json").write_text(
        '{"meta":{"version":3},"phases":[]}', encoding="utf-8")
    (repo / ".gitignore").write_text(".claude/\n", encoding="utf-8")
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]

    def run_git(*argv):
        return subprocess.run(git + list(argv), cwd=str(repo),
                              capture_output=True, text=True, timeout=30)
    run_git("init", "-q")
    run_git("add", "-A")
    run_git("commit", "-qm", "init")
    jcfg = _config._deep_merge(_config.DEFAULTS, {})
    jsd = repo / ".claude" / "state"
    jmod = _config._load_journal_lib()
    prev_env = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(repo)
    try:
        def row(sid, via, ts=None):
            entry = {"action": "manifest.edit", "target": "",
                     "summary": "a row", "actor": {"sessionId": sid, "via": via}}
            if ts:
                entry["ts"] = ts
            return jmod.append(str(repo), entry, config=jcfg)

        def look(sid, command="ps"):
            ok, got = _harness.attempt(
                M.decide, {"tool_name": "Bash", "session_id": sid,
                           "cwd": str(repo), "tool_input": {"command": command}},
                cfg=jcfg, state_dir=jsd)
            return got if ok else ("EXC", got)

        def baseline(sid):
            look(sid)

        # ja1/ja2: a PEER session's hook appends to its own file.
        baseline("ja-a")
        peer = row("bbbbbbbb-0000-4000-8000-00000000000b", "hook")
        v, why = look("ja-a")
        check("ja1 a peer session's own hook rows, chained and fresh, are named "
              "as the plugin's writer - that session, by id - and not as a "
              "shell write into the audit trail",
              v == "warn" and "bbbbbbbb" in why and "the plugin's own" in why
              and "append-only audit journal" not in why, repr((v, why[:300])))
        # ja2 is the direction that fails if the content check always says yes:
        # a line appended by hand to a file of the same shape.
        baseline("ja-b")
        tampered = row("cccccccc-0000-4000-8000-00000000000c", "hook")
        with open(tampered, "a", encoding="utf-8") as fh:
            fh.write('{"v": 1, "action": "manifest.edit", "hash": "0"}\n')
        v, why = look("ja-b")
        check("ja2 ...while a row appended by hand after them breaks the chain, "
              "and the file keeps the tamper notice",
              v == "warn" and "append-only audit journal" in why
              and "the plugin's own" not in why, repr((v, why[:300])))

        # ja2b/ja2c each break ONE link and keep every other part of a plugin
        # row, so each check is the only thing between it and an acquittal.
        def forge(sid, fix_hash, fix_prev):
            path = row(sid, "hook")
            with open(path, "r", encoding="utf-8") as fh:
                last = json.loads(fh.read().splitlines()[-1])
            forged = dict(last, summary="forged")
            forged["prev"] = last["hash"] if fix_prev else "0" * 64
            forged.pop("hash", None)
            forged["hash"] = jmod.row_hash(forged) if fix_hash else "0" * 64
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(forged, sort_keys=True) + "\n")
        baseline("ja-b2")
        forge("ffffffff-0000-4000-8000-00000000000f", False, True)
        v, why = look("ja-b2")
        check("ja2b a plugin-shaped row that chains onto its predecessor but "
              "carries a hash that does not verify keeps the tamper notice",
              v == "warn" and "append-only audit journal" in why,
              repr((v, why[:300])))
        baseline("ja-b3")
        forge("abababab-0000-4000-8000-0000000000ab", True, False)
        v, why = look("ja-b3")
        check("ja2c ...and so does one whose own hash verifies but whose `prev` "
              "does not name the row before it",
              v == "warn" and "append-only audit journal" in why,
              repr((v, why[:300])))
        baseline("ja-c")
        row("dddddddd-0000-4000-8000-00000000000d", "manual")
        v, why = look("ja-c")
        check("ja3 a valid chain whose rows do not say the plugin wrote them "
              "keeps the tamper notice - `via` is part of the evidence",
              v == "warn" and "append-only audit journal" in why, repr((v, why[:300])))
        baseline("ja-d")
        row("eeeeeeee-0000-4000-8000-00000000000e", "hook",
            ts="2020-01-01T00:00:00Z")
        v, why = look("ja-d")
        check("ja4 rows stamped long before this session's previous look are "
              "not fresh, so they are not taken for an append made while the "
              "command ran", v == "warn" and "append-only audit journal" in why,
              repr((v, why[:300])))
        # ja5: a COMMITTED file - the rows must chain onto the committed tail,
        # and the committed bytes must be untouched.
        run_git("add", "-A")
        run_git("commit", "-qm", "journal so far")
        baseline("ja-e")
        row("bbbbbbbb-0000-4000-8000-00000000000b", "hook")
        v, why = look("ja-e")
        check("ja5 new rows appended to a COMMITTED journal file chain onto "
              "its committed tail and are the plugin's",
              v == "warn" and "the plugin's own" in why
              and "append-only audit journal" not in why, repr((v, why[:300])))
        run_git("checkout", "--", ".")
        baseline("ja-f")
        with open(peer, "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        # The SAME byte length, so the rows after it still line up where the
        # committed tail ended - only the prefix test tells this from an append.
        lines[0] = lines[0].replace('"a row"', '"b row"', 1)
        with open(peer, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        row("bbbbbbbb-0000-4000-8000-00000000000b", "hook")
        v, why = look("ja-f")
        check("ja6 ...but a committed row rewritten in place is not an append, "
              "whatever is chained after it - the tamper notice stands",
              v == "warn" and "append-only audit journal" in why,
              repr((v, why[:300])))
        run_git("checkout", "--", ".")
        # ja7/ja8: a merge brings another branch's journal file in.
        run_git("switch", "-q", "-c", "feat")
        jdir = repo / "docs" / "audit" / "journal"
        brought = jdir / "2026-09.8775a6bed318e390.jsonl"
        brought.write_text(json.dumps({"action": "audit.state.committed",
                                       "actor": {"via": "commit-task-work"}})
                           + "\n", encoding="utf-8")
        run_git("add", "-A")
        run_git("commit", "-qm", "branch row")
        run_git("switch", "-q", "main")
        baseline("ja-g")
        run_git("merge", "--no-ff", "--no-commit", "feat")
        v, why = look("ja-g", "git merge --no-ff --no-commit feat")
        check("ja7 a journal file byte-identical to the version the merge "
              "brought in is named as the merge's, not as a shell write",
              v == "warn" and "brought in by the merge" in why
              and "append-only audit journal" not in why, repr((v, why[:300])))
        run_git("merge", "--abort")
        baseline("ja-h")
        run_git("merge", "--no-ff", "--no-commit", "feat")
        with open(brought, "a", encoding="utf-8") as fh:
            fh.write('{"v": 1, "hash": "0"}\n')
        v, why = look("ja-h", "git merge --no-ff --no-commit feat")
        check("ja8 ...while the same file edited on top of the merge matches no "
              "version git holds, and keeps the tamper notice",
              v == "warn" and "append-only audit journal" in why
              and "brought in by the merge" not in why, repr((v, why[:300])))
        run_git("merge", "--abort")
        # ja9-ja11: ORIG_HEAD is evidence only for the operation that just
        # set it, and never for bytes that cut committed rows off HEAD's own.
        # The rows are not the plugin's (no chain), so only the ref can acquit.
        orig = jdir / "2026-09.origtest.jsonl"
        v1 = '{"row": 1}\n'
        v2 = v1 + '{"row": 2}\n'
        orig.write_text(v1, encoding="utf-8")
        run_git("add", "-A")
        run_git("commit", "-qm", "orig v1")
        orig.write_text(v2, encoding="utf-8")
        run_git("add", "-A")
        run_git("commit", "-qm", "orig v2")
        b_sha = run_git("rev-parse", "HEAD").stdout.strip()
        baseline("ja-i")
        run_git("reset", "-q", "HEAD~1")
        v, why = look("ja-i", "git reset HEAD~1")
        check("ja9 a reset made in this window leaves the journal file at the "
              "version ORIG_HEAD names, and that is git's write",
              v == "warn" and "brought in by the merge" in why
              and "append-only audit journal" not in why, repr((v, why[:300])))
        run_git("checkout", "--", ".")
        orig_path = run_git("rev-parse", "--git-path", "ORIG_HEAD").stdout.strip()
        old = time.time() - 3600
        os.utime(str(repo / orig_path), (old, old))
        baseline("ja-j")
        orig.write_text(v2, encoding="utf-8")
        v, why = look("ja-j", "git show ORIG_HEAD:x > x")
        check("ja10 ...but a STALE ORIG_HEAD acquits nothing: restoring a file "
              "to the version an hour-old reset left behind is a shell write",
              v == "warn" and "append-only audit journal" in why
              and "brought in by the merge" not in why, repr((v, why[:300])))
        run_git("checkout", "--", ".")
        run_git("reset", "-q", "--hard", b_sha)
        baseline("ja-k")
        orig.write_text(v1, encoding="utf-8")
        v, why = look("ja-k", "git show ORIG_HEAD:x > x")
        check("ja11 ...and a fresh one does not acquit bytes that are HEAD's own "
              "version with rows cut off the end",
              v == "warn" and "append-only audit journal" in why
              and "brought in by the merge" not in why, repr((v, why[:300])))
        run_git("checkout", "--", ".")
    finally:
        if prev_env is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = prev_env
        _harness.remove_tree(str(root))


def _slot_size_cases(check):
    """(sz) A SHELL WRITE THAT TOOK THE FREE-FILE SLOT IS MEASURED AFTER IT LANDS.

    PreToolUse sees a command, not the change it makes, so a shell write whose
    command does not state its content takes the session's free-file slot
    unmeasured. This pass is where the change is visible: the slot's file is
    measured with `_config.text_magnitude`, the formula require-plan applies to
    an Edit, and over `trivialLineThreshold` it is reported with the file, the
    magnitude and the threshold. Within the threshold it is the session's free
    file and says nothing - which is the allow twin, and the case that goes red
    if the report fires on every slot file. Real git throughout: the magnitude
    of a tracked file is read off its diff, so an injected dirty list could not
    exercise it.
    """
    root = Path(_harness.fixture_root("bash-writes-slot-size-"))
    repo = root / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "docs" / "audit").mkdir(parents=True)
    # Nothing running: the warn tier, so the plan-coverage class is graded and
    # a silence below is the slot's doing rather than the observe rung's.
    (repo / "docs" / "audit" / "audit-plan.json").write_text(json.dumps({
        "meta": {"version": 2},
        "phases": [{"id": "P0", "title": "p", "status": "done", "tasks": [
            {"id": "P0.1", "title": "t", "status": "done"}]}],
    }), encoding="utf-8")
    (repo / ".gitignore").write_text(".claude/\n", encoding="utf-8")
    tracked = "".join("line %d\n" % i for i in range(10))
    (repo / "src" / "grown.py").write_text(tracked, encoding="utf-8")
    (repo / "src" / "cut.py").write_text(tracked, encoding="utf-8")
    (repo / "src" / "tweak.py").write_text(tracked, encoding="utf-8")
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]

    def run_git(*argv):
        return subprocess.run(git + list(argv), cwd=str(repo),
                              capture_output=True, text=True, timeout=30)
    run_git("init", "-q")
    run_git("add", "-A")
    run_git("commit", "-qm", "init")
    # A threshold small enough that every fixture is a few lines, and distinct
    # from every magnitude below so a report naming the wrong number is seen.
    zcfg = _config._deep_merge(_config.DEFAULTS, {"trivialLineThreshold": 5})
    zsd = repo / ".claude" / "state"
    prev_env = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(repo)

    def shell_write(sid, rel, body, take=True):
        """Baseline the session, take the slot for `rel` the way the
        PreToolUse arm does, land `body` there, and return the Post verdict."""
        look = {"tool_name": "Bash", "session_id": sid, "cwd": str(repo),
                "tool_input": {"command": "ps"}}
        M.decide(look, cfg=zcfg, state_dir=zsd)
        if take:
            _config.take_trivial_slot(zsd, sid, [rel])
        (repo / rel).write_text(body, encoding="utf-8")
        ok, got = _harness.attempt(
            M.decide, {"tool_name": "Bash", "session_id": sid, "cwd": str(repo),
                       "tool_input": {"command": "python3 gen.py"}},
            cfg=zcfg, state_dir=zsd)
        return got if ok else ("EXC", repr(got))

    try:
        v, d = shell_write("sz-new-big", "src/big.py",
                           "".join("x%d = 1\n" % i for i in range(12)))
        check("sz1 an untracked file the slot took, written at 12 lines over a "
              "threshold of 5, is reported naming the file, the magnitude and "
              "the threshold", v == "warn" and "src/big.py" in d
              and "change magnitude 12 > trivialLineThreshold 5" in d, d)
        check("sz2 ...and the report names the remedy - an in_progress task or "
              "the operator - and no edit tool",
              "/audit:task scope" in d and "ask the operator" in d
              and "Edit/Write" not in d, d)
        v, d = shell_write("sz-new-small", "src/small.py", "a = 1\nb = 2\n")
        check("sz3 the allow twin: a file the slot took, written within the "
              "threshold, is the session's free file and is not reported at "
              "all - not as oversized and not as uncovered",
              v == "silent", "%s: %s" % (v, d))
        v, d = shell_write("sz-blob", "src/blob.py", "x = '%s'\n" % ("y" * 1200))
        check("sz4 one long line is measured as require-plan measures an edit's "
              "text - its 200-character lines - so a one-line blob is not small",
              v == "warn" and "change magnitude 7 > trivialLineThreshold 5" in d,
              d)
        v, d = shell_write("sz-grown", "src/grown.py",
                           tracked + "".join("y%d = 2\n" % i for i in range(8)))
        check("sz5 a TRACKED file the slot took is measured by what its diff "
              "adds, not by its whole length: 8 added lines to a committed file "
              "of 10", v == "warn"
              and "change magnitude 8 > trivialLineThreshold 5" in d, d)
        v, d = shell_write("sz-cut", "src/cut.py", "line 0\nline 1\nline 2\n")
        check("sz6 removed lines count, as an Edit's old text does: 7 lines "
              "deleted from a tracked file is reported", v == "warn"
              and "change magnitude 7 > trivialLineThreshold 5" in d, d)
        v, d = shell_write("sz-tweak", "src/tweak.py",
                           tracked.replace("line 3\n", "line three\n"))
        check("sz7 ...and its twin: one line changed in a tracked file is "
              "within the threshold and is not reported", v == "silent",
              "%s: %s" % (v, d))
        v, d = shell_write("sz-noslot", "src/other.py",
                           "".join("z%d = 3\n" % i for i in range(12)),
                           take=False)
        check("sz8 a file the slot does NOT hold keeps the plan-coverage notice "
              "and gets no size report - the slot excuses its own file only",
              v == "warn" and "src/other.py" in d
              and "trivialLineThreshold" not in d, d)
        # A size nobody could measure is said as unmeasured, never filled in
        # with a number and never read as "within the limit".
        real_measure = M.slot_write_magnitude
        M.slot_write_magnitude = lambda *a: (None, "git could not diff the "
                                             "file against HEAD")
        try:
            v, d = shell_write("sz-unmeasured", "src/dark.py", "a = 1\n")
        finally:
            M.slot_write_magnitude = real_measure
        check("sz9 a slot file whose change could not be measured is reported "
              "as unmeasured, with the reason and the threshold, not as free",
              v == "warn" and "src/dark.py (change magnitude unmeasured: git "
              "could not diff the file against HEAD; trivialLineThreshold 5)"
              in d, d)
    finally:
        if prev_env is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = prev_env
        _harness.remove_tree(str(root))


def _installer_block_cases(check):
    """(ib) THE MERGE-DRIVER INSTALLER'S `.gitattributes` BLOCK IS PLUGIN-OWNED.

    Run for real: `merge-manifest.py install` writes the block into a scratch
    repository whose plan has a phase running (the deny tier, where a
    non-source file outside every task's scope is refused), and the guard reads
    the dirt that leaves. Only a change that is exactly the block - added by
    install, removed by uninstall - is the plugin's own; every other edit of the
    same file is graded as before, which is what ib3-ib5 hold in place if the
    exemption is ever widened to the file's name."""
    root = Path(_harness.fixture_root("bash-writes-ib-"))
    repo = root / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "docs" / "audit").mkdir(parents=True)
    manifest = repo / "docs" / "audit" / "audit-plan.json"
    manifest.write_text(json.dumps({
        "meta": {"version": 2},
        "phases": [{"id": "P0", "title": "p", "status": "in_progress", "tasks": [
            {"id": "P0.1", "title": "t", "status": "in_progress",
             "files": ["src/covered.py"], "tests": {"mode": "gate-only"}}]}],
    }), encoding="utf-8")
    (repo / ".gitignore").write_text(".claude/\n", encoding="utf-8")
    (repo / "README.md").write_text("x\n", encoding="utf-8")
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]

    def run_git(*argv):
        return subprocess.run(git + list(argv), cwd=str(repo),
                              capture_output=True, text=True, timeout=30)
    run_git("init", "-q")
    run_git("add", "-A")
    run_git("commit", "-qm", "init")
    script = os.path.join(_harness.SCRIPTS_DIR, "manifest", "merge-manifest.py")
    attrs = repo / ".gitattributes"
    cfg_ib = _config._deep_merge(_config.DEFAULTS, {})
    sd_ib = repo / ".claude" / "state"
    prev_env = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(repo)

    def installer(verb):
        got = subprocess.run([sys.executable, script, verb, str(manifest)],
                             cwd=str(repo), capture_output=True, text=True,
                             timeout=60)
        return got.returncode

    def after(sid, mutate):
        """Baseline the session, run `mutate`, and return the Post verdict."""
        M.decide({"tool_name": "Bash", "session_id": sid, "cwd": str(repo),
                  "tool_input": {"command": "ps"}}, cfg=cfg_ib, state_dir=sd_ib)
        mutate()
        ok, got = _harness.attempt(
            M.decide, {"tool_name": "Bash", "session_id": sid, "cwd": str(repo),
                       "tool_input": {"command": "python3 gen.py"}},
            cfg=cfg_ib, state_dir=sd_ib)
        return got if ok else ("EXC", repr(got))

    try:
        v, d = after("ib-new", lambda: installer("install"))
        block = attrs.read_text(encoding="utf-8") if attrs.exists() else ""
        check("ib1 RED-FIRST: the installer's own block, written into a new "
              ".gitattributes while a phase runs, is not reported (the file "
              "holds the block: %s)" % (block.count("merge=audit-manifest") == 2,),
              block.count("merge=audit-manifest") == 2
              and v == "silent", "%s: %s" % (v, d))
        run_git("add", "-A")
        run_git("commit", "-qm", "attrs")
        v, d = after("ib-rm", lambda: installer("uninstall"))
        check("ib2 ...and its removal, uninstall deleting the file it alone "
              "wrote, is not reported either (file gone: %s)"
              % (not attrs.exists(),), not attrs.exists() and v == "silent",
              "%s: %s" % (v, d))
        run_git("checkout", "-q", "--", ".gitattributes")
        v, d = after("ib-foreign", lambda: attrs.write_text(
            attrs.read_text(encoding="utf-8") + "*.png binary\n",
            encoding="utf-8"))
        check("ib3 ALLOW (still reported): a line of the user's own added to "
              "the file beside the block is a source-less edit the plan does "
              "not cover - blocked, naming .gitattributes",
              v == "block" and ".gitattributes" in d, "%s: %s" % (v, d))
        run_git("checkout", "-q", "--", ".gitattributes")
        v, d = after("ib-other", lambda: attrs.write_text(
            "*.png binary\n", encoding="utf-8"))
        check("ib4 ALLOW (still reported): replacing the block with another "
              "rule is not the installer's removal", v == "block"
              and ".gitattributes" in d, "%s: %s" % (v, d))
        run_git("checkout", "-q", "--", ".gitattributes")

        def retarget():
            attrs.write_text(attrs.read_text(encoding="utf-8").replace(
                "docs/audit/audit-plan.json merge", "README.md merge"),
                encoding="utf-8")
        v, d = after("ib-retarget", retarget)
        check("ib5 ALLOW (still reported): the header kept but a line pointed "
              "at another file is not the block install writes for this plan",
              v == "block" and ".gitattributes" in d, "%s: %s" % (v, d))
        run_git("checkout", "-q", "--", ".gitattributes")
        (repo / ".gitattributes").unlink()
        v, d = after("ib-plain", lambda: (repo / "notes.txt").write_text(
            "x\n", encoding="utf-8"))
        check("ib6 ALLOW (still reported): an unrelated non-source file "
              "outside scope is still refused in the same repository, so the "
              "silence above is the block's and not the tier's",
              v == "block" and "notes.txt" in d, "%s: %s" % (v, d))
    finally:
        if prev_env is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = prev_env
        _harness.remove_tree(str(root))


def _copy_outcome_cases(check):
    """(ca) ONE COMMAND, ONE OUTCOME across the two hook timings.

    The plan gate reads a copy BEFORE it runs, against the disk as it stands
    then; this guard runs AFTER it and names the statement that wrote each file
    the copy changed, a directory destination covering the files under it. The
    two read one command at different moments, so the outcome is what must
    agree: each spelling is run for real in a scratch repository, and every
    file it landed is one the plan gate graded beforehand AND one this guard
    attributes to the copy."""
    secrets = _loader.load(os.path.join(_harness.HOOKS_DIR,
                                        "guard-secrets-read.py"),
                           "_ca_guard_secrets_read")
    for cid, dirs, cmd in (
            ("ca1", ["src"], "cp a.py src"),
            ("ca2", ["src"], "cp -r src/ lib/"),
            ("ca3", ["out"], "mv a.py b.py out"),
            ("ca4", [], "cp a.py c.py")):
        root = _harness.fixture_root("bash-writes-ca-")
        try:
            _harness.git(None, "init", "-q", root, prefix=("git",), timeout=30)
            for name in dirs:
                os.makedirs(os.path.join(root, name))
            for rel in ("a.py", "b.py", "src/k.py"):
                if os.path.isdir(os.path.dirname(os.path.join(root, rel))):
                    with open(os.path.join(root, rel), "w", encoding="utf-8",
                              newline="\n") as fh:
                        fh.write("x = 1\n")
            before = set(_tree_files(root))
            graded = sorted(secrets._copy_targets(cmd, cwd=root))
            subprocess.run(cmd, shell=True, cwd=root, check=True,
                           capture_output=True, timeout=30)
            landed = sorted(set(_tree_files(root)) - before)
            named = [rel for rel in landed
                     if M.writing_statement(cmd, root, root, rel)]
            check("%s `%s`: every file it landed was graded by the plan gate "
                  "beforehand and is attributed to it here: landed=%r "
                  "graded=%r named=%r" % (cid, cmd, landed, graded, named),
                  bool(landed) and set(landed) <= set(graded)
                  and named == landed)
        finally:
            _harness.remove_tree(root)
    # A copy INTO a directory that already existed lands under it; a file a
    # peer wrote beside it in the same window is not this copy's, and naming it
    # would block a write this command never made. Run for real, so where the
    # copy lands is this machine's cp's answer, graded and attributed alike.
    for cid, cmd in (("ca5", "cp -r src lib/"), ("ca6", "cp -r src/ lib/")):
        root = _harness.fixture_root("bash-writes-%s-" % cid)
        try:
            _harness.git(None, "init", "-q", root, prefix=("git",), timeout=30)
            for name in ("src", "lib"):
                os.makedirs(os.path.join(root, name))
            with open(os.path.join(root, "src", "k.py"), "w",
                      encoding="utf-8", newline="\n") as fh:
                fh.write("x = 1\n")
            before = set(_tree_files(root))
            graded = sorted(secrets._copy_targets(cmd, cwd=root))
            subprocess.run(cmd, shell=True, cwd=root, check=True,
                           capture_output=True, timeout=30)
            landed = sorted(set(_tree_files(root)) - before)
            with open(os.path.join(root, "lib", "peer.py"), "w",
                      encoding="utf-8", newline="\n") as fh:
                fh.write("y = 2\n")
            named = [rel for rel in landed
                     if M.writing_statement(cmd, root, root, rel)]
            peer = M.writing_statement(cmd, root, root, "lib/peer.py")
            check("%s `%s` onto an existing lib: what it landed was graded "
                  "beforehand and is named here, and a peer's lib/peer.py is "
                  "not: landed=%r graded=%r named=%r peer=%r"
                  % (cid, cmd, landed, graded, named, peer),
                  bool(landed) and set(landed) <= set(graded)
                  and named == landed and peer is None)
        finally:
            _harness.remove_tree(root)


def _tree_files(root):
    """Every file under `root` outside `.git`, root-relative, `/`-separated."""
    out = []
    for at, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            out.append(os.path.relpath(os.path.join(at, name), root)
                       .replace(os.sep, "/"))
    return out


NESTED_SHELL_CLAUSE = ("nested project - a shell write to a project file is "
                       "attributed under its project-relative name and its "
                       "window test reads the real file")


def _member_cases(check):
    """A real `git init` with the project at `member/` and no `gitRoot` set:
    `git status` prints the checkout's paths, and every rel this hook keeps is
    the project's."""
    tmp = Path(os.path.realpath(_harness.fixture_root("bash-writes-member-")))
    repo, sd = tmp / "repo", tmp / "state"
    proj = repo / "member"
    (proj / "src").mkdir(parents=True)
    (proj / "docs" / "audit").mkdir(parents=True)
    (proj / "docs" / "audit" / "audit-plan.json").write_text(
        json.dumps({"meta": {"version": 2}, "phases": []}), encoding="utf-8")
    sd.mkdir()
    cfg = _config._deep_merge(_config.DEFAULTS, {})
    prev_env = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(proj)

    def bash(sid):
        return {"tool_name": "Bash", "tool_input": {"command": "make build"},
                "session_id": sid, "cwd": str(proj)}

    try:
        _harness.git(str(repo), "init", "-q", prefix=("git",), timeout=10)
        M.decide(bash("hm-a"), cfg=cfg, state_dir=sd)            # the baseline
        (proj / "src" / "shellmade.ts").write_text("export const x=1\n",
                                                   encoding="utf-8")
        verdict, detail = M.decide(bash("hm-a"), cfg=cfg, state_dir=sd)
        check("hm1 %s (the write is reported as src/shellmade.ts and never "
              "under the checkout's member/ spelling: %r)"
              % (NESTED_SHELL_CLAUSE, (verdict, detail)),
              verdict == "warn" and "src/shellmade.ts" in detail
              and "member/src/shellmade.ts" not in detail)

        M.decide(bash("hm-b"), cfg=cfg, state_dir=sd)            # the baseline
        old = proj / "src" / "peer.ts"
        old.write_text("x\n", encoding="utf-8")
        os.utime(str(old), (time.time() - 600, time.time() - 600))
        call = bash("hm-b")
        _config.record_call_start(proj, cfg, call, now=time.time() - 5)
        verdict2, detail2 = M.decide(call, cfg=cfg, state_dir=sd)
        # Read at the checkout's spelling the window test finds no file, cannot
        # tell, and keeps the finding - the silent half is the real file's.
        check("hm2 %s (a file that changed long before the call began is read "
              "where it is, so it is not blamed on the call: %r)"
              % (NESTED_SHELL_CLAUSE, (verdict2, detail2)),
              verdict2 == "silent")
    finally:
        if prev_env is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = prev_env


def _selftest():
    def body(check):
        _cases(check)
        _member_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_guard_bash_writes.py --selftest\n")
    raise SystemExit(2)
