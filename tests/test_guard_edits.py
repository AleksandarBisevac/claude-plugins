#!/usr/bin/env python3
"""
The cases for `hooks/guard-edits.py`, moved out of it - a hook, hyphenated.

The module comes through `_loader.load` by path out of `_harness.HOOKS_DIR`;
`_config` is imported directly, the way the hook imports it, because the fixtures
build their configs with `_config._deep_merge(_config.DEFAULTS, ...)`.

THE PATHS THE SELF-EDIT CASES BUILD COME OFF THE SUBJECT, NOT OFF THIS FILE. `s1`,
`s2` and `s3` need "a file inside the installed plugin" and "the repository that
contains the plugin", and the hook decides both against its OWN module-level
`_PLUGIN_ROOT` (derived from the hook's `__file__`). So they are spelled `M._HOOKS_DIR`
and `M._PLUGIN_ROOT` - the same objects `_self_edit_target` compares against - rather
than re-derived from this file's location, which is the fourth shape the guide forbids
carrying literally. `M._HOOKS_DIR == _harness.HOOKS_DIR` holds, and that is the point:
if it ever stopped holding, the subject's spelling would be the correct one.

`_HOOKS_DIR` and `_PLUGIN_ROOT` are the only location-dependent expressions in this
suite. The rest of the AST scan came back empty: no `globals()`, no `vars()`, no bare
`__file__`, no `split(a)[1].split(b)[0]`.

THE TWO DOMAIN WRAPPERS STAY HERE. `check(name, expected, tool, path, text)` and
`st_check(name, expected, tool, ti, cfg)` both ran `decide()` for the caller and printed
`(expected X, got Y)` on EVERY line, green ones included. They now hand that text to
the harness as a DETAIL, which is rendered only on failure - see `_harness`'s docstring
for that decision. The case labels are unchanged.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _config                                     # noqa: E402

M = _loader.load(os.path.join(_harness.HOOKS_DIR, "guard-edits.py"),
                 modname="guard_edits")


# --- cases --------------------------------------------------------------------
def _cases(check):
    tmp = _harness.fixture_root("guard-edits-selftest-")
    # token identifier assembled at runtime so this SOURCE file never contains a
    # literal logger-call-with-token (which the guard itself would flag).
    tok = "access" + "Token"
    cfg = _config._deep_merge(_config.DEFAULTS, {
        "guardEdits": {
            "tokenVars": ["accessToken", "refreshToken", "idToken"],
            "customRules": [
                {
                    "pathPrefix": "src/realtime/",
                    "bannedPattern": r"\.removeAllListeners\s*\(",
                    "message": "removeAllListeners() nukes sibling listeners — use a ref.",
                }
            ],
        }
    })

    def _expect(name, expected, tool, path, text, cwd=tmp, use_cfg=None):
        """One case: run `decide` on a synthesised payload, compare the verdict.

        Guarded through `_harness.attempt` rather than the hand-rolled
        `except Exception as exc: verdict = "EXC:%s"` the inline form carried."""
        ti = {"file_path": path, "content": text}
        if tool == "NotebookEdit":
            ti = {"notebook_path": path, "new_source": text}
        data = {"tool_name": tool, "tool_input": ti, "cwd": cwd}
        ok, got = _harness.attempt(M.decide, data,
                                   cfg=cfg if use_cfg is None else use_cfg)
        verdict = got[0] if ok else got
        check(name, verdict == expected,
              "expected %s, got %s" % (expected, verdict))

    # custom rule fires only under its pathPrefix
    _expect("c1 removeAllListeners under prefix blocked", "block", "Write",
            "src/realtime/useX.tsx", "qObject.removeAllListeners()")
    _expect("c2 removeAllListeners elsewhere allowed", "allow", "Write",
            "src/other/useX.tsx", "qObject.removeAllListeners()")
    # `pathPrefix` is matched as a SUBSTRING of the path the tool reported, which is
    # normally ABSOLUTE. Four documents said "starts with" instead; a rule written
    # to that description would have been believed to cover nothing (no real edit
    # path starts with "src/") while actually covering every occurrence anywhere in
    # the tree. These two pin the behaviour the docs now describe: an implementation
    # using str.startswith would fail c3, and one anchoring at the repo root would
    # fail c4.
    _expect("c3 the same rule fires from an ABSOLUTE path (a startswith match "
            "would not)", "block", "Write",
            "/Users/dev/checkout/src/realtime/useX.tsx", "q.removeAllListeners()")
    _expect("c4 and from a second root in a monorepo - the match is a substring, "
            "so one rule covers every place the concern lives", "block", "Write",
            "packages/web/src/realtime/useX.tsx", "q.removeAllListeners()")
    # token logging
    _expect("t1 logger with token value blocked", "block", "Write",
            "src/api.ts", "console.log('tok', %s)" % tok)
    _expect("t2 token prefix debug allowed", "allow", "Write",
            "src/api.ts", "console.log(%s.slice(0,6))" % tok)
    _expect("t3 innocent code allowed", "allow", "Write",
            "src/api.ts", "const x = 1 + 2;")
    _expect("t4 logger with token as SOLE arg blocked", "block", "Write",
            "src/api.ts", "console.log(%s)" % tok)
    _expect("t5 logger with token via property access blocked", "block", "Write",
            "src/api.ts", "console.log(this.%s)" % tok)
    _expect("t6 logger of a DIFFERENT identifier (token-prefix) allowed", "allow",
            "Write", "src/api.ts", "console.log(%sExpiry)" % tok)
    # NotebookEdit is covered too
    _expect("n1 notebook cell logging token blocked", "block", "NotebookEdit",
            "notebooks/train.ipynb", "console.log('t', %s)" % tok)
    _expect("n2 innocent notebook cell allowed", "allow", "NotebookEdit",
            "notebooks/train.ipynb", "print('hello')")

    # bearer value: refused only when a logger call carries it. Every literal is
    # assembled at runtime, because the guard refuses an edit holding one.
    bw = "Bear" + "er"
    tmpl = "${" + "token" + "}"
    hdr = "Authorization: %s %s" % (bw, tmpl)
    _expect("b1 a header object built from a token variable is allowed", "allow",
            "Write", "src/api.ts", "const h = { Authorization: `%s %s` };" % (bw, tmpl))
    _expect("b2 a fetch with headers built from the access token is allowed", "allow",
            "Write", "src/api.ts",
            "fetch(url, { headers: { Authorization: `%s %s` } });"
            % (bw, "${" + tok + "}"))
    _expect("b3 a curl -H line built from a shell variable is allowed", "allow",
            "Write", "scripts/call.sh",
            "curl -H \"Authorization: %s $TOKEN\" https://example.test/x" % bw)
    _expect("b4 a Markdown file quoting a header line is allowed", "allow", "Write",
            "docs/auth.md", "Send `%s` on every request." % hdr)
    for sfx, logger in (("a", "console.log"), ("b", "console.error"),
                        ("c", "Sentry.captureMessage"), ("d", "Sentry.captureException"),
                        ("e", "Sentry.addBreadcrumb"), ("f", "Sentry.setExtra"),
                        ("g", "Sentry.setContext"), ("h", "remoteLog")):
        _expect("b5%s %s carrying a bearer template is blocked" % (sfx, logger),
                "block", "Write", "src/api.ts", "%s(`%s`)" % (logger, hdr))
    _expect("b6 a logger call spread over lines, the bearer value on a later one, "
            "is blocked", "block", "Write", "src/api.ts",
            "console.error(\n  'auth failed',\n  { h: `%s` },\n);" % hdr)
    _expect("b7 a bearer line AFTER a closed logger call is allowed (the call "
            "ended before it)", "allow", "Write", "src/api.ts",
            "console.log('ready');\nconst h = `%s`;" % hdr)
    # A nested call before the bearer text ends the pattern's reach (`[^)]*?`), the
    # same shape the token pattern has; pinned so a widening is a decision.
    _expect("b8 KNOWN GAP: a nested call before the bearer text in a logger call "
            "is not seen", "allow", "Write", "src/api.ts",
            "console.log(fmt(1), `%s`)" % hdr)
    sk = "session" + "Key"
    cfg_sk = _config._deep_merge(_config.DEFAULTS, {
        "guardEdits": {"tokenVars": [sk]}})
    sk_hdr = "Authorization: %s %s" % (bw, "${" + sk + "}")
    # The configured-name arm of the bearer pattern does work the token-log pattern
    # cannot (it needs a logger call and a brace with no space): b9c is a shell print
    # of the configured name, b9d spaces inside the braces. Dropping the names from
    # the bearer pattern turns both red.
    _expect("b9 a tokenVars name inside a logger call is blocked (either pattern)",
            "block", "Write",
            "src/api.ts", "console.warn(`%s`)" % sk_hdr, use_cfg=cfg_sk)
    _expect("b9c a shell echo of a tokenVars name is blocked (only the bearer "
            "pattern's name arm sees it)", "block", "Write", "deploy.sh",
            'echo "Authorization: %s %s"' % (bw, "$" + sk.upper()), use_cfg=cfg_sk)
    _expect("b9d a tokenVars name with spaces inside the braces, in a logger "
            "call, is blocked", "block", "Write", "src/api.ts",
            "console.warn(`%s %s`)" % (bw, "${ " + sk + " }"), use_cfg=cfg_sk)
    _expect("b10 the same tokenVars name outside a logger call is allowed", "allow",
            "Write", "src/api.ts", "const h = `%s`;" % sk_hdr, use_cfg=cfg_sk)
    _expect("b11 the always-on name token cannot be removed by tokenVars: blocked "
            "inside a logger call", "block", "Write", "src/api.ts",
            "console.warn(`%s`)" % hdr, use_cfg=cfg_sk)
    _expect("b12 a lower-case bearer word inside a logger call is blocked", "block",
            "Write", "src/api.ts", "console.log(`%s`)" % hdr.lower())
    # A bearer value that is PRINTED is refused whatever prints it: a shell print
    # verb at a command position, or a logger object call; one that is only BUILT
    # stays allowed. The shell form reads the variable without braces too.
    shell_tok = "$" + "TOKEN"
    for sfx, verb in (("a", "echo"), ("b", "printf"), ("c", "logger")):
        _expect("b13%s a shell %s printing a bearer value from a token variable "
                "is blocked" % (sfx, verb), "block", "Write", "deploy.sh",
                '%s "Authorization: %s %s"' % (verb, bw, shell_tok))
    _expect("b13d a shell print verb after a command separator is blocked", "block",
            "Write", "deploy.sh",
            'set -e; echo "Authorization: %s %s"' % (bw, shell_tok))
    _expect("b13e a shell print of a braced variable is blocked", "block", "Write",
            "deploy.sh", 'echo "%s %s"' % (bw, "${" + "TOKEN" + "}"))
    _expect("b14 a curl -H line after an echo of something else is allowed", "allow",
            "Write", "deploy.sh",
            'echo "calling"\ncurl -H "Authorization: %s %s" https://example.test/x'
            % (bw, shell_tok))
    _expect("b14b a print verb inside a string that is only assigned is not at a "
            "command position: allowed", "allow", "Write", "deploy.sh",
            'HDR="echo Authorization: %s %s"' % (bw, shell_tok))
    for sfx, obj in (("a", "logger.info"), ("b", "log.debug"), ("c", "logger.error")):
        _expect("b15%s %s carrying a bearer template is blocked" % (sfx, obj),
                "block", "Write", "src/a.ts", "%s(`%s`)" % (obj, hdr))
    _expect("b16a an object whose name merely ends in `log` is not a logger "
            "object", "allow", "Write", "src/a.ts", "catalog.info(`%s`)" % hdr)
    _expect("b16b a name ending in `logger` is not the logger object", "allow",
            "Write", "src/a.ts", "mylogger.info(`%s`)" % hdr)
    _expect("b17 a JS string with a no-brace dollar name logs literal text: "
            "allowed", "allow", "Write", "src/a.ts",
            "console.log('%s %s')" % (bw, "$" + "token"))
    _expect("b17c ...also through a logger OBJECT: the shell arm's logger verb is "
            "not the JS logger.info", "allow", "Write", "src/a.ts",
            "logger.info('%s %s')" % (bw, "$" + "token"))
    _expect("b17b ...but the braced form in the same call is blocked", "block",
            "Write", "src/a.ts", "console.log('%s %s')" % (bw, tmpl))
    _expect("b18 an upper-case bearer word inside a logger call is blocked",
            "block", "Write", "src/a.ts", "console.log(`%s`)" % hdr.upper())

    # self-edit protection: plugin dir is OUTSIDE the tmp "project" → block,
    # even with empty content
    _expect("s1 editing an installed plugin file blocked", "block", "Write",
            os.path.join(M._HOOKS_DIR, "guard-edits.py"), "tampered")
    _expect("s2 empty-content write to plugin file blocked", "block", "Write",
            os.path.join(M._HOOKS_DIR, "hooks.json"), "")
    # dev mode: when cwd IS the repo containing the plugin → allow
    plugin_repo = os.path.dirname(os.path.dirname(M._PLUGIN_ROOT))
    _expect("s3 dev-mode edit of plugin file allowed", "allow", "Write",
            os.path.join(M._HOOKS_DIR, "guard-edits.py"), "dev change",
            cwd=plugin_repo)

    # bypass forgery
    _expect("f1 writing plan-bypass state blocked", "block", "Write",
            ".claude/state/plan-bypass-abc.json", "{}")
    _expect("f2 other state files allowed", "allow", "Write",
            ".claude/state/tdd-reminder-abc.json", "{}")
    # The drive's kept answer: only drive-phase.py's own process writes it, so
    # an edit tool writing one is forging an answer. Its neighbours in the same
    # directory, and a read of it, are nothing this rule holds.
    kept = ".claude/state/sessions/drive/P1.phase.answer.json"
    _expect("f3 writing the drive's kept answer is blocked", "block", "Write",
            kept, '{"word": "override"}')
    _expect("f4 ...an Edit of it too, and a recased spelling that opens the "
            "same file on a case-insensitive volume", "block", "Edit",
            ".claude/state/Sessions/Drive/P1.PHASE.ANSWER.JSON", "{}")
    _expect("f5 a session record beside it in the same directory is allowed",
            "allow", "Write",
            ".claude/state/sessions/drive/P1.1.20270101T000000Z.0.jsonl", "{}")
    _expect("f6 a file merely ending in the suffix one directory deeper is "
            "allowed", "allow", "Write",
            ".claude/state/sessions/drive/x/P1.phase.answer.json", "{}")
    ok_r, got_r = _harness.attempt(M.decide, {
        "tool_name": "Read", "tool_input": {"file_path": kept}, "cwd": tmp},
        cfg=cfg)
    check("f7 a Read of the kept answer is allowed: %r" % (got_r,),
          ok_r and got_r[0] == "allow")

    # the append-only journal. Blocked with empty content too: the point is the
    # PATH, and a truncation to nothing is the most destructive edit of all.
    _expect("j1 editing a journal file blocked", "block", "Edit",
            "docs/audit/journal/2026-08.abc.jsonl", '{"v":1}')
    _expect("j2 truncating one is blocked as well", "block", "Write",
            "docs/audit/journal/2026-08.abc.jsonl", "")
    _expect("j3 a notebook path under the journal is no different", "block",
            "NotebookEdit", "docs/audit/journal/x.ipynb", "print(1)")
    # ...and the guard is about that directory alone. A neighbour whose name
    # merely starts the same way is ordinary work.
    _expect("j4 the manifest beside it is not the journal - and with "
            "journal.strictManifestState at its DEFAULT (off) a manifest write "
            "is allowed outright", "allow", "Write",
            "docs/audit/audit-plan.json", '{"meta":{"version":3}}')
    _expect("j5 a sibling directory with a similar name is not the journal",
            "allow", "Write", "docs/audit/journal-notes/why.md", "notes")
    _expect("j6 and a journal moved by config is protected where it actually is",
            "block", "Write", "trail/2026-08.abc.jsonl", "{}",
            use_cfg=_config._deep_merge(cfg, {"journal": {"dir": "trail"}}))
    _expect("j7 ...which means the default location is then no longer special",
            "allow", "Write", "docs/audit/journal/2026-08.abc.jsonl", "{}",
            use_cfg=_config._deep_merge(cfg, {"journal": {"dir": "trail"}}))

    # deny payload is canonical PreToolUse JSON
    # The hook's own name in front of the reason is pinned byte for byte by
    # test__config.py's shared-payload case; this one holds the shape.
    blob = json.loads(json.dumps(_config.deny_payload("why")))
    hso = blob.get("hookSpecificOutput") or {}
    check("d1 deny payload is canonical PreToolUse JSON",
          hso.get("hookEventName") == "PreToolUse"
          and hso.get("permissionDecision") == "deny"
          and hso.get("permissionDecisionReason") == "why")

    # --- st: opt-in strict manifest state (journal.strictManifestState) -------
    # "ask", never deny: the orchestrator completes tasks through these SAME
    # tools, and a deny here would deny the pipeline its own bookkeeping. Off by
    # default; detection (the journal + doctor) stays the default defence.
    _prev_pd = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = tmp
    try:
        strict_cfg = _config._deep_merge(
            cfg, {"journal": {"strictManifestState": "ask"}})
        man = "docs/audit/audit-plan.json"

        def st_decide(tool, ti, use_cfg):
            data = {"tool_name": tool, "tool_input": ti, "cwd": tmp}
            ok, got = _harness.attempt(M.decide, data, cfg=use_cfg)
            return (got if ok else (got, ""))

        def st_check(name, expected, tool, ti, use_cfg):
            v, _m = st_decide(tool, ti, use_cfg)
            check(name, v == expected, "expected %s, got %s" % (expected, v))

        st_check("st1 strict asks on a status flip via Edit", "ask", "Edit",
                 {"file_path": man,
                  "old_string": '"status": "in_progress"',
                  "new_string": '"status": "done"'}, strict_cfg)
        st_check("st2 an ordinary manifest edit stays allowed in strict",
                 "allow", "Edit",
                 {"file_path": man,
                  "old_string": '"title": "Old title"',
                  "new_string": '"title": "New title"'}, strict_cfg)
        st_check("st3 the DEFAULT is off: the same state flip passes untouched",
                 "allow", "Edit",
                 {"file_path": man,
                  "old_string": '"status": "in_progress"',
                  "new_string": '"status": "done"'}, cfg)
        # A Write is compared against the on-disk file, not sniffed for key
        # names -- every whole-manifest Write contains the word "status".
        os.makedirs(os.path.join(tmp, "docs", "audit"), exist_ok=True)
        _st_doc = {"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "t", "status": "in_progress",
                 "commit": None, "attempts": 1}]}]}
        with open(os.path.join(tmp, "docs", "audit", "audit-plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(_st_doc, fh)
        import copy as _copy
        _st_done = _copy.deepcopy(_st_doc)
        _st_done["phases"][0]["tasks"][0]["status"] = "done"
        st_check("st4 strict asks on a Write whose STATE differs from disk",
                 "ask", "Write",
                 {"file_path": man, "content": json.dumps(_st_done)},
                 strict_cfg)
        _st_titled = _copy.deepcopy(_st_doc)
        _st_titled["phases"][0]["tasks"][0]["title"] = "renamed"
        st_check("st4b a Write changing only content fields is allowed in "
                 "strict, though it contains the word status", "allow",
                 "Write",
                 {"file_path": man, "content": json.dumps(_st_titled)},
                 strict_cfg)
        st_check("st5 a phase shard is governed too", "ask", "Edit",
                 {"file_path": "docs/audit/phases/P1.json",
                  "old_string": '"completedAt": null',
                  "new_string": '"completedAt": "2026-08-11T00:00:00Z"'},
                 strict_cfg)
        st_check("st6 an ordinary source file is never strict's business",
                 "allow", "Edit",
                 {"file_path": "src/app.py",
                  "old_string": '"status": "a"',
                  "new_string": '"status": "b"'}, strict_cfg)
        _v, _m = st_decide("Edit", {"file_path": man,
                                    "old_string": '"attempts": 1',
                                    "new_string": '"attempts": 0'}, strict_cfg)
        check("st7 strict NEVER denies - the verdict is ask, and the "
              "orchestrator keeps its own bookkeeping (got %s)" % (_v,),
              _v == "ask")
        blob = json.loads(json.dumps(_config.ask_payload("why")))
        hso = blob.get("hookSpecificOutput") or {}
        check("st8 the ask payload is canonical PreToolUse JSON",
              hso.get("hookEventName") == "PreToolUse"
              and hso.get("permissionDecision") == "ask"
              and hso.get("permissionDecisionReason") == "why")
    finally:
        if _prev_pd is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = _prev_pd

    # --- mc: an MCP server's write tool ---------------------------------------
    # It reaches no edit-tool matcher, so before `_decide_mcp` it was outside
    # every rule this file holds. The cases below pin WHICH rules it reaches and
    # which it does not, because "widened" with no line between the two is the
    # shape that lets a gap be read as coverage.
    #
    # THE SERVER SEGMENT IS DELIBERATELY DIFFERENT IN EVERY CASE. `mcp__fs__`,
    # `mcp__filesystem__` and `mcp__github__` are one server under three
    # operator spellings, and a verdict that moved with the spelling would go red
    # here rather than in somebody's repository.
    def _mcp(name, expected, tool, ti, cwd=tmp, use_cfg=None):
        data = {"tool_name": tool, "tool_input": ti, "cwd": cwd}
        ok, got = _harness.attempt(M.decide, data,
                                   cfg=cfg if use_cfg is None else use_cfg)
        verdict = got[0] if ok else got
        check(name, verdict == expected,
              "expected %s, got %s" % (expected, verdict))

    _plugin_file = os.path.join(M._HOOKS_DIR, "guard-edits.py")
    _mcp("mc1 an MCP write into the installed plugin is refused, as the Edit "
         "of the same path is", "block", "mcp__fs__write_file",
         {"path": _plugin_file, "content": "tampered\n"})
    # The TARGET alone, whatever the operation - the one rule here that does not
    # wait for a write basis, and the sentence in the module docstring says why.
    # A read payload: one short single-line scalar, nothing a write test can see.
    _mcp("mc2 ...and so is a READ of it, because a PreToolUse payload cannot "
         "tell the two apart and nothing ordinary reads that directory",
         "block", "mcp__filesystem__read_text_file", {"path": _plugin_file})
    _mcp("mc3 dev mode still exempts the plugin's own checkout on this lane too",
         "allow", "mcp__fs__write_file",
         {"path": _plugin_file, "content": "dev change\n"},
         cwd=os.path.dirname(os.path.dirname(M._PLUGIN_ROOT)))

    _mcp("mc4 an MCP write of the bypass state is forgery here as well", "block",
         "mcp__fs__write_file",
         {"path": ".claude/state/plan-bypass-abc.json", "content": "{}\n"})
    _mcp("mc4k an MCP write of the drive's kept answer is forgery too",
         "block", "mcp__fs__write_file",
         {"path": ".claude/state/sessions/drive/P1.phase.answer.json",
          "content": '{"word": "override", "asked": {"decision": "gate-red"}}\n'})
    _mcp("mc4r ...while an MCP read of it carries no write basis and is "
         "allowed", "allow", "mcp__filesystem__read_text_file",
         {"path": ".claude/state/sessions/drive/P1.phase.answer.json"})
    _mcp("mc5 an MCP write into the journal is refused - the trail is "
         "append-only whatever wrote it", "block", "mcp__github__push_files",
         {"files": [{"path": "docs/audit/journal/2026-08.abc.jsonl",
                     "content": "{}"}]})
    # THE ALLOW CASE FOR THE INSIDE-THE-REPO HALF, and the reason those two rules
    # wait for a write basis while self-edit does not: the journal is committed
    # and meant to be read, so a guard that refused this would be friction on
    # honest work and would be routed around within a day.
    _mcp("mc6 a READ of a journal file is not refused - no write basis in the "
         "payload, and the trail is committed to be read", "allow",
         "mcp__filesystem__read_text_file",
         {"path": "docs/audit/journal/2026-08.abc.jsonl"})
    _mcp("mc7 ...nor is a rename of one, which is the UNDER-coverage the write "
         "test is chosen to have: short single-line scalars carry no basis",
         "allow", "mcp__fs__move_file",
         {"source": "docs/audit/journal/2026-08.abc.jsonl",
          "destination": "docs/audit/journal/2026-09.abc.jsonl"})
    _mcp("mc8 an ordinary MCP write elsewhere in the repo is this guard's "
         "business in no rule at all", "allow", "mcp__fs__write_file",
         {"path": "src/api.ts", "content": "const x = 1;\n"})
    # THE RULE THAT IS NOT REACHED, pinned as a rule and not as an accident. The
    # module docstring says the token-logging ban stays on the edit tools because
    # only their schema can name the text that will become file bytes; if somebody
    # later runs the regex over every string in an MCP payload, this goes red and
    # they have to come and read that paragraph.
    _mcp("mc9 the token-logging ban is NOT reached through an MCP payload - "
         "stated in the docstring, pinned here, and the cost of the other "
         "choice is refusing a commit message that quotes the pattern",
         "allow", "mcp__fs__write_file",
         {"path": "src/api.ts", "content": "console.log(%s)\n" % tok})

    # (tf) A LINKED WORKTREE'S JOURNAL IS A JOURNAL. The trail and the bypass
    # state were located under CLAUDE_PROJECT_DIR only, so from a session
    # started in the main checkout, an edit into a phase worktree's journal was
    # nobody's business - the one file the plugin promises is append-only,
    # rewritable by hand one tree over.
    _tf_ok, _tf = _harness.attempt(_harness.worktree_pair, "guard-edits-wt-")
    if not _tf_ok:
        check("tf0 the worktree fixture builds (%s)" % (_tf,), False)
    else:
        _prev_tf = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = _tf["main"]
        try:
            _tf_j = os.path.join(_tf["wt"], "docs", "audit", "journal",
                                 "2026-09.abc.jsonl")
            _expect("tf1 an Edit into a linked worktree's journal is refused as "
                    "the append-only trail it is", "block", "Edit", _tf_j,
                    '{"v":1}', cwd=_tf["main"])
            _expect("tf2 ...and a plan-first bypass forged into the worktree's "
                    "state directory is refused as forgery", "block", "Write",
                    os.path.join(_tf["wt"], ".claude", "state",
                                 "plan-bypass-x.json"), "{}", cwd=_tf["main"])
            _mcp("tf3 ...and an MCP write into it is refused on the same "
                 "evidence, not skipped as a path outside the project",
                 "block", "mcp__fs__write_file",
                 {"path": _tf_j, "content": '{"v": 1, "hash": "x"}\n' * 3})
            _expect("tf4 ...while an ordinary source file in the worktree is "
                    "nothing these rules hold - the re-root found the journal, "
                    "it did not widen the journal to the worktree", "allow",
                    "Write", os.path.join(_tf["wt"], "src", "app.ts"), "x",
                    cwd=_tf["main"])
        finally:
            if _prev_tf is None:
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
            else:
                os.environ["CLAUDE_PROJECT_DIR"] = _prev_tf

    _config_cases(check, cfg, tmp, _tf if _tf_ok else None)


# --- cf: the audit config is the owner's, not an agent's ------------------------
# The plan gate exempts `.claude/**`, so before this rule an agent could switch the
# capability policy, the plan gate or the journal off with one Edit, and only a
# journal row recorded it. A subagent is refused; the orchestrator is ASKED,
# because the owner legitimately has the main session change config.
#
# EVERY REFUSING CASE HAS A TWIN THAT IS QUIET, so an implementation that fires
# on every `.claude/` path, on the basename, on a path SUFFIX, on any tool, or
# on the subagent bit alone goes red here rather than in somebody's session.
_CF_ROUTES = ("/audit:panel", "by hand")
_CF_BODY = '{"policy": {"enabled": false}}\n'


def _cf_decide(cfg, tool, ti, cwd, agent, role=None):
    """The verdict with the writer-session mark PINNED: `role` set, or the mark
    removed - a sweep run inside a writer session inherits one, and the
    main-session cases must not read it."""
    data = {"tool_name": tool, "tool_input": ti, "cwd": cwd}
    if agent:
        data["agent_id"] = agent
    name = _config.WRITER_SESSION_ENV
    prev = os.environ.pop(name, None)
    if role is not None:
        os.environ[name] = role
    try:
        ok, got = _harness.attempt(M.decide, data, cfg=cfg)
    finally:
        os.environ.pop(name, None)
        if prev is not None:
            os.environ[name] = prev
    return (got[0], got[1] or "") if ok else (got, "")


def _config_cases(check, cfg, tmp, tf):
    def _cf(name, expected, tool, ti, agent="agent-cf", cwd=tmp, words=(),
            role=None):
        verdict, reason = _cf_decide(cfg, tool, ti, cwd, agent, role)
        missing = [w for w in words if w not in reason]
        check(name, verdict == expected and not missing,
              "expected %s, got %s; reason lacks %s: %r"
              % (expected, verdict, missing, reason[:300]))

    def _w(path):
        return {"file_path": path, "content": _CF_BODY}

    prev = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = tmp
    conf = os.path.join(tmp, *_config.CONFIG_REL.split("/"))
    try:
        # The file under test is the one the hooks read their config from, shown
        # by having `_config.load` read a marker out of it, not by a spelling.
        os.makedirs(os.path.dirname(conf), exist_ok=True)
        with open(conf, "w", encoding="utf-8") as fh:
            json.dump({"cfProbe": 7}, fh)
        check("cf0 the fixture's config path is the file _config.load reads",
              _config.load(tmp).get("cfProbe") == 7, _config.load(tmp))
        os.remove(conf)

        # acceptance 1 and 2: deny to a subagent, ask of the main session
        _cf("cf1 a subagent's Write to the project's audit config is refused, "
            "naming the owner's routes", "block", "Write", _w(conf),
            words=_CF_ROUTES)
        _cf("cf2 the same Write from the main session is asked, not refused",
            "ask", "Write", _w(conf), agent=None, words=("audit config",))
        # A runner-started writer or reviewer session is no subagent - it has
        # no agent_id - but nobody is at its prompt to answer an ask, so the
        # environment mark refuses it; a mark the runner does not name counts.
        for role in ("writer", "reviewer", "junk-role"):
            _cf("cf1%s an Edit from a session marked %s=%s is refused" % (
                role[0], _config.WRITER_SESSION_ENV, role), "block", "Edit",
                {"file_path": conf, "old_string": "true",
                 "new_string": "false"}, agent=None, role=role, words=_CF_ROUTES)
        _cf("cf1b a blank mark is no mark - the main session is still asked",
            "ask", "Write", _w(conf), agent=None, role="  ")
        _cf("cf2b an EMPTY Write is held too - the path decides, and truncating "
            "the config to nothing switches every setting back to its default",
            "block", "Write", {"file_path": conf, "content": ""})
        if os.name != "nt":
            # The decision reads the resolved file, not the spelling.
            os.makedirs(os.path.dirname(conf), exist_ok=True)
            os.symlink(os.path.dirname(conf), os.path.join(tmp, "cf-link"))
            _cf("cf2c a subagent's Write through a symlink to .claude/ is the "
                "same file and is refused", "block", "Write",
                _w(os.path.join(tmp, "cf-link", os.path.basename(conf))))
        _cf("cf3 a subagent's Edit spelled relative to the session's directory "
            "is the same file", "block", "Edit",
            {"file_path": _config.CONFIG_REL, "old_string": "true",
             "new_string": "false"})
        _cf("cf4 ...and a MultiEdit of it", "block", "MultiEdit",
            {"file_path": conf, "edits": [{"old_string": '"observe"',
                                           "new_string": '"deny"'}]})
        _cf("cf5 ...and a NotebookEdit naming it", "block", "NotebookEdit",
            {"notebook_path": conf, "new_source": _CF_BODY})
        _cf("cf6 a subagent's MCP write of it is refused as the Edit is",
            "block", "mcp__fs__write_file", {"path": conf, "content": _CF_BODY})
        _cf("cf7 the main session's MCP write of it is asked", "ask",
            "mcp__filesystem__write_file", {"path": conf, "content": _CF_BODY},
            agent=None)

        # the allow twins: the rule is one file, a write, of THIS project
        for agent, who, k in (("agent-cf", "subagent", "s"),
                              (None, "main session", "m")):
            _cf("cf8%s a %s's write to .claude/settings.json is not this rule's"
                % (k, who), "allow", "Write",
                _w(os.path.join(tmp, ".claude", "settings.json")), agent=agent)
            _cf("cf9%s a %s's write to a skill under .claude/ is not this rule's"
                % (k, who), "allow", "Write",
                _w(os.path.join(tmp, ".claude", "skills", "x", "SKILL.md")),
                agent=agent)
            _cf("cf10%s a %s's write to a file merely named audit.config.json "
                "elsewhere in the tree is untouched" % (k, who), "allow",
                "Write", _w(os.path.join(tmp, "docs", "audit.config.json")),
                agent=agent)
            _cf("cf11%s a %s's write to a nested .claude/audit.config.json (a "
                "path-suffix match would refuse it) is untouched" % (k, who),
                "allow", "Write",
                _w(os.path.join(tmp, "sub", *_config.CONFIG_REL.split("/"))),
                agent=agent)
            _cf("cf12%s a %s's Read of the config is never asked" % (k, who),
                "allow", "Read", {"file_path": conf}, agent=agent)
            _cf("cf13%s a %s's MCP read of the config is never asked - no write "
                "basis in the payload" % (k, who), "allow",
                "mcp__filesystem__read_text_file", {"path": conf}, agent=agent)

        # Dev mode: rule 3 exempts the plugin's own checkout from the
        # installed-plugin rule, because editing plugin source is the work there.
        # The config is not plugin source - it governs that checkout's own agents
        # as it governs any project's - so this rule applies there unchanged.
        repo = os.path.dirname(os.path.dirname(M._PLUGIN_ROOT))
        os.environ["CLAUDE_PROJECT_DIR"] = repo
        rconf = os.path.join(repo, *_config.CONFIG_REL.split("/"))
        _cf("cf14 in the plugin's own checkout a subagent's write to its audit "
            "config is still refused", "block", "Write", _w(rconf), cwd=repo)
        _cf("cf15 ...and the main session's is still asked", "ask", "Write",
            _w(rconf), cwd=repo, agent=None)
        _cf("cf16 ...while the dev-mode exception for plugin source still holds "
            "for the same subagent", "allow", "Write",
            _w(os.path.join(M._HOOKS_DIR, "guard-edits.py")), cwd=repo)
    finally:
        if os.path.exists(conf):
            os.remove(conf)
        if prev is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = prev
    if tf is None:
        return
    # A linked worktree's config is the config that tree's hooks read when a
    # session runs there, and the one a merge carries back: the same rule.
    prev = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = tf["main"]
    try:
        wconf = os.path.join(tf["wt"], *_config.CONFIG_REL.split("/"))
        _cf("cf17 a subagent's write to a linked worktree's audit config is "
            "refused from a session in the main checkout", "block", "Write",
            _w(wconf), cwd=tf["main"])
        _cf("cf18 ...while a write to a file beside it in that worktree's "
            ".claude/ is not", "allow", "Write",
            _w(os.path.join(tf["wt"], ".claude", "settings.json")),
            cwd=tf["main"])
    finally:
        if prev is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = prev


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_guard_edits.py --selftest\n")
    raise SystemExit(2)
