#!/usr/bin/env python3
"""
The cases for `usage_ledger.py`, moved out of it - a module loaded BY PATH.

`M` is the module under test; see `test__cli_fmt.py` for why that prefix and not a
`from ... import` list. Here the prefix is more than a convention: nothing imports
`usage_ledger` by name - `hooks/meter-usage.py`, `_report_usage` and `audit-usage`
all reach it through `_loader.load_script("usage_ledger.py", ...)` and read
attributes off the module object. `M.` is exactly the shape those call sites use.

THREE `globals()` REBINDS HAD TO BECOME ATTRIBUTE WORK ON `M`, and they fail in two
different ways if carried literally:

  * `_home` - the `discover:` cases swap it for a lambda pointing at a fixture home
    so the ledger walk cannot escape upward. From here `globals()["_home"] = ...`
    patches a name nothing calls, `find_ledger_dir` keeps calling the real `_home()`,
    and the three cases would walk into the DEVELOPER'S OWN `~/.claude/usage` - a
    directory that exists on nearly every machine that ever ran Claude Code, which
    is the exact failure those cases exist to prevent. Silent: they would still pass
    on a machine with no such directory.
  * `rx1`/`rx2` - "is this public name served by usage_ledger?" was `n in globals()`
    because the suite WAS that namespace. It is `hasattr(M, n)` / `getattr(M, n)`
    here. This half fails loudly (every name reported missing) rather than
    quietly, and is written out anyway so the next reader does not have to
    rediscover which of the two shapes was which.

`aggregate`, `totals` and `parse_ts` are spelled `M.aggregate` and so on rather than
imported from `_usage_core`: they are re-exports, and `rx2` is the case that pins
them to being the SAME object. Reaching for `_usage_core` directly here would test
the wrong module.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402
from _output import safe_stdio                     # noqa: E402
import usage_ledger as M                           # noqa: E402


# --- the identity memo ----------------------------------------------------------
def _git_spawns(fn, *args, **kwargs):
    """`(fn's answer, the argv of every git process started while it ran)`,
    counted at `subprocess.Popen`, which `run` reaches through the module
    attribute."""
    import subprocess
    real = subprocess.Popen
    seen = []

    def counting(argv, *a, **k):
        words = [argv] if isinstance(argv, str) else list(argv)
        if words and os.path.basename(str(words[0])).startswith("git"):
            seen.append(tuple(str(w) for w in words))
        return real(argv, *a, **k)
    subprocess.Popen = counting
    try:
        return fn(*args, **kwargs), seen
    finally:
        subprocess.Popen = real


def _same_second_rewrite(path, text):
    """Rewrite `path` with `text` - the same length as what it held - and put
    its modification time back, so only its bytes tell the two apart."""
    st = os.stat(path)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


def _author_memo_cases(check):
    """`resolve_author` keeps git's answer beside the bytes of every config file
    git reads for the repository - and the environment naming them - and asks
    again the moment any of them moves. Each SECOND DIRECTION case changes one
    witness and requires the new answer; each reuse case requires no git."""
    import tempfile
    root = tempfile.mkdtemp(prefix="usage-ledger-memo-")
    keys = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_SYSTEM",
            "XDG_CONFIG_HOME", "USER", "USERNAME", "HOME")
    saved = dict((k, os.environ.get(k)) for k in keys)
    try:
        glob_a = os.path.join(root, "global-a")
        os.environ.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": glob_a,
                           "XDG_CONFIG_HOME": os.path.join(root, "xdg"),
                           "HOME": os.path.join(root, "home"),
                           "USER": "memo-user", "USERNAME": "memo-user"})
        os.environ.pop("GIT_CONFIG_SYSTEM", None)
        repo = os.path.join(root, "repo")
        _harness.git(None, "init", "-q", repo, prefix=("git",), timeout=30)
        named, spawned = _git_spawns(M.resolve_author, repo, "email")
        check("am1 an uncached resolve is ONE git process even when the email is "
              "missing and the name decides - not one per key: %r" % (spawned,),
              named == "memo-user" and len(spawned) == 1, repr((named, spawned)))
        with open(glob_a, "w", encoding="utf-8") as fh:
            fh.write("[user]\n\tname = Global Name\n")
        named, _s = _git_spawns(M.resolve_author, repo, "email")
        check("am2 SECOND DIRECTION: a global config that did not EXIST when the "
              "answer was kept is seen the moment it appears",
              named == "Global Name", repr(named))
        again, spawned = _git_spawns(M.resolve_author, repo, "email")
        check("am3 the second ask with nothing moved starts no git process and "
              "hands back the same answer: %r" % (spawned,),
              again == "Global Name" and spawned == [], repr((again, spawned)))
        _harness.git(repo, "config", "user.email", "aaaa@example.com",
                     prefix=("git",), timeout=30)
        local, _s = _git_spawns(M.resolve_author, repo, "email")
        check("am4 SECOND DIRECTION: the repository's own config changed is seen",
              local == "aaaa@example.com", repr(local))
        cfg = os.path.join(repo, ".git", "config")
        with open(cfg, "r", encoding="utf-8") as fh:
            held = fh.read()
        M.resolve_author(repo, "email")
        _same_second_rewrite(cfg, held.replace("aaaa@example.com",
                                               "bbbb@example.com"))
        swapped, _s = _git_spawns(M.resolve_author, repo, "email")
        check("am5 SECOND DIRECTION: a same-length rewrite with its modification "
              "time put back is still seen - the bytes are compared, not the stat",
              swapped == "bbbb@example.com", repr(swapped))
        inc = os.path.join(root, "included")             # absent for now
        _harness.git(repo, "config", "--unset", "user.email", prefix=("git",),
                     timeout=30)
        _harness.git(repo, "config", "include.path", inc, prefix=("git",),
                     timeout=30)
        before_inc = M.resolve_author(repo, "email")
        with open(inc, "w", encoding="utf-8") as fh:
            fh.write("[user]\n\temail = inc@example.com\n")
        included, _s = _git_spawns(M.resolve_author, repo, "email")
        check("am6 SECOND DIRECTION: an include TARGET - a path only git's answer "
              "names, absent when the answer was kept - is watched too, and the "
              "identity it brings once written is seen",
              before_inc == "Global Name" and included == "inc@example.com",
              repr((before_inc, included)))
        glob_b = os.path.join(root, "global-b")
        with open(glob_b, "w", encoding="utf-8") as fh:
            fh.write("[user]\n\tname = Other Global\n")
        _harness.git(repo, "config", "--unset", "include.path", prefix=("git",),
                     timeout=30)
        M.resolve_author(repo, "email")
        os.environ["GIT_CONFIG_GLOBAL"] = glob_b
        moved, _s = _git_spawns(M.resolve_author, repo, "email")
        check("am7 SECOND DIRECTION: GIT_CONFIG_GLOBAL pointed elsewhere changes "
              "the answer - the environment is part of the witness, by value",
              moved == "Other Global", repr(moved))
        wt = os.path.join(root, "wt")
        _harness.git(repo, "commit", "-q", "--allow-empty", "-m", "b",
                     prefix=("git", "-c", "user.name=t", "-c", "user.email=t@t"),
                     timeout=30)
        _harness.git(repo, "config", "extensions.worktreeConfig", "true",
                     prefix=("git",), timeout=30)
        _harness.git(repo, "worktree", "add", "-q", wt, prefix=("git",), timeout=30)
        M.resolve_author(wt, "email")
        kept, spawned = _git_spawns(M.resolve_author, wt, "email")
        _harness.git(wt, "config", "--worktree", "user.email", "wt@example.com",
                     prefix=("git",), timeout=30)
        per_wt, _s = _git_spawns(M.resolve_author, wt, "email")
        check("am8 a linked worktree's answer is kept (no git on the second ask), "
              "and SECOND DIRECTION: its own config.worktree - behind the `.git` "
              "file's gitdir, absent when the answer was kept - is seen once "
              "written: %r" % ((kept, spawned, per_wt),),
              kept == "Other Global" and spawned == []
              and per_wt == "wt@example.com", repr((kept, spawned, per_wt)))
        real_ask = M._ask_identity

        def edited_during(where):
            got = real_ask(where)
            with open(glob_b, "w", encoding="utf-8") as fh:
                fh.write("[user]\n\tname = Edited During\n")
            return got
        with open(glob_b, "w", encoding="utf-8") as fh:
            fh.write("[user]\n\tname = Before Race\n")
        M._ask_identity = edited_during
        try:
            raced = M.resolve_author(repo, "email")
        finally:
            M._ask_identity = real_ask
        after_race, _s = _git_spawns(M.resolve_author, repo, "email")
        check("am10 a config file edited while git was being asked is not kept "
              "under the edited bytes: the answer git gave is returned, and the "
              "next ask goes to git and sees the edit",
              raced == "Before Race" and after_race == "Edited During",
              repr((raced, after_race)))
        M.resolve_author(wt, "email")                   # a kept answer to ignore
        fresh, spawned = _git_spawns(M.resolve_author, wt, "email", cache=False)
        check("am9 cache=False asks git even with a kept answer standing - the "
              "caller keeping its own answer under its own token is not answered "
              "from this one", fresh == "wt@example.com" and len(spawned) == 1,
              repr((fresh, spawned)))
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        _harness.remove_tree(root)


# --- a task's cost, read off its session record ----------------------------------
def _session(role, start, seq, cost="absent"):
    """One `sessions` entry of a task, with `cost` left out when it is "absent"."""
    entry = {"role": role, "start": start, "seq": seq, "round": 0,
             "sessionId": "s%d" % (seq,), "record": "r%d.json" % (seq,)}
    if cost != "absent":
        entry["cost"] = cost
    return entry


def _session_cost_cases(check):
    """The cost of a task's current start is the sum of its sessions' recorded
    cost, with the basis said; one session with no cost makes it unknown, never
    zero; another start's sessions are not in it."""
    held = [_session("writer", "S1", 1, 1.25), _session("reviewer", "S1", 2, 0.5),
            _session("writer", "S0", 1, 99.0)]
    got = M.session_cost(held, "S1")
    check("sc1 a task's cost is the sum of its current start's sessions' cost "
          "- the writer's and the reviewer's, never an earlier start's - and "
          "the basis names what was summed: %r" % (got,),
          got["cost"] == 1.75 and got["sessions"] == 2 and got["unknown"] == []
          and got["basis"].startswith("sum of the cost recorded on 2 sessions")
          and "S1" in got["basis"] and "99" not in got["basis"])

    gap = M.session_cost(held[:1] + [_session("writer", "S1", 3)], "S1")
    check("sc2 a session with no cost makes the task's cost UNKNOWN - None, not "
          "the sum of the rest read as the whole - and the basis names the "
          "session and the partial sum: %r" % (gap,),
          gap["cost"] is None and gap["unknown"] == [3]
          and gap["recorded"] == 1.25 and gap["sessions"] == 2
          and "no cost" in gap["basis"] and "3" in gap["basis"]
          and "1.25" in gap["basis"])

    nothing = [M.session_cost(arg, "S1") for arg in
               (None, [], "not a list", [_session("writer", "S0", 1, 5.0)])]
    check("sc3 a task whose current start has no session record has an unknown "
          "cost with that said - never 0.0: %r" % (nothing,),
          all(n["cost"] is None and n["sessions"] == 0 and n["recorded"] is None
              and "no session" in n["basis"] for n in nothing)
          and M.session_cost(held, "")["cost"] is None
          and M.session_cost(held, None)["cost"] is None)

    # SECOND DIRECTION, for the mutation that reads every falsy cost as missing:
    # a recorded zero is a cost the runner printed, and stays one.
    zero = M.session_cost([_session("writer", "S1", 1, 0),
                           _session("writer", "S1", 2, 0.0)], "S1")
    check("sc4 SECOND DIRECTION: sessions whose recorded cost is zero sum to "
          "zero - a recorded zero is not an unknown: %r" % (zero,),
          zero["cost"] == 0 and zero["cost"] is not None
          and zero["unknown"] == [])

    bad = M.session_cost([_session("writer", "S1", 1, True),
                          _session("writer", "S1", 2, -1.0),
                          _session("writer", "S1", 3, "2.0"),
                          _session("writer", "S1", 4, float("nan")),
                          _session("writer", "S1", 5, 2.0)], "S1")
    check("sc5 a cost that is no non-negative number (a bool, a negative, a "
          "string, nan) is an unknown session, and the one good cost is the "
          "partial sum only: %r" % (bad,),
          bad["cost"] is None and bad["unknown"] == [1, 2, 3, 4]
          and bad["recorded"] == 2.0)

    # A resumed session is one session: its runner total is cumulative, so the
    # task's cost reads the LAST entry of each session id, never the sum of them.
    def run(seq, rnd, sid, cost="absent"):
        entry = {"role": "writer", "start": "S1", "seq": seq, "round": rnd,
                 "record": "r%d-%d.json" % (seq, rnd)}
        if sid is not None:
            entry["sessionId"] = sid
        if cost != "absent":
            entry["cost"] = cost
        return entry

    resumed = M.session_cost([run(1, 0, "w", 1.00), run(1, 1, "w", 1.50)], "S1")
    check("sc6 a resumed session (one sessionId, rounds 0 and 1, cumulative "
          "cost 1.00 then 1.50) costs 1.50, not 2.50, and the basis says the "
          "figure is per-session cumulative: %r" % (resumed,),
          resumed["cost"] == 1.5 and resumed["sessions"] == 1
          and resumed["unknown"] == [] and "cumulative" in resumed["basis"]
          and "1 session" in resumed["basis"])

    shuffled = M.session_cost([run(2, 0, "w", 9.0), run(1, 1, "w", 1.5),
                               run(1, 0, "w", 1.0), run(2, 1, "w", 9.75)], "S1")
    check("sc7 the last entry of a session is the highest seq, then the highest "
          "round, whatever order the entries are held in (seq 2 round 1 = 9.75, "
          "not the largest or the first-held): %r" % (shuffled,),
          shuffled["cost"] == 9.75 and shuffled["sessions"] == 1)

    two = M.session_cost([run(1, 0, "w", 1.00), run(1, 1, "w", 1.50),
                          run(2, 0, "r", 0.25)], "S1")
    check("sc8 distinct sessions still sum: the writer's last total and the "
          "reviewer's make 1.75 over 2 sessions: %r" % (two,),
          two["cost"] == 1.75 and two["sessions"] == 2 and two["unknown"] == [])

    tail = M.session_cost([run(1, 0, "w", 1.00), run(1, 1, "w")], "S1")
    check("sc9 a session whose LAST entry recorded no cost is unknown, not the "
          "earlier total read as its cost, and the basis names it: %r" % (tail,),
          tail["cost"] is None and tail["unknown"] == [1]
          and "no cost" in tail["basis"])

    # SECOND DIRECTION, for the mutation that fails on any cost-less entry: an
    # earlier entry with no cost is superseded by a later cumulative total.
    head = M.session_cost([run(1, 0, "w"), run(1, 1, "w", 1.5)], "S1")
    check("sc10 SECOND DIRECTION: a cost-less EARLIER entry of a session whose "
          "last entry recorded a total does not make the cost unknown: %r"
          % (head,), head["cost"] == 1.5 and head["unknown"] == [])

    anon = M.session_cost([run(1, 0, None, 0.5), run(2, 0, None, 0.5),
                           run(3, 0, "w", 1.0)], "S1")
    check("sc11 entries with no sessionId are each their own session - never "
          "merged under one missing key - so two of 0.5 and one of 1.0 make "
          "2.0 over 3 sessions: %r" % (anon,),
          anon["cost"] == 2.0 and anon["sessions"] == 3)
    anon_gap = M.session_cost([run(1, 0, None), run(2, 0, "w", 1.0)], "S1")
    check("sc12 an entry with no sessionId and no cost leaves the task cost "
          "unknown: %r" % (anon_gap,),
          anon_gap["cost"] is None and anon_gap["unknown"] == [1])


# --- cases --------------------------------------------------------------------
# --- the scan's pricing options, one builder for every caller (sp) -------------
def _sp_opts_of(call):
    """The `scan_transcripts` options the caller handed in, with the scan itself
    replaced by a recorder that finds nothing."""
    seen = []
    spy = type(M)("usage_ledger_spy")
    spy.__dict__.update(M.__dict__)

    def scan(transcript, session_id, cursor, manifest, opts):
        seen.append(dict(opts))
        return [], dict(cursor or {})
    spy.scan_transcripts = scan
    call(spy)
    return seen[0] if seen else None


def _scan_pricing_opts_cases(check):
    import shutil
    import pathlib
    import tempfile
    import types
    import _config
    import _loader
    import _harness
    resolved = {"table": {"claude-opus-5-6": {"in": 1}}, "asOf": "2026-10-10",
                "rowAsOf": {"claude-opus-5-6": "2026-12-23"},
                "source": "https://example.invalid/pricing", "basis": "shipped"}
    got = M.scan_pricing_opts(resolved)
    check("sp1 the helper carries the resolved table, its date, its row dates, "
          "its source and its basis under the keys the scan reads: %r" % (got,),
          got == {"pricing": resolved["table"], "pricingAsOf": "2026-10-10",
                  "pricingRowAsOf": {"claude-opus-5-6": "2026-12-23"},
                  "pricingSource": "https://example.invalid/pricing",
                  "pricingBasis": "shipped"})
    quiet = {"pricing": None, "pricingAsOf": None, "pricingRowAsOf": None,
             "pricingSource": None, "pricingBasis": None}
    check("sp2 ...and its twin: nothing resolved, or a pricing naming only a "
          "table, stamps None for every key it lacks - no date or basis is "
          "filled in: %r / %r" % (M.scan_pricing_opts(None),
                                  M.scan_pricing_opts({"table": {}})),
          M.scan_pricing_opts(None) == quiet
          and M.scan_pricing_opts({"table": {}}) == dict(quiet, pricing={}))

    hook = _loader.load(os.path.join(_harness.HOOKS_DIR, "meter-usage.py"),
                        modname="meter_usage_sp")
    cli = _loader.load_script("audit-usage.py", modname="audit_usage_sp")
    root = tempfile.mkdtemp(prefix="sp-")
    try:
        transcripts = os.path.join(root, "transcripts")
        os.makedirs(transcripts)
        transcript = os.path.join(transcripts, "S-SP.jsonl")
        with open(transcript, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "type": "assistant", "timestamp": "2026-12-24T10:00:00Z",
                "message": {"id": "m1", "model": "claude-opus-5-6",
                            "usage": {"input_tokens": 1, "output_tokens": 1,
                                      "cache_creation_input_tokens": 0,
                                      "cache_read_input_tokens": 0}}}) + "\n")
        same = M.project_pricing(None, None, root)
        cfg = _config.load(root)
        payload = {"session_id": "S-SP", "cwd": root,
                   "transcript_path": transcript, "hook_event_name": "Stop"}
        from_hook = _sp_opts_of(lambda spy: hook.meter(
            payload, ul=spy, cfg=cfg, root=pathlib.Path(root)))
        args = types.SimpleNamespace(transcript_dir=transcripts,
                                     author_mode="none")
        real_ul = cli.ul

        def run_backfill(spy):
            cli.ul = spy
            try:
                cli.backfill(args, root, os.path.join(root, "usage"), None, same)
            finally:
                cli.ul = real_ul
        from_backfill = _sp_opts_of(run_backfill)
        keys = sorted(M.scan_pricing_opts(None))
        def pick(opts):
            return dict((k, (opts or {}).get(k, "<absent>")) for k in keys)

        def dates(opts):
            return dict((k, v) for k, v in pick(opts).items() if k != "pricing")
        check("sp3 the metering hook and --backfill hand the scan equal pricing "
              "options for one resolution, and that resolution carries a row "
              "date to lose: hook=%r backfill=%r"
              % (dates(from_hook), dates(from_backfill)),
              pick(from_hook) == pick(from_backfill)
              and pick(from_hook) == M.scan_pricing_opts(same)
              and bool(same.get("rowAsOf")))
        check("sp4 ...and each carries the row dates under pricingRowAsOf: "
              "hook=%r backfill=%r"
              % (pick(from_hook)["pricingRowAsOf"],
                 pick(from_backfill)["pricingRowAsOf"]),
              pick(from_hook)["pricingRowAsOf"] == same["rowAsOf"]
              and pick(from_backfill)["pricingRowAsOf"] == same["rowAsOf"])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _cases(check):
    import shutil
    import tempfile

    _scan_pricing_opts_cases(check)

    # --- is_model_id: ids that name no model --------------------------------
    check("is_model_id: a real model id is one, the synthetic turn, an empty "
          "id and a non-string are not",
          [M.is_model_id(m) for m in
           ("claude-opus-5", "some-future-model", "<synthetic>", "<x>", "",
            None, 7)]
          == [True, True, False, False, False, False, False])

    # --- usage normalization ----------------------------------------------
    counts = M._usage_counts({
        "input_tokens": 2, "output_tokens": 264,
        "cache_creation_input_tokens": 24813,
        "cache_creation": {"ephemeral_1h_input_tokens": 24813,
                           "ephemeral_5m_input_tokens": 0},
        "cache_read_input_tokens": 22494})
    check("usage: cache tiers split from the breakdown",
          counts["cacheW1h"] == 24813 and counts["cacheW5m"] == 0)
    fallback = M._usage_counts({"cache_creation_input_tokens": 900})
    check("usage: missing breakdown bills the whole write at the 5m rate",
          fallback["cacheW5m"] == 900 and fallback["cacheW1h"] == 0)
    # Observed in real transcripts: total 0 but the breakdown still reports a 1h
    # figure. Trusting the breakdown there inflated cache-write spend by 2,494
    # tokens across one session, so the total must clamp it.
    stale = M._usage_counts({"cache_creation_input_tokens": 0,
                           "cache_creation": {"ephemeral_1h_input_tokens": 145,
                                              "ephemeral_5m_input_tokens": 0}})
    check("usage: breakdown exceeding the total is clamped to the total",
          stale["cacheW5m"] + stale["cacheW1h"] == 0)
    partial = M._usage_counts({"cache_creation_input_tokens": 100,
                             "cache_creation": {"ephemeral_1h_input_tokens": 400,
                                                "ephemeral_5m_input_tokens": 0}})
    check("usage: over-reported 1h tier clamps without going negative",
          partial["cacheW1h"] == 100 and partial["cacheW5m"] == 0)
    check("usage: negative / garbage counts clamp to 0",
          M._usage_counts({"input_tokens": -5, "output_tokens": "x"})["in"] == 0)

    # --- attribution -------------------------------------------------------
    manifest = {"phases": [
        {"id": "P3", "title": "Sharding",
         "claim": {"sessionId": "sess-1"},
         "tasks": [
             {"id": "P3.1", "status": "done",
              "startedAt": "2026-08-06T07:00:00Z",
              "completedAt": "2026-08-06T07:30:00Z"},
             {"id": "P3.2", "status": "in_progress",
              "startedAt": "2026-08-06T07:10:00Z"},
         ]},
        {"id": "P4", "title": "Panel", "tasks": [{"id": "P4.1", "status": "pending"}]},
    ]}
    att = M.Attributor(manifest, "sess-1")
    check("attr: claimed phase found via claim.sessionId",
          att.claimed_phase is not None and att.claimed_phase["id"] == "P3")
    check("attr: subagent description yields an exact task id",
          att.attribute({"description": "P3.2 shard writer"}, None)
          == ("P3", "P3.2", "task"))
    check("attr: a task id from another phase still resolves",
          att.attribute({"description": "P4.1 panel tab"}, None)
          == ("P4", "P4.1", "task"))
    sided = {"meta": {"version": 2}, "phases": [
        {"id": "P4", "title": "Panel", "tasks": [{"id": "P4.1", "status": "pending"},
                                                 {"id": "P4.2-k7m", "status": "pending"}]}]}
    att_s = M.Attributor(sided, "sess-1")
    check("attr: a task id carrying a branch suffix is read whole - `P4.2-k7m: ...` "
          "attributes to P4.2-k7m, not to nothing",
          att_s.attribute({"description": "P4.2-k7m wire the tab"}, None)
          == ("P4", "P4.2-k7m", "task"),
          att_s.attribute({"description": "P4.2-k7m wire the tab"}, None))
    check("attr: ...and a hyphenated WORD after an unsuffixed id is not swallowed "
          "into it - `P4.1-fix the tab` is P4.1, because P4.1-fix is no task",
          att_s.attribute({"description": "P4.1-fix the tab"}, None)
          == ("P4", "P4.1", "task"),
          att_s.attribute({"description": "P4.1-fix the tab"}, None))
    check("attr: description naming no known task is ignored",
          att.attribute({"description": "Z9.9 nonsense"},
                        M.parse_ts("2026-08-06T06:00:00Z"))[2] == "phase")
    check("attr: main session outside every window -> phase",
          att.attribute({}, M.parse_ts("2026-08-06T06:00:00Z")) == ("P3", None, "phase"))
    check("attr: single matching window -> window attribution",
          att.attribute({}, M.parse_ts("2026-08-06T07:05:00Z"))
          == ("P3", "P3.1", "window"))
    check("attr: overlapping parallel windows collapse to the phase",
          att.attribute({}, M.parse_ts("2026-08-06T07:20:00Z"))
          == ("P3", None, "phase"))
    # The session that claimed a phase writes `claim.sessionId` from Bash under
    # $CLAUDE_CODE_SESSION_ID, while meter-usage identifies the session by its HOOK
    # PAYLOAD id. Those are different values in a live session, so matching only the
    # payload id can never fire — and it fails silently, as spend that stays
    # `unattributed`. Aliases exist so the reader accepts either name.
    aliased = M.Attributor(manifest, "hook-payload-id",
                         session_aliases=["sess-1"])
    check("attr: a claim written under the session's OTHER name still matches",
          aliased.claimed_phase is not None
          and aliased.claimed_phase.get("id") == manifest["phases"][0]["id"])
    check("attr: an alias never matches somebody else's claim",
          M.Attributor(manifest, "hook-payload-id",
                     session_aliases=["sess-nope"]).claimed_phase is None)
    check("attr: aliases are optional and None is not an alias",
          M.Attributor(manifest, "sess-1", session_aliases=[None, ""]).claimed_phase
          is not None)

    unclaimed = M.Attributor(manifest, "sess-other")
    check("attr: unclaimed session -> unattributed, never dropped",
          unclaimed.attribute({}, M.parse_ts("2026-08-06T07:20:00Z"))
          == (None, None, "unattributed"))
    check("attr: subagent label still works for an unclaimed session",
          unclaimed.attribute({"description": "P3.2 x"}, None)
          == ("P3", "P3.2", "task"))

    # --- the session's own subject: what a runner started it for ------------
    def told(att_obj, subject_meta, at, handoff=None):
        return att_obj.attribute(subject_meta, M.parse_ts(at), handoff=handoff)

    inside = "2026-08-06T07:05:00Z"
    for_task = M.Attributor(manifest, "sess-1", subject="P4.1")
    got = told(for_task, {"description": "P3.2 x"}, inside, handoff="P3.1")
    check("attr: the session's task subject outranks a hand-off, a subagent "
          "label and a claimed window",
          got == ("P4", "P4.1", "session"), got)
    got = told(M.Attributor(manifest, "sess-other", subject="P4"), {}, inside)
    check("attr: a phase subject lands on the phase with no task",
          got == ("P4", None, "session"), got)
    # Naming nothing this manifest knows must not invent a task or a phase.
    got = told(M.Attributor(manifest, "sess-1", subject="Z9.9"), {}, inside)
    check("attr: a subject naming no known task or phase changes nothing",
          got == ("P3", "P3.1", "window"), got)

    # --- author ------------------------------------------------------------
    # A FIXTURE REPOSITORY, NOT `"."`. These cases passed the PROCESS CWD as
    # the project root, so the identity they hashed was whatever the directory the
    # suite happened to be launched from carried: the developer's own address from
    # inside a checkout, and `$USER` through `resolve_author`'s fallback from
    # anywhere else. Both spellings satisfy "starts with anon- and is stable", so
    # the pair asserted the prefix and the determinism of sha256 - never that the
    # repository was read at all. Pinning `user.email` in a fixture makes the
    # expected digest a value no ambient identity can produce.
    import hashlib
    authroot = _harness.fixture_root("usage-ledger-author-")
    _author_email = "fixture-author@example.invalid"
    _harness.git(None, "init", "-q", authroot, prefix=("git",), timeout=30)
    _harness.git(None, "-C", authroot, "config", "user.email", _author_email,
                 prefix=("git",), timeout=30)
    _want = "anon-" + hashlib.sha256(
        _author_email.encode("utf-8")).hexdigest()[:12]
    check("author: none mode returns None",
          M.resolve_author(authroot, "none") is None)
    h = M.resolve_author(authroot, "hash")
    check("author: hash mode is the pseudonym of the REPOSITORY's identity, "
          "and stable - the digest is the one that address produces and no "
          "other, so a lookup that read the ambient identity instead cannot "
          "match it (got %r, wanted %r)" % (h, _want),
          h == _want and h == M.resolve_author(authroot, "hash"))
    check("author: ...and email mode hands back that same address unhashed, "
          "which is what makes the digest above a claim about the repository "
          "rather than about sha256",
          M.resolve_author(authroot, "email") == _author_email)
    _author_memo_cases(check)
    _session_cost_cases(check)

    tmp = tempfile.mkdtemp(prefix="usage-ledger-selftest-")
    try:
        # --- scanning: the dedup trap -------------------------------------
        proj = os.path.join(tmp, "projects")
        os.makedirs(proj)
        main = os.path.join(proj, "sess-1.jsonl")

        def entry(mid, ts, out_tokens, model="claude-opus-5"):
            return json.dumps({
                "type": "assistant", "timestamp": ts, "gitBranch": "audit/p3",
                "message": {"id": mid, "model": model, "usage": {
                    "input_tokens": 1, "output_tokens": out_tokens,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 10}}})

        with open(main, "w", encoding="utf-8") as fh:
            # msg-A repeated 3x (the real-world shape), msg-B once
            for _ in range(3):
                fh.write(entry("msg-A", "2026-08-06T07:20:10.266Z", 100) + "\n")
            fh.write(entry("msg-B", "2026-08-06T07:25:00Z", 50) + "\n")
            fh.write("{ this line is not json\n")
            fh.write(json.dumps({"type": "user", "message": {}}) + "\n")

        opts = {"repo": "demo", "backfillOnFirstRun": True}
        rows, cur = M.scan_transcripts(main, "sess-1", {}, manifest, opts)
        agg = M.totals(rows)
        check("scan: repeated message.id counted ONCE (out == 150, not 350)",
              agg["out"] == 150, "got %s" % agg["out"])
        check("scan: msgs counts unique messages", agg["msgs"] == 2)
        check("scan: malformed line tolerated, scan continues", agg["in"] == 2)
        check("scan: non-assistant entries ignored", agg["tokens"] == 2 + 150 + 20)

        # --- scanning: cursor resume --------------------------------------
        rows2, cur2 = M.scan_transcripts(main, "sess-1", cur, manifest, opts)
        check("scan: re-scan with cursor yields nothing new", rows2 == [])
        with open(main, "a", encoding="utf-8") as fh:
            fh.write(entry("msg-C", "2026-08-06T08:05:00Z", 7) + "\n")
        rows3, cur3 = M.scan_transcripts(main, "sess-1", cur2, manifest, opts)
        check("scan: appended entry picked up incrementally",
              M.totals(rows3)["out"] == 7)
        check("scan: new hour lands in its own bucket",
              rows3 and rows3[0]["ts"] == "2026-08-06T08")

        # --- scanning: duplicate split across a chunk boundary -------------
        split_path = os.path.join(proj, "sess-split.jsonl")
        with open(split_path, "w", encoding="utf-8") as fh:
            fh.write(entry("msg-D", "2026-08-06T07:00:00Z", 11) + "\n")
        r_a, c_a = M.scan_transcripts(split_path, "sess-1", {}, manifest, opts)
        with open(split_path, "a", encoding="utf-8") as fh:
            fh.write(entry("msg-D", "2026-08-06T07:00:00Z", 11) + "\n")
        r_b, _ = M.scan_transcripts(split_path, "sess-1", c_a, manifest, opts)
        check("scan: duplicate spanning two scans is caught by the recent ring",
              M.totals(r_a + r_b)["out"] == 11,
              "got %s" % M.totals(r_a + r_b)["out"])

        # --- scanning: partial trailing line -------------------------------
        partial = os.path.join(proj, "sess-partial.jsonl")
        with open(partial, "w", encoding="utf-8") as fh:
            fh.write(entry("msg-E", "2026-08-06T07:00:00Z", 5) + "\n")
            fh.write(entry("msg-F", "2026-08-06T07:00:00Z", 5)[:20])  # torn
        r_p, c_p = M.scan_transcripts(partial, "sess-1", {}, manifest, opts)
        check("scan: torn trailing line is not consumed",
              M.totals(r_p)["out"] == 5)
        with open(partial, "a", encoding="utf-8") as fh:
            fh.write(entry("msg-F", "2026-08-06T07:00:00Z", 5)[20:] + "\n")
        r_p2, _ = M.scan_transcripts(partial, "sess-1", c_p, manifest, opts)
        check("scan: completed line is picked up on the next pass",
              M.totals(r_p2)["out"] == 5)

        # --- scanning: a streaming partial, then the final entry -----------
        # The shape a real subagent transcript wrote: one message id twice, first
        # with stop_reason null and the output count of the first streamed
        # tokens, then with the stop reason and the real count. Input and cache
        # fields are the same on both entries, so a fix that counted both would
        # show up as a doubled `in`.
        def streamed(mid, out_tokens, stop):
            return json.dumps({
                "type": "assistant", "timestamp": "2026-08-06T07:30:00Z",
                "gitBranch": "audit/p3",
                "message": {"id": mid, "model": "claude-haiku-4-5",
                            "stop_reason": stop, "usage": {
                                "input_tokens": 2306, "output_tokens": out_tokens,
                                "cache_creation_input_tokens": 0,
                                "cache_read_input_tokens": 0}}})

        one_scan = os.path.join(proj, "sess-stream.jsonl")
        with open(one_scan, "w", encoding="utf-8") as fh:
            fh.write(streamed("msg-S", 3, None) + "\n")
            fh.write(streamed("msg-S", 164, "tool_use") + "\n")
        r_s, _ = M.scan_transcripts(one_scan, "sess-1", {}, manifest, opts)
        t_s = M.totals(r_s)
        check("sf1 a streaming partial followed by its final entry is counted "
              "once, at the final entry's output tokens (164, not the partial's 3)",
              (t_s["out"], t_s["in"], t_s["msgs"]) == (164, 2306, 1),
              (t_s["out"], t_s["in"], t_s["msgs"]))

        two_scans = os.path.join(proj, "sess-stream-split.jsonl")
        with open(two_scans, "w", encoding="utf-8") as fh:
            fh.write(streamed("msg-T", 1, None) + "\n")
        r_t1, c_t1 = M.scan_transcripts(two_scans, "sess-1", {}, manifest, opts)
        with open(two_scans, "a", encoding="utf-8") as fh:
            fh.write(streamed("msg-T", 125, "end_turn") + "\n")
        r_t2, c_t2 = M.scan_transcripts(two_scans, "sess-1", c_t1, manifest, opts)
        t_t = M.totals(r_t1 + r_t2)
        check("sf2 a scan that ends after the partial and a later scan that reads "
              "the final entry together count the message once, at the final "
              "entry's tokens (125 out, 2306 in, one message)",
              (t_t["out"], t_t["in"], t_t["msgs"]) == (125, 2306, 1),
              (t_t["out"], t_t["in"], t_t["msgs"]))
        r_t3, _ = M.scan_transcripts(two_scans, "sess-1", c_t2, manifest, opts)
        with open(two_scans, "a", encoding="utf-8") as fh:
            fh.write(streamed("msg-T", 125, "end_turn") + "\n")
        r_t4, _ = M.scan_transcripts(two_scans, "sess-1", c_t2, manifest, opts)
        check("sf3 ...and once the final is counted, a re-scan and a repeat of the "
              "final entry add nothing",
              r_t3 == [] and M.totals(r_t4)["tokens"] == 0,
              (r_t3, M.totals(r_t4)))
        pend = (c_t2.get("files") or {}).get(two_scans, {}).get("pending")
        check("sf4 ...and the cursor keeps the counted-so-far tally for an id "
              "still in the ring even once a final entry is counted, so a "
              "later repeat (sf3) or a later growth is still measured "
              "against something",
              pend == {"msg-T": {"in": 2306, "out": 125, "cacheW5m": 0,
                                  "cacheW1h": 0, "cacheR": 0}}, pend)

        # Allow twin, for the mutation that counts final entries only: a message
        # whose stream was cut off never gets a final entry, and its partial is
        # the only record that tokens were spent at all.
        cut_off = os.path.join(proj, "sess-stream-cut.jsonl")
        with open(cut_off, "w", encoding="utf-8") as fh:
            fh.write(streamed("msg-U", 7, None) + "\n")
        r_u, _ = M.scan_transcripts(cut_off, "sess-1", {}, manifest, opts)
        t_u = M.totals(r_u)
        check("sf5 a partial that never gets a final entry is still counted, "
              "rather than dropped",
              (t_u["out"], t_u["in"], t_u["msgs"]) == (7, 2306, 1),
              (t_u["out"], t_u["in"], t_u["msgs"]))

        # --- scanning: a non-null stop_reason on every entry, growing -------
        # A subagent's repeat can carry a non-null stop_reason on every entry
        # while later entries still carry more output_tokens than the first;
        # dedup on id alone must still track the per-field excess rather than
        # keeping only whichever entry it saw first.
        def finalized(mid, out_tokens, ts="2026-08-06T09:00:00Z"):
            return json.dumps({
                "type": "assistant", "timestamp": ts, "gitBranch": "audit/p3",
                "message": {"id": mid, "model": "claude-haiku-4-5",
                            "stop_reason": "end_turn", "usage": {
                                "input_tokens": 2306, "output_tokens": out_tokens,
                                "cache_creation_input_tokens": 0,
                                "cache_read_input_tokens": 0}}})

        grows = os.path.join(proj, "sess-grows.jsonl")
        with open(grows, "w", encoding="utf-8") as fh:
            fh.write(finalized("msg-G", 1) + "\n")
            fh.write(finalized("msg-G", 1) + "\n")
            fh.write(finalized("msg-G", 412) + "\n")
        r_g, _ = M.scan_transcripts(grows, "sess-1", {}, manifest, opts)
        t_g = M.totals(r_g)
        check("sf6 an id seen three times with a non-null stop_reason on every "
              "entry and output_tokens growing 1, 1, 412 records the largest "
              "figure (412) and exactly one message, not the first entry's 1",
              (t_g["out"], t_g["msgs"]) == (412, 1), (t_g["out"], t_g["msgs"]))

        grows_split = os.path.join(proj, "sess-grows-split.jsonl")
        with open(grows_split, "w", encoding="utf-8") as fh:
            fh.write(finalized("msg-H", 1) + "\n")
            fh.write(finalized("msg-H", 1) + "\n")
        r_h1, c_h1 = M.scan_transcripts(grows_split, "sess-1", {}, manifest, opts)
        with open(grows_split, "a", encoding="utf-8") as fh:
            fh.write(finalized("msg-H", 412) + "\n")
        r_h2, _ = M.scan_transcripts(grows_split, "sess-1", c_h1, manifest, opts)
        t_h = M.totals(r_h1 + r_h2)
        check("sf7 the same growth split across two scans at the second line "
              "still records 412 total and one message",
              (t_h["out"], t_h["msgs"]) == (412, 1), (t_h["out"], t_h["msgs"]))

        shrinks = os.path.join(proj, "sess-shrinks.jsonl")
        with open(shrinks, "w", encoding="utf-8") as fh:
            fh.write(finalized("msg-K", 412) + "\n")
        r_k1, c_k1 = M.scan_transcripts(shrinks, "sess-1", {}, manifest, opts)
        with open(shrinks, "a", encoding="utf-8") as fh:
            fh.write(finalized("msg-K", 50) + "\n")
        r_k2, _ = M.scan_transcripts(shrinks, "sess-1", c_k1, manifest, opts)
        check("sf8 a later entry whose counts are lower than the already-"
              "counted ones adds nothing and writes no row",
              r_k2 == [], r_k2)

        # --- scanning: subagents + parallel attribution --------------------
        sub = os.path.join(proj, "sess-1", "subagents")
        os.makedirs(sub)
        for aid, task, out_tokens in (("a1", "P3.1", 1000), ("a2", "P3.2", 2000)):
            with open(os.path.join(sub, "agent-%s.jsonl" % aid), "w",
                      encoding="utf-8") as fh:
                fh.write(entry("m-%s" % aid, "2026-08-06T07:20:00Z",
                               out_tokens, "claude-haiku-4-5") + "\n")
            with open(os.path.join(sub, "agent-%s.meta.json" % aid), "w",
                      encoding="utf-8") as fh:
                json.dump({"agentType": "audit-executor",
                           "description": "%s do the thing" % task,
                           "toolUseId": "toolu_x", "spawnDepth": 1}, fh)
        rows4, _ = M.scan_transcripts(main, "sess-1", cur3, manifest, opts)
        by_task = M.aggregate(rows4, "task")
        check("scan: parallel subagents attributed to distinct tasks",
              by_task.get("P3.1", {}).get("out") == 1000
              and by_task.get("P3.2", {}).get("out") == 2000)
        check("scan: subagent agentType recorded",
              all(r["agentType"] == "audit-executor" for r in rows4))
        check("scan: subagent model priced separately from the orchestrator",
              M.aggregate(rows4, "model").get("claude-haiku-4-5", {}).get("msgs") == 2)

        # --- a continued agent's next task --------------------------------
        # THE MEASUREMENT THE ORCHESTRATOR'S OWN PREFERENCE RESTS ON. It is told
        # to continue a running executor rather than spawn a replacement, and a
        # continued agent keeps the `.meta.json` it was spawned with - so without
        # a second label its whole second task reads as free and the first task
        # reads as having cost both. The label is the first line of the message
        # that hands it the next task, which is the spawn description's own
        # convention one message later.
        #
        # THE ENVELOPE IS THE HARNESS'S, not the sender's: a message handed to a
        # running agent arrives with a lead line ahead of the text somebody
        # typed, so "first line" has to mean the sender's first line or the
        # convention is unwritable. The literals here are the ones live
        # transcripts carry, which is why they are fixtures and not paraphrases.
        def handoff(text, kind="coordinator",
                    lead=M.CONTINUATION_LEADS[0]):
            return json.dumps({
                "type": "user", "origin": {"kind": kind},
                "timestamp": "2026-08-06T09:00:00Z", "isSidechain": True,
                "message": {"role": "user", "content": lead + "\n" + text}})

        def tool_result(text):
            """A `user` entry that is a TOOL RESULT - no `origin`, like the spawn
            prompt and an injected skill. All three are `type: "user"`, and a
            reader that took any of them for a hand-off would move a task's spend
            onto whatever id appeared in a tool's output."""
            return json.dumps({
                "type": "user", "timestamp": "2026-08-06T09:00:00Z",
                "toolUseResult": {"stdout": text},
                "message": {"role": "user", "content": text}})

        def continued(aid, lines):
            """One subagent transcript spawned for P3.1, written in order."""
            with open(os.path.join(cont_sub, "agent-%s.jsonl" % aid), "w",
                      encoding="utf-8") as fh:
                for line in lines:
                    fh.write(line + "\n")
            with open(os.path.join(cont_sub, "agent-%s.meta.json" % aid), "w",
                      encoding="utf-8") as fh:
                json.dump({"agentType": "audit-executor",
                           "description": "P3.1 the task it was spawned for",
                           "toolUseId": "toolu_c", "spawnDepth": 1}, fh)

        cont_main = os.path.join(proj, "sess-cont.jsonl")
        with open(cont_main, "w", encoding="utf-8") as fh:
            fh.write("")
        cont_sub = os.path.join(proj, "sess-cont", "subagents")
        os.makedirs(cont_sub)
        continued("c1", [entry("m-c1a", "2026-08-06T09:00:00Z", 100),
                         handoff("P3.2 carry on - the scope is widened"),
                         entry("m-c1b", "2026-08-06T09:10:00Z", 400)])
        # AN UNCLAIMED SESSION, so nothing here can be attributed by a window and
        # the only two answers available are the description and the hand-off.
        cont_rows, cont_cur = M.scan_transcripts(cont_main, "sess-cont", {},
                                                 manifest, opts)
        by_task = M.aggregate(cont_rows, "task")
        check("ho1 a continued agent's spend after a message naming the next "
              "task lands on THAT task, and what it spent before it stays on the "
              "task it was spawned for - the pair, because either half alone "
              "also passes for a reader that moved everything: %r"
              % ({k: v.get("out") for k, v in by_task.items()},),
              by_task.get("P3.1", {}).get("out") == 100
              and by_task.get("P3.2", {}).get("out") == 400)
        check("ho2 ...and the moved spend is `task` attribution with the phase "
              "that owns the named task, not a phase average: %r"
              % ([(r.get("taskId"), r.get("phaseId"), r.get("attr"))
                  for r in cont_rows],),
              sorted((r.get("taskId"), r.get("phaseId"), r.get("attr"))
                     for r in cont_rows)
              == [("P3.1", "P3", "task"), ("P3.2", "P3", "task")])

        # THE CURSOR CARRIES IT, because a scan reads only the new bytes: the
        # message that moved attribution is in a chunk already consumed by the
        # time the rest of the second task's spend is written.
        with open(os.path.join(cont_sub, "agent-c1.jsonl"), "a",
                  encoding="utf-8") as fh:
            fh.write(entry("m-c1c", "2026-08-06T10:00:00Z", 7) + "\n")
        cont_rows2, _ = M.scan_transcripts(cont_main, "sess-cont", cont_cur,
                                           manifest, opts)
        check("ho3 ...and a LATER scan, which never sees that message again, "
              "still attributes to the task it named - a hand-off forgotten "
              "between scans puts the rest of the second task back on the "
              "first: %r" % ([(r.get("taskId"), r.get("out")) for r in cont_rows2],),
              [(r.get("taskId"), r.get("out")) for r in cont_rows2]
              == [("P3.2", 7)])

        # --- what must NOT move it ----------------------------------------
        quiet_main = os.path.join(proj, "sess-quiet.jsonl")
        with open(quiet_main, "w", encoding="utf-8") as fh:
            fh.write("")
        cont_sub = os.path.join(proj, "sess-quiet", "subagents")
        os.makedirs(cont_sub)
        continued("c2", [handoff("carry on, the gate is green"),
                         entry("m-c2a", "2026-08-06T09:00:00Z", 50)])
        continued("c3", [handoff("keep going with what you have\n\nthe review "
                                 "for P3.2 is somebody else's job"),
                         entry("m-c3a", "2026-08-06T09:00:00Z", 60)])
        continued("c4", [tool_result("P3.2 appears in this tool's output"),
                         entry("m-c4a", "2026-08-06T09:00:00Z", 70)])
        quiet_rows, _ = M.scan_transcripts(quiet_main, "sess-quiet", {},
                                           manifest, opts)
        quiet_tasks = M.aggregate(quiet_rows, "task")
        check("ho4 a message naming no task changes nothing - the spawn "
              "description still answers, because a known attribution being "
              "coarse is better than an invented one being precise: %r"
              % ({k: v.get("out") for k, v in quiet_tasks.items()},),
              quiet_tasks.get("P3.1", {}).get("out") == 50 + 60 + 70
              and "P3.2" not in quiet_tasks)
        check("ho5 ...and that holds when a task id appears further down the "
              "message and when one appears in a TOOL RESULT: the convention "
              "names the first line the sender wrote, so an id mentioned in "
              "passing cannot re-bill an agent's work: %r"
              % (sorted(set(r.get("taskId") for r in quiet_rows)),),
              sorted(set(r.get("taskId") for r in quiet_rows)) == ["P3.1"])

        # THE MAIN TRANSCRIPT IS NOT A CONTINUED AGENT. A message there is
        # addressed to the orchestrator, which hands nobody a second task, and
        # its spend is answered by the phase claim and the task windows.
        orch_main = os.path.join(proj, "sess-orch.jsonl")
        with open(orch_main, "w", encoding="utf-8") as fh:
            fh.write(handoff("P3.2 please", kind="human") + "\n")
            fh.write(entry("m-o1", "2026-08-06T06:00:00Z", 9) + "\n")
        orch_rows, _ = M.scan_transcripts(orch_main, "sess-1", {}, manifest, opts)
        check("ho6 ...and a message in the MAIN transcript moves nothing: the "
              "orchestrator's own spend is answered by the claim and the "
              "windows, and there is no spawn description there to correct: %r"
              % ([(r.get("phaseId"), r.get("taskId"), r.get("attr"))
                  for r in orch_rows],),
              [(r.get("phaseId"), r.get("taskId"), r.get("attr"))
               for r in orch_rows] == [("P3", None, "phase")])

        # --- backfill sizing guard ----------------------------------------
        rows5, _ = M.scan_transcripts(
            main, "sess-1", {}, manifest,
            {"repo": "demo", "backfillOnFirstRun": True, "maxScanBytes": 10})
        check("scan: oversized transcript on first sight skips history",
              rows5 == [])
        rows6, _ = M.scan_transcripts(
            main, "sess-1", {}, manifest,
            {"repo": "demo", "backfillOnFirstRun": False})
        check("scan: backfillOnFirstRun=False starts at EOF", rows6 == [])

        # --- ledger I/O ----------------------------------------------------
        ledger = os.path.join(tmp, "usage")
        all_rows, _ = M.scan_transcripts(main, "sess-1", {}, manifest, opts)
        n = M.append_rows(ledger, all_rows)
        check("ledger: append writes one line per row", n == len(all_rows))
        check("ledger: monthly file named after the bucket",
              os.path.isfile(os.path.join(ledger, "2026-08.jsonl")))
        back = M.read_ledger(ledger)
        check("ledger: round-trips", M.totals(back) == M.totals(all_rows))
        check("ledger: --since filters by date",
              M.totals(M.read_ledger(ledger, since="2026-08-06"))["msgs"]
              == M.totals(back)["msgs"])
        check("ledger: --since in the future returns nothing",
              M.read_ledger(ledger, since="2099-01-01") == [])
        check("ledger: --until in the past returns nothing",
              M.read_ledger(ledger, until="1999-01-01") == [])
        with open(os.path.join(ledger, "2026-08.jsonl"), "a",
                  encoding="utf-8") as fh:
            fh.write("{ torn line\n")
        check("ledger: torn line tolerated on read",
              M.totals(M.read_ledger(ledger)) == M.totals(all_rows))

        # --- cursor persistence -------------------------------------------
        M.save_cursor(ledger, "sess-1", {"author": "a@b.c", "files": {}})
        check("cursor: round-trips",
              M.load_cursor(ledger, "sess-1").get("author") == "a@b.c")
        check("cursor: missing cursor -> {}",
              M.load_cursor(ledger, "nope") == {})
        # Ledger discovery must never GUESS. The fixed-depth version of this
        # resolved examples/acme-store/audit-plan.json to the enclosing repo and
        # rendered that project's spend under the example's name.
        deep = os.path.join(tmp, "proj", "docs", "audit")
        os.makedirs(os.path.join(tmp, "proj", ".claude", "usage"), exist_ok=True)
        os.makedirs(deep, exist_ok=True)
        flat = os.path.join(tmp, "proj", "sub")
        os.makedirs(os.path.join(flat, ".claude", "usage"), exist_ok=True)
        check("discover: docs/audit/<m>.json finds the repo-root ledger",
              M.find_ledger_dir(os.path.join(deep, "m.json"), ".claude/usage")
              == os.path.join(tmp, "proj", ".claude", "usage"))
        check("discover: a manifest beside its own ledger prefers THAT one",
              M.find_ledger_dir(os.path.join(flat, "m.json"), ".claude/usage")
              == os.path.join(flat, ".claude", "usage"))
        check("discover: no ledger anywhere -> None, never a guessed ancestor",
              M.find_ledger_dir(os.path.join(tmp, "elsewhere", "m.json"),
                              ".claude/nonexistent") is None)
        check("discover: an explicit project dir always wins",
              M.find_ledger_dir(os.path.join(flat, "m.json"), ".claude/usage",
                              os.path.join(tmp, "proj"))
              == os.path.join(tmp, "proj", ".claude", "usage"))
        # The three cases above pass `.claude/usage` — the shipped default, written
        # with a forward slash because it is authored in JSON — and compare against
        # os.path.join. That is not incidental: it is the assertion. On Windows the
        # unnormalised join returns `C:\proj\.claude/usage`, which opens fine and so
        # goes unnoticed until the string is compared or printed, and audit-status.py
        # puts it straight into the JSON the panel reads. These two state the rule
        # outright so it cannot be optimised away as redundant.
        for label, got in (
                ("upward search",
                 M.find_ledger_dir(os.path.join(deep, "m.json"), ".claude/usage")),
                ("explicit project dir",
                 M.find_ledger_dir(os.path.join(flat, "m.json"), ".claude/usage",
                                 os.path.join(tmp, "proj")))):
            check("discover: %s returns a path in this platform's own separator"
                  % label, got == os.path.normpath(got))

        # The walk is bounded by the repo itself. Unbounded, a manifest
        # inside a repo with no ledger walked PAST the repo root, found
        # ~/.claude/usage -- the user's global Claude state, which exists on
        # nearly every machine that ever ran Claude Code -- and rendered every
        # project's spend under this one manifest's name.
        fake_home = os.path.join(tmp, "home")
        os.makedirs(os.path.join(fake_home, ".claude", "usage"), exist_ok=True)
        with open(os.path.join(fake_home, ".claude", "usage", "2026-08.jsonl"),
                  "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"v": 1, "tokens": 7}) + "\n")
        repo = os.path.join(fake_home, "repo")
        os.makedirs(os.path.join(repo, ".git"), exist_ok=True)  # a real clone
        os.makedirs(os.path.join(repo, "docs", "audit"), exist_ok=True)
        # `M._home`, not `globals()["_home"]`. Inline this rebound the global
        # `find_ledger_dir` actually reads; from here `globals()` is this file's
        # namespace, `find_ledger_dir` would keep calling the real `_home()`,
        # the walk would reach the REAL `~/.claude/usage` on this machine and
        # the three cases below would be measuring the developer's home
        # directory rather than the fixture. Restored on `M` in the same
        # `finally` - a leaked patch would silently re-route every later case.
        _real_home = getattr(M, "_home", None)
        M._home = lambda: fake_home
        try:
            check("discover: the walk stops at the repo root (.git dir) and "
                  "never finds the HOME ledger above it",
                  M.find_ledger_dir(os.path.join(repo, "docs", "audit", "m.json"),
                                  ".claude/usage") is None)
            # Worktrees and submodules mark the boundary with a FILE named
            # .git; the ledger above such a checkout belongs to someone else.
            parent = os.path.join(tmp, "parent")
            os.makedirs(os.path.join(parent, ".claude", "usage"), exist_ok=True)
            wt = os.path.join(parent, "wt")
            os.makedirs(os.path.join(wt, "docs"), exist_ok=True)
            with open(os.path.join(wt, ".git"), "w", encoding="utf-8") as fh:
                fh.write("gitdir: /somewhere/else\n")
            check("discover: a worktree's .git FILE is the same boundary",
                  M.find_ledger_dir(os.path.join(wt, "docs", "m.json"),
                                  ".claude/usage") is None)
            # No .git anywhere on the way up: the home guard alone must
            # refuse ~/.claude before the walk runs out of ancestors.
            check("discover: outside any repo the walk still never answers "
                  "with the user's own ~/.claude",
                  M.find_ledger_dir(os.path.join(fake_home, "notes", "m.json"),
                                  ".claude/usage") is None)
        finally:
            if _real_home is None:
                del M._home
            else:
                M._home = _real_home
        # The boundary must not shadow the repo's OWN ledger: the candidate
        # is tested before the .git stop, so a root holding both still answers.
        os.makedirs(os.path.join(tmp, "proj", ".git"), exist_ok=True)
        check("discover: a repo root holding both .git and the ledger still "
              "answers with the ledger",
              M.find_ledger_dir(os.path.join(deep, "m.json"), ".claude/usage")
              == os.path.join(tmp, "proj", ".claude", "usage"))

        check("cursor: lives outside stateDir, next to the ledger",
              os.path.isfile(os.path.join(ledger, ".cursors", "sess-1.json")))

        # --- backfill idempotency ------------------------------------------
        month_rows = M.read_ledger(ledger)
        before = M.totals(month_rows)
        fresh, _ = M.scan_transcripts(main, "sess-1", {}, manifest, opts)
        kept = [r for r in month_rows if r.get("sessionId") != "sess-1"]
        M.rewrite_month(ledger, "2026-08", kept + fresh)
        check("backfill: rebuild is idempotent (totals unchanged)",
              M.totals(M.read_ledger(ledger)) == before)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # --- context: read once vs re-read, and the peak a single turn reached --
    # WHY a task got expensive has two causes with OPPOSITE repairs - a lot of
    # NEW work (narrow the task) or a long-lived run re-paying for context it
    # already read (hand the rest to a fresh agent) - and a single cost total
    # cannot tell them apart. `_context_of` and `context_shape` are that split.
    check("ctx1 _context_of counts every billed field except `out` - a "
          "generated token is not context a later turn has to carry forward",
          M._context_of({"in": 3, "out": 999, "cacheW5m": 2, "cacheW1h": 1,
                         "cacheR": 5}) == 11)

    ctx_manifest = {"phases": [{"id": "PC", "tasks": [
        {"id": "PC.1", "status": "done"}, {"id": "PC.2", "status": "done"}]}]}

    # PC.1: one big new-read turn, one small re-read turn.
    pc1_rows = [
        {"taskId": "PC.1", "in": 100, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 5,
         "maxContext": 100},
        {"taskId": "PC.1", "in": 1, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 200,
         "maxContext": 201},
    ]
    shape = M.context_shape(ctx_manifest, pc1_rows)
    check("ctx2 newTokens/reReadTokens sum the raw fields every row has "
          "always carried, across every row naming this task: %r"
          % (shape.get("PC.1"),),
          shape["PC.1"]["newTokens"] == 101 and shape["PC.1"]["reReadTokens"] == 205)
    check("ctx3 maxContext is the PEAK single turn (201), never the sum of "
          "the rows it comes from (101 + 205 = 306)",
          shape["PC.1"]["maxContext"] == 201
          and shape["PC.1"]["contextBasis"] == "measured")

    # PC.2: one row predates the field entirely - the peak has to say so
    # rather than reporting the max of what it COULD see, which would
    # silently understate the truth whenever the missing row was the bigger
    # one of the two.
    pc2_rows = [
        {"taskId": "PC.2", "in": 5, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 0,
         "maxContext": 5},
        {"taskId": "PC.2", "in": 5, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 0},
    ]
    shape2 = M.context_shape(ctx_manifest, pc2_rows)
    check("ctx4 a task with even one row that predates maxContext tracking "
          "reports None and says why, never a zero and never the partial "
          "max of the rows that do carry it: %r" % (shape2.get("PC.2"),),
          shape2["PC.2"]["maxContext"] is None
          and shape2["PC.2"]["contextBasis"] == "predates-tracking")
    check("ctx5 ...but newTokens/reReadTokens still answer - that split has "
          "no missing-basis case, because every row this ledger has ever "
          "written carries the raw fields it is built from",
          shape2["PC.2"]["newTokens"] == 10 and shape2["PC.2"]["reReadTokens"] == 0)

    check("ctx6 a row naming a task the manifest does not have is excluded, "
          "never folded into a bucket nobody asked for - the same "
          "`task_index` filter cost_bands/unit_economics already apply",
          "GHOST" not in M.context_shape(
              ctx_manifest, [{"taskId": "GHOST", "in": 1, "maxContext": 1}]))

    # --- context: the SCANNER tracks the peak, never the sum -----------------
    ctx_tmp = tempfile.mkdtemp(prefix="usage-ledger-context-")
    try:
        ctx_proj = os.path.join(ctx_tmp, "projects")
        os.makedirs(ctx_proj)
        ctx_main = os.path.join(ctx_proj, "sess-ctx.jsonl")

        def usage_entry(mid, ts, in_tokens, cache_read):
            return json.dumps({
                "type": "assistant", "timestamp": ts, "gitBranch": "audit/ctx",
                "message": {"id": mid, "model": "claude-opus-5", "usage": {
                    "input_tokens": in_tokens, "output_tokens": 1,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": cache_read}}})

        with open(ctx_main, "w", encoding="utf-8") as fh:
            # context 50, then context 10 - both in the same hour bucket, so
            # they fold into ONE row and the row must keep the larger figure.
            fh.write(usage_entry("ctx-A", "2026-08-06T07:00:00Z", 40, 10) + "\n")
            fh.write(usage_entry("ctx-B", "2026-08-06T07:05:00Z", 5, 5) + "\n")
        ctx_rows, _ = M.scan_transcripts(ctx_main, "sess-ctx", {}, {},
                                         {"backfillOnFirstRun": True})
        check("ctx7 one bucket folding two turns carries the LARGER turn's "
              "context (50), never their sum (60) and never the other one "
              "(10): %r" % (ctx_rows,),
              len(ctx_rows) == 1 and ctx_rows[0]["maxContext"] == 50)
    finally:
        shutil.rmtree(ctx_tmp, ignore_errors=True)

    # --- st: a written row is STAMPED with the rate it was priced at --------
    # (the rate dict, its effectiveFrom, and the table's own source/asOf) so a
    # later price change can never rewrite what an old row claims it cost.
    _st_tmp = tempfile.mkdtemp(prefix="usage-ledger-stamp-")
    try:
        st_proj = os.path.join(_st_tmp, "projects")
        os.makedirs(st_proj)
        st_main = os.path.join(st_proj, "sess-stamp.jsonl")
        with open(st_main, "w", encoding="utf-8") as fh:
            fh.write(entry("msg-stamp", "2026-09-01T10:00:00Z", 100) + "\n")
        st_table = {"claude-opus-5": {"in": 5.0, "out": 25.0, "cacheW5m": 6.25,
                                      "cacheW1h": 10.0, "cacheR": 0.5}}
        st_rows, _ = M.scan_transcripts(
            st_main, "sess-stamp", {}, {},
            {"backfillOnFirstRun": True, "pricing": st_table,
             "pricingAsOf": "2026-10-10",
             "pricingSource": "https://example.invalid/pricing",
             "pricingBasis": "published"})
        check("st1 a row written today carries the rate it was priced at, "
              "the rate's own effectiveFrom (None for a flat/legacy row), "
              "and the table's own source, asOf and basis: %r" % (st_rows[0],),
              st_rows[0].get("rate") == st_table["claude-opus-5"]
              and st_rows[0].get("rateEffectiveFrom") is None
              and st_rows[0].get("rateSource")
              == "https://example.invalid/pricing"
              and st_rows[0].get("rateAsOf") == "2026-10-10"
              and st_rows[0].get("rateBasis") == "published")
        st_bare, _ = M.scan_transcripts(
            st_main, "sess-stamp-bare", {}, {},
            {"backfillOnFirstRun": True, "pricing": st_table,
             "pricingAsOf": "2026-10-10"})
        check("st1b ...and a caller naming no basis stamps None, never a basis "
              "filled in: %r" % ([r.get("rateBasis") for r in st_bare],),
              len(st_bare) == 1 and "rateBasis" in st_bare[0]
              and st_bare[0]["rateBasis"] is None)
        # A row dated apart from its table is stamped with ITS date: the
        # 5.6 row 2026-12-23, the 5.5 row beside it the table's 2026-10-10.
        # `pricingRowAsOf` is what meter-usage hands in off the resolver.
        st56_table = {"claude-opus-5-5": st_table["claude-opus-5"],
                      "claude-opus-5-6": st_table["claude-opus-5"]}
        st56_main = os.path.join(st_proj, "sess-stamp56.jsonl")
        with open(st56_main, "w", encoding="utf-8") as fh:
            fh.write(entry("m55", "2026-12-24T10:00:00Z", 100, "claude-opus-5-5")
                     + "\n"
                     + entry("m56", "2026-12-24T10:00:00Z", 100, "claude-opus-5-6")
                     + "\n")
        st56_rows, _ = M.scan_transcripts(
            st56_main, "sess-stamp56", {}, {},
            {"backfillOnFirstRun": True, "pricing": st56_table,
             "pricingAsOf": "2026-10-10",
             "pricingRowAsOf": {"claude-opus-5-6": "2026-12-23"}})
        st56_by = dict((r["model"], r.get("rateAsOf")) for r in st56_rows)
        check("st3 a row's rateAsOf is its own row's date where the table "
              "dates that row apart (claude-opus-5-6 2026-12-23), and the "
              "table's for a row it does not (claude-opus-5-5 2026-10-10): %r"
              % (st56_by,),
              st56_by == {"claude-opus-5-5": "2026-10-10",
                          "claude-opus-5-6": "2026-12-23"})
        st_written_cost = st_rows[0]["costUSD"]
        st_changed_table = {"claude-opus-5": {"in": 999.0, "out": 999.0,
                                              "cacheW5m": 999.0, "cacheW1h": 999.0,
                                              "cacheR": 999.0}}
        st_repriced = M.priced_at_read(st_rows, st_changed_table)["rows"]
        check("st2 re-pricing it after the table changes completely returns "
              "the STAMPED figure, not one recomputed from the new table: "
              "%r vs written %r" % (st_repriced[0]["costUSD"], st_written_cost),
              abs(st_repriced[0]["costUSD"] - st_written_cost) < 1e-9
              and st_repriced[0]["costUSD"] < 1.0)
        # A model the table does not price is written with no `rate` key and
        # the unpriced marker; a row priced beside it keeps its rate. A
        # mutation writing rate None again, or dropping the key for priced
        # rows too, goes red on one side or the other.
        st_un_main = os.path.join(st_proj, "sess-stamp-un.jsonl")
        with open(st_un_main, "w", encoding="utf-8") as fh:
            fh.write(entry("mu1", "2026-09-01T10:00:00Z", 100,
                           "claude-future-9") + "\n"
                     + entry("mu2", "2026-09-01T10:00:00Z", 100) + "\n")
        st_un_rows, _ = M.scan_transcripts(
            st_un_main, "sess-stamp-un", {}, {},
            {"backfillOnFirstRun": True, "pricing": st_table,
             "pricingAsOf": "2026-10-10"})
        st_un_by = dict((r["model"], r) for r in st_un_rows)
        check("st4 a row for a model the table does not price carries no rate "
              "key, costUSD None and unpriced True: %r"
              % (st_un_by.get("claude-future-9"),),
              "rate" not in st_un_by["claude-future-9"]
              and st_un_by["claude-future-9"]["costUSD"] is None
              and st_un_by["claude-future-9"]["unpriced"] is True)
        check("st4b ...while the priced row beside it keeps its rate and no "
              "unpriced marker: %r" % (st_un_by.get("claude-opus-5"),),
              st_un_by["claude-opus-5"].get("rate") == st_table["claude-opus-5"]
              and "unpriced" not in st_un_by["claude-opus-5"])
        # Once a table names the model, the same stored row prices at read.
        st_later = dict(st_table, **{"claude-future-9": st_table["claude-opus-5"]})
        st_un_read = M.priced_at_read(st_un_rows, st_later)["rows"]
        st_un_read_by = dict((r["model"], r) for r in st_un_read)
        check("st4c ...and prices at read once a table names the model, at "
              "the rate its own date had: %r"
              % (st_un_read_by["claude-future-9"],),
              st_un_read_by["claude-future-9"]["costUSD"]
              == st_un_read_by["claude-opus-5"]["costUSD"]
              and st_un_read_by["claude-future-9"]["costUSD"] > 0
              and st_un_read_by["claude-future-9"]["priceKind"] == "table")
    finally:
        shutil.rmtree(_st_tmp, ignore_errors=True)

    # --- hk: Haiku 5.5's published long-prompt tier, per MESSAGE -------------
    # A message whose own prompt (in + cacheW5m + cacheW1h + cacheR) crosses
    # 100,000 tokens is billed at a different, higher rate - and must land in
    # its OWN row key, never averaged into the same hour bucket as a small
    # short-prompt message of the same model.
    _hk_tmp = tempfile.mkdtemp(prefix="usage-ledger-haiku-tier-")
    try:
        hk_proj = os.path.join(_hk_tmp, "projects")
        os.makedirs(hk_proj)
        hk_main = os.path.join(hk_proj, "sess-haiku.jsonl")

        def haiku_entry(mid, ts, cache_read):
            return json.dumps({
                "type": "assistant", "timestamp": ts, "gitBranch": "audit/p125",
                "message": {"id": mid, "model": "claude-haiku-5-5", "usage": {
                    "input_tokens": 0, "output_tokens": 0,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": cache_read}}})

        with open(hk_main, "w", encoding="utf-8") as fh:
            # Same hour bucket, deliberately: the only thing separating the
            # two rows must be the tier, not the time.
            fh.write(haiku_entry("hk-long", "2026-09-01T10:05:00Z", 150_000) + "\n")
            fh.write(haiku_entry("hk-short", "2026-09-01T10:10:00Z", 50_000) + "\n")
        hk_rows, _ = M.scan_transcripts(
            hk_main, "sess-haiku", {}, {},
            {"backfillOnFirstRun": True,
             "pricing": M.resolve_pricing(None, None)["table"]})
        by_model = {r["model"]: r for r in hk_rows}
        long_key = "claude-haiku-5-5" + M.LONG_PROMPT_SUFFIX
        check("hk1 the 150,000-token message lands in its own long-prompt row "
              "key, distinct from the 50,000-token one - two rows, not one "
              "averaged bucket: %r" % (sorted(by_model),),
              len(hk_rows) == 2 and long_key in by_model
              and "claude-haiku-5-5" in by_model)
        check("hk2 the long-prompt row is priced at $0.05/MTok cache read "
              "(150,000 * 0.05 / 1e6 = 0.0075): %r"
              % (by_model[long_key]["costUSD"],),
              abs(by_model[long_key]["costUSD"] - 0.0075) < 1e-9)
        check("hk3 ...while the base-tier row (50,000 tokens, under the "
              "threshold) keeps the $0.01/MTok rate (50,000 * 0.01 / 1e6 "
              "= 0.0005): %r" % (by_model["claude-haiku-5-5"]["costUSD"],),
              abs(by_model["claude-haiku-5-5"]["costUSD"] - 0.0005) < 1e-9)
    finally:
        shutil.rmtree(_hk_tmp, ignore_errors=True)

    # --- ig: the ledger dir is self-ignoring --------------------------------
    # It holds person identities and per-machine cursors; a `*` .gitignore
    # written by every dir-creating writer keeps `git add .claude` from
    # publishing either. An existing marker is the user's file - preserved.
    _ig_tmp = tempfile.mkdtemp(prefix="ledger-ignore-")
    try:
        _ig = os.path.join(_ig_tmp, "ledger")
        M.append_rows(_ig, [{"ts": "2026-08-01T09", "out": 5}])
        check("ig1 append_rows drops a `*` .gitignore beside the monthly file",
              os.path.exists(os.path.join(_ig, ".gitignore")))
        _ig2 = os.path.join(_ig_tmp, "ledger2")
        M.save_cursor(_ig2, "s-ig", {"pos": 1})
        check("ig2 save_cursor marks the LEDGER ROOT self-ignoring, covering "
              ".cursors beneath it",
              os.path.exists(os.path.join(_ig2, ".gitignore")))
        with open(os.path.join(_ig, ".gitignore"), "w", encoding="utf-8") as fh:
            fh.write("custom\n")
        M.rewrite_month(_ig, "2026-08", [{"ts": "2026-08-01T09", "out": 5}])
        check("ig3 an existing marker is preserved by every writer",
              open(os.path.join(_ig, ".gitignore"),
                   encoding="utf-8").read() == "custom\n")
    finally:
        shutil.rmtree(_ig_tmp, ignore_errors=True)

    # --- tw: a replace's temp file is this writer's own --------------------
    # A temp name derived from the target alone is shared by every writer of
    # that target: a second writer's half-written temp is truncated, or moved
    # into place as if it were this one's. Each writer takes a name nobody else
    # can hold, so a file planted under the derived name is left as it was.
    _tw_tmp = tempfile.mkdtemp(prefix="ledger-temp-")
    try:
        _tw = os.path.join(_tw_tmp, "ledger")
        os.makedirs(os.path.join(_tw, ".cursors"))
        _tw_month_foreign = os.path.join(_tw, "2026-08.jsonl.tmp")
        _tw_cursor_foreign = M.cursor_path(_tw, "s-tw") + ".tmp"
        for _p in (_tw_month_foreign, _tw_cursor_foreign):
            with open(_p, "w", encoding="utf-8") as fh:
                fh.write("FOREIGN WRITER IN FLIGHT\n")
        _tw_row = {"ts": "2026-08-01T09", "out": 5}
        _tw_ok_month = M.rewrite_month(_tw, "2026-08", [_tw_row])
        _tw_ok_cursor = M.save_cursor(_tw, "s-tw", {"pos": 7})

        def _tw_read(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    return fh.read()
            except OSError:
                return None
        check("tw1 rewrite_month neither overwrites nor consumes a foreign "
              "`<month>.jsonl.tmp` beside the ledger: it is still there, byte "
              "for byte",
              _tw_read(_tw_month_foreign) == "FOREIGN WRITER IN FLIGHT\n",
              "got %r" % (_tw_read(_tw_month_foreign),))
        check("tw2 ...and save_cursor leaves a foreign cursor temp file the "
              "same way",
              _tw_read(_tw_cursor_foreign) == "FOREIGN WRITER IN FLIGHT\n",
              "got %r" % (_tw_read(_tw_cursor_foreign),))
        # The allow twin: a writer that kept its hands off the foreign file by
        # not writing at all would pass both cases above.
        _tw_month_text = _tw_read(os.path.join(_tw, "2026-08.jsonl"))
        _tw_cursor_text = _tw_read(M.cursor_path(_tw, "s-tw"))
        check("tw3 ...while both writes still land: the month holds exactly the "
              "row handed over, the cursor reads back, and both writers say so",
              _tw_ok_month is True and _tw_ok_cursor is True
              and _tw_month_text is not None
              and [json.loads(x) for x in _tw_month_text.splitlines()] == [_tw_row]
              and M.load_cursor(_tw, "s-tw") == {"pos": 7},
              "month=%r cursor=%r ok=%r/%r" % (_tw_month_text, _tw_cursor_text,
                                               _tw_ok_month, _tw_ok_cursor))
        _tw_left = sorted(os.listdir(_tw)) + sorted(
            os.listdir(os.path.join(_tw, ".cursors")))
        check("tw4 ...and leave no temp file of their own behind - only the "
              "planted pair, the two targets, the month's lock file and the "
              "ignore marker: %r" % (_tw_left,),
              _tw_left == sorted([".cursors", ".gitignore", "2026-08.jsonl",
                                  "2026-08.jsonl.lock", "2026-08.jsonl.tmp"])
              + sorted(["s-tw.json", "s-tw.json.tmp"]))
    finally:
        shutil.rmtree(_tw_tmp, ignore_errors=True)

    # --- nm: a month with no file is held like every other month ------------
    # A writer that does not take the month's lock - a copy of this file from
    # before it had one - can still create the month file while the backfill
    # is rebuilding that month, writing into a file the replace then retires;
    # so the rewrite must hold a descriptor on the file it would otherwise
    # never have seen. `append_rows` itself waits for the lock (lk1), so the
    # writer here appends directly.
    _nm_tmp = tempfile.mkdtemp(prefix="ledger-new-month-")
    try:
        _nm = os.path.join(_nm_tmp, "ledger")
        os.makedirs(_nm)
        _nm_rebuilt = {"ts": "2026-09-01T09", "sessionId": "S-BF", "out": 3}
        _nm_hook = {"ts": "2026-09-01T10", "sessionId": "S-HOOK", "out": 5}
        _nm_keep, _nm_tail = M.open_month(_nm, "2026-09", {"S-BF"})
        _nm_real = M._replace_rows
        _nm_fired = []

        def _nm_replace(path, rows):
            # The hook's append lands after the rewrite looked for the file and
            # before the replace: it creates the file, or appends to the one
            # the rewrite created.
            if not _nm_fired:
                with open(os.path.join(_nm, "2026-09.jsonl"), "a",
                          encoding="utf-8") as fh:
                    fh.write(M._row_line(_nm_hook))
                _nm_fired.append(1)
            return _nm_real(path, rows)
        if not M.REPLACE_PASSES_OPEN_FILE:
            # The writer appends after the rewrite's last drain, which is the
            # window `rewrite_month` names for a lock-free writer there.
            _harness.skip(check, "nm1 a lock-free writer's row in a created "
                          "month", "this platform refuses to replace an open "
                          "file, so the rewrite lets go of the file before the "
                          "replace and nothing is carried after it", True)
        else:
            M._replace_rows = _nm_replace
            try:
                _nm_ok = M.rewrite_month(_nm, "2026-09",
                                         _nm_keep + [_nm_rebuilt], tail=_nm_tail)
            finally:
                M._replace_rows = _nm_real
            _nm_rows = M.read_ledger(_nm)
            check("nm1 a row a writer appends to a month file created during a "
                  "backfill of a month that had no file survives the rewrite: "
                  "ok=%r fired=%r rows=%r" % (_nm_ok, _nm_fired, _nm_rows),
                  _nm_ok is True and _nm_fired == [1]
                  and _nm_rows.count(_nm_hook) == 1
                  and _nm_rows.count(_nm_rebuilt) == 1 and len(_nm_rows) == 2)
        M._close_tail(_nm_tail)
        # ALLOW TWIN: with no writer in the window, the created month holds
        # exactly the rows handed over - the mutation it catches is a carry
        # that re-reads the rebuilt file and doubles its own rows.
        _nm2 = os.path.join(_nm_tmp, "ledger2")
        os.makedirs(_nm2)
        _nm2_keep, _nm2_tail = M.open_month(_nm2, "2026-09", {"S-BF"})
        _nm2_ok = M.rewrite_month(_nm2, "2026-09", _nm2_keep + [_nm_rebuilt],
                                  tail=_nm2_tail)
        check("nm2 ...and a missing month rebuilt with no writer holds exactly "
              "the rows handed over: ok=%r rows=%r"
              % (_nm2_ok, M.read_ledger(_nm2)),
              _nm2_ok is True and M.read_ledger(_nm2) == [_nm_rebuilt]
              and os.path.isfile(os.path.join(_nm2, "2026-09.jsonl")))
    finally:
        shutil.rmtree(_nm_tmp, ignore_errors=True)

    # --- rs: a refused replace is the shared helper's to wait out -----------
    # The rewrite has no retry of its own: a sharing denial raised by someone
    # else holding the month open is waited out by `_output.while_shared` inside
    # the atomic write, and past that wait the rewrite reports failure with the
    # old file standing. The Windows reading is pinned, so the rewrite has let
    # go of its own descriptor and the emulated holder is the only one.
    import errno as _rs_errno
    _rs_tmp = tempfile.mkdtemp(prefix="ledger-refused-")
    _rs_real_replace = os.replace
    _rs_passes = M.REPLACE_PASSES_OPEN_FILE
    _rs_wait = _output.SHARING_WAIT_SECONDS
    try:
        def _rs_month(name):
            led = os.path.join(_rs_tmp, name)
            os.makedirs(led)
            path = os.path.join(led, "2026-09.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(M._row_line({"ts": "2026-09-01T08", "sessionId": "S-BF",
                                      "probeId": "rs-old"}))
            with open(path, "rb") as fh:
                before = fh.read()
            return led, path, before

        def _rs_rewrite(led, path, refusals):
            """Rewrite with `os.replace` onto the month refused `refusals`
            times by a holder that is not the rewrite -> (ok, calls, own),
            where `own` counts the calls made while the rewrite's own
            descriptor was still open."""
            keep, tail = M.open_month(led, "2026-09", {"S-BF"})
            state = {"calls": 0, "own": 0}

            def replace(src, dst, *a, **kw):
                if os.path.abspath(dst) != os.path.abspath(path):
                    return _rs_real_replace(src, dst, *a, **kw)
                state["calls"] += 1
                if tail.get("fh") is not None:
                    state["own"] += 1
                if state["calls"] <= refusals:
                    raise PermissionError(_rs_errno.EACCES,
                                          "Access is denied (emulated)", dst)
                return _rs_real_replace(src, dst, *a, **kw)
            os.replace = replace
            try:
                ok = M.rewrite_month(led, "2026-09", keep + [
                    {"ts": "2026-09-01T09", "sessionId": "S-BF",
                     "probeId": "rs-new"}], tail=tail)
            finally:
                os.replace = _rs_real_replace
            return ok, state["calls"], state["own"]

        def _rs_probes(led):
            return sorted(r.get("probeId") for r in M.read_ledger(led))

        M.REPLACE_PASSES_OPEN_FILE = False
        _rs_led, _rs_path, _rs_unused = _rs_month("rs1")
        _rs_ok, _rs_calls, _rs_own = _rs_rewrite(_rs_led, _rs_path, 3)
        _rs_landed = _rs_probes(_rs_led)

        # The deadline is shortened so the case costs a fraction of a second;
        # what it pins is the answer past it, not the length of the wait.
        _output.SHARING_WAIT_SECONDS = 0.2
        _rs2_led, _rs2_path, _rs2_before = _rs_month("rs2")
        _rs2_ok, _rs2_calls, _rs2_own = _rs_rewrite(_rs2_led, _rs2_path, 10 ** 6)
        with open(_rs2_path, "rb") as fh:
            _rs2_intact = fh.read() == _rs2_before
        _rs2_left = sorted(n for n in os.listdir(_rs2_led) if n.endswith(".tmp"))
        check("rs1 a month rewrite whose only holder is another process waits "
              "through the shared helper and lands; one whose replace stays "
              "refused past the deadline returns False with the old file "
              "intact: landed ok=%r calls=%d own=%d probes=%r; refused ok=%r "
              "calls=%d own=%d intact=%r temp=%r"
              % (_rs_ok, _rs_calls, _rs_own, _rs_landed, _rs2_ok, _rs2_calls,
                 _rs2_own, _rs2_intact, _rs2_left),
              _rs_ok is True and _rs_calls == 4 and _rs_own == 0
              and _rs_landed == ["rs-new"]
              and _rs2_ok is False and _rs2_calls > 1 and _rs2_own == 0
              and _rs2_intact and _rs2_left == [])
    finally:
        os.replace = _rs_real_replace
        M.REPLACE_PASSES_OPEN_FILE = _rs_passes
        _output.SHARING_WAIT_SECONDS = _rs_wait
        shutil.rmtree(_rs_tmp, ignore_errors=True)

    # --- lk: an append waits for the month's lock, and never for ever -------
    # A rewrite holds the month's lock across its replace; an append made then
    # must land after the swap, not in the file the swap erases. Threads stand
    # in for processes: the lock is per open file, so two in one process
    # exclude each other as two processes do.
    import threading
    _lk_tmp = tempfile.mkdtemp(prefix="ledger-lock-")
    _lk_wait = M.MONTH_LOCK_WAIT_S
    try:
        _lk_path = os.path.join(_lk_tmp, "2026-09.jsonl")
        _lk_row = {"ts": "2026-09-01T09", "out": 3, "probeId": "lk"}

        def _lk_count():
            try:
                with open(_lk_path, encoding="utf-8") as fh:
                    return sum(1 for line in fh if '"lk"' in line)
            except OSError:
                return 0

        _lk_res = []
        _lk_held = M.lock_month(_lk_path)
        _lk_thread = threading.Thread(
            target=lambda: _lk_res.append(M.append_rows(_lk_tmp, [_lk_row])))
        _lk_thread.start()
        _lk_thread.join(0.3)
        _lk_during = (_lk_thread.is_alive(), _lk_count())
        M.unlock_month(_lk_held)
        _lk_thread.join(30)
        check("lk1 an append made while the month's lock is held waits for it, "
              "then writes its row once: held=%r after=%d result=%r"
              % (_lk_during, _lk_count(), _lk_res),
              _lk_held is not None and _lk_during == (True, 0)
              and _lk_count() == 1 and _lk_res == [1])

        # The other direction: a wait that ends in a dropped row trades a row
        # at risk for a row certainly lost. The lock is never released here.
        M.MONTH_LOCK_WAIT_S = 0.05
        _lk_held = M.lock_month(_lk_path, wait_s=0)
        _lk_n = M.append_rows(_lk_tmp, [_lk_row])
        M.unlock_month(_lk_held)
        check("lk2 ...and an append whose lock is not had within the wait "
              "writes its row anyway: written=%r rows=%d" % (_lk_n, _lk_count()),
              _lk_held is not None and _lk_n == 1 and _lk_count() == 2)
        M.MONTH_LOCK_WAIT_S = _lk_wait

        # An append that kept its lock would stall every later one for the
        # whole wait; the lock must be free the moment it returns.
        _lk_after = M.lock_month(_lk_path, wait_s=0)
        M.unlock_month(_lk_after)
        check("lk3 ...and the lock is free again once append_rows returns",
              _lk_after is not None)
    finally:
        M.MONTH_LOCK_WAIT_S = _lk_wait
        shutil.rmtree(_lk_tmp, ignore_errors=True)

    # --- lf: a count is rows known on disk, and a refused lock costs nothing --
    import errno
    import time as _time
    _lf_tmp = tempfile.mkdtemp(prefix="ledger-lockfail-")
    _lf_open, _lf_try = vars(M).get("open"), M._try_lock
    _lf_shadowed = "open" in vars(M)

    def _lf_restore():
        M._try_lock = _lf_try
        if _lf_shadowed:
            M.open = _lf_open
        elif "open" in vars(M):
            del M.open

    class _LfLostOnClose(object):
        """A handle whose writes sit in a buffer the close fails to flush -
        a full disk met at the flush, not at any write."""
        def __init__(self, *_a, **_k):
            self.buf = []

        def write(self, text):
            self.buf.append(text)
            return len(text)

        def close(self):
            raise OSError(errno.ENOSPC, "No space left on device (emulated)")

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            self.close()

    def _lf_rows(path, probe):
        try:
            with open(path, encoding="utf-8") as fh:
                return sum(1 for line in fh if '"%s"' % probe in line)
        except OSError:
            return 0

    try:
        _lf_row = {"ts": "2026-09-01T09", "out": 3, "probeId": "lf-close"}
        _lf_path = os.path.join(_lf_tmp, "2026-09.jsonl")
        M.open = _LfLostOnClose
        try:
            _lf_n = M.append_rows(_lf_tmp, [_lf_row, dict(_lf_row, out=4)])
        finally:
            _lf_restore()
        check("lf1 append_rows whose close fails reports no row written - the "
              "buffered rows never reached the disk: written=%r on disk=%d"
              % (_lf_n, _lf_rows(_lf_path, "lf-close")),
              _lf_n == 0 and _lf_rows(_lf_path, "lf-close") == 0)

        # The carry: a writer that does not take the lock opens the month
        # before the replace and writes after it, so the rewrite must append
        # that row to the new file - through a close that fails here (lf2)
        # and one that succeeds (lf3, the twin a rewrite reporting failure
        # unconditionally would turn red).
        def _lf_carry(name, failing):
            led = os.path.join(_lf_tmp, name)
            os.makedirs(led)
            month = os.path.join(led, "2026-09.jsonl")
            with open(month, "w", encoding="utf-8") as fh:
                fh.write(M._row_line({"ts": "2026-09-01T08", "sessionId": "S-BF",
                                      "out": 1}))
            keep, tail = M.open_month(led, "2026-09", {"S-BF"})
            real = M._replace_rows

            def replace(path, rows):
                late = open(path, "a", encoding="utf-8")
                try:
                    return real(path, rows)
                finally:
                    late.write(M._row_line({"ts": "2026-09-01T09",
                                            "sessionId": "S-OTHER",
                                            "probeId": "lf-carry"}))
                    late.close()
                    if failing:
                        M.open = _LfLostOnClose
            M._replace_rows = replace
            try:
                ok = M.rewrite_month(led, "2026-09", keep, tail=tail)
            finally:
                M._replace_rows = real
                _lf_restore()
            return ok, _lf_rows(month, "lf-carry")

        if os.name == "nt":
            _harness.skip(check, "lf2 the carry through a failing close",
                          "this platform refuses to replace an open file, so "
                          "nothing is carried after the replace", True)
            _harness.skip(check, "lf3 the carry through a close that holds",
                          "as lf2", True)
        else:
            _lf_ok, _lf_on = _lf_carry("lf2", True)
            check("lf2 a rewrite whose carried row is lost on close reports "
                  "failure rather than success: ok=%r on disk=%d"
                  % (_lf_ok, _lf_on), _lf_ok is False and _lf_on == 0)
            _lf_ok, _lf_on = _lf_carry("lf3", False)
            check("lf3 ...and the same carry through a close that holds "
                  "reports success with the row written once: ok=%r on disk=%d"
                  % (_lf_ok, _lf_on), _lf_ok is True and _lf_on == 1)

        # A filesystem that refuses the lock outright: waiting cannot change
        # that, and the wait is the metering hook's whole budget.
        #
        # Judged by what lock_month DID, never by the seconds it took, which a
        # loaded runner stretches: the module's clock is swapped for one that
        # stands still, so a lock_month that waits on the refusal has to sleep,
        # and every sleep and every attempt is counted. A sleep moves that clock
        # past the wait's deadline, so a waiting version ends after one round
        # instead of spinning on a clock that never moves.
        import types
        _lf_seen = {"now": 0.0, "slept": 0, "tries": 0}

        def _lf_refuse(_fd):
            _lf_seen["tries"] += 1
            raise OSError(errno.ENOTSUP, "Operation not supported (emulated)")

        def _lf_nap(_seconds):
            _lf_seen["slept"] += 1
            _lf_seen["now"] += M.MONTH_LOCK_WAIT_S + 1

        _lf_clock = types.ModuleType("time")
        _lf_clock.__dict__.update(vars(_time))
        _lf_clock.monotonic = lambda: _lf_seen["now"]
        _lf_clock.sleep = _lf_nap
        _lf_real_time = M.time
        M._try_lock = _lf_refuse
        M.time = _lf_clock
        try:
            _lf_n = M.append_rows(_lf_tmp, [dict(_lf_row, probeId="lf-notsup")])
            _lf_did = dict(_lf_seen)
        finally:
            M.time = _lf_real_time
            _lf_restore()
        M._try_lock = _lf_refuse
        try:
            _lf_given = M.lock_month(_lf_path, wait_s=0)
            _lf_rew = M.rewrite_month(_lf_tmp, "2026-08",
                                      [{"ts": "2026-08-01T09", "out": 2}])
        finally:
            _lf_restore()
        check("lf4 a lock the filesystem refuses (ENOTSUP) is not waited for: "
              "append_rows asks for the lock once, never sleeps on it, and "
              "writes its row - written=%r attempts=%d sleeps=%d, on disk=%d"
              % (_lf_n, _lf_did["tries"], _lf_did["slept"],
                 _lf_rows(_lf_path, "lf-notsup")),
              _lf_n == 1 and _lf_did["tries"] == 1 and _lf_did["slept"] == 0
              and _lf_rows(_lf_path, "lf-notsup") == 1)
        check("lf5 ...lock_month names it unavailable rather than contended, "
              "and a rewrite goes on lock-free there: lock=%r rewrite=%r"
              % (_lf_given, _lf_rew),
              _lf_given == M.LOCK_UNAVAILABLE and _lf_rew is True)

        # The wait's basis, read off the code rather than restated: above the
        # longest a rewrite holds the lock through its replace - the shared
        # sharing-denial wait, its one retry - and well under the timeout that
        # kills the metering hook.
        with open(os.path.join(_output.HOOKS_DIR, "hooks.json"),
                  encoding="utf-8") as fh:
            _lf_hooks = json.load(fh)
        _lf_timeouts = [h.get("timeout")
                        for groups in _lf_hooks.get("hooks", {}).values()
                        for group in groups for h in group.get("hooks", [])
                        if "meter-usage.py" in h.get("command", "")]
        _lf_retry = _output.SHARING_WAIT_SECONDS
        check("lf6 the lock wait outlasts a rewrite's replace retries and stays "
              "under half of every metering hook timeout: wait=%r retries=%r "
              "timeouts=%r" % (M.MONTH_LOCK_WAIT_S, _lf_retry, _lf_timeouts),
              bool(_lf_timeouts) and all(isinstance(t, (int, float))
                                         for t in _lf_timeouts)
              and _lf_retry < M.MONTH_LOCK_WAIT_S <= min(_lf_timeouts) / 2.0)

        # One reading of a lock call's errno, in the anchor the claim mutex in
        # `_locks` reads too: the month lock asks it at the moment of the
        # refusal, so a set of errnos kept here as well could only ever
        # disagree with it. The ledger asks it for "held" alone - anything else
        # goes on lock-free, a lock call that FAILED (EIO) included.
        class _LfFlock(object):
            LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8

            def __init__(self, code):
                self.code = code

            def flock(self, _fd, op):
                if op & self.LOCK_EX:
                    raise OSError(self.code, os.strerror(self.code))

        _lf_codes = [errno.EWOULDBLOCK, errno.EACCES, errno.ENOLCK,
                     errno.EOPNOTSUPP, errno.EIO]

        def _lf_given_for(classify):
            real = (M.fcntl, M.msvcrt, _output.kernel_lock_refusal)
            given = []
            try:
                _output.kernel_lock_refusal = classify
                M.msvcrt = None
                for code in _lf_codes:
                    M.fcntl = _LfFlock(code)
                    given.append(M.lock_month(_lf_path, wait_s=0))
            finally:
                M.fcntl, M.msvcrt, _output.kernel_lock_refusal = real
            return given

        _lf_shared = _lf_given_for(_output.kernel_lock_refusal)
        _lf_flipped = _lf_given_for(
            lambda _exc, msvcrt_call=False: _output.LOCK_HELD)
        _lf_expect = [None if _output.kernel_lock_refusal(OSError(c, "x"))
                      == _output.LOCK_HELD else M.LOCK_UNAVAILABLE
                      for c in _lf_codes]
        check("lf7 the month lock reads a refusal through the anchor's "
              "reading, the one the claim mutex uses: a held lock (EWOULDBLOCK, "
              "EACCES) is waited for, and a refused (ENOLCK, EOPNOTSUPP) or "
              "failed (EIO) one is unavailable - and when that reading is "
              "swapped for one calling every refusal held, the ledger follows "
              "it, which a copy of its own would not: shared=%r swapped=%r"
              % (_lf_shared, _lf_flipped),
              _lf_shared == _lf_expect
              == [None, None] + [M.LOCK_UNAVAILABLE] * 3
              and _lf_flipped == [None] * len(_lf_codes))
    finally:
        _lf_restore()
        shutil.rmtree(_lf_tmp, ignore_errors=True)

    # The metering hook loads the ledger on every event it is registered for,
    # so the errno reading it needs lives in the anchor it already imports
    # rather than in the lock library. A fresh interpreter, because this one
    # has long since loaded `_locks` for its own reasons.
    import subprocess
    _lf_probe = subprocess.run(
        [sys.executable, "-c",
         "import json, sys; sys.path.insert(0, sys.argv[1]); import _output; "
         "_output.install_path(); import usage_ledger; "
         "print(json.dumps(sorted(m for m in ('_locks', 'usage_ledger', "
         "'_output') if m in sys.modules)))", _output.SCRIPTS_DIR],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True)
    try:
        _lf_loaded = json.loads(_lf_probe.stdout)
    except ValueError:
        _lf_loaded = None
    check("lf8 importing the ledger in a fresh interpreter loads no `_locks`: "
          "loaded=%r exit=%r stderr=%r"
          % (_lf_loaded, _lf_probe.returncode, _lf_probe.stderr[-300:]),
          _lf_probe.returncode == 0
          and _lf_loaded == ["_output", "usage_ledger"])

    # --- rx: the re-export this module exists to keep serving --------------
    # Nothing imports `usage_ledger` by name: every consumer loads it BY PATH and
    # reads attributes off the module object. A name that quietly stopped being
    # served would therefore fail at a call site in another file, at runtime, in
    # whichever surface happened to ask for it first. Counted against what the two
    # modules below actually define, not against a hand-copied list, so adding a
    # public name down there and forgetting it up here goes red HERE.
    import _usage_core as _core_mod
    import _usage_coverage
    import _usage_economics
    import _usage_routing
    import _usage_spend

    # The four modules `_usage_analytics` was cut into. `_usage_bench` is
    # NOT here and that is not an omission: every name it defines starts with an
    # underscore, so it contributes nothing to re-export, and the passes it holds
    # are the four below's, counted there.
    _analytics_mods = (_usage_spend, _usage_economics, _usage_routing,
                       _usage_coverage)

    def _public_names(mod):
        """What `mod` DEFINES for others: no underscore names, and no modules it
        merely imported (`re`, `time`) - those are not part of anyone's API."""
        return sorted(n for n, v in vars(mod).items()
                      if not n.startswith("_")
                      and not isinstance(v, type(_core_mod)))

    _core_public = _public_names(_core_mod)
    # Each analytics module imports names from `_usage_core`, so they are ITS
    # attributes too. They belong to core and are counted there, once.
    _analytics_public = sorted(set(
        n for mod in _analytics_mods for n in _public_names(mod)
        if n not in _core_public))
    # `M` rather than `globals()`, and this is the pair that would have failed
    # LOUDLY rather than quietly - which is why it is worth naming. Inline,
    # "is this name served?" was "is it in my own namespace?", because the suite
    # WAS the module. Here it has to ask the module: `hasattr(M, n)` and
    # `getattr(M, n, None)`. Carried literally, `_missing` would list every
    # name and rx1 would go red on a re-export that is perfectly intact.
    _missing = [n for n in _core_public + _analytics_public
                if not hasattr(M, n)]
    check("rx1 every public name _usage_core and the four analytics modules define "
          "is served by usage_ledger too - the re-export is what lets a six-way "
          "split change no call site",
          _missing == [], "missing: %r" % (_missing,))

    def _definer(name):
        """The module that DEFINES `name`, for the identity check below. Read
        rather than assumed: since the split a name can come from any of five files,
        and asking the wrong one would compare an object against itself."""
        for mod in (_core_mod,) + _analytics_mods:
            if name in _public_names(mod) and (
                    mod is _core_mod or name not in _core_public):
                return mod
        return None

    check("rx2 ...and each one IS the object the defining module holds, not a "
          "same-named copy that could drift",
          all(getattr(M, n, None) is getattr(_definer(n), n, object())
              for n in _core_public + _analytics_public))
    # The second direction, and it is the one that looks vacuous: rx1 passes by
    # construction if `_public_names` narrows to NOTHING (a filter that narrows
    # to empty must never read as 'all clear'). The yardstick is read off
    # usage_ledger.py's own import statements by AST rather than written here
    # as a count, so it is a second source that cannot be gutted along with the
    # filter, and a name added below and re-exported above moves both sides at
    # once instead of turning a literal stale.
    import ast

    def _reexported_by_source():
        """{defining module: sorted names} that usage_ledger.py's own
        `from _usage_* import (...)` statements list."""
        with open(M.__file__, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        found = {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.level == 0 and (
                    node.module or "").startswith("_usage_"):
                found.setdefault(node.module, []).extend(
                    a.name for a in node.names)
        return dict((mod, sorted(names)) for mod, names in found.items())

    _rx_src = _reexported_by_source()
    _rx_core_src = _rx_src.get("_usage_core", [])
    _rx_analytics_src = sorted(set(
        n for mod in _analytics_mods for n in _rx_src.get(mod.__name__, [])))
    check("rx3 ...and the names counted are exactly the ones usage_ledger.py's "
          "import statements re-export, none of them empty, so rx1 cannot be "
          "green over a filter that narrowed to nothing",
          bool(_rx_core_src) and bool(_rx_analytics_src)
          and _core_public == _rx_core_src
          and _analytics_public == _rx_analytics_src,
          "core %r vs source %r; analytics %r vs source %r"
          % (_core_public, _rx_core_src, _analytics_public, _rx_analytics_src))

    # The published-table readers, named one by one: rx1 compares two lists the
    # same filter produced, this reads each name off the module a caller imports.
    _rx4_names = ["PUBLISHED_PRICING_FILE", "pricing_table_name",
                  "published_pricing_path", "published_table_problem",
                  "read_published_pricing"]
    _rx4_wrong = [n for n in _rx4_names
                  if getattr(M, n, None) is not getattr(_core_mod, n, object())]
    check("rx4 the published-table names a price refresh reads are served by "
          "usage_ledger as the very objects _usage_core defines",
          _rx4_wrong == [] and M.PUBLISHED_PRICING_FILE == "published-pricing.json",
          "not the core object: %r" % (_rx4_wrong,))


    # --- the CLI's own cost reading (cc) -----------------------------------
    import shutil
    import tempfile

    def _write_jsonl(path, entries):
        with open(path, "w", encoding="utf-8") as fh:
            for entry in entries:
                fh.write(json.dumps(entry) + "\n")

    _cc_dir = tempfile.mkdtemp(prefix="usage-ledger-ccstate-")
    try:
        _cc_path = os.path.join(_cc_dir, "s-cc.jsonl")
        # Two `cost-state` entries - `cost-state` is cumulative for a session,
        # so the LATER one must win, never a sum of the two.
        _write_jsonl(_cc_path, [
            {"type": "cost-state", "sessionId": "s-cc", "totalCostUSD": 1.0,
             "modelUsage": {"claude-opus-5[1m]": {"costUSD": 1.0}},
             "hasUnknownModelCost": False},
            {"type": "cost-state", "sessionId": "s-cc", "totalCostUSD": 5.5,
             "modelUsage": {"claude-opus-5[1m]": {"costUSD": 5.5},
                           "claude-haiku-4-5": {"costUSD": 0.2}},
             "hasUnknownModelCost": True},
        ])
        cost_state = M.read_cost_state(_cc_path)
        check("cc1 cost-state: the LAST entry wins, never an earlier partial "
              "total", cost_state["totalCostUSD"] == 5.5, cost_state)
        check("cc2 cost-state: the CLI's own [tier] suffix is stripped so the "
              "model id compares against a ledger row's",
              cost_state["perModel"] == {"claude-opus-5": 5.5,
                                        "claude-haiku-4-5": 0.2},
              cost_state["perModel"])
        check("cc3 cost-state: hasUnknownModelCost carries through unchanged",
              cost_state["hasUnknownModelCost"] is True)
        check("cc4 cost-state: a transcript with none of these entries "
              "answers None, never an empty dict standing in for 'absent'",
              M.read_cost_state(os.path.join(_cc_dir, "nope.jsonl")) is None)

        # Beside the plugin's own figure for the SAME session - what the
        # description actually asks for: the CLI's per-model costUSD recorded
        # next to the plugin's own reading, not instead of it.
        _cc_rows = [
            {"sessionId": "s-cc", "model": "claude-opus-5", "costUSD": 5.5},
            {"sessionId": "s-cc", "model": "claude-haiku-4-5", "costUSD": 0.9},
        ]
        _cc_cmp = M.cli_cost_compare(_cc_rows, cost_state)
        check("cc5 cli cost: the CLI's figure sits beside the plugin's own, "
              "per model - agreeing on one, disagreeing on the other",
              _cc_cmp["claude-opus-5"] == {"cliCostUSD": 5.5,
                                           "pluginCostUSD": 5.5,
                                           "agrees": True}
              and _cc_cmp["claude-haiku-4-5"]["cliCostUSD"] == 0.2
              and _cc_cmp["claude-haiku-4-5"]["pluginCostUSD"] == 0.9
              and _cc_cmp["claude-haiku-4-5"]["agrees"] is False,
              _cc_cmp)
        check("cc6 cli cost: divergences narrows to the disagreement only",
              list(M.cli_cost_divergences(_cc_rows, cost_state))
              == ["claude-haiku-4-5"])
        check("cc7 cli cost: no cost-state recorded means no comparison at "
              "all, never one manufactured from nothing",
              M.cli_cost_compare(_cc_rows, None) == {})

        # --- the CLI's figure recorded at METER time (cm) ------------------
        # The scan that writes the rows also keeps the last `cost-state` the
        # main transcript carried, on the session's cursor - so a reader asks
        # the cursor rather than re-reading a transcript that may be gone.
        _cm_main = os.path.join(_cc_dir, "s-cm.jsonl")
        _cm_turn = {"type": "assistant", "timestamp": "2026-10-01T10:00:00Z",
                    "message": {"id": "m-cm-1", "model": "claude-opus-5",
                                "usage": {"input_tokens": 3,
                                          "output_tokens": 4}}}
        _write_jsonl(_cm_main, [
            _cm_turn,
            {"type": "cost-state", "totalCostUSD": 2.0,
             "modelUsage": {"claude-opus-5[1m]": {"costUSD": 2.0}}},
            {"type": "cost-state", "totalCostUSD": 7.25,
             "modelUsage": {"claude-opus-5[1m]": {"costUSD": 7.0},
                           "claude-haiku-4-5": {"costUSD": 0.25}},
             "hasUnknownModelCost": True},
        ])
        # A subagent transcript carrying its own cost-state: never the
        # session's figure - its value differs, so a scan that read it would
        # be told apart.
        _cm_sub = os.path.join(_cc_dir, "s-cm", "subagents")
        os.makedirs(_cm_sub)
        _write_jsonl(os.path.join(_cm_sub, "agent-x.jsonl"), [
            {"type": "cost-state", "totalCostUSD": 999.0,
             "modelUsage": {"claude-opus-5": {"costUSD": 999.0}}}])
        _cm_rows, _cm_cur = M.scan_transcripts(
            _cm_main, "s-cm", {}, None, {"pricing": dict(M.DEFAULT_PRICING)})
        _cm_want = {"totalCostUSD": 7.25,
                    "perModel": {"claude-opus-5": 7.0, "claude-haiku-4-5": 0.25},
                    "hasUnknownModelCost": True}
        check("cm1 scan_transcripts records the main transcript's LAST "
              "cost-state on the cursor (as cliCost, normalised like "
              "read_cost_state; a subagent's own entry is never it): %r"
              % (_cm_cur.get("cliCost"),),
              _cm_cur.get("cliCost") == _cm_want
              and _cm_cur.get("cliCost") == M.read_cost_state(_cm_main),
              _cm_cur.get("cliCost"))
        with open(_cm_main, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "assistant",
                                 "timestamp": "2026-10-01T10:05:00Z",
                                 "message": {"id": "m-cm-2",
                                             "model": "claude-opus-5",
                                             "usage": {"input_tokens": 1,
                                                       "output_tokens": 1}}})
                     + "\n")
        _cm_rows2, _cm_cur2 = M.scan_transcripts(
            _cm_main, "s-cm", _cm_cur, None, {"pricing": dict(M.DEFAULT_PRICING)})
        check("cm2 a later scan whose new bytes carry no cost-state keeps the "
              "recorded figure (carried, not erased by a quiet turn)",
              len(_cm_rows2) == 1 and _cm_cur2.get("cliCost") == _cm_want,
              (_cm_rows2, _cm_cur2.get("cliCost")))
        _cm_quiet = os.path.join(_cc_dir, "s-cq.jsonl")
        _write_jsonl(_cm_quiet, [_cm_turn])
        _cm_rows3, _cm_cur3 = M.scan_transcripts(
            _cm_quiet, "s-cq", {}, None, {"pricing": dict(M.DEFAULT_PRICING)})
        check("cm3 a transcript with no cost-state records no cliCost key at "
              "all (never an empty reading standing in for 'none recorded')",
              len(_cm_rows3) == 1 and "cliCost" not in _cm_cur3, _cm_cur3)
        _co_bad = M.cli_cost_outcome(os.path.join(_cc_dir, "none"), None)
        _co_ok = M.cli_cost_outcome(os.path.join(_cc_dir, "none"), [])
        check("cm3b cli_cost_outcome answers None plus the exception's name "
              "and message when the comparison raised, and `[]` plus no "
              "reason only when nothing differs",
              _co_bad[0] is None and _co_bad[1].startswith("TypeError: ")
              and _co_ok == ([], None), (_co_bad, _co_ok))
        _cm_ledger = os.path.join(_cc_dir, "ledger")
        M.save_cursor(_cm_ledger, "s-cm", _cm_cur2)
        M.save_cursor(_cm_ledger, "s-cq", _cm_cur3)
        check("cm4 recorded_cost_state reads the figure back off the saved "
              "cursor (None for a session that recorded none)",
              getattr(M, "recorded_cost_state", None) is not None
              and M.recorded_cost_state(_cm_ledger, "s-cm") == _cm_want
              and M.recorded_cost_state(_cm_ledger, "s-cq") is None
              and M.recorded_cost_state(_cm_ledger, "never-seen") is None)

        # --- the orchestrator's own CURRENT context (ctx) ----------------------
        _ctx_path = os.path.join(_cc_dir, "s-ctx.jsonl")
        _write_jsonl(_ctx_path, [
            {"type": "assistant", "message": {
                "model": "claude-sonnet-5-5",
                "usage": {"input_tokens": 100, "output_tokens": 50,
                         "cache_read_input_tokens": 900}}},
            {"type": "assistant", "message": {
                "model": "claude-sonnet-5-5",
                "usage": {"input_tokens": 10, "output_tokens": 5,
                         "cache_creation_input_tokens": 200,
                         "cache_creation": {"ephemeral_5m_input_tokens": 200,
                                           "ephemeral_1h_input_tokens": 0},
                         "cache_read_input_tokens": 1500}}},
        ])
        tokens, model, reason = M.current_context_size(_ctx_path)
        check("cctx1 current_context_size: the LAST assistant turn's own "
              "usage, never a sum across every turn in the file (10 + 200 + "
              "1500 = 1710, not 1000 + 1710)",
              tokens == 1710 and model == "claude-sonnet-5-5" and reason is None,
              (tokens, model, reason))
        tokens, model, reason = M.current_context_size(
            os.path.join(_cc_dir, "nope-ctx.jsonl"))
        check("cctx2 current_context_size: a transcript that cannot be opened "
              "answers (None, None, <reason>), never a number standing in for "
              "one that was not measured",
              tokens is None and model is None and bool(reason), reason)
        _empty_path = os.path.join(_cc_dir, "s-empty.jsonl")
        _write_jsonl(_empty_path, [{"type": "user", "message": {"content": "hi"}}])
        tokens, model, reason = M.current_context_size(_empty_path)
        check("cctx3 current_context_size: a transcript with no assistant "
              "usage yet answers unknown, not zero",
              tokens is None and model is None and bool(reason), reason)

        _home_dir = tempfile.mkdtemp(prefix="usage-ledger-home-")
        try:
            _proj_dir = os.path.join(_home_dir, "projects", "-some-project")
            os.makedirs(_proj_dir)
            _sid = "11111111-2222-3333-4444-555555555555"
            shutil.copyfile(_ctx_path, os.path.join(_proj_dir, _sid + ".jsonl"))
            check("cctx4 main_transcript_path: found by globbing every "
                  "project dir for the session id alone - no project-path "
                  "slug needed",
                  M.main_transcript_path(_sid, home=_home_dir)
                  == os.path.join(_proj_dir, _sid + ".jsonl"))
            check("cctx5 main_transcript_path: no match, and no session id, "
                  "both answer None rather than raising",
                  M.main_transcript_path("no-such-session", home=_home_dir)
                  is None and M.main_transcript_path(None, home=_home_dir) is None)

            # --- the previous session (prv), for SessionStart -----------------
            _new_id = "99999999-0000-1111-2222-333333333333"
            _new_path = os.path.join(_proj_dir, _new_id + ".jsonl")
            # The new session's own file may not even exist yet - a
            # SessionStart payload names it before Claude Code has written
            # one, and discovery must not depend on it being there.
            check("prv1 previous_session_transcript: the only OTHER file in "
                  "the project dir, even though the new session's own file "
                  "does not exist on disk yet",
                  M.previous_session_transcript(
                      {"session_id": _new_id, "transcript_path": _new_path})
                  == os.path.join(_proj_dir, _sid + ".jsonl"))
            import time as _time
            _older_id = "88888888-0000-1111-2222-333333333333"
            _older_path = os.path.join(_proj_dir, _older_id + ".jsonl")
            shutil.copyfile(_ctx_path, _older_path)
            _now = _time.time()
            os.utime(_older_path, (_now - 100, _now - 100))
            os.utime(os.path.join(_proj_dir, _sid + ".jsonl"), (_now, _now))
            check("prv2 previous_session_transcript: the MOST RECENTLY "
                  "modified sibling wins, not just any other file",
                  M.previous_session_transcript(
                      {"session_id": _new_id, "transcript_path": _new_path})
                  == os.path.join(_proj_dir, _sid + ".jsonl"))
            check("prv3 previous_session_transcript: no transcript_path, or a "
                  "directory that cannot be listed, answers None rather than "
                  "raising",
                  M.previous_session_transcript({}) is None
                  and M.previous_session_transcript(
                      {"session_id": "x", "transcript_path":
                       os.path.join(_home_dir, "projects", "no-such-dir",
                                   "x.jsonl")}) is None)
        finally:
            shutil.rmtree(_home_dir, ignore_errors=True)
    finally:
        shutil.rmtree(_cc_dir, ignore_errors=True)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_usage_ledger.py --selftest\n")
    raise SystemExit(2)
