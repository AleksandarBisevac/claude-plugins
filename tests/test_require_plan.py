#!/usr/bin/env python3
"""
The cases for `hooks/require-plan.py`, moved out of it - a hook, hyphenated, and the
one this repo dogfoods hardest: it is the gate that decides whether an edit happens.

The module comes through `_loader.load` by path out of `_harness.HOOKS_DIR`;
`_config` is imported directly, the way the hook imports it, because the fixtures
build configs from `_config.DEFAULTS` and the `o` group swaps `resolve_author` on the
module `_config._ledger_lib()` hands back.

SEVEN WRAPPERS WENT IN, TWO CAME OUT. `check`, `check_custom`, `check_graded` and
`check_knob` each re-implemented the same try/except around `decide` and printed
`(expected X, got Y)` on EVERY line; they now share one `_verdict()` built on
`_harness.attempt`, and that text is a DETAIL the harness renders only on failure.
`lkok`, `hok` and `ocheck` were already `check(label, cond, detail="")` with detail on
failure only - the exact contract `_harness` measured into the shared runner - so they
are simply bound to it. Seventeen further cases hand-rolled
`results.append(ok)` + `print("%s <label>")`; they call `check` now. The first
wrapper's name is `_expect` here, because `check` is the harness's.

THE ONE REBIND IS NOT THE `globals()` HAZARD. The `o` group swaps `resolve_author` on
the ledger module, and that module is fetched through `_config._ledger_lib()` - the
same cached object the production `_owner_note` path resolves the author through - so
it is seen from `tests/` exactly as it was from beside the hook, and it is restored in
a `finally`. Nothing here reads `globals()` or `vars()`, there is no `__file__`, no
path built off the suite's own directory, and no `split(a)[1].split(b)[0]`.

NO IMPORT EDGE MOVED WITH THIS SUITE, measured per CALL SITE. The `lk` group is the
only place in the file that named `_config._load_lock_lib()` directly, so that call
site left the hook - but the load it performs lives in `_config.py`, and production
still reaches it on every gated manifest write through
`_config.manifest_lock_conflict()`, which `decide()`'s lock branch calls. `_deps` does
not model `hooks/` as graph nodes at all (only the static hooks->scripts import ban),
so no `KNOWN_LAYER_DEBT` entry could have retired here even if one had.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (PLUGIN_ROOT, to read the executor brief)
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _config                                     # noqa: E402
import _task_outputs                               # noqa: E402  (a task's implicit fragment entries)

M = _loader.load(os.path.join(_harness.HOOKS_DIR, "require-plan.py"),
                 modname="require_plan")

# The name the runner sets on the session it starts, written out here rather than
# read from `_config`, so a renamed constant on one side is a failing case.
WRITER_MARKER = "AUDIT_WRITER_SESSION"


def _under_marker(value, fn):
    """`fn()` with the writer-session marker set to `value` - None for absent -
    and the caller's own value put back after, whatever `fn` did."""
    held = os.environ.get(WRITER_MARKER)
    try:
        if value is None:
            os.environ.pop(WRITER_MARKER, None)
        else:
            os.environ[WRITER_MARKER] = value
        return fn()
    finally:
        if held is None:
            os.environ.pop(WRITER_MARKER, None)
        else:
            os.environ[WRITER_MARKER] = held


# --- cases --------------------------------------------------------------------
def _cases(check):
    import platform
    import shutil

    tmp = Path(_harness.fixture_root("require-plan-selftest-"))
    sd = tmp / "state"
    ld = tmp / "logs"
    sd.mkdir(parents=True, exist_ok=True)
    ld.mkdir(parents=True, exist_ok=True)
    cfg = dict(_config.DEFAULTS)  # generic defaults, no project specifics

    # Pin the project dir. `decide` resolves the root via _config.repo_root, which
    # prefers CLAUDE_PROJECT_DIR over the payload's cwd — so run inside a real
    # session this suite was reading THIS repository's manifest. That was harmless
    # while the verdict ignored the manifest; now that its existence selects the
    # tier, an unpinned run would grade against whatever repo happens to be open.
    _prev_project_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)

    # Most cases below predate evidence grading and assert the fully-enforced
    # behaviour, so they run with enforce:true. The tiers themselves are exercised
    # by group (k), against real manifest fixtures.
    cfg["enforce"] = True

    def write_manifest(obj):
        """Write a manifest at the default manifestPath inside the temp project."""
        d = tmp / "docs" / "audit"
        d.mkdir(parents=True, exist_ok=True)
        (d / "audit-plan.json").write_text(json.dumps(obj), encoding="utf-8")

    def clear_manifest():
        shutil.rmtree(tmp / "docs", ignore_errors=True)

    session = "selftest-session-1"
    big = "\n".join("line %d" % i for i in range(120))  # 120 lines > 80

    def payload(tool, file_path, *, new_string=None, old_string=None,
                content=None, edits=None, new_source=None, sid=session,
                agent=None):
        ti = {}
        if tool == "NotebookEdit":
            ti["notebook_path"] = file_path
        else:
            ti["file_path"] = file_path
        if content is not None:
            ti["content"] = content
        if new_string is not None:
            ti["new_string"] = new_string
        if old_string is not None:
            ti["old_string"] = old_string
        if edits is not None:
            ti["edits"] = edits
        if new_source is not None:
            ti["new_source"] = new_source
        out = {"tool_name": tool, "tool_input": ti, "session_id": sid,
               "cwd": str(tmp)}
        if agent is not None:
            out["agent_id"] = agent
        return out

    def _read_events(path):
        """Non-blank rows of a gate-events feed, or [] when it was never
        written. A COUNT, never a presence test: the cases that use it are
        asserting how many verdicts a decision recorded."""
        try:
            return [x for x in path.read_text(encoding="utf-8").splitlines()
                    if x.strip()]
        except Exception:
            return []

    def _verdict(data, use_cfg, event="PreToolUse"):
        """`decide`'s verdict, or the exception text - the guard all four of
        this suite's wrappers hand-rolled, now borrowed from `_harness`."""
        ok, got = _harness.attempt(M.decide, data, cfg=use_cfg, state_dir=sd,
                                   logs_dir=ld, event=event)
        return got[0] if ok else got

    def _expect(name, expected, data, event="PreToolUse"):
        verdict = _verdict(data, cfg, event)
        check(name, verdict == expected,
              "expected %s, got %s" % (expected, verdict))

    # (a) exempt paths → allow
    _expect("a1 .md file", "allow", payload("Write", "README.md", content="hi"))
    _expect("a2 manifest json (docs/audit/**)", "allow",
          payload("Write", "docs/audit/x.json", content="{}"))
    _expect("a3 *.spec.ts", "allow",
          payload("Write", "src/foo/bar.spec.ts", content="test('x',()=>{})"))

    # (q) A1 (v0.36): a build config named like a test is NOT a test file. With
    # the gate enforced, `tsconfig.test.json` used to ride the `**/*.test.*`
    # exemption straight through; a real test file keeps it.
    _expect("q1 tsconfig.test.json is gated - config, not a test", "block",
          payload("Edit", "tsconfig.test.json", new_string=big,
                  sid="selftest-session-q1"))
    _expect("q2 a real test file stays exempt", "allow",
          payload("Edit", "src/foo/cart.test.ts", new_string=big,
                  sid="selftest-session-q1"))

    # (a4-a6) the manifest + its lock are never gated, even with a custom
    # manifestPath OUTSIDE the exempt globs
    cfg_custom = dict(cfg)
    cfg_custom["manifestPath"] = "planning/plan.json"

    def check_custom(name, expected, data):
        verdict = _verdict(data, cfg_custom)
        check(name, verdict == expected,
              "expected %s, got %s" % (expected, verdict))

    check_custom("a4 custom-path manifest edit allowed", "allow",
                 payload("Edit", "planning/plan.json", new_string=big,
                         sid="selftest-session-a4"))
    check_custom("a5 custom-path lockfile allowed", "allow",
                 payload("Write", "planning/plan.json.lock", content="{}",
                         sid="selftest-session-a4"))
    # The plan is the ORCHESTRATOR's, and the exemption said otherwise: a
    # subagent refused a source file could widen its own scope instead, and on a
    # live run four tasks out of five took that route because it was the only door
    # left open. A task that edits the plan it is judged by is a task nobody can
    # review. `agent_id` is present on a subagent's payload and absent on the main
    # agent's, which is `guard-bash-writes`' probe.
    _sub_man = dict(payload("Edit", "planning/plan.json", new_string=big,
                            sid="selftest-a4sub"))
    _sub_man["agent_id"] = "exec-91c2"
    _v_sub, _m_sub = M.decide(_sub_man, cfg=cfg_custom, state_dir=sd,
                              logs_dir=ld)
    check("a4b a SUBAGENT is refused the manifest, which the orchestrator is "
          "allowed - the writer's brief once said so and only the "
          "guard can be checked",
          _v_sub == "block" and "belongs to the orchestrator" in _m_sub,
          repr((_v_sub, _m_sub[:120])))
    check("a4c ...and the refusal points at the real remedy - tell the "
          "orchestrator - rather than at a wider scope this agent cannot grant "
          "itself, and names the case it exists for",
          "tell the orchestrator" in _m_sub
          and "plan-gate refusal on a source file" in _m_sub, repr(_m_sub))
    # A REFUSAL A SUBAGENT CANNOT ACT ON WITHOUT A HUMAN. "Tell the orchestrator
    # what you need - a wider `files` scope, a status change, a new task" named
    # three writes and no verb, so the report back had to be turned into a command
    # by somebody else. `_declaration_note` had already paid for this on its
    # unstarted branch and names `/audit:task start`; this is the same repair on
    # the two clauses that still had it.
    check("a4e ...and each of the three writes it may ask for is named as a "
          "COMMAND, so the report the subagent stops to write is already "
          "actionable",
          "/audit:task scope" in _m_sub and "/audit:task start" in _m_sub
          and "/audit:task add" in _m_sub, repr(_m_sub))
    check("a4f ...marked as the ORCHESTRATOR's commands, because naming a verb "
          "to an agent forbidden to run it is how the manifest got edited from "
          "inside a task in the first place",
          "not yours to run" in _m_sub, repr(_m_sub))
    _sub_shard = dict(payload("Edit", "planning/phases/P1.json", new_string=big,
                              sid="selftest-a4sub2"))
    _sub_shard["agent_id"] = "exec-91c2"
    check("a4d ...and the phase SHARDS go with it, because that is where a task's "
          "own status, scope and outcome actually live",
          _verdict(_sub_shard, cfg_custom) == "block",
          repr(_verdict(_sub_shard, cfg_custom)))
    # A WRITER SESSION THE RUNNER STARTED IS A SUBAGENT TO THIS GATE. It is a
    # top-level `claude -p` session, so its payload carries no `agent_id` and the
    # probe above reads it as the orchestrator - the one writer the plan is open
    # to. The runner marks the session's environment instead. Each payload below
    # carries NO agent_id; only the marker differs, and each run takes a session
    # of its own so no state one run leaves can decide another.

    def _ws_decide(marker, sid, path="planning/plan.json"):
        data = payload("Edit", path, new_string=big, sid=sid)
        return _under_marker(marker, lambda: M.decide(
            data, cfg=cfg_custom, state_dir=sd, logs_dir=ld))

    _ws_on = _ws_decide("writer", "selftest-wsp1")
    _ws_off = _ws_decide(None, "selftest-wsp2")
    check("wsp1 a payload with NO agent_id but the writer-session marker, editing "
          "the manifest, is refused the way a subagent is - today it passes as the "
          "orchestrator: %r" % ((_ws_on[0], _ws_on[1][:120]),),
          _ws_on[0] == "block" and "belongs to the orchestrator" in _ws_on[1],
          repr(_ws_on))
    check("wsp2 ...and the same payload without the marker is the orchestrator's, "
          "allowed exactly as a4 allows it: %r" % (_ws_off[0],),
          _ws_off[0] == "allow" and _verdict(
              payload("Edit", "planning/plan.json", new_string=big,
                      sid="selftest-wsp2b"), cfg_custom) == "allow",
          repr(_ws_off))
    # The marker may only ADD restriction: a reviewer's, and a value naming no
    # role at all, are refused the manifest and its shards like the writer's.
    _ws_more = [(m, p, _ws_decide(m, "selftest-wsp3-%d" % i, p)[0])
                for i, (m, p) in enumerate(
                    [("reviewer", "planning/plan.json"),
                     ("orchestrator", "planning/plan.json"),
                     ("0", "planning/plan.json"),
                     ("writer", "planning/phases/P1.json")])]
    check("wsp3 a reviewer's marker, a forged value naming the orchestrator or "
          "nothing, and a shard edit under the marker are each refused: %r"
          % (_ws_more,),
          all(v == "block" for _m, _p, v in _ws_more))
    # a5b-a5d: the SHARDS of a custom-path manifest. The orchestrator writes
    # `<manifest dir>/phases/<phaseId>.json` on every bookkeeping step, and exact
    # equality with manifestPath does not match those. At the default path it
    # worked by accident — `docs/audit/**` swallows the shards — so a phase run on
    # a custom sharded path died one step in, right after phase entry set
    # `in_progress` and flipped the gate to deny. Found by running the pipeline in
    # a sandbox whose manifest was not at the default path.
    check_custom("a5b custom-path phase shard allowed", "allow",
                 payload("Edit", "planning/phases/P1.json", new_string=big,
                         sid="selftest-session-a5b"))
    check_custom("a5c custom-path bugfix shard allowed", "allow",
                 payload("Edit", "planning/phases/BF1.json", new_string=big,
                         sid="selftest-session-a5c"))
    # Scoped to phases/*.json, NOT to the manifest's directory: a manifest at the
    # repo root would make that directory `.` and bypass the gate for everything.
    check_custom("a5d a non-shard file beside the manifest is still gated", "block",
                 payload("Edit", "planning/notes.json", new_string=big,
                         sid="selftest-session-a5d"))
    check_custom("a5e a non-JSON file inside phases/ is still gated", "block",
                 payload("Edit", "planning/phases/notes.txt", new_string=big,
                         sid="selftest-session-a5e"))
    check_custom("a6 sibling file still gated", "block",
                 payload("Write", "planning/other.json", content=big,
                         sid="selftest-session-a6"))

    # (lk) The concurrency lock, ENFORCED. Everything above decides whether an edit
    # is in the plan; this decides whether this session is the one holding the pen.
    # It is the only denial here that is not about the plan, so it gets pinned in
    # both directions and on every fail-open path — an unattributable lock that
    # could deny would brick legitimate work in a plugin that fails open by design.
    import subprocess as _sp
    _git = shutil.which("git")
    if not _git:
        print("SKIP lk* (git is not on PATH)")
    else:
        lkroot = Path(tempfile.mkdtemp(prefix="require-plan-lock-"))
        _harness.git(None, "init", "-q", str(lkroot), prefix=(_git,))
        (lkroot / "audit" / "phases").mkdir(parents=True, exist_ok=True)
        # From DEFAULTS, not from `cfg` — earlier cases mutate that dict (enforce),
        # and the lock check must be pinned independently of whichever plan tier
        # happens to be in force when this block runs.
        lkcfg = dict(_config.DEFAULTS)
        lkcfg["manifestPath"] = "audit/plan.json"
        lockdir = Path(_config._load_lock_lib().lock_dir(str(lkroot)))
        lockdir.mkdir(parents=True, exist_ok=True)

        def put_lock(name, **fields):
            info = {"hostname": platform.node(),
                    "startedAt": _config.utc_stamp(), "note": "phase run"}
            info.update(fields)
            with open(lockdir / (name + ".lock"), "w", encoding="utf-8") as fh:
                json.dump(info, fh)

        # `lkok` was already the harness's shape - a label and a condition -
        # so it is simply `check`. These are plain assertions about the TEXT of
        # a refusal, which is the part a human acts on.
        lkok = check

        def lk(name, expected, rel, sid, event="PreToolUse"):
            data = payload("Edit", str(lkroot / rel), new_string=big, sid=sid)
            data["cwd"] = str(lkroot)
            data["hook_event_name"] = event
            got, msg = M.decide(data, cfg=lkcfg, state_dir=sd, logs_dir=ld,
                                event=event)
            check(name, got == expected,
                  "expected %s, got %s" % (expected, got))
            return msg

        _prev_lk = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = str(lkroot)
        try:
            lk("lk0 no lock at all -> the shard is writable", "allow",
               "audit/phases/P1.json", "sess-B")

            # A live holder. os.getpid() is a pid that is certainly running.
            put_lock("phase-P1", sessionId="sess-A", pid=os.getpid())
            msg = lk("lk1 another LIVE session's phase lock denies the shard", "block",
                     "audit/phases/P1.json", "sess-B")
            lkok("lk1b the denial names the holder", "sess-A" in msg)
            lkok("lk1c and the basis for calling it live", "is running on this host" in msg)
            lkok("lk1d and the one command that resolves it",
                  "audit-lock.py\" acquire phase-P1 --takeover" in msg)
            lk("lk2 the holder itself still writes freely", "allow",
               "audit/phases/P1.json", "sess-A")
            lk("lk3 a lock on P1 says nothing about P2", "allow",
               "audit/phases/P2.json", "sess-B")
            lk("lk4 nor about the index", "allow", "audit/plan.json", "sess-B")

            # An abandoned holder is not a denial case: nobody is writing against
            # you, so blocking would add friction after a crash and protect nothing.
            dead = _sp.Popen([sys.executable, "-c", "pass"]); dead.wait()
            put_lock("phase-P1", sessionId="sess-A", pid=dead.pid)
            msg = lk("lk5 an ABANDONED holder warns instead of denying", "warn",
                     "audit/phases/P1.json", "sess-B")
            lkok("lk5b the warning still says the lock is there",
                  "no longer running" in msg and "--takeover" in msg)

            # Fail-open paths. Each of these must allow, and each is a different
            # reason the lock cannot be attributed to anyone.
            put_lock("phase-P1", pid=os.getpid())
            lk("lk6 a lock with no sessionId can never deny", "allow",
               "audit/phases/P1.json", "sess-B")
            put_lock("phase-P1", sessionId="sess-A", pid=os.getpid())
            lk("lk7 nor can it deny a session with no id of its own", "allow",
               "audit/phases/P1.json", "")
            with open(lockdir / "phase-P1.lock", "w", encoding="utf-8") as fh:
                fh.write("{not json")
            lk("lk8 an unreadable lock allows", "allow",
               "audit/phases/P1.json", "sess-B")

            # The index tier, and the boundary: a lock governs manifest paths only.
            os.unlink(lockdir / "phase-P1.lock")
            put_lock("index", sessionId="sess-A", pid=os.getpid())
            msg = lk("lk9 a live index lock denies an index write", "block",
                     "audit/plan.json", "sess-B")
            lkok("lk9b and names the index tier", "index lock" in msg)
            lk("lk10 but not a shard write", "allow", "audit/phases/P1.json", "sess-B")
            msg = lk("lk11 an ordinary source file is untouched by the lock",
                     "observe", "src/other.py", "sess-B")
            # Not `"lock" not in msg`: "blocked" contains "lock". Assert on the
            # phrases the lock verdict actually uses.
            lkok("lk11b and its verdict talks about the plan, never the lock",
                 "would have blocked" in msg
                 and "under the" not in msg and "audit-lock.py" not in msg)

            # Post cannot deny; main() is what enforces that, so pin it there.
            put_lock("phase-P1", sessionId="sess-A", pid=os.getpid())
            lk("lk12 the verdict is the same on the Post pass", "block",
               "audit/phases/P1.json", "sess-B", event="PostToolUse")
            lkok("lk12b but main() prints no deny payload on Post",
                  "PostToolUse" in M._warn_payload("x")["hookSpecificOutput"]["hookEventName"])
        finally:
            if _prev_lk is None:
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
            else:
                os.environ["CLAUDE_PROJECT_DIR"] = _prev_lk
            shutil.rmtree(lkroot, ignore_errors=True)

    # (b) the slot is taken at Pre - the shell arm takes the same slot at its
    #     own Pre, so a slot left free until Post was a window - and the
    #     matching Post confirms it.
    sess_b = "selftest-session-b"
    p_first = payload("Write", "src/foo/a.ts", content="export const a = 1;",
                      sid=sess_b)
    _expect("b1 first small file (Pre) allowed", "allow", p_first)
    gate = sd / ("plan-gate-%s.json" % sess_b)

    def slot_b():
        """The slot read off disk, not through the reader under test."""
        if not gate.exists():
            return []
        return json.loads(gate.read_text(encoding="utf-8")).get("files")

    check("b2 Pre took the slot for the file it allowed",
          slot_b() == ["src/foo/a.ts"], slot_b())
    _expect("b3 a second small file before the first one's Post is already a "
            "second file", "block",
            payload("Write", "src/foo/b.ts", content="export const b = 2;",
                    sid=sess_b))
    _expect("b4 Post of the first file confirms it", "allow", p_first,
            event="PostToolUse")
    check("b5 the slot still names the first file after Post",
          slot_b() == ["src/foo/a.ts"], slot_b())
    _expect("b6 second distinct file after Post blocks", "block",
          payload("Write", "src/foo/b.ts", content="export const b = 2;", sid=sess_b))
    _expect("b7 same first file again allowed", "allow", p_first)

    # (b2) the free file is per dispatched attempt, not per session: every
    #      subagent of one orchestrator session carries the SAME session_id, so
    #      the first executor spent the budget for all the later ones and a later
    #      refusal named a file the current executor never edited.
    sess_ag = "selftest-session-agents"

    def small(name, agent=None):
        return payload("Write", "src/ag/%s.ts" % name,
                       content="export const x = 1;", sid=sess_ag, agent=agent)

    _expect("b8 the first agent's first small file is its free file", "allow",
            small("one", "exec-aaaa"))
    _expect("b9 a second agent of the same session gets its own free file",
            "allow", small("two", "exec-bbbb"))
    _expect("b10 the main loop still has its own, apart from both agents",
            "allow", small("main"))
    def _verdict_text(data):
        return M.decide(data, cfg=cfg, state_dir=sd, logs_dir=ld,
                        event="PreToolUse")

    msg_ag = _verdict_text(small("three", "exec-aaaa"))
    check("b11 a second file of the first agent is refused, naming its own "
          "file, the agent that spent the slot and when",
          msg_ag[0] == "block" and "src/ag/one.ts" in msg_ag[1]
          and "exec-aaaa" in msg_ag[1] and "src/ag/two.ts" not in msg_ag[1]
          and re.search(r"at 20\d\d-\d\d-\d\dT", msg_ag[1]) is not None,
          repr(msg_ag))
    msg_main = _verdict_text(small("four"))
    check("b12 the main loop's refusal names the main loop, not an agent",
          msg_main[0] == "block" and "src/ag/main.ts" in msg_main[1]
          and "exec-" not in msg_main[1] and "main" in msg_main[1],
          repr(msg_main))

    # (c) magnitude: many lines, single-line blob, deletion-heavy edit
    _expect("c1 large new file blocks", "block",
          payload("Write", "src/foo/huge.ts", content=big, sid="selftest-session-c"))
    _expect("c2 single-line 20k-char blob blocks", "block",
          payload("Write", "src/foo/min.js", content="x" * 20000,
                  sid="selftest-session-c2"))
    _expect("c3 deletion-heavy edit blocks", "block",
          payload("Edit", "src/foo/mod.ts", new_string="// removed",
                  old_string=big + big, sid="selftest-session-c3"))
    _expect("c4 big NotebookEdit blocks", "block",
          payload("NotebookEdit", "notebooks/train.ipynb", new_source=big,
                  sid="selftest-session-c4"))
    _expect("c5 small NotebookEdit is the free slot", "allow",
          payload("NotebookEdit", "notebooks/train.ipynb", new_source="print(1)",
                  sid="selftest-session-c5"))

    # (d) with no in_progress task (empty tmp manifest), an uncovered file blocks
    _expect("d1 uncovered file blocks", "block",
          payload("Edit", "src/example/module.ts", new_string=big,
                  sid="selftest-session-d"))

    # (e) armed bypass: Pre observes without consuming; Post consumes + logs
    sess_e = "selftest-session-e"
    bp = sd / ("plan-bypass-%s.json" % sess_e)
    bp.write_text(json.dumps({"ts": _config.local_stamp(), "reason": "selftest"}),
                  encoding="utf-8")
    p_bypass = payload("Write", "src/foo/bypassed.ts", content=big, sid=sess_e)
    _expect("e1 armed bypass (Pre) allows", "allow", p_bypass)
    check("e2 Pre left the bypass armed", bp.exists())
    _expect("e3 Post consumes the bypass", "allow", p_bypass, event="PostToolUse")
    check("e4 bypass consumed (single-use)", not bp.exists())

    # (f) bypass consumption writes to the provided logs_dir
    log_file = ld / "plan-bypass.log"
    wrote = log_file.exists() and "session=%s" % sess_e in log_file.read_text(
        encoding="utf-8")
    check("f1 bypass logged to provided logs_dir", wrote)

    # (j) deny payload is canonical PreToolUse JSON
    # The hook's own name in front of the reason is pinned byte for byte by
    # test__config.py's shared-payload case; this one holds the shape.
    blob = json.loads(json.dumps(_config.deny_payload("why")))
    hso = blob.get("hookSpecificOutput") or {}
    check("j1 deny payload is canonical PreToolUse JSON",
          hso.get("hookEventName") == "PreToolUse"
          and hso.get("permissionDecision") == "deny"
          and hso.get("permissionDecisionReason") == "why")

    # (k) evidence grading. Same out-of-policy edit at each tier; only the amount
    #     the gate knows changes. cfg_graded drops the enforce override the rest of
    #     this suite uses.
    cfg_graded = dict(cfg)
    cfg_graded["enforce"] = False

    def check_graded(name, expected, data, event="PreToolUse"):
        verdict = _verdict(data, cfg_graded, event)
        check(name, verdict == expected,
              "expected %s, got %s" % (expected, verdict))

    def offending(sid):
        return payload("Edit", "src/graded/mod.ts", new_string=big, sid=sid)

    clear_manifest()
    check_graded("k1 no manifest -> observe, never block", "observe",
                 offending("selftest-k1"))

    write_manifest({"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "p", "status": "done",
         "tasks": [{"id": "P1.1", "title": "t", "status": "done"}]}]})
    check_graded("k2 manifest holding phases, nothing running -> block: the "
                 "plan exists, so an edit outside a running phase waits for one",
                 "block", offending("selftest-k2"))
    write_manifest({"meta": {"version": 2}, "phases": []})
    check_graded("k2b a manifest holding no phase keeps the warn tier", "warn",
                 offending("selftest-k2b"))

    write_manifest({"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "p", "status": "in_progress",
         "tasks": [{"id": "P1.1", "title": "t", "status": "pending"}]}]})
    check_graded("k3 manifest + running phase -> block", "block",
                 offending("selftest-k3"))

    # (np) A PLAN WITH PHASES AND NONE RUNNING. Edits past a session's free file
    #      used to be reported only after they landed, so a session could change
    #      several files before any phase existed. The step sits on the ladder:
    #      the free file stays free, a read is never graded, the tiers with no
    #      manifest and with no phase are unchanged, and a pin outranks it.
    np_plan = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "p", "status": "done",
         "tasks": [{"id": "P1.1", "title": "t", "status": "done"}]}]}

    def np_decide(data, use_cfg=None, event="PreToolUse"):
        ok, got = _harness.attempt(M.decide, data, cfg=use_cfg or cfg_graded,
                                   state_dir=sd, logs_dir=ld, event=event)
        return got if ok else ("raised", str(got))

    def np_spend(sid, use_cfg=None):
        return np_decide(payload("Write", "src/np/free-%s.ts" % sid,
                                 content="const a = 1;", sid=sid), use_cfg)

    def np_second(sid, agent=None):
        return payload("Edit", "src/np/second.ts", new_string="const b = 2;",
                       sid=sid, agent=agent)

    write_manifest(np_plan)
    np_free = np_spend("selftest-np1")
    check("np1 with phases and none running, the session's first small file "
          "is still its free file: %r" % (np_free,), np_free[0] == "allow")
    np_again = np_decide(payload("Write", "src/np/free-selftest-np1.ts",
                                 content="const a = 2;", sid="selftest-np1"))
    check("np1b ...and editing that free file again is still allowed: %r"
          % (np_again,), np_again[0] == "allow")
    np_v, np_m = np_decide(np_second("selftest-np1"))
    check("np2 the next small edit to ANOTHER file is denied at PreToolUse, "
          "before it lands: %r" % ((np_v, np_m[:120]),), np_v == "block")
    check("np3 ...naming that no phase is running and the two commands that "
          "add a phase and start it, each once - and not the running-phase "
          "cause, which would be false here: %r" % (np_m,),
          "no phase is in_progress" in np_m
          and np_m.count('/audit:phase add "<title>" --outcome') == 1
          and np_m.count("/audit:phase <the id add printed>") == 1
          and "is in_progress, so edits are held" not in np_m
          and "Phase ?" not in np_m)
    np_read = np_decide({"tool_name": "Read", "session_id": "selftest-np1",
                         "cwd": str(tmp),
                         "tool_input": {"file_path": str(tmp / "src/np/x.ts")}})
    check("np4 a read-only tool in that same session is never graded: %r"
          % (np_read,), np_read[0] == "allow")
    np_main_free = np_spend("selftest-np5")
    np_sub = np_decide(np_second("selftest-np5", agent="exec-np"))
    np_ag_free = np_decide(payload("Write", "src/np/ag-free.ts",
                                   content="const a = 1;", sid="selftest-np6",
                                   agent="exec-np6"))
    np_ag_v, np_ag_m = np_decide(np_second("selftest-np6", agent="exec-np6"))
    check("np5 a subagent whose own free file is spent is refused too, told "
          "to stop, with the same no-phase cause: %r"
          % ((np_ag_free[0], np_ag_v, np_ag_m[:160]),),
          np_ag_free[0] == "allow" and np_ag_v == "block"
          and "YOU ARE A SUBAGENT" in np_ag_m
          and "no phase is in_progress" in np_ag_m)
    check("np5b ...while a different writer's spent slot does not spend it: "
          "the agent's first file is its own free one: %r"
          % ((np_main_free[0], np_sub[0]),),
          np_main_free[0] == "allow" and np_sub[0] == "allow")

    write_manifest({"meta": {"version": 2}, "phases": []})
    np_spend("selftest-np7")
    np_nophase = np_decide(np_second("selftest-np7"))
    check("np7 a manifest holding no phase keeps today's warn tier past the "
          "free file: %r" % ((np_nophase[0],),), np_nophase[0] == "warn")
    clear_manifest()
    np_spend("selftest-np8")
    np_none = np_decide(np_second("selftest-np8"))
    check("np8 no manifest at all keeps today's observe tier past the free "
          "file: %r" % ((np_none[0],),), np_none[0] == "observe")

    write_manifest({"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "p", "status": "done",
         "tasks": [{"id": "P1.1", "title": "t", "status": "done"}]},
        {"id": "P2", "title": "q", "status": "in_progress", "tasks": [
            {"id": "P2.1", "title": "t", "status": "in_progress",
             "files": ["src/np/second.ts"]}]}]})
    np_spend("selftest-np9")
    np_cov = np_decide(np_second("selftest-np9"))
    check("np9 while a phase runs, an edit its task covers is allowed past "
          "the free file: %r" % ((np_cov[0],),), np_cov[0] == "allow")
    np_unc_v, np_unc_m = np_decide(payload("Edit", "src/np/stray.ts",
                                           new_string="x = 1",
                                           sid="selftest-np9"))
    check("np9b ...and an uncovered one is refused with the RUNNING phase as "
          "its cause, not the no-phase step: %r" % (np_unc_m[:200],),
          np_unc_v == "block" and "Phase P2 is in_progress" in np_unc_m
          and "no phase is in_progress" not in np_unc_m)

    write_manifest(np_plan)
    for np_pin, np_want in (("warn", "warn"), ("observe", "observe"),
                            ("ask", "ask")):
        np_cfg = dict(cfg_graded)
        np_cfg["planGate"] = np_pin
        np_sid = "selftest-np-pin-%s" % np_pin
        np_spend(np_sid, np_cfg)
        np_pinned = np_decide(np_second(np_sid), np_cfg)
        check("np10 planGate pinned to %r keeps that tier with phases and none "
              "running - the pin outranks the step: %r"
              % (np_pin, np_pinned[0]), np_pinned[0] == np_want)
    clear_manifest()

    # A covered file is allowed on the strictest tier — grading changes only the
    # verdict for edits that were already out of policy.
    write_manifest({"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
            {"id": "P1.1", "title": "t", "status": "in_progress",
             "files": ["src/graded/covered.ts"]}]}]})
    check_graded("k4 a covered file is allowed even at the deny tier", "allow",
                 payload("Edit", "src/graded/covered.ts", new_string=big,
                         sid="selftest-k4"))
    # A directory declared WITHOUT a trailing slash opens the gate for what is
    # under it and not for a sibling sharing only the prefix; the old matcher
    # opened neither.
    write_manifest({"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
            {"id": "P1.1", "title": "t", "status": "in_progress",
             "files": ["src/dirdecl"]}]}]})
    check_graded("k4b a slash-less directory entry opens the gate for a file "
                 "under it", "allow",
                 payload("Edit", "src/dirdecl/a.ts", new_string=big,
                         sid="selftest-k4b"))
    check_graded("k4c ...and not for a sibling sharing only its prefix",
                 "block",
                 payload("Edit", "src/dirdecl-old/a.ts", new_string=big,
                         sid="selftest-k4c"))
    check_graded("k5 an exempt glob is allowed at the deny tier", "allow",
                 payload("Write", "README.md", content=big, sid="selftest-k5"))

    # The free small-file slot survives grading, on every tier.
    clear_manifest()
    check_graded("k6 a first small file is still allowed under observe", "allow",
                 payload("Write", "src/graded/small.ts", content="const a = 1;",
                         sid="selftest-k6"))

    # Observe records at Post so the next prompt can report it once; Pre does not.
    clear_manifest()
    obs_sid = "selftest-k7"
    obs_file = sd / ("plan-gate-observed-%s.json" % obs_sid)
    check_graded("k7 observe on Pre writes no tally", "observe",
                 offending(obs_sid))
    check("k8 Pre leaves the observe tally unwritten", not obs_file.exists())
    check_graded("k9 observe on Post still observes", "observe",
                 offending(obs_sid), event="PostToolUse")
    try:
        tally = json.loads(obs_file.read_text(encoding="utf-8"))
    except Exception:
        tally = {}
    check("k10 Post records the file in the observe tally (%r)"
          % (tally.get("files"),),
          tally.get("files") == ["src/graded/mod.ts"])

    # The tally name has to fall under the existing GC prefixes or it leaks forever.
    check("k11 the tally filename is swept by detect-plan-skip's GC prefixes",
          obs_file.name.startswith("plan-gate-"))
    check("k12 the tally does not collide with the free-file slot",
          obs_file.name != ("plan-gate-%s.json" % obs_sid))

    # enforce:true restores the pre-0.20 behaviour on the weakest evidence.
    check_graded("k13 enforce:false with no manifest observes", "observe",
                 offending("selftest-k13"))
    cfg_enforced = dict(cfg_graded)
    cfg_enforced["enforce"] = True
    verdict = _verdict(offending("selftest-k14"), cfg_enforced)
    check("k14 enforce:true blocks with no manifest at all (expected block, "
          "got %s)" % (verdict,), verdict == "block")

    # The warn payload must not be a permissionDecision — emitting `allow` would
    # auto-approve the tool call and bypass the user's own prompt.
    wp = json.loads(json.dumps(M._warn_payload("why")))
    hso = wp.get("hookSpecificOutput") or {}
    check("k15 warn is additionalContext on Post, never a permissionDecision",
          "permissionDecision" not in hso
          and hso.get("hookEventName") == "PostToolUse"
          and str(hso.get("additionalContext", ""))
          .startswith("[require-plan]"))

    # (g) the planGate knob, and the ask tier (v0.34 B1). Everything above
    # step 6 is untouched by pinning a tier: an exempt file, a covered file and
    # the first small file are allowed on EVERY tier, ask included (the k4/k5
    # rule, re-proven under the knob).
    def check_knob(name, expected, data, use_cfg=None, event="PreToolUse"):
        verdict = _verdict(data, use_cfg, event)
        check(name, verdict == expected,
              "expected %s, got %s" % (expected, verdict))

    cfg_ask = dict(cfg_graded)
    cfg_ask["planGate"] = "ask"
    clear_manifest()
    check_knob("g1 planGate:'ask' turns an out-of-policy edit into ask", "ask",
               offending("selftest-g1"), use_cfg=cfg_ask)
    check_knob("g2 an exempt file is allowed at the ask tier", "allow",
               payload("Write", "README.md", content=big, sid="selftest-g2"),
               use_cfg=cfg_ask)
    write_manifest({"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
            {"id": "P1.1", "title": "t", "status": "in_progress",
             "files": ["src/graded/covered.ts"]}]}]})
    check_knob("g3 a covered file is allowed at the ask tier", "allow",
               payload("Edit", "src/graded/covered.ts", new_string=big,
                       sid="selftest-g3"), use_cfg=cfg_ask)
    clear_manifest()
    check_knob("g4 the first small file is still free under ask", "allow",
               payload("Write", "src/graded/small.ts", content="const a=1;",
                       sid="selftest-g4"), use_cfg=cfg_ask)
    cfg_pin_deny = dict(cfg_graded)
    cfg_pin_deny["planGate"] = "deny"
    check_knob("g5 planGate:'deny' blocks with no manifest at all", "block",
               offending("selftest-g5"), use_cfg=cfg_pin_deny)
    write_manifest({"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "p", "status": "in_progress",
         "tasks": [{"id": "P1.1", "title": "t", "status": "pending"}]}]})
    cfg_pin_obs = dict(cfg_graded)
    cfg_pin_obs["planGate"] = "observe"
    check_knob("g6 planGate:'observe' observes even while a phase runs", "observe",
               offending("selftest-g6"), use_cfg=cfg_pin_obs)
    cfg_both = dict(cfg_graded)
    cfg_both.update(planGate="observe", enforce=True)
    check_knob("g7 planGate beats enforce when both are set", "observe",
               offending("selftest-g7"), use_cfg=cfg_both)
    check_knob("g8 ask is the verdict on the Post pass too - main() is what "
               "turns it into silence (the edit happened = the human approved)",
               "ask", offending("selftest-g8"), use_cfg=cfg_ask,
               event="PostToolUse")
    clear_manifest()

    # The ask payload's SHAPE is the pinned contract - the dialog itself cannot
    # be driven by a selftest (mirror of j1 and k15).
    ap = json.loads(json.dumps(_config.ask_payload("why")))
    hso = ap.get("hookSpecificOutput") or {}
    check("g9 the ask payload is a canonical PreToolUse 'ask' decision",
          hso.get("hookEventName") == "PreToolUse"
          and hso.get("permissionDecision") == "ask"
          and hso.get("permissionDecisionReason") == "why")

    # main() routing: Pre prints the ask payload; Post prints nothing (silence
    # is the approval record - the gate event feed carries the trace).
    import io as _io
    gproj = Path(_harness.fixture_root("require-plan-ask-"))
    (gproj / ".claude").mkdir(parents=True, exist_ok=True)
    (gproj / ".claude" / "audit.config.json").write_text(
        json.dumps({"planGate": "ask"}), encoding="utf-8")

    def drive_main(event):
        _stdin, _stdout = sys.stdin, sys.stdout
        cap = _io.StringIO()
        code = None
        _prev = os.environ.get("CLAUDE_PROJECT_DIR")
        try:
            sys.stdin = _io.StringIO(json.dumps(
                {"tool_name": "Edit", "session_id": "ask-main",
                 "hook_event_name": event,
                 "tool_input": {"file_path": "src/asked.ts", "new_string": big},
                 "cwd": str(gproj)}))
            sys.stdout = cap
            os.environ["CLAUDE_PROJECT_DIR"] = str(gproj)
            try:
                M.main()
            except SystemExit as exc:
                code = exc.code
        finally:
            sys.stdin, sys.stdout = _stdin, _stdout
            if _prev is None:
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
            else:
                os.environ["CLAUDE_PROJECT_DIR"] = _prev
        return code, cap.getvalue()

    code, spoke = drive_main("PreToolUse")
    try:
        blob = json.loads(spoke) if spoke.strip() else {}
    except Exception:
        blob = {}
    check("g10 main() on Pre prints the ask payload and exits 0",
          code in (0, None) and (blob.get("hookSpecificOutput") or {})
          .get("permissionDecision") == "ask"
          and str((blob.get("hookSpecificOutput") or {})
                  .get("permissionDecisionReason", ""))
          .startswith("[require-plan]"))
    code, spoke = drive_main("PostToolUse")
    check("g11 main() on Post prints NOTHING for ask - the edit happening "
          "IS the approval", code in (0, None) and spoke == "")
    shutil.rmtree(gproj, ignore_errors=True)

    # (h) what a refusal SAYS, by actual cause, and the bypass TTL (B4).
    # The deny used to claim "A phase is in_progress" whether or not one was -
    # enforce:true with an empty repo produced a sentence that was flatly false,
    # and nothing pinned the text, which is how the bug shipped.
    def deny_msg(use_cfg, sid):
        try:
            return M.decide(offending(sid), cfg=use_cfg, state_dir=sd,
                          logs_dir=ld)
        except Exception as exc:  # pragma: no cover
            return ("EXC", str(exc))

    # `hok` and `ocheck` below were already `check(label, cond, detail="")`,
    # detail rendered on failure only - the exact contract `_harness` measured
    # into the shared runner, so they are that runner.
    hok = check

    clear_manifest()
    cfg_leg = dict(cfg_graded)
    cfg_leg["enforce"] = True
    v, m = deny_msg(cfg_leg, "selftest-h1")
    hok("h1 enforce:true with NO phase running blames the config, not a "
        "phantom phase",
        v == "block" and "enforce: true" in m and "legacy" in m
        and "A phase is in_progress" not in m, repr(m))
    cfg_pin = dict(cfg_graded)
    cfg_pin["planGate"] = "deny"
    v, m = deny_msg(cfg_pin, "selftest-h2")
    hok("h2 planGate:'deny' names the knob and says it holds regardless of "
        "what is running",
        v == "block" and 'planGate is set to "deny"' in m
        and "regardless of what is running" in m, repr(m))
    write_manifest({"meta": {"version": 2}, "phases": [
        {"id": "P3", "title": "p", "status": "in_progress",
         "tasks": [{"id": "P3.1", "title": "t", "status": "pending"}]}]})
    v, m = deny_msg(cfg_graded, "selftest-h3")
    hok("h3 a real running phase is NAMED - 'phase P3', not 'a phase'",
        v == "block" and "Phase P3 is in_progress" in m, repr(m))
    # The remedy used to be one text for everybody: "add a task
    # covering this file to <manifest>". A subagent may not edit the manifest and
    # has no channel to the human, so that line sent it into an action it is
    # forbidden to take - one executor stopped to ask the operator which of two
    # things IT should do, and in another run the same refusal produced three
    # different resolutions, four of them the agent editing the manifest itself
    # because `docs/audit/**` is exempt from this gate.
    hok("h4 the ORCHESTRATOR's refusal offers the two ways forward, and tells it "
        "to continue a running subagent rather than replace it",
        "add a task covering this file" in m
        and "do not re-spawn it" in m, repr(m))
    _sub = dict(offending("selftest-h4b"))
    _sub["agent_id"] = "exec-7f3a"
    _vs, _ms = M.decide(_sub, cfg=cfg_graded, state_dir=sd, logs_dir=ld)
    hok("h4b a SUBAGENT is told to stop and report to the orchestrator, and is "
        "NOT told to edit a manifest it may not touch - the payload carries "
        "`agent_id` only for a subagent, which is the probe guard-bash-writes "
        "already uses",
        _vs == "block" and "YOU ARE A SUBAGENT" in _ms
        and "report to the orchestrator" in _ms
        and "add a task covering this file" not in _ms, repr(_ms))
    # THE PLAN-GATE VERDICT, not only the manifest refusal: a runner-started
    # session with no agent_id is told what a subagent is told, and the same
    # payload without the marker still hears the orchestrator's remedy.
    _ws_gate_on = _under_marker("writer", lambda: M.decide(
        offending("selftest-wsp4"), cfg=cfg_graded, state_dir=sd, logs_dir=ld))
    _ws_gate_off = _under_marker(None, lambda: M.decide(
        offending("selftest-wsp4b"), cfg=cfg_graded, state_dir=sd, logs_dir=ld))
    hok("wsp4 a writer session's out-of-scope edit, with no agent_id, gets the "
        "subagent's refusal - stop and report - and not the orchestrator's remedy",
        _ws_gate_on[0] == "block" and "YOU ARE A SUBAGENT" in _ws_gate_on[1]
        and "add a task covering this file" not in _ws_gate_on[1],
        repr(_ws_gate_on))
    hok("wsp5 ...and without the marker the same edit still gets the "
        "orchestrator's refusal, unchanged",
        _ws_gate_off[0] == "block" and "YOU ARE A SUBAGENT" not in _ws_gate_off[1]
        and "add a task covering this file" in _ws_gate_off[1],
        repr(_ws_gate_off))
    # THE REMEDY IT NAMES HAS TO EXIST WHERE THE READER IS STANDING. This
    # sentence promised a widening flatly, and at sign-off that is false:
    # `in_progress_task_map` reads only `in_progress` tasks, sign-off runs when
    # every task is `done`, so nothing is covered - and widening a finished task
    # settles an index without opening an edit. A live run spent three fix-run
    # subagents discovering that. A refusal naming a remedy the reader cannot
    # reach is worse than one naming none: it sends them to spend the spawn twice.
    hok("h4b2 the remedy it promises is the one the orchestrator can actually "
        "reach: BOTH routes, because widening is unavailable at sign-off and a "
        "flat promise of it was measured false",
        "either widen the scope" in _ms and "add a task for the work" in _ms
        and "It will widen the scope\nand tell you" not in _ms, repr(_ms))
    hok("h4c ...and it names the three worse resolutions that were actually "
        "taken, because an agent that only hears 'no' invents one",
        "edit the manifest yourself" in _ms
        and "somewhere it does not belong" in _ms
        and "abandon work" in _ms, repr(_ms))
    hok("h4d ...and it says it will not be re-spawned, which is what makes "
        "stopping cheap rather than a lost 60-150k of context",
        "not be re-spawned" in _ms, repr(_ms))
    # h4c pins the three moves as WARNED AGAINST; this pins the separate claim
    # sitting right after them, that every one of the three was actually taken.
    # That claim is a fact about operational history, not a description of the
    # code (unlike "YOU ARE A SUBAGENT" or the three moves themselves, which are
    # true by construction of this branch) - it is exactly the kind of sentence
    # that rots silently: a rewording could drop it, or keep it past the point
    # it stopped being true, and nothing else in this suite would notice either
    # way. Only this one clause gets a case; the reasoning around it ("the
    # manifest belongs to the orchestrator...", "which does not make it yours")
    # is policy, not a measured claim, so pinning it too would be a pin per
    # word for no defect it could ever catch.
    hok("h4e ...and says the three were not merely warned against but "
        "measured - each one actually happened, which is what makes the "
        "warning read as evidence rather than boilerplate",
        "All three have happened" in _ms, repr(_ms))
    hok("h5 ...and states the bypass facts: the HUMAN types it, single-use, "
        "logged, 30-minute expiry",
        "HUMAN" in m and "single-use" in m and "30 minutes" in m
        and "Agents cannot arm it" in m, repr(m))
    clear_manifest()

    # The TTL itself (require-plan's half: honouring it). Armed slots carry
    # armedAtEpoch (written by detect-plan-skip); older than the TTL = never
    # armed, deleted + logged on the Post pass; a legacy slot without the
    # field is honoured WITHOUT a TTL.
    sess_h = "selftest-h-ttl"
    bp_h = sd / ("plan-bypass-%s.json" % sess_h)
    p_ttl = payload("Write", "src/ttl/big.ts", content=big, sid=sess_h)
    bp_h.write_text(json.dumps({"ts": _config.local_stamp(), "reason": "fresh",
                                "armedAtEpoch": int(time.time())}),
                    encoding="utf-8")
    v, _m = M.decide(p_ttl, cfg=cfg, state_dir=sd, logs_dir=ld)
    hok("h6 a fresh armed bypass still allows on Pre", v == "allow")
    stale_epoch = int(time.time()) - _config.BYPASS_TTL_SECONDS - 120
    bp_h.write_text(json.dumps({"ts": _config.local_stamp(), "reason": "stale",
                                "armedAtEpoch": stale_epoch}),
                    encoding="utf-8")
    v, _m = M.decide(p_ttl, cfg=cfg, state_dir=sd, logs_dir=ld)
    hok("h7 an EXPIRED bypass does not arm - the edit is gated as if none "
        "existed (Pre leaves the file for Post to clean)",
        v == "block" and bp_h.exists(), repr(v))
    v, _m = M.decide(p_ttl, cfg=cfg, state_dir=sd, logs_dir=ld,
                     event="PostToolUse")
    log_txt = ((ld / "plan-bypass.log").read_text(encoding="utf-8")
               if (ld / "plan-bypass.log").exists() else "")
    hok("h8 the Post pass deletes the expired slot and logs 'expired unused'",
        v == "block" and not bp_h.exists()
        and "expired unused" in log_txt, repr((v, bp_h.exists())))
    bp_h.write_text(json.dumps({"ts": _config.local_stamp(), "reason": "legacy"}),
                    encoding="utf-8")
    v, _m = M.decide(p_ttl, cfg=cfg, state_dir=sd, logs_dir=ld)
    hok("h9 a legacy slot without armedAtEpoch is honoured WITHOUT a TTL "
        "(fail-open; the 7-day GC still sweeps it)", v == "allow")
    try:
        bp_h.unlink()
    except Exception:
        pass

    # (s) WHICH OF TWO CAUSES THE REFUSAL FOUND. One sentence was printed for
    # both - "outside your task's `files`" to a subagent, "add a task covering
    # this file (status \"in_progress\")" to the orchestrator - and both are
    # true only when NO task declares the path. When one does and nobody has
    # started it, the first is flatly false and the second sends the
    # orchestrator to write a second task for a file the plan already declares.
    # The gate had the fact and dropped it: `in_progress_task_map` filters every
    # other status away before `decide` looks, and reads only the `files` of
    # what is left - never a fileIndex row.
    SAN = "src/search/sanitize.ts"
    MAN = "docs/audit/audit-plan.json"

    def plan_with(status):
        """P2 running; P2.5 declares SAN twice over - `files` AND fileIndex."""
        return {"meta": {"version": 2},
                "phases": [{"id": "P2", "title": "search",
                            "status": "in_progress",
                            "tasks": [{"id": "P2.5", "title": "sanitize",
                                       "status": status, "files": [SAN]}]}],
                "fileIndex": {SAN: ["P2.5"]}}

    def refuse(sid, agent=False, file_path=SAN):
        """The verdict + message for one out-of-policy edit at the deny tier."""
        data = payload("Edit", file_path, new_string=big, sid=sid)
        if agent:
            data["agent_id"] = "exec-5d10"
        ok, got = _harness.attempt(M.decide, data, cfg=cfg_graded, state_dir=sd,
                                   logs_dir=ld)
        return got if ok else ("EXC", str(got))

    write_manifest(plan_with("pending"))
    v_s, m_s = refuse("selftest-s1", agent=True)
    check("s1 a SUBAGENT refused a file an UNSTARTED task declares is no "
          "longer told the file is outside every task's `files` - the sentence "
          "that is false in exactly this state - and the task is named with "
          "the status the plan holds",
          v_s == "block" and "outside your task's `files`" not in m_s
          and (SAN + " IS declared by P2.5 (status \"pending\")") in m_s,
          repr(m_s))
    check("s2 ...and its remedy names the STATE that has to change, the verb "
          "only as the route to it: a command respelt later leaves the "
          "sentence true, and the `files` list is named as the wrong thing to "
          "touch",
          "to \"in_progress\"" in m_s and "/audit:task start P2.5" in m_s
          and "not the `files` list" in m_s, repr(m_s))
    v_o, m_o = refuse("selftest-s2")
    check("s3 the ORCHESTRATOR is sent to start P2.5, never to add a second "
          "task declaring a file the plan already declares",
          v_o == "block" and "add a task covering this file" not in m_o
          and "move P2.5 to status \"in_progress\"" in m_o
          and "Do not add a second task" in m_o, repr(m_o))

    v_u, m_u = refuse("selftest-s3", agent=True, file_path="src/search/new.ts")
    check("s4 the OTHER cause keeps its own sentence and its own remedy: a "
          "file no task declares is still 'outside your task's `files`', and "
          "no task id is invented to fill the gap",
          v_u == "block" and "outside your task's `files`" in m_u
          and "declares src/search/new.ts" in m_u
          and "P2.5" not in m_u, repr(m_u))
    check("s4b ...and that remedy names the COMMANDS the orchestrator runs for "
          "it, because a subagent's only move is to stop and report, and a "
          "report naming no verb is one a human has to translate",
          "/audit:task scope" in m_u and "/audit:task add" in m_u
          and "its commands, not yours" in m_u, repr(m_u))
    v_uo, m_uo = refuse("selftest-s4", file_path="src/search/new.ts")
    check("s5 ...and the orchestrator's undeclared remedy is the one it always "
          "was - add a task, with no task to start named beside it",
          v_uo == "block" and "add a task covering this file" in m_uo
          and "/audit:task start" not in m_uo, repr(m_uo))
    check("s5b ...and it does NOT pick up the subagent clause's framing: the "
          "orchestrator owns those verbs, so telling it they are not its own "
          "would be the branch collapsed into one text again",
          "its commands, not yours" not in m_uo
          and "not yours to run" not in m_uo, repr(m_uo))

    write_manifest(plan_with("in_progress"))
    v_ok, m_ok = refuse("selftest-s5")
    check("s6 THE ALLOWED SET DID NOT MOVE: the same file under the same task "
          "at status in_progress is allowed exactly as before - naming an "
          "unstarted task in a message is not starting it",
          v_ok == "allow", repr((v_ok, m_ok)))
    write_manifest(plan_with("pending"))
    v_no, _m_no = refuse("selftest-s6")
    check("s7 ...and at status pending the same edit is still refused, so s6 "
          "is not a gate that quietly stopped gating",
          v_no == "block", repr(v_no))
    _dir_plan = plan_with("pending")
    _dir_plan["phases"][0]["tasks"][0]["files"] = ["src/search/"]
    _dir_plan["fileIndex"] = {"src/search/": ["P2.5"]}
    write_manifest(_dir_plan)
    v_d, m_d = refuse("selftest-s7b", agent=True, file_path="src/search/new.ts")
    check("s7b a file covered only by the DIRECTORY entry of an unstarted task "
          "is not stated as declared by that task: the sentence says what the "
          "entry is, and the remedy is the undeclared one (widen the scope)",
          v_d == "block" and "IS declared by" not in m_d
          and "directory entry `src/search/` of P2.5 (status \"pending\")" in m_d
          and "/audit:task scope" in m_d, repr(m_d))
    _term = {}
    for _st in ("done", "cancelled"):
        _term_plan = plan_with(_st)
        _term_plan["phases"][0]["tasks"][0]["files"] = ["src/search/"]
        _term_plan["fileIndex"] = {"src/search/": ["P2.5"]}
        write_manifest(_term_plan)
        _term[_st] = refuse("selftest-s7c-" + _st, agent=True,
                            file_path="src/search/new.ts")
    check("s7c a done task covering the file through a directory entry gets a "
          "refusal sentence that does not say the entry opens when the task "
          "starts",
          all(v == "block" and "until that task is started" not in m
              and "directory entry `src/search/` of P2.5 (status \"%s\")" % st
              in m and "terminal" in m and "/audit:task start P2.5" in m
              for st, (v, m) in sorted(_term.items())),
          repr(_term))
    write_manifest(_dir_plan)
    _v_pend, _m_pend = refuse("selftest-s7d", agent=True,
                              file_path="src/search/new.ts")
    check("s7d ...and the unstarted task keeps the sentence that IS true of it",
          _v_pend == "block" and "until that task is started" in _m_pend
          and "terminal" not in _m_pend, repr(_m_pend))
    write_manifest(plan_with("pending"))
    check("s8 the DECISION's map still holds in_progress coverage alone: the "
          "pending task is invisible to it and visible only to the read-only "
          "lookup the message uses",
          _config.covering_key(
              _config.in_progress_task_map(str(tmp), MAN), SAN) is None
          and [d["taskId"] for d in
               _config.declaring_tasks(str(tmp), MAN, SAN)] == ["P2.5"],
          repr(_config.declaring_tasks(str(tmp), MAN, SAN)))

    # (op) `outputs`: a PLACE in the plan for what a run PRODUCES, and never a
    # hole in the gate. Documentation and evidence writes were uncovered on every
    # save, which is how an operator learns to read this gate's warnings as noise
    # - and a gate whose warnings are noise is a gate that is off. The bound is
    # the part that needs the cases: a pattern covering the whole tree would turn
    # the gate off through the door built to keep it on.
    #
    # THE FIXTURE DELIBERATELY AVOIDS THE EXEMPT SET. `exemptGlobs` already
    # carries `docs/audit/**` and `**/*.md`, so a plan whose documents are
    # markdown under the audit directory never reaches this clause at all - and a
    # case written there would be green on a gate that had never grown the
    # feature. What was measured uncovered in the field is the rest: a rendered
    # report, an evidence directory a project put somewhere else, and any project
    # that replaced the default list with its own.
    DOC = "reports/q3.html"
    EVID = "var/evidence/2026-09.host.jsonl"
    check("op0 the paths these cases use are NOT already exempt, or every "
          "allow below would be the exemption answering and the clause could "
          "be deleted with the suite still green",
          not _config.matches_exempt(DOC, cfg["exemptGlobs"])
          and not _config.matches_exempt(EVID, cfg["exemptGlobs"]),
          repr(cfg["exemptGlobs"]))

    def plan_with_outputs(outputs, status="in_progress"):
        return {"meta": {"version": 2},
                "phases": [{"id": "P2", "title": "search",
                            "status": "in_progress",
                            "tasks": [{"id": "P2.5", "title": "sanitize",
                                       "status": status, "files": [SAN],
                                       "outputs": outputs}]}],
                "fileIndex": {SAN: ["P2.5"]}}

    write_manifest(plan_with_outputs(["reports/**"]))
    v_op, m_op = refuse("selftest-op1", file_path=DOC)
    check("op1 a write matching an in_progress task's declared `outputs` is "
          "ALLOWED - the documents a run produces cannot be enumerated in "
          "`files` before the run makes them, and every such write was reported "
          "as uncovered: %r" % (m_op,),
          v_op == "allow" and "P2.5" in str(m_op))
    _outs = _config.in_progress_outputs(str(tmp), MAN)
    # Every task also declares its own changelog fragments without listing them,
    # after the patterns it lists.
    _frags = [(p, "P2.5") for p in _task_outputs.implicit_outputs("P2.5")]
    check("op2 ...and the pattern is carried with the task that declared it, so "
          "the allow can NAME who sanctioned the write rather than saying a "
          "pattern somewhere matched, the task's own fragments after it: %r"
          % (_outs,),
          _outs == [("reports/**", "P2.5")] + _frags and _frags)
    v_op, _m = refuse("selftest-op2", file_path="src/other/thing.ts")
    check("op3 SECOND-DIRECTION CASE: a file the pattern does NOT cover is "
          "still refused. A clause that allowed once any pattern existed would "
          "pass op1 and be the gate switched off: %r" % (v_op,),
          v_op == "block")
    write_manifest(plan_with_outputs(["reports/**"], status="pending"))
    v_op, _m = refuse("selftest-op3", file_path=DOC)
    check("op4 ...and the task has to be IN PROGRESS, exactly as the `files` "
          "clause requires: a pattern on a task nobody started sanctions "
          "nothing",
          v_op == "block")
    check("op5 ...which is the map itself being empty, not a later test "
          "declining: the two are different bugs and only this tells them apart",
          _config.in_progress_outputs(str(tmp), MAN) == [],
          repr(_config.in_progress_outputs(str(tmp), MAN)))

    for wide in (["**"], ["**/*.md"], ["."], ["*/reports/**"], ["/etc/**"],
                 ["../outside/**"]):
        write_manifest(plan_with_outputs(wide))
        v_w, _m = refuse("selftest-opw", file_path=DOC)
        check("op6 %r is honoured by NOTHING - a plan that may declare an "
              "output pattern may also declare one covering the whole tree, and "
              "that is the gate turned off through the door built to keep it "
              "on" % (wide,),
              v_w == "block"
              and _config.in_progress_outputs(str(tmp), MAN) == _frags,
              repr(_config.in_progress_outputs(str(tmp), MAN)))
    write_manifest(plan_with_outputs(["**", "reports/**"]))
    check("op7 ...and a refused entry does not take its legal neighbours with "
          "it: the grading is per entry, so one bad pattern is one dropped "
          "pattern rather than a task whose whole declaration is void",
          _config.in_progress_outputs(str(tmp), MAN)
          == [("reports/**", "P2.5")] + _frags,
          repr(_config.in_progress_outputs(str(tmp), MAN)))

    write_manifest(plan_with_outputs(["var/evidence/**"]))
    v_e, _m = refuse("selftest-op4", file_path=EVID)
    check("op8 the evidence directory is the other half of what was uncovered "
          "on every write, and it is covered the same way - by a place in the "
          "plan", v_e == "allow")
    check("op9 `covering_output` takes the GRADED list and not the manifest, "
          "which is what keeps the decision honest: there is no path on which "
          "an ungraded pattern can cover anything",
          _config.covering_output(_config.in_progress_outputs(str(tmp), MAN),
                                  EVID)[1] == "P2.5"
          and _config.covering_output([], EVID) is None)
    check("op10 ...and it answers None for a file no honoured pattern reaches, "
          "rather than the first pattern in the list",
          _config.covering_output(_config.in_progress_outputs(str(tmp), MAN),
                                  "src/x.ts") is None)

    # AND THE REFUSAL STILL ASKS THE RIGHT QUESTION. The gate's question is "is
    # this file in the plan" and a home for documentation output is a place in
    # the plan, never a hole in the gate - so the message an uncovered write
    # earns has to name `outputs` as one of the places that were looked at.
    write_manifest(plan_with("in_progress"))
    _v_n, m_n = refuse("selftest-op5", file_path="reports/nobody.html",
                       agent=True)
    check("op11 an uncovered write names all three places the gate looked - "
          "`files`, `outputs` and `fileIndex` - because a refusal that lists two "
          "of three sends the reader to fix the wrong one: %r" % (m_n,),
          "`files`" in m_n and "`outputs`" in m_n and "`fileIndex`" in m_n)

    # (t) ONE DEFINITION OF "TRIVIAL", AND IT IS THIS GATE'S. The executor's
    # brief once told the writer to stay in its `files` scope "unless a trivial
    # adjacent fix is unavoidable"; this hook defines trivial by MAGNITUDE and a
    # one-file-per-session budget and knows nothing about unavoidability. Same
    # word, two rules, and the one the writer read was the one that does not
    # decide. The brief is gone (a writer is a session handed its prompt), so
    # the check now reads the two documents an agent could still take a
    # definition from, and the gate keeps the only one.
    #
    # READ, NOT CAUGHT: a suite that cannot open the document it compares must
    # fail rather than assert over an empty string.
    _docs = {}
    for _rel in (("agents", "audit-reviewer.md"),
                 ("reference", "execute-task.md")):
        _brief_path = os.path.join(_output.PLUGIN_ROOT, *_rel)
        with open(_brief_path, "r", encoding="utf-8") as _fh:
            _docs["/".join(_rel)] = _fh.read()

    def _own_exception(text):
        """The words with which a document would be DEFINING trivial itself
        rather than pointing at the gate that does.

        Deliberately not the word `trivial`: the repair is one definition cited,
        not a banned vocabulary. t3 drives this predicate against the sentence
        that was actually there, so the empty result in t2 is a measurement."""
        return [w for w in ("unavoidable", "trivialLineThreshold",
                            "lines or fewer", "small enough to skip")
                if w in text]

    _own = {name: _own_exception(text) for name, text in sorted(_docs.items())}
    check("t2 the reviewer's brief and the task reference state no criterion of "
          "their own for when an adjacent file is allowed: %r" % (_own,),
          len(_own) == 2 and all(found == [] for found in _own.values()))
    check("t3 ...and that check can fail - the sentence that used to be there "
          "is caught by the same predicate",
          _own_exception("Stay inside the task's `files` scope unless a "
                         "trivial adjacent fix is unavoidable - then say so in "
                         "the outcome.") == ["unavoidable"])
    _v_t, _m_t = refuse("selftest-t5", file_path="src/search/new.ts")
    check("t5 and the ONE definition is still here, spelled out where the "
          "refusal is read: magnitude, and the per-session budget",
          _v_t == "block" and "magnitude <= " in _m_t
          and "non-exempt file per session" in _m_t
          and "lines added, chars/200, or lines removed" in _m_t, repr(_m_t))

    write_manifest({"meta": {"version": 2},
                    "phases": [{"id": "P2", "title": "search",
                                "status": "in_progress",
                                "tasks": [{"id": "P2.5", "title": "sanitize",
                                           "status": "pending"}]}],
                    "fileIndex": {SAN: ["P2.5"]}})
    v_fi, m_fi = refuse("selftest-s7", agent=True)
    check("s9 a declaration carried ONLY by fileIndex is found too - the arm "
          "in_progress_task_map skips for every id outside its filtered set",
          v_fi == "block" and "P2.5 (status \"pending\")" in m_fi, repr(m_fi))

    # A RUNNING task that names a path ONLY through its fileIndex row. The gate
    # opens an edit through `files` alone, so the refusal is right; what was
    # wrong is the sentence: the declaring task came back as a direct owner and
    # the refusal called a task that IS in_progress "not started", sent the
    # reader to start it (a no-op) and forbade the actual repair. The fixture
    # gives P2.5 a `files` entry of its own so the task is genuinely running
    # with work declared, and SAN reaches it only through the index.
    _fi_plan = {"meta": {"version": 2},
                "phases": [{"id": "P2", "title": "search",
                            "status": "in_progress",
                            "tasks": [{"id": "P2.5", "title": "sanitize",
                                       "status": "in_progress",
                                       "files": ["src/search/other.ts"]}]}],
                "fileIndex": {SAN: ["P2.5"],
                              "src/search/other.ts": ["P2.5"]}}
    write_manifest(_fi_plan)
    v_fa, m_fa = refuse("selftest-fi1", agent=True)
    v_fo, m_fo = refuse("selftest-fi2")
    _fi_remedies = ("/audit:task scope P2.5 --files +" + SAN,
                    "/audit:task reindex")
    _not_started = ("has not been started", "/audit:task start",
                    "Do not add a second task", "move P2.5 to status")
    check("fi1 a path only a RUNNING task's fileIndex row names is refused "
          "and the row is named as index drift, with both repairs - scope the "
          "path into the task's `files`, or re-derive the index - spelled out, "
          "for the subagent and the orchestrator alike",
          v_fa == "block" and v_fo == "block"
          and all("fileIndex" in m and "drift" in m
                  and all(r in m for r in _fi_remedies) for m in (m_fa, m_fo)),
          repr((m_fa, m_fo)))
    check("fi2 ...and neither reader is told the running task has not been "
          "started, sent to start it, or forbidden the second declaration "
          "that is the actual repair",
          not [(w, m) for w in _not_started for m in (m_fa, m_fo) if w in m],
          repr((m_fa, m_fo)))
    check("fi3 ...and the task is named with the status the plan holds, so "
          "the reader sees it is running rather than inferring otherwise",
          all("P2.5 (status \"in_progress\")" in m for m in (m_fa, m_fo)),
          repr((m_fa, m_fo)))
    # The other direction: the drift branch must not swallow the genuinely
    # unstarted task. P2.5 pending and declaring SAN in `files` still gets the
    # start route, and is NOT told its declaration is index drift.
    write_manifest(plan_with("pending"))
    v_fp, m_fp = refuse("selftest-fi4")
    check("fi4 a PENDING task declaring the file in `files` keeps the "
          "not-started route and is not called index drift - the branch is "
          "for a fileIndex-only row, not for every declaration the index "
          "also carries",
          v_fp == "block" and "move P2.5 to status \"in_progress\"" in m_fp
          and "drift" not in m_fp and "/audit:task reindex" not in m_fp,
          repr(m_fp))
    check("fi5 a PENDING task reaching the file only through fileIndex (s9's "
          "plan) is drift as well - starting it alone would open nothing - so "
          "the scope comes first and the start after it, never the start "
          "alone as the route",
          "drift" in m_fi and ("/audit:task scope P2.5 --files +" + SAN) in m_fi
          and "/audit:task start P2.5" in m_fi
          and m_fi.index("/audit:task scope P2.5")
          < m_fi.index("/audit:task start P2.5")
          and "has not been started" not in m_fi, repr(m_fi))

    write_manifest({"meta": {"version": 2},
                    "phases": [{"id": "P2", "title": "search",
                                "status": "in_progress",
                                "tasks": [{"id": "P2.4", "title": "shipped",
                                           "status": "done", "files": [SAN]},
                                          {"id": "P2.5", "title": "other",
                                           "status": "pending"}]}]})
    v_d, m_d = refuse("selftest-s8", agent=True)
    check("s10 the status printed is the one the plan holds rather than "
          "'pending' assumed: a DONE task that declares the file is named as "
          "done, so nobody is sent to start work that is finished",
          v_d == "block" and "P2.4 (status \"done\")" in m_d, repr(m_d))
    v_do, m_do = refuse("selftest-s8b")
    check("s10b the ORCHESTRATOR reading a file a DONE task declares is not "
          "sent to start it - that command refuses terminal work - it is "
          "sent to add a NEW task instead, the route "
          "`reference/phase-signoff.md` step 1 mandates for a finding in a "
          "file whose declaring task is already done",
          v_do == "block" and "refuses it" in m_do
          and "add a NEW task" in m_do and "/audit:task add" in m_do
          and "/audit:run" in m_do
          and "move P2.4 to status" not in m_do, repr(m_do))
    check("s10c the SUBAGENT reading the same DONE task's file is told "
          "restarting is refused rather than being sent to start it, and "
          "named the same two commands the orchestrator runs",
          v_d == "block" and "restarting it is refused" in m_d
          and "/audit:task add" in m_d and "/audit:run" in m_d
          and "the task has not been started" not in m_d, repr(m_d))

    write_manifest({"meta": {"version": 2},
                    "phases": [{"id": "P2", "title": "search",
                                "status": "in_progress",
                                "tasks": [{"id": "P2.6", "title": "dropped",
                                           "status": "cancelled",
                                           "files": [SAN]},
                                          # open work, so the phase is still
                                          # RUNNING - one whose tasks are all
                                          # terminal only awaits sign-off
                                          {"id": "P2.7", "title": "open",
                                           "status": "pending"}]}]})
    v_c, m_c = refuse("selftest-s8c")
    check("s10d CANCELLED is the same fault one status further, not a "
          "second one to fix separately - `/audit:task start` refuses it "
          "exactly like `done`, so the terminal branch is keyed on BOTH "
          "rather than matching 'done' by name",
          v_c == "block" and "refuses it" in m_c and "/audit:task add" in m_c
          and "move P2.6 to status" not in m_c, repr(m_c))

    write_manifest({"meta": {"version": 2},
                    "phases": [{"id": "P2", "title": "search",
                                "status": "in_progress",
                                "tasks": [{"id": "P2.7", "title": "dir",
                                           "status": "pending",
                                           "files": ["src/search/"]}]}]})
    v_dir, m_dir = refuse("selftest-s9", agent=True)
    check("s11 a task declaring the DIRECTORY declares the file under it - the "
          "message asks the same matcher the decision does, so it can never "
          "name a task that would not in fact have opened the file",
          v_dir == "block" and "P2.7 (status \"pending\")" in m_dir,
          repr(m_dir))
    write_manifest({"meta": {"version": 2},
                    "phases": [{"id": "P2", "title": "search",
                                "status": "in_progress",
                                "tasks": [{"id": "P2.7", "title": "dir",
                                           "status": "in_progress",
                                           "files": ["src/search/"]}]}]})
    v_dok, _m_dok = refuse("selftest-s9b")
    check("s11b ...and the DECISION reads that same matcher: the directory arm "
          "still covers a file under it, which is what the extraction into "
          "`_config.covering_key` moved out of `decide` and had to leave "
          "behaving identically",
          v_dok == "allow", repr(v_dok))

    write_manifest({"meta": {"version": 2},
                    "phases": [{"id": "P2", "title": "search",
                                "status": "in_progress",
                                "tasks": [{"id": "P2.8", "title": "sibling",
                                           "status": "pending",
                                           "files": ["src/search/index.ts"]}]}]})
    v_sib, m_sib = refuse("selftest-s10", agent=True)
    check("s12 ...and a task declaring a SIBLING file is NOT named: the "
          "sentence is about this path, not about the phase it might have "
          "belonged to. This is the case that goes red if the declaring "
          "lookup is widened until it over-fires",
          v_sib == "block" and "P2.8" not in m_sib
          and "outside your task's `files`" in m_sib, repr(m_sib))

    clear_manifest()
    cfg_enf_s = dict(cfg_graded)
    cfg_enf_s["enforce"] = True
    v_nm, m_nm = M.decide(offending("selftest-s11"), cfg=cfg_enf_s,
                          state_dir=sd, logs_dir=ld)
    check("s13 with NO manifest the refusal says nothing about declarations: "
          "'no task declares this' is equally true of a missing plan, an empty "
          "one and one that never mentions the path, and only the config cause "
          "is worth the reader's line",
          v_nm == "block" and "declares" not in m_nm
          and "enforce: true" in m_nm, repr(m_nm))

    # (i) the gate events feed (v0.34 B3). Verdicts used to leave NO trace -
    # only the bypass had a log - so each branch now drops one compact line
    # into <logsDir>/plan-gate-events.jsonl. Pre records only what has no Post
    # (deny, ask.shown); everything else lands when the edit actually happened.
    def feed(p):
        f = p / _config.GATE_EVENTS_FILE
        if not f.exists():
            return []
        return [json.loads(line) for line in
                f.read_text(encoding="utf-8").splitlines() if line.strip()]

    clear_manifest()
    ild = tmp / "ev-observe"
    M.decide(offending("selftest-i1"), cfg=cfg_graded, state_dir=sd, logs_dir=ild)
    hok("i1 observe on Pre leaves no event - Pre records only deny/ask.shown",
        feed(ild) == [], repr(feed(ild)))
    M.decide(offending("selftest-i1"), cfg=cfg_graded, state_dir=sd,
             logs_dir=ild, event="PostToolUse")
    rows = feed(ild)
    hok("i2 observe on Post leaves ONE observe event naming file and session",
        len(rows) == 1 and rows[0].get("event") == "observe"
        and rows[0].get("file") == "src/graded/mod.ts"
        and rows[0].get("sessionId") == "selftest-i1", repr(rows))
    ild = tmp / "ev-deny"
    v, _m = M.decide(offending("selftest-i3"), cfg=cfg_pin, state_dir=sd,
                     logs_dir=ild)
    rows = feed(ild)
    hok("i3 a deny is recorded on Pre - there is no Post after a denial",
        v == "block" and len(rows) == 1 and rows[0].get("event") == "deny"
        and rows[0].get("mode") == "deny", repr(rows))
    ild = tmp / "ev-ask"
    M.decide(offending("selftest-i4"), cfg=cfg_ask, state_dir=sd, logs_dir=ild)
    M.decide(offending("selftest-i4"), cfg=cfg_ask, state_dir=sd,
             logs_dir=ild, event="PostToolUse")
    rows = feed(ild)
    hok("i4 ask leaves ask.shown on Pre and ask.approved on Post - the "
        "approval's only durable trace",
        [r.get("event") for r in rows] == ["ask.shown", "ask.approved"],
        repr(rows))
    ild = tmp / "ev-warn"
    write_manifest({"meta": {"version": 2}, "phases": []})
    v, m = M.decide(offending("selftest-i5"), cfg=cfg_graded, state_dir=sd,
                    logs_dir=ild, event="PostToolUse")
    rows = feed(ild)
    hok("i5 warn on Post leaves a warn event",
        v == "warn" and [r.get("event") for r in rows] == ["warn"], repr(rows))
    hok("i6 the warn text LEADS with the relay instruction - the cheap half "
        "of visibility, the feed is the durable half",
        m.startswith("Tell the human this verbatim:"),
        repr(m[:80]))
    hok("i6f ...and it does NOT ask for that relay 'before continuing': this "
        "verdict reaches a human only from main()'s PostToolUse branch, so "
        "the write has landed by the time the sentence is read, and the "
        "paragraph says so instead",
        "before continuing" not in m and "already been made" in m, repr(m))
    # SAID IN FULL ONCE PER SESSION. A field session met a long run of distinct
    # uncovered files and read this whole paragraph for each of them; which
    # tier this is and the two routes forward belong to the SESSION, and only
    # the file's name and the running total change from one to the next. The
    # throttle is on the RELAY TEXT, never on the event - i6b keeps the feed
    # complete - and i6h is the second-direction case that goes red if a later
    # file is silenced instead of shortened.
    v2, m2 = M.decide(offending("selftest-i5"), cfg=cfg_graded, state_dir=sd,
                      logs_dir=ild, event="PostToolUse")
    rows = feed(ild)
    hok("i6a a SECOND edit of the same uncovered file in the same session is "
        "still a warn, but no longer carries the relay instruction or the "
        "paragraph - it names the file, the running total and that the "
        "explanation was said in full already",
        v2 == "warn"
        and not m2.startswith("Tell the human this verbatim")
        and "src/graded/mod.ts" in m2 and "said in full once" in m2
        and "1 uncovered file this session" in m2,
        repr(m2[:160]))
    hok("i6b ...and the EVENT is still appended for that second edit: the "
        "throttle thins what the model relays, never what the log records",
        [r.get("event") for r in rows] == ["warn", "warn"], repr(rows))
    warned_file = sd / "plan-gate-warned-selftest-i5.json"
    hok("i6c the throttle slot is named `plan-gate-warned-<sid>.json`, so the "
        "`plan-gate-` prefix detect-plan-skip's GC already sweeps covers it",
        warned_file.exists()
        and json.loads(warned_file.read_text(encoding="utf-8"))["files"]
        == ["src/graded/mod.ts"], repr(warned_file))
    v3, m3 = M.decide(payload("Edit", "src/graded/other.ts", new_string=big,
                              sid="selftest-i5"),
                      cfg=cfg_graded, state_dir=sd, logs_dir=ild,
                      event="PostToolUse")
    hok("i6d a DIFFERENT uncovered file gets ONE LINE, not the paragraph "
        "again - it names the file and the running total, and the total is "
        "read from the throttle slot rather than frozen at an ordinal",
        v3 == "warn"
        and not m3.startswith("Tell the human this verbatim")
        and "\n" not in m3
        and "src/graded/other.ts" in m3
        and "2 uncovered files this session" in m3, repr(m3))
    v5, m5 = M.decide(payload("Edit", "src/graded/third.ts", new_string=big,
                              sid="selftest-i5"),
                      cfg=cfg_graded, state_dir=sd, logs_dir=ild,
                      event="PostToolUse")
    hok("i6h a THIRD distinct uncovered file is STILL a warn that names it "
        "and counts it. The stronger proposal - stop entirely after enough "
        "uncovered edits and say so once - would silence the tier field "
        "reports credit with getting a phase started, so it was declined and "
        "this case is what holds the decline",
        v5 == "warn" and "src/graded/third.ts" in m5
        and "3 uncovered files this session" in m5, repr(m5))
    v4, m4 = M.decide(offending("selftest-i5"), cfg=cfg_graded, state_dir=sd,
                      logs_dir=ild, event="PreToolUse")
    hok("i6e Pre READS the throttle and does not write it: the first file is "
        "already a repeat on Pre, and Pre added nothing to the slot",
        v4 == "warn" and "said in full once" in m4
        and json.loads(warned_file.read_text(encoding="utf-8"))["files"]
        == ["src/graded/mod.ts", "src/graded/other.ts",
            "src/graded/third.ts"], repr(m4[:60]))
    # THE FROZEN ORDINAL. Once the session's one free small file is spent, the
    # reason read "second distinct file in session" for every uncovered file
    # after it, however far down the session that file was. The free slot holds
    # the name of the file that spent it, so the reason says that - in the
    # relayed text and in the gate-events row, which is the copy that outlives
    # the message.
    ild_o = tmp / "ev-ordinal"
    sess_o = "selftest-i6o"
    M.decide(payload("Write", "src/graded/free.ts", content="const a = 1;",
                     sid=sess_o), cfg=cfg_graded, state_dir=sd,
             logs_dir=ild_o, event="PostToolUse")
    v6, m6 = M.decide(payload("Write", "src/graded/after.ts",
                              content="const b = 2;", sid=sess_o),
                      cfg=cfg_graded, state_dir=sd, logs_dir=ild_o,
                      event="PostToolUse")
    rows_o = feed(ild_o)
    hok("i6g the reason names the file that spent this session's one free "
        "slot instead of an ordinal nothing was counting",
        v6 == "warn" and "second distinct file" not in m6
        and "src/graded/free.ts" in m6 and "src/graded/after.ts" in m6,
        repr(m6))
    hok("i6i ...and the gate-events row carries that same reason: the row is "
        "what a later reader has, so a frozen ordinal left there outlives "
        "every message it was ever printed beside",
        [r.get("event") for r in rows_o] == ["allow.trivial", "warn"]
        and "second distinct file" not in (rows_o[-1].get("reason") or "")
        and "src/graded/free.ts" in (rows_o[-1].get("reason") or ""),
        repr(rows_o))
    clear_manifest()
    ild = tmp / "ev-bypass"
    sess_i = "selftest-i7"
    bp_i = sd / ("plan-bypass-%s.json" % sess_i)
    bp_i.write_text(json.dumps({"ts": _config.local_stamp(), "reason": "x",
                                "armedAtEpoch": int(time.time())}),
                    encoding="utf-8")
    p_i = payload("Write", "src/ev/i7.ts", content=big, sid=sess_i)
    M.decide(p_i, cfg=cfg, state_dir=sd, logs_dir=ild, event="PostToolUse")
    rows = feed(ild)
    hok("i7 a consumed bypass is bypass.consumed",
        [r.get("event") for r in rows] == ["bypass.consumed"], repr(rows))
    bp_i.write_text(json.dumps({"ts": _config.local_stamp(), "reason": "x",
                                "armedAtEpoch": stale_epoch}), encoding="utf-8")
    M.decide(p_i, cfg=cfg, state_dir=sd, logs_dir=ild, event="PostToolUse")
    rows = feed(ild)
    hok("i8 an expired one is bypass.expired",
        rows and rows[-1].get("event") == "bypass.expired", repr(rows))
    ild = tmp / "ev-trivial"
    M.decide(payload("Write", "src/ev/small.ts", content="const a=1;",
                     sid="selftest-i9"), cfg=cfg_graded, state_dir=sd,
             logs_dir=ild, event="PostToolUse")
    rows = feed(ild)
    hok("i9 the recorded first small file is allow.trivial - the free slot is "
        "part of the gate's story too",
        [r.get("event") for r in rows] == ["allow.trivial"], repr(rows))
    ild = tmp / "ev-quiet"
    M.decide(payload("Write", "README.md", content=big, sid="selftest-i10"),
             cfg=cfg_graded, state_dir=sd, logs_dir=ild,
             event="PostToolUse")
    hok("i10 an exempt path leaves no feed line - the feed is verdicts, not "
        "an access log", feed(ild) == [])

    # (o) the ownership advisory on the covered path (v0.34 D2). Advisory by
    # construction: it rides additionalContext on the Post pass, never a
    # permissionDecision — Pre never speaks, no tier can turn it into a block,
    # and silence is the default in every direction (no owner declared
    # anywhere, explicit null, author matches, authorMode none). The git
    # subprocess behind the author is paid only past every cheaper gate, which
    # the call counter below pins.
    _ledmod = _config._ledger_lib()
    _orig_resolve = getattr(_ledmod, "resolve_author", None) if _ledmod else None
    _calls = {"n": 0}

    def _fake_resolve(_root, mode="email"):
        _calls["n"] += 1
        return None if mode == "none" else "sam@x.com"

    ocheck = check

    if _ledmod is None:
        print("SKIP o* (usage_ledger module unavailable)")
    else:
        _ledmod.resolve_author = _fake_resolve
        try:
            def own_phase(pid, area, files):
                return {"id": pid, "title": "p", "status": "in_progress",
                        "area": area,
                        "tasks": [{"id": pid + ".1", "title": "t",
                                   "status": "in_progress", "files": files}]}

            write_manifest({"meta": {"version": 2, "areas": {
                "api": {"root": "services/api", "owner": "jane@x.com"},
                "web": {"root": "apps/web", "owner": "sam@x.com"},
                "lib": {"root": "lib", "owner": None},
                "sec": {"root": "sec", "owner": "raj@x.com"}}},
                "phases": [
                    own_phase("P1", "api", ["src/own/a.ts", "src/own/a2.ts"]),
                    own_phase("P2", "web", ["src/own/b.ts"]),
                    own_phase("P3", "lib", ["src/own/c.ts"]),
                    own_phase("P4", "sec", ["src/own/d.ts"])]})
            sess_o = "selftest-own-1"
            overdicts = []

            def own(file, sid=sess_o, event="PreToolUse", use_cfg=None):
                v, m = M.decide(
                    payload("Edit", file, new_string=big, sid=sid),
                    cfg=use_cfg if use_cfg is not None else cfg_graded,
                    state_dir=sd, logs_dir=ld, event=event)
                overdicts.append(v)
                return v, m

            v, m = own("src/own/a.ts")
            ocheck("o1 Pre never speaks: a covered file with a mismatched owner "
                   "is a plain allow, and the author subprocess is never paid",
                   v == "allow" and _calls["n"] == 0, repr((v, _calls["n"])))
            v, m = own("src/own/a.ts", event="PostToolUse")
            ocheck("o2 Post on a mismatch is a warn with the measured wording - "
                   "heads-up, phase, area, owner, author, fine to continue",
                   v == "warn" and m.startswith("heads-up, not a gate:")
                   and "src/own/a.ts belongs to phase P1 (area 'api')" in m
                   and "whose owner is jane@x.com" in m
                   and "you are recorded as sam@x.com" in m
                   and "Fine to continue" in m
                   and "say so in the handoff" in m, repr((v, m)))
            note_file = sd / ("owner-note-%s.json" % sess_o)
            ocheck("o3 the throttle slot exists and its name starts with "
                   "'owner-note-' - the prefix detect-plan-skip's GC sweeps",
                   note_file.exists()
                   and note_file.name.startswith("owner-note-"),
                   repr(note_file))
            v, m = own("src/own/a2.ts", event="PostToolUse")
            ocheck("o4 the same session+area warns ONCE - a second covered edit "
                   "in the same area stays quiet",
                   v == "allow", repr((v, m)))
            v, m = own("src/own/d.ts", event="PostToolUse")
            ocheck("o5 a DIFFERENT area in the same session warns again - the "
                   "throttle is per session+area, not per session",
                   v == "warn" and "area 'sec'" in m
                   and "raj@x.com" in m, repr((v, m)))
            v, m = own("src/own/a.ts", sid="selftest-own-2",
                       event="PostToolUse")
            ocheck("o6 a NEW session is told once too - the note is session "
                   "state, not repo state",
                   v == "warn" and "jane@x.com" in m, repr((v, m)))
            v, m = own("src/own/b.ts", sid="selftest-own-3",
                       event="PostToolUse")
            ocheck("o7 the owner editing their own area hears nothing",
                   v == "allow", repr((v, m)))
            n_before = _calls["n"]
            v, m = own("src/own/c.ts", sid="selftest-own-3",
                       event="PostToolUse")
            ocheck("o8 an explicit null owner is 'nobody owns this' - silent, "
                   "and the author subprocess is never paid for it",
                   v == "allow" and _calls["n"] == n_before, repr((v, m)))
            cfg_none = _config._deep_merge(cfg_graded,
                                           {"usage": {"authorMode": "none"}})
            v, m = own("src/own/a.ts", sid="selftest-own-4",
                       event="PostToolUse", use_cfg=cfg_none)
            ocheck("o9 authorMode 'none' turns the advisory off silently - a "
                   "project that refuses attribution is not nudged about it",
                   v == "allow", repr((v, m)))
            write_manifest({"meta": {"version": 2, "areas": {
                "api": {"root": "services/api"}}},
                "phases": [own_phase("P1", "api", ["src/own/a.ts"])]})
            n_before = _calls["n"]
            v, m = own("src/own/a.ts", sid="selftest-own-5",
                       event="PostToolUse")
            ocheck("o10 no owner declared ANYWHERE is the default-off: silent, "
                   "zero cost past the manifest read, no knob needed",
                   v == "allow" and _calls["n"] == n_before, repr((v, m)))
            ocheck("o11 the advisory can never harden: every verdict above was "
                   "allow or warn, never block or ask",
                   overdicts and set(overdicts) <= {"allow", "warn"},
                   repr(overdicts))
            clear_manifest()
        finally:
            if _orig_resolve is not None:
                _ledmod.resolve_author = _orig_resolve

    # (r) OUT OF SCOPE IS NOT UNPLANNED. `rel` is os.path.relpath, so a file
    # outside the repository reaches every step below as
    # `../../../private/tmp/probe.py` - an ordinary string nothing downstream
    # rejects. Reported live: a helper script written to the system temp
    # directory during a read-only /audit:sync status was refused for want of
    # plan coverage no plan could ever have given it. The gate declines such a
    # path and NAMES the scope, because silence is the same verdict with no
    # reason attached and a denial is the bug. r2 is the compatibility half and
    # is the case that goes red if the check ever answers "outside" for
    # everything; r4 and r5 pin that declining costs no session state, which a
    # bare early `return ("allow", ...)` would get wrong in the other direction.
    scope_out = Path(tempfile.mkdtemp(prefix="require-plan-outside-"))
    try:
        cfg_scope = dict(_config.DEFAULTS)
        cfg_scope["enforce"] = True
        ld_scope = scope_out / "logs"
        ev_scope = ld_scope / "plan-gate-events.jsonl"

        def scope(file_path, *, sid, event="PreToolUse", content=None,
                  logs=None):
            ok, got = _harness.attempt(
                M.decide,
                payload("Write", str(file_path),
                        content=big if content is None else content, sid=sid),
                cfg=cfg_scope, state_dir=sd,
                logs_dir=ld_scope if logs is None else logs, event=event)
            return got if ok else (got, got)

        _out_file = scope_out / "probe.py"
        _root_seen = str(_config.repo_root(payload("Write", "x", content="x",
                                                   sid="selftest-scope-0")))
        v_r1, why_r1 = scope(_out_file, sid="selftest-scope-1")
        check("r1 a file outside the repository is ALLOWED, not refused - the "
              "reported defect, and the only verdict a gate about a plan can "
              "honestly reach about a file no plan governs",
              v_r1 == "allow", repr((v_r1, why_r1)))
        check("r2 ...and an in-repo file of the same size is still refused, so "
              "r1 is not a gate that quietly stopped gating",
              scope(Path(tmp) / "src" / "probe.py",
                    sid="selftest-scope-2")[0] == "block")
        check("r3 the allow names WHICH scope it declined on - the repository "
              "root once, and the path it was asked about once",
              why_r1.count("outside the repository") == 1
              and why_r1.count(_root_seen) == 1
              and why_r1.count(str(_out_file)) == 1, repr(why_r1))

        _small = "x = 1"
        v_out, _ = scope(scope_out / "small.py", sid="selftest-scope-3",
                         event="PostToolUse", content=_small)
        v_in, why_in = scope(Path(tmp) / "src" / "small.py",
                             sid="selftest-scope-3", content=_small)
        check("r4 declining costs NO session state - the in-repo file that "
              "follows an out-of-scope edit is still the session's first "
              "trivial file, not its second",
              v_out == "allow" and v_in == "allow", repr((v_out, v_in, why_in)))

        _seen = len(_read_events(ev_scope))
        scope(scope_out / "probe2.py", sid="selftest-scope-4")
        _added_out = len(_read_events(ev_scope)) - _seen
        _seen = len(_read_events(ev_scope))
        scope(Path(tmp) / "src" / "probe2.py", sid="selftest-scope-5")
        _added_in = len(_read_events(ev_scope)) - _seen
        check("r5 ...and no gate event either: a path this gate does not "
              "govern has no verdict to record. Counted as a DELTA against the "
              "in-repo denial that follows it, so a feed nobody writes to "
              "cannot make the zero look right",
              _added_out == 0 and _added_in == 1,
              repr((_added_out, _added_in)))
    finally:
        shutil.rmtree(scope_out, ignore_errors=True)

    # (wt) A WORKTREE OF THE PROJECT IS NOT "OUTSIDE THE REPOSITORY". Reported
    # live: an edit landing in a linked worktree, with CLAUDE_PROJECT_DIR still
    # naming the checkout the session STARTED in, reached (r)'s own
    # out-of-scope branch and was allowed with nothing recorded at all - which
    # is the shape a real session runs in, since the project directory is the
    # checkout the session started in and a worktree is the recommended way to
    # run one task. `within_root` cannot tell that apart from a genuinely
    # unrelated location by itself; `_config.path_tree` is the second question
    # that can.
    if not _git:
        print("SKIP wt* (git is not on PATH)")
    else:
        wtroot = Path(tempfile.mkdtemp(prefix="require-plan-worktree-"))
        try:
            def _git_repo(path):
                path.mkdir(parents=True, exist_ok=True)
                _harness.git(None, "init", "-q", str(path), prefix=(_git,))
                _harness.git(None, "-C", str(path), "config", "user.email",
                             "t@t.t", prefix=(_git,))
                _harness.git(None, "-C", str(path), "config", "user.name", "t",
                             prefix=(_git,))

            def _commit(path, msg):
                _harness.git(None, "-C", str(path), "add", "-A", prefix=(_git,))
                _harness.git(None, "-C", str(path), "commit", "-q", "-m", msg,
                             prefix=(_git,))

            def _write_manifest_at(path, phase_status):
                d = path / "docs" / "audit"
                d.mkdir(parents=True, exist_ok=True)
                obj = {"phases": [{"id": "P1", "status": phase_status,
                                   "tasks": [{"id": "P1.1",
                                             "status": phase_status,
                                             "files": []}]}]}
                with open(d / "audit-plan.json", "w", encoding="utf-8") as fh:
                    json.dump(obj, fh)

            wmain = wtroot / "main"
            _git_repo(wmain)
            (wmain / "src.py").write_text("x = 1\n", encoding="utf-8")
            _commit(wmain, "before the manifest existed")
            _write_manifest_at(wmain, "in_progress")
            _commit(wmain, "phase running")
            wlinked = wtroot / "linked"
            _harness.git(None, "-C", str(wmain), "worktree", "add", "-q",
                         str(wlinked), "-b", "feature", prefix=(_git,))

            wtcfg = dict(_config.DEFAULTS)
            wtsd = wtroot / "state"
            wtld = wtroot / "logs"

            def wt(name, expected, project_dir, target_file, *, sid,
                  tool="Edit", ti_extra=None):
                _prev = os.environ.get("CLAUDE_PROJECT_DIR")
                os.environ["CLAUDE_PROJECT_DIR"] = str(project_dir)
                try:
                    if ti_extra is not None:
                        ti = dict(ti_extra)
                        data = {"tool_name": tool, "tool_input": ti,
                                "session_id": sid, "cwd": str(project_dir)}
                    else:
                        data = payload(tool, str(target_file), new_string=big,
                                      old_string="x = 1\n", sid=sid)
                        data["cwd"] = str(project_dir)
                    got, msg = M.decide(data, cfg=wtcfg, state_dir=wtsd,
                                        logs_dir=wtld, event="PreToolUse")
                    check(name, got == expected,
                          "expected %s, got %s (%s)" % (expected, got, msg))
                    return msg
                finally:
                    if _prev is None:
                        os.environ.pop("CLAUDE_PROJECT_DIR", None)
                    else:
                        os.environ["CLAUDE_PROJECT_DIR"] = _prev

            wt("wt1 an edit IN the linked worktree, CLAUDE_PROJECT_DIR naming "
               "the MAIN checkout, is judged - the reported gap, and the row "
               "that goes red if the gate stops re-rooting onto a worktree",
               "block", wmain, wlinked / "src.py", sid="wt-sess-1")
            wt("wt2 the SAME edit with CLAUDE_PROJECT_DIR naming the worktree "
               "itself agrees with wt1 - a worktree's own manifest governs it "
               "either way, and this case never leaves `root` in the first "
               "place so it is untouched by whatever wt1's own mutation is",
               "block", wlinked, wlinked / "src.py", sid="wt-sess-2")
            wt("wt3 an MCP write into the same worktree file gets the SAME "
               "verdict Edit gets - the plan gate re-roots the same way "
               "however the write arrived",
               "block", wmain, None, sid="wt-sess-3", tool="mcp__fs__write",
               ti_extra={"path": str(wlinked / "src.py"), "content": big})

            # A GENUINELY UNRELATED REPOSITORY, as opposed to (r)'s temp file
            # that names no git tree at all - the case a widened `path_tree`
            # can reach and (r)'s cannot, since (r)'s scenario never gets past
            # "git names no working tree" to ask `_shares_repository` anything.
            wother = wtroot / "other"
            _git_repo(wother)
            (wother / "b.py").write_text("x = 1\n", encoding="utf-8")
            _commit(wother, "unrelated repo")
            wt("wtu1 a file in a SEPARATE, unrelated repository stays outside "
               "the plan - the row that goes red if the gate is widened until "
               "it claims a stranger's checkout as its own worktree",
               "allow", wmain, wother / "b.py", sid="wt-sess-4")

            # THE SECOND, INDEPENDENT CAUSE investigated rather than guessed
            # at: a linked worktree pinned to a commit that predates the
            # in_progress phase carries its OWN, weaker evidence - no manifest
            # at all, at that commit - so it settles on "observe" (never
            # blocks) at ITS OWN project directory, with no cross-tree bug
            # involved at all. The re-rooting fix must consult THAT tree's
            # evidence rather than either silently allowing (the old bug) or
            # borrowing the sibling's stronger one, so both configurations
            # below must agree with EACH OTHER on "observe", not on "block".
            c1 = _harness.git(None, "-C", str(wmain), "rev-parse", "HEAD~1",
                              prefix=(_git,), timeout=20).strip()
            wstale = wtroot / "stale"
            _harness.git(None, "-C", str(wmain), "worktree", "add", "-q",
                         str(wstale), c1, prefix=(_git,))
            check("wt5a the stale worktree really does predate the manifest - "
                  "the fixture's own precondition, not an assumption",
                  not (wstale / "docs" / "audit" / "audit-plan.json").exists())
            v_stale_own = wt("wt5b the stale worktree, at its OWN project "
                             "directory, is graded on ITS OWN evidence - no "
                             "manifest there yet, so it observes rather than "
                             "blocks", "observe", wstale, wstale / "src.py",
                             sid="wt-sess-5")
            v_stale_cross = wt("wt5c ...and CROSS-tree, naming the ACTIVE "
                               "worktree as CLAUDE_PROJECT_DIR, agrees with "
                               "wt5b rather than inheriting the active tree's "
                               "stronger evidence or falling back to a silent "
                               "allow", "observe", wlinked, wstale / "src.py",
                               sid="wt-sess-6")
            check("wt5d ...and not merely the SAME TIER: the two configurations "
                  "give the identical reason too, so a re-rooted read really "
                  "did open the same file the own-root read opened rather "
                  "than answering from a different one that happens to share "
                  "a tier name",
                  v_stale_own == v_stale_cross, repr((v_stale_own, v_stale_cross)))

            # UNPLACEABLE, THE THIRD ANSWER `path_tree` CAN GIVE. Forced here
            # rather than found on disk - no existing directory fails to
            # contain a real absolute path on any filesystem this suite runs
            # on - which is exactly why `path_tree` needed to be reached
            # through this one seam and not discovered by searching for a
            # fixture.
            _orig_nearest = _config._nearest_existing_dir
            _config._nearest_existing_dir = lambda p: None
            try:
                wt("wt6 a tree this process cannot even ask git about is a "
                   "REFUSAL, not a guess - the guard fails loud rather than "
                   "defaulting to the cheaper 'not my business' answer",
                   "block", wmain, wtroot / "ghost" / "x.py", sid="wt-sess-7")
            finally:
                _config._nearest_existing_dir = _orig_nearest
        finally:
            _harness.remove_tree(str(wtroot))

    # (tf) THE WORKTREE'S OWN PLAN DECIDES, and only a fixture whose two plans
    # DISAGREE can show it: wt1's worktree carries the main tree's committed
    # manifest, so a gate that judged it against the main tree blocked it for
    # the same reason and stayed green. Here the trees run different phases.
    _tf_ok, _tf = _harness.attempt(_harness.worktree_pair, "require-plan-wt-")
    if not _tf_ok:
        check("tf0 the worktree fixture builds (%s)" % (_tf,), False)
    else:
        _tf_prev = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = _tf["main"]
        try:
            def _tf_edit(rel, sid):
                data = payload("Edit", os.path.join(_tf["wt"], rel),
                               new_string=big, old_string="export const a = 1;\n",
                               sid=sid)
                data["cwd"] = _tf["main"]
                ok, got = _harness.attempt(
                    M.decide, data, cfg=dict(_config.DEFAULTS),
                    state_dir=Path(_tf["root"]) / "state",
                    logs_dir=Path(_tf["root"]) / "logs", event="PreToolUse")
                return got if ok else ("EXC", got)
            _v = _tf_edit("src/app.ts", "tf-1")
            check("tf1 a worktree file the WORKTREE's running task declares is "
                  "allowed - the main tree's plan does not declare it",
                  _v[0] == "allow", repr(_v))
            _v = _tf_edit("src/other.ts", "tf-2")
            check("tf2 ...and one only the MAIN tree's task declares is refused "
                  "in the worktree, naming the worktree's phase",
                  _v[0] == "block" and "P48" in _v[1] and "P41" not in _v[1],
                  repr(_v))
        finally:
            if _tf_prev is None:
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
            else:
                os.environ["CLAUDE_PROJECT_DIR"] = _tf_prev

    # (bt) A TASK WORKTREE IS BOUND TO ITS TASK. The worktree's own shard still
    # shows the task as pending, so judged against it the gate was off; the
    # marker in the tree's admin dir names the phase tree, and THAT tree's plan
    # (where the task is in_progress) decides, restricted to the one task.
    def _bt_build(prefix):
        root = os.path.realpath(_harness.fixture_root(prefix))
        main = os.path.join(root, "main")
        os.makedirs(os.path.join(main, "src"))
        os.makedirs(os.path.join(main, "docs", "audit"))
        for name in ("a.ts", "b.ts", "c.ts", "d.ts"):
            with open(os.path.join(main, "src", name), "w",
                      encoding="utf-8") as fh:
                fh.write("export const a = 1;\n")
        plan = {"meta": {"version": 3, "developmentBranch": "main"},
                "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                            "tasks": [
                                {"id": "P1.1", "title": "a", "status": "in_progress",
                                 "files": ["src/a.ts"]},
                                {"id": "P1.2", "title": "b", "status": "in_progress",
                                 "files": ["src/b.ts"]},
                                {"id": "P1.3", "title": "c", "status": "pending",
                                 "files": ["src/c.ts"]},
                                {"id": "P1.4", "title": "d", "status": "pending",
                                 "files": ["src/d.ts"]},
                                # the directory-entry group (bt8): a pending
                                # task listing a directory, another pending
                                # task naming one file under it, and a running
                                # task listing a directory of its own.
                                {"id": "P1.5", "title": "e", "status": "pending",
                                 "files": ["lib/"]},
                                {"id": "P1.6", "title": "f", "status": "pending",
                                 "files": ["lib/exact.ts"]},
                                {"id": "P1.7", "title": "g",
                                 "status": "in_progress",
                                 "files": ["lib2/"]}]}]}
        with open(os.path.join(main, "docs", "audit", "audit-plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(plan, fh, indent=2)
        git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
               "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]
        trees = {"A": "P1.1", "B": "P1.2", "C": "P1.3", "G": "P1.1",
                 "N": "P1.9", "S": "P1.4", "U": None}
        steps = [["init", "-q"], ["add", "-A"], ["commit", "-qm", "init"]]
        steps += [["worktree", "add", "-q", "--detach",
                   os.path.join(root, "wt" + k)] for k in sorted(trees)]
        for argv in steps:
            _harness.git(main, *argv, prefix=git, timeout=30)
        paths = {k: os.path.join(root, "wt" + k) for k in trees}
        for k, task in sorted(trees.items()):
            if task is None:
                continue
            admin = _harness.git(paths[k], "rev-parse", "--git-dir",
                                 prefix=git, timeout=30).strip()
            tree_of_plan = main if k != "G" else os.path.join(root, "gone")
            with open(os.path.join(admin, "audit-worktree.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"createdBy": "audit", "phaseId": "P1",
                           "taskId": task, "base": "x",
                           "phaseTree": tree_of_plan, "at": "t"}, fh)
        # P1.4 starts AFTER the worktrees were cut: the phase tree's shard says
        # in_progress, the worktree's committed copy still says pending - the stale-shard case.
        plan["phases"][0]["tasks"][3]["status"] = "in_progress"
        with open(os.path.join(main, "docs", "audit", "audit-plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(plan, fh, indent=2)
        return {"root": root, "main": main, "wt": paths}

    _bt_ok, _bt = _harness.attempt(_bt_build, "require-plan-bt-")
    if not _bt_ok:
        check("bt0 the task-worktree fixture builds (%s)" % (_bt,), False)
    else:
        _bt_prev = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = _bt["main"]
        try:
            def _bt_edit(tree, rel, sid):
                data = payload("Edit", os.path.join(tree, rel), new_string=big,
                               old_string="export const a = 1;\n", sid=sid)
                data["cwd"] = _bt["main"]
                ok, got = _harness.attempt(
                    M.decide, data, cfg=dict(_config.DEFAULTS),
                    state_dir=Path(_bt["root"]) / "state",
                    logs_dir=Path(_bt["root"]) / "logs", event="PreToolUse")
                return got if ok else ("EXC", got)
            _w = _bt["wt"]
            _v = _bt_edit(_w["A"], "src/b.ts", "bt-1")
            check("bt1 an edit in task P1.1's tree to a file only sibling "
                  "P1.2 declares is refused, naming the sibling: %r" % (_v,),
                  _v[0] == "block" and "P1.2" in _v[1])
            _v = _bt_edit(_w["A"], "src/a.ts", "bt-1b")
            check("bt1b ...and to the task's OWN file it is allowed - the "
                  "mutation this is for is a binding that refuses everything: "
                  "%r" % (_v,), _v[0] == "allow")
            _v = _bt_edit(_bt["main"], "src/a.ts", "bt-2")
            check("bt2 an edit in the PHASE tree to a file of a task bound to "
                  "a worktree is refused, naming that worktree: %r" % (_v,),
                  _v[0] == "block"
                  and os.path.normcase(os.path.realpath(_w["A"]))
                  in os.path.normcase(_v[1]))
            _v = _bt_edit(_bt["main"], "src/c.ts", "bt-2b")
            check("bt2b ...but a file of a task with no worktree is judged as "
                  "before, and the refusal does not claim a binding: %r" % (_v,),
                  "bound to" not in _v[1])
            _v = _bt_edit(_w["U"], "src/a.ts", "bt-3")
            _v2 = _bt_edit(_w["U"], "src/c.ts", "bt-3b")
            check("bt3 an UNMARKED linked worktree resolves exactly as today - "
                  "its own committed plan decides: a declared in_progress file "
                  "is allowed, a pending task's is refused: %r %r" % (_v, _v2),
                  _v[0] == "allow" and _v2[0] == "block"
                  and "bound" not in _v2[1].lower())
            _v = _bt_edit(_w["G"], "src/a.ts", "bt-4")
            check("bt4 a marker naming a phase tree that does not exist fails "
                  "LOUD, refusing even the task's own file: %r" % (_v,),
                  _v[0] == "block" and "phase tree" in _v[1])
            _v = _bt_edit(_w["N"], "src/a.ts", "bt-5")
            check("bt5 a marker naming a task the phase tree does not hold "
                  "fails loud: %r" % (_v,),
                  _v[0] == "block" and "P1.9" in _v[1])
            _v = _bt_edit(_w["C"], "src/c.ts", "bt-6")
            check("bt6 a task still pending in the PHASE tree edits nothing, "
                  "even its own file: %r" % (_v,),
                  _v[0] == "block" and "P1.3" in _v[1])
            _v = _bt_edit(_w["S"], "src/d.ts", "bt-7")
            check("bt7 the status is read from the PHASE tree, never the "
                  "worktree's stale shard: P1.4 is pending in the worktree's "
                  "copy and in_progress in the phase tree, so its own file is "
                  "allowed: %r" % (_v,), _v[0] == "allow")
            _v_dir = _bt_edit(_w["A"], "lib/new.ts", "bt-8a")
            _v_self = _bt_edit(_w["A"], "lib/exact.ts", "bt-8b")
            _v_run = _bt_edit(_w["A"], "lib2/new.ts", "bt-8c")
            check("bt8 a bound in_progress task refused a new file under a "
                  "directory entry of a pending task gets a refusal that does "
                  "not name the pending task as the file's owner; a pending "
                  "task naming the file itself, and an in_progress task "
                  "covering it, are still named",
                  all(v[0] == "block" for v in (_v_dir, _v_self, _v_run))
                  and "declared by P1.5" not in _v_dir[1]
                  and "directory entry `lib/` of P1.5" in _v_dir[1]
                  and "declared by P1.6, a different task" in _v_self[1]
                  and "declared by P1.6, P1.5" not in _v_self[1]
                  and "declared by P1.5" not in _v_self[1]
                  and "declared by P1.7, a different task" in _v_run[1],
                  repr((_v_dir, _v_self, _v_run)))
        finally:
            if _bt_prev is None:
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
            else:
                os.environ["CLAUDE_PROJECT_DIR"] = _bt_prev

    # (m) AN MCP SERVER'S WRITE TOOL IS THE SAME WRITE. It reaches no edit-tool
    # matcher, so a filesystem server's `write_file` used to walk past this gate
    # while `Edit` of the same path was refused - the disagreement `sed -i` had,
    # in the other direction.
    #
    # THE PARITY IS THE CASE, not a second expectation written beside it: m1 runs
    # BOTH payloads and compares the two verdicts to each other, so a change that
    # moved the edit lane without the MCP lane goes red even if it moved both to
    # "allow". And every case here spells a DIFFERENT server segment, because a
    # verdict that moved with `mcp__fs__` vs `mcp__filesystem__` is the defect the
    # design rule exists to prevent.
    clear_manifest()
    write_manifest({"phases": []})
    _mcp_src = "src/mcp-uncovered.ts"

    def _mcp_payload(tool, ti, sid):
        return {"tool_name": tool, "tool_input": ti, "session_id": sid,
                "cwd": str(tmp)}

    _m_edit = _verdict(payload("Edit", _mcp_src, new_string=big,
                               sid="selftest-m1"), cfg)
    _m_mcp = _verdict(_mcp_payload("mcp__filesystem__write_file",
                                   {"path": _mcp_src, "content": big},
                                   "selftest-m1b"), cfg)
    check("m1 an MCP write of an uncovered source file gets the verdict the "
          "same path gets through Edit - the two are compared to each OTHER, so "
          "a lane that stops gating cannot be green by matching a literal",
          _m_mcp == _m_edit == "block",
          repr((_m_edit, _m_mcp)))
    # THE ALLOW CASES SHARE A SESSION WHOSE FREE SLOT IS ALREADY SPENT, and that
    # is not tidiness. Driven first with the slot still free, m2, m3 and m5 were
    # green under a mutation that deleted the write-basis guard outright: the gate
    # HAD seen those reads and allowed them as "the session's first small file",
    # which is a different verdict wearing the same word. An allow that can be
    # produced two ways proves neither. Spending the slot first is what makes
    # these mean "this gate never saw the call".
    _mread = "selftest-m-reads"
    _verdict(payload("Edit", "src/mcp-slot.ts", new_string="x", sid=_mread),
             cfg, "PostToolUse")
    _expect("m2a THE PRECONDITION, checked rather than assumed: with the free "
            "slot spent, a second small file in that session is refused - so an "
            "allow below can only come from the gate not being reached",
            "block",
            payload("Edit", "src/mcp-other.ts", new_string="x", sid=_mread))
    # A read names the same path and carries no body, so nothing here fires. This
    # is the whole reason the write test is sufficient-rather-than-necessary: a
    # refused read is the failure this side is not allowed to have.
    _expect("m2 ...and a READ of that same path is not gated at all", "allow",
            _mcp_payload("mcp__fs__read_text_file", {"path": _mcp_src}, _mread))
    _expect("m3 a batch read of it is no different - a list of SCALARS is how a "
            "read selects a view", "allow",
            _mcp_payload("mcp__fs__read_multiple_files",
                         {"paths": [_mcp_src, "README.md"]}, _mread))
    # The record shape: `edits=[{...}]` carries no newline anywhere, so the body
    # arm alone would have missed the commonest write a filesystem server offers.
    _expect("m4 a record inside a list is a write basis too, which is what "
            "reaches an `edit_file` whose fragments are single lines", "block",
            _mcp_payload("mcp__fs__edit_file",
                         {"path": _mcp_src,
                          "edits": [{"oldText": "a", "newText": big}]},
                         "selftest-m4"))
    # THE UNDER-COVERAGE, pinned as a decision rather than left to be discovered.
    # A rename carries short single-line scalars and nothing else, so no basis is
    # found and the gate never sees it. If somebody widens the test until this
    # goes red, they have widened it into reads as well.
    _expect("m5 a rename carries no write basis, so it reaches this gate "
            "through nothing - the direction the test is chosen to fail in",
            "allow",
            _mcp_payload("mcp__fs__move_file",
                         {"source": _mcp_src, "destination": "src/moved.ts"},
                         _mread))
    _expect("m6 a payload naming no source file and no plan file is nobody's "
            "business here, however much body text it carries", "allow",
            _mcp_payload("mcp__github__create_issue",
                         {"title": "fix the thing", "repo": "acme/store",
                          "body": big}, "selftest-m6"))
    # The PLAN half of `_mcp_plan_target`: resolved through `governing_lock`, not
    # through an extension, because `.json` is deliberately not a source ext.
    _m_sub = _mcp_payload("mcp__fs__write_file",
                          {"path": "docs/audit/phases/P1.json",
                           "content": '{"id":"P1"}\n'}, "selftest-m7")
    _m_sub["agent_id"] = "exec-91c2"
    _expect("m7 a subagent writing a phase shard through an MCP server is "
            "refused as its Edit and its `sed -i` are - the plan belongs to the "
            "orchestrator whatever spells the write", "block", _m_sub)
    _m_sub_read = _mcp_payload("mcp__fs__read_text_file",
                               {"path": "docs/audit/phases/P1.json"},
                               "selftest-m7b")
    _m_sub_read["agent_id"] = "exec-91c2"
    _expect("m8 ...while the same subagent READING its own shard is untouched, "
            "which is the whole point of asking for a write basis first",
            "allow", _m_sub_read)
    check("m9 an MCP change is measured off the longest string the payload "
          "carries, so it lands on the same magnitude a Write of that content "
          "does - the key holding the bytes is the server author's vocabulary",
          M._change_magnitude("mcp__fs__write_file",
                              {"path": _mcp_src, "content": big})
          == M._change_magnitude("Write", {"content": big}) > 0,
          repr(M._change_magnitude("mcp__fs__write_file", {"content": big})))
    # One formula sizes an Edit here and the diff a shell write left behind in
    # guard-bash-writes, so the free-file limit means the same thing before and
    # after a write. Each pair is decided by a different term - new lines, the
    # new text's 200-character lines, the removed lines - so a copy that drops
    # or reweights one term disagrees on at least one of them.
    _cm_pairs = (("a\nb\nc\n", "x\n"),
                 ("y" * 1200, "x\n"),
                 ("z\n", "".join("old %d\n" % i for i in range(9))))
    _cm_got = [(M._change_magnitude("Edit", {"new_string": n,
                                             "old_string": o}),
                _config.change_magnitude(n, o)) for n, o in _cm_pairs]
    check("m10 an Edit's magnitude is `_config.change_magnitude` of its new and "
          "old text, the one formula guard-bash-writes sizes a shell write's "
          "diff with",
          all(a == b for a, b in _cm_got)
          and len(set(b for _, b in _cm_got)) == len(_cm_pairs), repr(_cm_got))
    clear_manifest()

    # (u) THE SENTENCES ARE PUBLISHED, AND THE PUBLICATION IS FLOORED BOTH WAYS.
    # `GATE_REASONS` exists because the screenshot fixture paints these rows and
    # used to derive them by walking this module's SYNTAX - a walk that lost an
    # arm without saying so the day that arm became a call to a helper. Stopping
    # the capture was the right end of that; a derivation whose view of its
    # subject can shrink in silence was not. A table fixes the spelling problem
    # and buys a different one: a table can go on looking complete while the
    # writer moves past it. So nothing here reads the table on its own. The first
    # pair ask the SOURCE what this hook writes rows for, because a branch no
    # fixture reaches still writes one on somebody's machine; the third DRIVES
    # every published wording and matches the row that really landed; the fourth
    # is the over-fire direction, red when the table carries a sentence none of
    # those drives could produce.
    def event_names(node):
        """The event names one gate-row payload can carry: a plain name, or the
        two-armed choice that spells an ask differently before and after."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, ast.IfExp):
            return event_names(node.body) + event_names(node.orelse)
        return []

    def written_events(tree):
        """Every event this hook appends a gate row for, off its own source."""
        out = []
        for call in ast.walk(tree):
            if not (isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Attribute)
                    and call.func.attr == "append_gate_event" and call.args):
                continue
            row = call.args[-1]
            if not isinstance(row, ast.Dict):
                continue
            for key, val in zip(row.keys, row.values):
                if isinstance(key, ast.Constant) and key.value == "event":
                    out += event_names(val)
        return sorted(set(out))

    def produced_by(template, text):
        """Whether `template % (...)` can yield `text` - its literal segments in
        order, with something non-empty standing at each conversion."""
        pattern = "".join(
            "(.+)" if part in ("%d", "%s") else re.escape(part)
            for part in re.split(r"(%[sd])", template))
        return re.match(r"\A" + pattern + r"\Z", text, re.S) is not None

    u_tree = ast.parse(_harness.module_source(M))
    check("u1 every published event is keyed to at least one usable template - "
          "an empty table, or an event keyed to nothing, is exactly the gap a "
          "fixture seeding these rows would fill with a sentence of its own",
          bool(M.GATE_REASONS)
          and all(isinstance(k, str) and k
                  and isinstance(v, tuple) and v
                  and all(isinstance(t, str) and t.strip() for t in v)
                  for k, v in M.GATE_REASONS.items()),
          repr(M.GATE_REASONS))
    check("u2 the events this hook's SOURCE writes gate rows for are exactly "
          "the events the table publishes - a branch added without a template, "
          "and a template keyed to a branch nothing writes, fail here as the "
          "one defect they are",
          written_events(u_tree) == sorted(M.GATE_REASONS),
          repr((written_events(u_tree), sorted(M.GATE_REASONS))))

    uld = tmp / "ev-published"
    usd = tmp / "st-published"
    usd.mkdir(parents=True, exist_ok=True)

    def drive(sid, use_cfg, spent=False, event="PostToolUse"):
        """One out-of-policy edit, optionally in a session whose free file was
        already spent - which is what chooses between the two wordings an
        out-of-policy edit has."""
        if spent:
            M.decide(payload("Write", "src/pub/%s.ts" % sid,
                             content="const a = 1;", sid=sid),
                     cfg=use_cfg, state_dir=usd, logs_dir=uld,
                     event="PostToolUse")
        M.decide(offending(sid), cfg=use_cfg, state_dir=usd, logs_dir=uld,
                 event=event)

    clear_manifest()
    drive("selftest-u-obs", cfg_graded)
    drive("selftest-u-obs-spent", cfg_graded, spent=True)
    write_manifest({"meta": {"version": 2}, "phases": []})
    drive("selftest-u-warn", cfg_graded)
    drive("selftest-u-warn-spent", cfg_graded, spent=True)
    clear_manifest()
    drive("selftest-u-ask", cfg_ask, event="PreToolUse")
    drive("selftest-u-ask", cfg_ask)
    drive("selftest-u-ask-spent", cfg_ask, spent=True, event="PreToolUse")
    drive("selftest-u-ask-spent", cfg_ask)
    drive("selftest-u-deny", cfg_pin_deny, event="PreToolUse")
    drive("selftest-u-deny-spent", cfg_pin_deny, spent=True,
          event="PreToolUse")
    u_byp_sid = "selftest-u-bypass"
    u_byp_slot = usd / ("plan-bypass-%s.json" % u_byp_sid)
    u_byp = payload("Write", "src/pub/bypassed.ts", content=big, sid=u_byp_sid)
    u_byp_slot.write_text(json.dumps({"ts": _config.local_stamp(),
                                      "armedAtEpoch": int(time.time())}),
                          encoding="utf-8")
    M.decide(u_byp, cfg=cfg_graded, state_dir=usd, logs_dir=uld,
             event="PostToolUse")
    u_byp_slot.write_text(
        json.dumps({"ts": _config.local_stamp(),
                    "armedAtEpoch": (int(time.time())
                                     - _config.BYPASS_TTL_SECONDS - 120)}),
        encoding="utf-8")
    M.decide(u_byp, cfg=cfg_graded, state_dir=usd, logs_dir=uld,
             event="PostToolUse")

    u_rows = feed(uld)
    u_matched = [(r.get("event"), r.get("reason"),
                  [t for t in M.GATE_REASONS.get(r.get("event")) or ()
                   if produced_by(t, r.get("reason") or "")])
                 for r in u_rows]
    check("u3 every gate row these drives really wrote is worded by exactly "
          "one published template keyed to its own event - a row the table "
          "cannot produce, and a row it could produce two ways, are each a "
          "picture nobody can read back to a writer",
          bool(u_rows) and all(len(t) == 1 for _e, _r, t in u_matched),
          repr([m for m in u_matched if len(m[2]) != 1]))
    u_hit = set((e, t[0]) for e, _r, t in u_matched if len(t) == 1)
    u_published = set((e, t) for e, ts in M.GATE_REASONS.items() for t in ts)
    check("u4 ...and every published template was produced by one of those "
          "drives, so the table cannot be widened with a wording this hook has "
          "no way to reach - the direction a table rots in once nothing but "
          "the table is read",
          u_hit == u_published, repr(sorted(u_published - u_hit)))
    clear_manifest()

    if _prev_project_dir is None:
        os.environ.pop("CLAUDE_PROJECT_DIR", None)
    else:
        os.environ["CLAUDE_PROJECT_DIR"] = _prev_project_dir

    # (p) _ensure_dir yields self-ignoring local dirs
    tmp_ig = Path(tempfile.mkdtemp(prefix="rp-ignore-"))
    try:
        M._ensure_dir(tmp_ig / "state")
        check("p1 _ensure_dir drops a `*` .gitignore - state and logs "
              "never belong in git",
              (tmp_ig / "state" / ".gitignore").exists())
    finally:
        shutil.rmtree(tmp_ig, ignore_errors=True)

    _harness.stage(check, "ss", _shell_slot_cases)
    _harness.stage(check, "dp", _declared_predicate_cases)
    _harness.stage(check, "ur", _unreadable_plan_cases)
    _harness.stage(check, "pc", _pre_confirm_cases)
    _harness.stage(check, "rs", _session_widen_cases)


# One plan whose `files` and `fileIndex` reach paths every way a declaration can
# be read: an entry with a line suffix, a directory entry, a sibling's file, a
# row only `fileIndex` carries, a pending task's and a finished task's files,
# and a path nobody declares.
_DP_PLAN = {
    "meta": {"version": 2},
    "phases": [{"id": "P1", "title": "p", "status": "in_progress", "tasks": [
        {"id": "P1.1", "title": "own", "status": "in_progress",
         "files": ["src/own.py:10-20", "src/dir/"]},
        {"id": "P1.2", "title": "sibling", "status": "in_progress",
         "files": ["src/sibling.py"]},
        {"id": "P1.3", "title": "unstarted", "status": "pending",
         "files": ["src/pending.py"]},
        {"id": "P1.4", "title": "finished", "status": "done",
         "files": ["src/done.py"]}]}],
    "fileIndex": {"src/own.py": ["P1.1"], "src/dir/": ["P1.1"],
                  "src/indexed.py": ["P1.1"], "src/sibling.py": ["P1.2"],
                  "src/pending.py": ["P1.3"], "src/pending-row.py": ["P1.3"],
                  "src/done.py": ["P1.4"]}}
_DP_PATHS = ("src/own.py", "src/dir/x.py", "src/sibling.py", "src/indexed.py",
             "src/pending.py", "src/pending-row.py", "src/done.py",
             "src/nobody.py")


def _declared_predicate_cases(check):
    """The plan gate and the task commit read ONE predicate for "declared".

    The gate let an executor write a file its task's commit then refused as
    undeclared, a gate run too late, because the two answered the question with
    two readings of the plan. Asked of the same plan, every path the gate opens
    to a large edit is one the commit counts as declared, and none other."""
    ctw = _loader.load_script("commit-task-work.py", "ctw_declared_predicate",
                              cache=False)
    import _manifest_io as _mio
    import _task_outputs
    root = Path(_harness.fixture_root("require-plan-declared-"))
    (root / "docs" / "audit").mkdir(parents=True)
    (root / "docs" / "audit" / "audit-plan.json").write_text(
        json.dumps(_DP_PLAN), encoding="utf-8")
    held = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(root)
    many = "\n".join("line %d" % (n,) for n in range(200))

    def gate_opens(rel, sid):
        # Over the threshold, so the free-file slot never decides the verdict.
        ok, got = _harness.attempt(M.decide, {
            "tool_name": "Write", "session_id": sid, "cwd": str(root),
            "tool_input": {"file_path": str(root / rel), "content": many}},
            event="PreToolUse")
        return ok and got[0] == "allow"

    def commit_counts(rel, owned):
        return any(_task_outputs.covers(entry, rel) for entry in owned)

    try:
        plan = _mio.load_manifest(str(root / "docs" / "audit" /
                                      "audit-plan.json"))
        task = _mio.tasks_by_id(plan)["P1.1"]
        owned = ctw.owned_rels(plan, str(root), str(root), task)
        gate = [p for n, p in enumerate(_DP_PATHS) if gate_opens(p, "dp-%d" % n)]
        commit = [p for p in _DP_PATHS if commit_counts(p, owned)]
        check("dp1 the plan gate and commit-task-work read one predicate for "
              "declared: every path the gate opens to a large edit is one the "
              "commit counts as declared, and none other (a line suffix, a "
              "directory entry, a sibling's file; never a row only `fileIndex` "
              "carries, which the commit would neither stage nor refuse, nor a "
              "pending or a finished task's): gate %r, commit %r"
              % (gate, commit),
              gate == commit == ["src/own.py", "src/dir/x.py", "src/sibling.py"])
        # THE SAME FUNCTION, NOT TWO THAT AGREE TODAY: the predicate is swapped
        # for one declaring only a path nobody declares, and both readers move
        # with it - a reader holding a reading of its own would not.
        loaded = _loader.load_hooks_config(modname="audit__config")
        real = (getattr(_config, "declared_task_map", None),
                getattr(loaded, "declared_task_map", None))

        def only_nobody(manifest, also=()):
            return {"src/nobody.py": [{"taskId": "P1.1", "testsMode": None}]}
        _config.declared_task_map = only_nobody
        loaded.declared_task_map = only_nobody
        try:
            swapped_owned = ctw.owned_rels(plan, str(root), str(root), task)
            swapped = ([p for n, p in enumerate(_DP_PATHS)
                        if gate_opens(p, "dp-swap-%d" % n)],
                       [p for p in _DP_PATHS if commit_counts(p, swapped_owned)])
        finally:
            for module, was in zip((_config, loaded), real):
                if was is None:
                    delattr(module, "declared_task_map")
                else:
                    module.declared_task_map = was
        check("dp2 ...and it is one function, `_config.declared_task_map`, both "
              "read: swapped for one declaring only src/nobody.py, the gate opens "
              "and the commit counts exactly that path: %r" % (swapped,),
              swapped == (["src/nobody.py"], ["src/nobody.py"]))
    finally:
        if held is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = held


def _shell_slot_cases(check):
    """The free-file slot is ONE slot per session, and a shell write takes it.

    guard-secrets-read grades the shell half of the plan gate; the fixture runs
    a phase so every undeclared source file meets the deny tier, which leaves
    the slot as the only thing deciding these verdicts. Neither `state_dir` nor
    `cfg` is overridden: both hooks must find the slot through the project's
    own configuration, or the two would be reading two different files."""
    root = Path(_harness.fixture_root("require-plan-shell-slot-"))
    (root / "src").mkdir(parents=True)
    (root / "docs" / "audit").mkdir(parents=True)
    (root / "docs" / "audit" / "audit-plan.json").write_text(json.dumps(
        {"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "t", "status": "in_progress",
                 "files": ["src/declared.py"]}]}]}), encoding="utf-8")
    guard = _loader.load(os.path.join(_harness.HOOKS_DIR, "guard-secrets-read.py"),
                         modname="guard_secrets_read_for_slot")
    held = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(root)

    def edit(sid, rel):
        ok, got = _harness.attempt(M.decide, {
            "tool_name": "Edit", "session_id": sid, "cwd": str(root),
            "tool_input": {"file_path": str(root / rel), "old_string": "A = 1",
                           "new_string": "A = 2"}}, event="PreToolUse")
        return got if ok else ("raised", str(got))

    try:
        fresh = edit("ss-fresh", "src/edited.py")
        check("ss0 with nothing spent, a one-line Edit of an uncovered file is "
              "the session's trivial file at the deny tier: %r" % (fresh,),
              fresh[0] == "allow")
        ok, shell = _harness.attempt(guard.decide, {
            "tool_name": "Bash", "session_id": "ss-a", "cwd": str(root),
            "tool_input": {"command": "sed -i '' 's/A = 1/A = 2/' src/shell.py"}})
        later = edit("ss-a", "src/edited.py")
        check("ss1 a slot taken by a shell write counts against a later Edit of "
              "a different uncovered file: shell %r, then Edit %r"
              % (shell, later),
              ok and shell[0] == "allow" and later[0] == "block")
        same = edit("ss-a", "src/shell.py")
        check("ss2 ...and an Edit of the file the shell write took is that "
              "file being worked, not a second one: %r" % (same,),
              same[0] == "allow")

        def edit_at(sid, rel, event):
            ok, got = _harness.attempt(M.decide, {
                "tool_name": "Edit", "session_id": sid, "cwd": str(root),
                "hook_event_name": event,
                "tool_input": {"file_path": str(root / rel),
                               "old_string": "A = 1", "new_string": "A = 2"}},
                event=event)
            return got if ok else ("raised", str(got))

        pre_b = edit_at("ss-w", "src/b.py", "PreToolUse")
        ok, shell_a = _harness.attempt(guard.decide, {
            "tool_name": "Bash", "session_id": "ss-w", "cwd": str(root),
            "tool_input": {"command": "echo x > src/a.py"}})
        post_b = edit_at("ss-w", "src/b.py", "PostToolUse")
        again_b = edit_at("ss-w", "src/b.py", "PreToolUse")
        check("ss3 the window between an Edit's Pre and its Post is closed: "
              "Edit of b allowed at Pre, a shell write of a in between is the "
              "second file, and b - already landed - stays the session's free "
              "file at its Post and on the next edit: %r"
              % ([pre_b[0], ok and shell_a[0], post_b[0], again_b[0]],),
              pre_b[0] == "allow" and ok and shell_a[0] == "block"
              and post_b[0] == "allow" and again_b[0] == "allow")
    finally:
        if held is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = held


def _pre_confirm_cases(check):
    """(pc) The free file is spent by an edit that happened. A PreToolUse take
    still closes the slot to a second file at once, but the file it named is
    'already being worked' only once that edit's Post confirmed it or the file
    differs from HEAD; a take with neither - a hook run by hand to ask whether
    an edit would pass - is graded as a fresh take of the same file.

    The fixture is a git repository with a phase running, so every uncovered
    file meets the deny tier and the slot alone decides the verdicts below.
    The tracked files are committed, so 'unchanged' is git's answer, not an
    assumption of the fixture."""
    root = Path(_harness.fixture_root("require-plan-pre-confirm-"))
    (root / "src").mkdir(parents=True)
    (root / "docs" / "audit").mkdir(parents=True)
    (root / "docs" / "audit" / "audit-plan.json").write_text(json.dumps(
        {"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "t", "status": "in_progress",
                 "files": ["src/declared.py"]}]}]}), encoding="utf-8")
    names = ("x", "y", "a", "b", "c", "d", "e")
    for n in names:
        (root / "src" / ("%s.py" % n)).write_text("A = 1\n", encoding="utf-8")
    big = "\n".join("B%d = %d" % (i, i) for i in range(120))
    held = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(root)
    guard = _loader.load(os.path.join(_harness.HOOKS_DIR, "guard-secrets-read.py"),
                         modname="guard_secrets_read_for_pre_confirm")

    def edit(sid, rel, event, new="A = 2"):
        ok, got = _harness.attempt(M.decide, {
            "tool_name": "Edit", "session_id": sid, "cwd": str(root),
            "hook_event_name": event,
            "tool_input": {"file_path": str(root / rel), "old_string": "A = 1",
                           "new_string": new}}, event=event)
        return got if ok else ("raised", str(got))

    try:
        _harness.git(root, "init", "-q")
        _harness.git(root, "add", "-A")
        _harness.git(root, "commit", "-q", "-m", "fixture")
        probe = edit("pc-probe", "src/x.py", "PreToolUse")
        other = edit("pc-probe", "src/y.py", "PreToolUse", new=big)
        again = edit("pc-probe", "src/x.py", "PreToolUse", new=big)
        check("pc1 a Pre for x with no edit and no Post still closes the slot to "
              "a large edit of y, and a later large edit of x is graded on the "
              "plan - not 'already being worked: src/x.py' on the probe's "
              "record alone: %r" % ([probe, other[0], again],),
              probe[0] == "allow" and other[0] == "block"
              and again[0] == "block"
              and "already being worked" not in again[1])
        small = edit("pc-probe", "src/x.py", "PreToolUse")
        check("pc2 ...and a small edit of x after the unconfirmed probe is the "
              "slot taken again for that same file, not 'already being "
              "worked': %r" % (small,),
              small[0] == "allow"
              and small[1] == "recorded first trivial code file (magnitude 1): "
              "src/x.py")

        pre_a = edit("pc-confirmed", "src/a.py", "PreToolUse")
        post_a = edit("pc-confirmed", "src/a.py", "PostToolUse")
        next_a = edit("pc-confirmed", "src/a.py", "PreToolUse", new=big)
        check("pc3 a Pre take followed by its Post still allows the next edit "
              "of the same file, large or not: %r" % ([pre_a, post_a, next_a],),
              pre_a[0] == "allow" and post_a[0] == "allow"
              and next_a == ("allow", "already being worked: src/a.py"))

        pre_b = edit("pc-landed", "src/b.py", "PreToolUse")
        (root / "src" / "b.py").write_text("A = 2\n", encoding="utf-8")
        next_b = edit("pc-landed", "src/b.py", "PreToolUse", new=big)
        check("pc4 a take whose Post never arrived but whose file differs from "
              "HEAD is that edit having happened: %r" % ([pre_b, next_b],),
              pre_b[0] == "allow"
              and next_b == ("allow", "already being worked: src/b.py"))

        pre_c = edit("pc-race", "src/c.py", "PreToolUse")
        pre_d = edit("pc-race", "src/d.py", "PreToolUse")
        lost = _config.take_trivial_slot(
            _config.state_dir(root, _config.load(root)),
            _config.slot_key({"session_id": "pc-race"}), ["src/d.py"])
        again_d = edit("pc-race", "src/d.py", "PreToolUse")
        check("pc5 two files racing the slot cannot both win it: c's "
              "unconfirmed Pre take still refuses d, a direct take of it "
              "loses, and d stays refused: %r"
              % ([pre_c[0], pre_d[0], lost, again_d[0]],),
              pre_c[0] == "allow" and pre_d[0] == "block"
              and lost is False and again_d[0] == "block")

        ok, shell = _harness.attempt(guard.decide, {
            "tool_name": "Bash", "session_id": "pc-shell", "cwd": str(root),
            "tool_input": {"command": "sed -i '' 's/A = 1/A = 2/' src/e.py"}})
        ok2, shell2 = _harness.attempt(guard.decide, {
            "tool_name": "Bash", "session_id": "pc-shell", "cwd": str(root),
            "tool_input": {"command": "sed -i '' 's/A = 1/A = 3/' src/e.py"}})
        ok3, shell3 = _harness.attempt(guard.decide, {
            "tool_name": "Bash", "session_id": "pc-shell", "cwd": str(root),
            "tool_input": {"command": "sed -i '' 's/A = 1/A = 3/' src/x.py"}})
        check("pc6 the shell arm is as it was: its own take of e allows its "
              "next write of e and refuses another file: %r"
              % ([shell, shell2, shell3],),
              ok and ok2 and ok3 and shell[0] == "allow"
              and shell2[0] == "allow" and shell3[0] == "block")
    finally:
        if held is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = held
        _harness.remove_tree(str(root))


def _ur_project(name, edit=None):
    """A sharded plan with phase P1 in progress, task P1.1 declaring
    `src/declared.py`, under a fresh fixture; `edit` (old, new) planted into
    the P1 shard. -> `(root, shard path)`."""
    import _manifest_io
    root = Path(_harness.fixture_root("require-plan-unreadable-%s-" % name))
    (root / "src").mkdir(parents=True)
    index = root / "docs" / "audit" / "audit-plan.json"
    index.parent.mkdir(parents=True)
    _manifest_io.save_sharded(str(index), {
        "meta": {"version": 3}, "phases": [
            {"id": "P1", "title": "One", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "t", "status": "in_progress",
                 "files": ["src/declared.py"]}]}]})
    shard = root / "docs" / "audit" / "phases" / "P1.json"
    if edit is not None:
        text = shard.read_text(encoding="utf-8")
        assert text.count(edit[0]) == 1, edit
        shard.write_text(text.replace(edit[0], edit[1], 1), encoding="utf-8")
    return root, shard


def _unreadable_plan_cases(check):
    """(ur) A plan that exists and will not read is not no plan: with a phase
    in progress, a key written twice in a shard - or a conflict left in it -
    keeps the gate denying past the free file, naming the file, the key and
    the hand step, while the repair, an edit to the plan's own file, stays
    allowed; a clean plan answers exactly as before."""
    held = os.environ.get("CLAUDE_PROJECT_DIR")
    roots = []

    def write(root, sid, rel, agent=None):
        data = {"tool_name": "Write", "session_id": sid, "cwd": str(root),
                "tool_input": {"file_path": str(root / rel),
                               "content": "\n".join("x%d = 1" % i
                                                    for i in range(60))}}
        if agent:
            data["agent_id"] = agent
        os.environ["CLAUDE_PROJECT_DIR"] = str(root)
        ok, got = _harness.attempt(M.decide, data, event="PreToolUse")
        return got if ok else ("raised", str(got))

    def run(root, sid):
        """The session's free file, a second uncovered file, and an edit of
        the P1 shard itself."""
        return (write(root, sid, "src/first.py"),
                write(root, sid, "src/second.py"),
                write(root, sid, "docs/audit/phases/P1.json"))

    try:
        clean, _s = _ur_project("clean")
        roots.append(clean)
        twice, _s = _ur_project("twice", ('"title": "One",',
                                          '"title": "One",\n  "title": "Uno",'))
        roots.append(twice)
        marks, _s = _ur_project("markers", ('"tasks": [',
                                            '<<<<<<< ours\n  "tasks": ['))
        roots.append(marks)
        c = run(clean, "ur-clean")
        t = run(twice, "ur-twice")
        k = run(marks, "ur-markers")
        sub = (write(twice, "ur-sub", "src/sub-first.py", agent="ag-ur"),
               write(twice, "ur-sub", "src/sub-second.py", agent="ag-ur"))
        pins = []
        for i, pin in enumerate(({"planGate": "deny"}, {"enforce": True})):
            proot, _s = _ur_project("pin%d" % i, ('"title": "One",',
                                                 '"title": "One",\n  "title": "Uno",'))
            roots.append(proot)
            (proot / ".claude").mkdir(exist_ok=True)
            (proot / ".claude" / "audit.config.json").write_text(
                json.dumps(pin), encoding="utf-8")
            pins.append(run(proot, "ur-pin%d" % i))
        stale = ("No task in", "Start a phase", "/audit:phase add",
                 "Two ways forward")
        check("ur1 RED-FIRST: a shard writing a key twice under a running "
              "phase keeps the gate denying the second uncovered file, the "
              "refusal naming the shard, the key's pointer and the hand step "
              "- never the allow a plan read as absent gets: %r"
              % ((t[0][0], t[1][0], t[1][1][-700:]),),
              t[0][0] == "allow" and t[1][0] == "block"
              and os.path.join("phases", "P1.json") in t[1][1]
              and "/title" in t[1][1] and "written twice" in t[1][1]
              and "by hand" in t[1][1])
        check("ur2 RED-FIRST: ...and so does a shard holding a conflict "
              "marker, naming the shard that will not parse: %r"
              % ((k[0][0], k[1][0], k[1][1][-500:]),),
              k[0][0] == "allow" and k[1][0] == "block"
              and "phases/P1.json" in k[1][1]
              and "cannot be read as a plan" in k[1][1])
        # THE OVER-FIRE, both halves: the repair - an edit to the plan file
        # that will not read - is allowed, and a clean plan answers as it
        # always did, with no word about a plan that cannot be read.
        check("ur3 the repair stays open: an edit of the shard that writes a "
              "key twice, or holds a conflict, is allowed: %r"
              % ((t[2], k[2]),),
              t[2][0] == "allow" and k[2][0] == "allow")
        check("ur4 ...and a clean plan answers exactly as before: the free "
              "file, the deny naming the running phase, the plan file allowed, "
              "and nothing said of a plan that cannot be read: %r"
              % ((c[0][0], c[1][0], c[2][0], c[1][1][:300]),),
              c[0][0] == "allow" and c[1][0] == "block"
              and "Phase P1 is in_progress" in c[1][1]
              and "cannot be read" not in c[1][1] and c[2][0] == "allow")
        check("ur5 RED-FIRST: the main loop's refusal over a plan that will "
              "not read ends in the hand repair, and says none of the remedies "
              "of a readable plan - no task declares, start a phase, two ways "
              "forward - since a plan that will not read declares and starts "
              "nothing: %r" % ((t[1][1][-400:], k[1][1][-400:]),),
              all(v[1][0] == "block" and "Repair the plan file named above by "
                  "hand" in v[1][1] and "YOU ARE A SUBAGENT" not in v[1][1]
                  and not any(s in v[1][1] for s in stale) for v in (t, k)))
        check("ur6 RED-FIRST: ...and a subagent's refusal tells it to STOP and "
              "report, with no repair of its own to make and no readable-plan "
              "remedy: %r" % ((sub[0][0], sub[1][0], sub[1][1][-400:]),),
              sub[0][0] == "allow" and sub[1][0] == "block"
              and "YOU ARE A SUBAGENT: STOP" in sub[1][1]
              and "/title" in sub[1][1]
              and "Repair the plan file named above" not in sub[1][1]
              and not any(s in sub[1][1] for s in stale))
        check("ur7 RED-FIRST: with the tier PINNED - planGate deny, or the "
              "legacy enforce - over a plan writing a key twice, the refusal "
              "still names the pin AND the unreadable plan: the shard, the "
              "key's pointer and the hand step the repair line points at: %r"
              % ([(p[1][0], p[1][1][-500:]) for p in pins],),
              len(pins) == 2
              and all(p[1][0] == "block"
                      and os.path.join("phases", "P1.json") in p[1][1]
                      and "/title" in p[1][1] and "written twice" in p[1][1]
                      and "Repair the plan file named above" in p[1][1]
                      for p in pins)
              and "planGate is set" in pins[0][1][1]
              and "enforce: true is set" in pins[1][1][1])
        # A PINNED WARN over a plan that will not read: the tier is advisory,
        # so nothing is refused - but "start a phase" is no remedy for a plan
        # that starts nothing, and the text names the plan and the repair.
        wroot, _s = _ur_project("warnpin", ('"title": "One",',
                                            '"title": "One",\n  "title": "Uno",'))
        roots.append(wroot)
        (wroot / ".claude").mkdir(exist_ok=True)
        (wroot / ".claude" / "audit.config.json").write_text(
            json.dumps({"planGate": "warn"}), encoding="utf-8")
        wn = run(wroot, "ur-warnpin")
        check("ur8 RED-FIRST: with planGate 'warn' pinned over a plan writing "
              "a key twice, the warn text names the unreadable plan - the "
              "shard, the key's pointer, the repair - and does not send the "
              "reader to start a phase; nothing is refused: %r"
              % ([(v[0], v[1][-500:]) for v in wn],),
              wn[0][0] == "allow" and wn[1][0] == "warn"
              and os.path.join("phases", "P1.json") in wn[1][1]
              and "/title" in wn[1][1] and "written twice" in wn[1][1]
              and "planGate is set to \"warn\"" in wn[1][1]
              and "Repair the plan file named above" in wn[1][1]
              and "start one with" not in wn[1][1]
              and "/audit:next" not in wn[1][1])
    finally:
        if held is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = held
        for root in roots:
            _harness.remove_tree(str(root))


# --- a writer session's widen at the edit ---------------------------------------
# The two marks the runner sets on the session it starts, spelled out for the
# reason `WRITER_MARKER` is.
SUBJECT_MARKER = "AUDIT_SESSION_SUBJECT"
_RS_BIG = "".join("line %d\n" % n for n in range(200))


def _rs_plan():
    tasks = [{"id": "P1.1", "title": "a", "status": "in_progress",
              "files": ["src/pkg/a.py", "hooks/run.py"]},
             {"id": "P1.2", "title": "b", "status": "in_progress",
              "files": ["src/pkg/held.py"]}]
    index = {}
    for task in tasks:
        for path in task["files"]:
            index.setdefault(path, []).append(task["id"])
    return {"meta": {"version": 3, "developmentBranch": "main"},
            "fileIndex": index,
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "tasks": tasks}]}


def _rs_project(name):
    root = Path(_harness.fixture_root("require-plan-rs-%s-" % name))
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "docs" / "audit").mkdir(parents=True)
    (root / ".claude").mkdir(parents=True)
    (root / "src" / "pkg" / "a.py").write_text("A = 1\n", encoding="utf-8")
    (root / ".claude" / "audit.config.json").write_text("{}", encoding="utf-8")
    (root / "docs" / "audit" / "audit-plan.json").write_text(
        json.dumps(_rs_plan(), indent=2), encoding="utf-8")
    return root


def _rs_files(root, task_id="P1.1"):
    plan = json.loads((Path(root) / "docs" / "audit" / "audit-plan.json")
                      .read_text(encoding="utf-8"))
    return [t.get("files") for t in plan["phases"][0]["tasks"]
            if t["id"] == task_id][0]


def _as_session(role, subject, fn):
    """`fn()` with the runner's two marks set to `role` and `subject` - None
    for absent - and the caller's own values put back after."""
    held = dict((k, os.environ.get(k)) for k in (WRITER_MARKER, SUBJECT_MARKER))
    try:
        for key, value in ((WRITER_MARKER, role), (SUBJECT_MARKER, subject)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        return fn()
    finally:
        for key, value in held.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _rs_edit(root, rel, role="writer", subject="P1.1", event="PreToolUse",
             sid="rs-writer"):
    data = {"tool_name": "Write", "session_id": sid, "cwd": str(root),
            "hook_event_name": event,
            "tool_input": {"file_path": str(Path(root) / rel),
                           "content": _RS_BIG}}
    ok, got = _as_session(role, subject, lambda: _harness.attempt(
        M.decide, data, event=event))
    return got if ok else ("raised", str(got))


def _rs_fake_script(root, body):
    path = Path(root) / ("fake-widen-%d.py" % len(os.listdir(str(root))))
    path.write_text(body, encoding="utf-8")
    return str(path)


def _session_widen_cases(check):
    """(rs) A writer session's edit of a file its task does not cover is
    offered a widen at the edit: a source file beside a declared one is
    widened there and the edit allowed; anything else - a never-widened path,
    a session that is not a writer's, an error of any kind in the widen - is
    refused, the plan untouched."""
    import _clause_coverage
    check("rs0 the hook's scope key is the one the drive parses: %r %r"
          % (M.SCOPE_REQUEST_KEY, _clause_coverage.SCOPE_REQUEST_KEY),
          M.SCOPE_REQUEST_KEY == _clause_coverage.SCOPE_REQUEST_KEY)
    root = _rs_project("widen")
    held = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(root)
    try:
        took = _rs_edit(root, "src/pkg/b.py")
        post = _rs_edit(root, "src/pkg/b.py", event="PostToolUse")
        check("rs1 a writer session's large write of a source file beside "
              "its declared one is widened at the edit and allowed, the plan "
              "now declaring it, and its Post pass finds it covered: %r %r %r"
              % (took, post, _rs_files(root)),
              took[0] == "allow" and "widened in session" in took[1]
              and "src/pkg/b.py" in _rs_files(root) and post[0] == "allow"
              and "covered" in post[1])
        never = _rs_edit(root, "hooks/new.py")
        check("rs2 a never-widened path is refused, the plan untouched, the "
              "refusal telling the writer why, to ask in its closing JSON "
              "object and to finish the rest - not the subagent's stop: %r"
              % (never,),
              never[0] == "block" and "hooks/new.py" not in _rs_files(root)
              and "Not widened in this session" in never[1]
              and '"scope" key' in never[1]
              and "Finish the rest of the task" in never[1]
              and "YOU ARE A SUBAGENT" not in never[1])
        for role, subject, why in ((None, None, "the orchestrator"),
                                   ("reviewer", "P1.1", "a reviewer session"),
                                   ("writer", None, "a writer with no task")):
            said = _rs_edit(root, "src/pkg/c.py", role=role, subject=subject,
                            sid="rs-%s" % (role,))
            check("rs3 %s asks no widen: the edit is refused as before and "
                  "nothing is declared: %r" % (why, said),
                  said[0] == "block" and "src/pkg/c.py" not in _rs_files(root)
                  and "Not widened" not in said[1])
        real = M._config.find_script

        def _faked(body, rel, timeout=None):
            """The hook's verdict for `rel` with `WIDEN_SCRIPT` replaced by
            a script of `body` (and, given, the timeout shortened)."""
            fake = _rs_fake_script(root, body)
            M._config.find_script = (
                lambda name, _p=fake: _p if name == M.WIDEN_SCRIPT
                else real(name))
            kept = M.WIDEN_TIMEOUT_SECONDS
            if timeout is not None:
                M.WIDEN_TIMEOUT_SECONDS = timeout
            try:
                return _rs_edit(root, rel)
            finally:
                M._config.find_script = real
                M.WIDEN_TIMEOUT_SECONDS = kept
        fakes = (
            ("exits 0 saying widened", 'print(\'{"widened": true}\')\n'),
            ("exits non-zero saying widened",
             'import sys\nprint(\'{"widened": true}\')\nsys.exit(3)\n'),
            ("prints a line that will not parse", 'print("widened")\n'),
            ("crashes", 'raise RuntimeError("boom")\n'),
            ("hangs past the timeout", 'import time\ntime.sleep(30)\n'))
        for name, body in fakes:
            said = _faked(body, "src/pkg/d.py", timeout=3)
            check("rs4 a widen that %s but leaves the plan without the path "
                  "is no widen: the edit is refused and nothing is "
                  "declared: %r" % (name, said),
                  said[0] == "block" and "src/pkg/d.py" not in _rs_files(root)
                  and "Not widened in this session" in said[1])
        # A verb that declared the path and then failed: the answer is the
        # plan's, so the edit the plan now covers is allowed.
        writes = ("import json, sys\n"
                  "path = sys.argv[3]\n"
                  "plan = json.load(open(path))\n"
                  "rel = %r\n"
                  "plan['phases'][0]['tasks'][0]['files'].append(rel)\n"
                  "plan['fileIndex'][rel] = ['P1.1']\n"
                  "json.dump(plan, open(path, 'w'))\n")
        for name, tail, rel in (
                ("crashes", 'raise RuntimeError("after the write")\n',
                 "src/pkg/w1.py"),
                ("hangs past the timeout", "import time\ntime.sleep(30)\n",
                 "src/pkg/w2.py")):
            said = _faked(writes % (rel,) + tail, rel, timeout=3)
            check("rs4b THE TWIN: a widen that declares the path and then %s "
                  "is answered by the plan, which declares it - the edit is "
                  "allowed, so the answer and the plan agree: %r"
                  % (name, said),
                  said[0] == "allow" and "widened in session" in said[1]
                  and rel in _rs_files(root))
        M._config.find_script = (
            lambda name: None if name == M.WIDEN_SCRIPT else real(name))
        try:
            gone = _rs_edit(root, "src/pkg/e.py")
        finally:
            M._config.find_script = real
        check("rs5 a widen script that is not installed widens nothing: %r"
              % (gone,),
              gone[0] == "block" and "not installed" in gone[1]
              and "src/pkg/e.py" not in _rs_files(root))
        data = {"tool_name": "Write", "session_id": "rs-sub", "cwd": str(root),
                "hook_event_name": "PreToolUse", "agent_id": "agent-7",
                "tool_input": {"file_path": str(root / "src" / "pkg" / "f.py"),
                               "content": _RS_BIG}}
        ok, sub = _as_session("writer", "P1.1", lambda: _harness.attempt(
            M.decide, data, event="PreToolUse"))
        twin = _rs_edit(root, "src/pkg/f.py", sid="rs-sub-twin")
        check("rs8 a dispatched subagent inside P1.1's writer session (it "
              "inherits the session's marks) asks no widen: refused, nothing "
              "declared - while the same edit from the writer itself is "
              "widened: %r %r" % (sub, twin),
              ok and sub[0] == "block" and "Not widened" not in sub[1]
              and twin[0] == "allow" and "widened in session" in twin[1])
        (root / "hooks").mkdir(exist_ok=True)
        (root / "hooks" / "run.py").write_text("X = 1\n", encoding="utf-8")
        os.symlink(os.path.join("..", "..", "hooks", "run.py"),
                   str(root / "src" / "pkg" / "link.py"))
        linked = _rs_edit(root, "src/pkg/link.py")
        check("rs9 a writer's edit of a link named as a sibling, pointing "
              "into hooks/, is refused as a symbolic link and nothing is "
              "declared: %r" % (linked,),
              linked[0] == "block" and "symbolic link" in linked[1]
              and "src/pkg/link.py" not in _rs_files(root))
    finally:
        if held is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = held
        _harness.remove_tree(str(root))
    _rs_bound_cases(check)


def _rs_bound_cases(check):
    """(rs6) In a task worktree bound to the writer's task, the widen is
    asked of the PHASE tree's plan - the one the binding reads - and the edit
    of a sibling is allowed there, where without it the bound task's refusal
    holds."""
    base = os.path.realpath(_harness.fixture_root("require-plan-rs-bound-"))
    main = os.path.join(base, "main")
    wt = os.path.join(base, "wt")
    os.makedirs(os.path.join(main, "src", "pkg"))
    os.makedirs(os.path.join(main, "docs", "audit"))
    os.makedirs(os.path.join(main, ".claude"))
    with open(os.path.join(main, "src", "pkg", "a.py"), "w",
              encoding="utf-8") as fh:
        fh.write("A = 1\n")
    with open(os.path.join(main, ".gitignore"), "w", encoding="utf-8") as fh:
        fh.write(".claude/\n")
    with open(os.path.join(main, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        fh.write("{}")
    with open(os.path.join(main, "docs", "audit", "audit-plan.json"), "w",
              encoding="utf-8") as fh:
        json.dump(_rs_plan(), fh, indent=2)
    for argv in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "init"],
                 ["worktree", "add", "-q", "--detach", wt]):
        _harness.git(main, *argv, prefix=_harness.GIT, timeout=30)
    admin = _harness.git(wt, "rev-parse", "--git-dir", prefix=_harness.GIT,
                         timeout=30).strip()
    with open(os.path.join(admin, "audit-worktree.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"createdBy": "audit", "phaseId": "P1", "taskId": "P1.1",
                   "base": "x", "phaseTree": main, "at": "t"}, fh)
    held = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = main
    try:
        other = _rs_edit(wt, "src/pkg/b.py", subject="P1.2", sid="rs-b1")
        took = _rs_edit(wt, "src/pkg/b.py", sid="rs-b2")
        check("rs6 in a worktree bound to P1.1, P1.1's writer is widened by a "
              "sibling through the phase tree's plan and allowed; a writer "
              "of another task meets the bound task's refusal: %r %r %r"
              % (other, took, _rs_files(main)),
              other[0] == "block" and "bound to" in other[1]
              and took[0] == "allow" and "widened in session" in took[1]
              and "src/pkg/b.py" in _rs_files(main))
        away = _rs_edit(main, "src/pkg/z.py", sid="rs-b3")
        check("rs7 P1.1's writer, bound to the worktree, writing a sibling "
              "into the PHASE tree by absolute path is not widened there: "
              "refused, and the plan does not declare it: %r %r"
              % (away, _rs_files(main)),
              away[0] == "block" and "widened in session" not in away[1]
              and "Not widened" not in away[1]
              and "src/pkg/z.py" not in _rs_files(main))
    finally:
        if held is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = held


def _selftest():
    # Every case outside the writer-session block asserts the ORCHESTRATOR's
    # verdict, so the suite runs with the marker absent: run from inside a writer
    # session, it would otherwise inherit that session's mark and grade itself
    # as a subagent.
    return _under_marker(None, lambda: _harness.run(_cases))


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_require_plan.py --selftest\n")
    raise SystemExit(2)
