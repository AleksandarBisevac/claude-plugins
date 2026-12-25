#!/usr/bin/env python3
"""
The cases for `hooks/meter-usage.py`, moved out of it - a hook, hyphenated.

The module comes through `_loader.load` by path out of `_harness.HOOKS_DIR`, and
`_config` is imported directly the way the hook imports it. `usage_ledger` is NOT
imported here: the suite gets it the way `meter()` does, through
`M._load_ledger_lib()`, so `ul` is the same object the production path builds and
the `a`/`h`/`i` groups cannot pass against a different copy of the ledger library.

That load has a PRODUCTION call site (`meter()` line ~196), so no import edge
retired with this suite - measured per call site, not per file.

NOTHING IN THIS SUITE HAD TO CHANGE MEANING TO MOVE. The AST scan for the six shapes
the guide forbids carrying literally came back empty: no `globals()`, no `vars()`, no
`__file__`, no path built off the suite's own directory, no `split(a)[1].split(b)[0]`.
Every fixture is a `tempfile.mkdtemp` removed in a `finally`.

ONE LINE OF OUTPUT CHANGED, AND IT IS A FIX. The inline suite printed
`meter-usage: N/M cases passed` - one of the nine files `_harness` measured as
printing the SAME last line whether the suite passed or failed, so the only sentinel
was the two numbers being equal. It now prints `ALL PASS` / `SELFTEST FAILED`. No
case label moved.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _config                                     # noqa: E402

M = _loader.load(os.path.join(_harness.HOOKS_DIR, "meter-usage.py"),
                 modname="meter_usage")

# The ledger library as `meter()` loads it, and the shipped table the advisory
# and the session line price rows at.
_UL = M._load_ledger_lib()
_TBL = dict(_UL.DEFAULT_PRICING)


def _ld(ledger):
    """What `meter()` hands both messages: the ledger read and priced at the
    shipped table, on demand."""
    return lambda: M._priced_ledger(_UL, ledger, _TBL)


def _in_for(usd):
    """Input tokens claude-opus-5 charges `usd` for in the shipped table."""
    return int(round(usd * 1000000 / _TBL["claude-opus-5"]["in"]))


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- the first-sight scan ceiling: zero is a SETTING, not an absence --------
    # `int(ucfg.get("maxScanBytes") or 33554432)` was here, and `_config_rules`
    # accepts a non-negative integer - so `0` is legal and means "scan nothing on
    # first sight", the strictest value the user can write. Through `or` it became
    # 32 MiB, the most permissive one. The pair below is what tells the two versions
    # apart: the old expression answers 33554432 to BOTH of the first two cases.
    check("mc0 a configured 0 survives - the strictest setting is reachable",
          M._scan_cap({"maxScanBytes": 0}) == 0,
          repr(M._scan_cap({"maxScanBytes": 0})))
    check("mc1 ...while an ABSENT key still takes the default, which is the answer "
          "the old `or` gave to both and the reason zero was unreachable",
          M._scan_cap({}) == _config.DEFAULTS["usage"]["maxScanBytes"],
          repr(M._scan_cap({})))
    check("mc2 an explicit null is an absence too - a config that spells the key "
          "and leaves it empty is asking for the default, not for zero",
          M._scan_cap({"maxScanBytes": None})
          == _config.DEFAULTS["usage"]["maxScanBytes"])
    check("mc3 a configured number is passed through unchanged",
          M._scan_cap({"maxScanBytes": 1024}) == 1024)
    # Written as `... or True` first, which is a tautology - a case that cannot
    # fail, in a suite whose whole subject this week was checks that assert
    # nothing. The assertion is the absence of the literal, and it has to be able
    # to go red: putting `33554432` back into the hook is what fails it.
    check("mc4 the default is READ from _config.DEFAULTS and not re-spelled in the "
          "hook: the literal had three homes, and a second copy is how two of them "
          "come to disagree",
          "33554432" not in _harness.module_source(M),
          "the hook spells the default itself again")

    ul = M._load_ledger_lib()
    tmp = Path(tempfile.mkdtemp(prefix="meter-usage-selftest-"))
    prev_env = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
    try:
        (tmp / "docs" / "audit").mkdir(parents=True, exist_ok=True)
        (tmp / "docs" / "audit" / "audit-plan.json").write_text(json.dumps({
            "meta": {"version": 2},
            "phases": [{"id": "P1", "title": "Alpha",
                        "claim": {"sessionId": "sess-1"},
                        "tasks": [{"id": "P1.1", "status": "in_progress",
                                   "startedAt": "2026-08-06T07:00:00Z"}]}],
        }), encoding="utf-8")

        transcript = tmp / "sess-1.jsonl"

        def entry(mid, out_tokens):
            return json.dumps({
                "type": "assistant", "timestamp": "2026-08-06T07:20:10Z",
                "gitBranch": "audit/p1", "message": {
                    "id": mid, "model": "claude-opus-5",
                    "usage": {"input_tokens": 1, "output_tokens": out_tokens,
                              "cache_creation_input_tokens": 0,
                              "cache_read_input_tokens": 0}}}) + "\n"

        transcript.write_text(entry("m1", 100) + entry("m1", 100) + entry("m2", 50),
                              encoding="utf-8")
        payload = {"session_id": "sess-1", "cwd": str(tmp),
                   "transcript_path": str(transcript),
                   "hook_event_name": "Stop"}

        cfg = _config.load(tmp)
        ledger = str(_config.ledger_dir(tmp, cfg))

        n = M.meter(payload, ul=ul, cfg=cfg, root=tmp)
        check("a1 first scan writes rows", n > 0, "wrote %s" % n)
        rows = ul.read_ledger(ledger)
        t = ul.totals(rows)
        check("a2 repeated message.id counted once", t["out"] == 150,
              "got %s" % t["out"])
        check("a3 author recorded on every row",
              all(r.get("author") for r in rows))
        check("a4 attributed to the claiming phase",
              all(r.get("phaseId") == "P1" for r in rows))
        check("a5 cost stored at write time",
              all(isinstance(r.get("costUSD"), float) for r in rows))
        check("a6 no prompt content in any row",
              all(set(r).issubset({
                  "ts", "author", "sessionId", "agentId", "agentType", "phaseId",
                  "taskId", "attr", "model", "branch", "repo", "msgs", "costUSD",
                  "in", "out", "cacheW5m", "cacheW1h", "cacheR", "maxContext",
                  "rate", "rateEffectiveFrom", "rateAsOf", "rateSource",
                  "rateBasis", "unpriced"})
                  for r in rows))

        # (b) re-running the same event is a no-op — the cursor holds the offset
        n2 = M.meter(payload, ul=ul, cfg=cfg, root=tmp)
        check("b1 re-run writes nothing new", n2 == 0, "wrote %s" % n2)
        check("b2 ledger totals unchanged after re-run",
              ul.totals(ul.read_ledger(ledger))["out"] == 150)

        # (c) incremental append is picked up
        with open(transcript, "a", encoding="utf-8") as fh:
            fh.write(entry("m3", 7))
        M.meter(payload, ul=ul, cfg=cfg, root=tmp)
        check("c1 appended turn metered incrementally",
              ul.totals(ul.read_ledger(ledger))["out"] == 157)

        # c2: the CLI's own per-session figure is recorded by the meter run
        # itself, on the session's saved cursor - not left for a later
        # reader to dig out of a transcript that may have moved.
        with open(transcript, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "cost-state", "totalCostUSD": 4.5,
                                 "modelUsage": {"claude-opus-5[1m]": {
                                     "costUSD": 4.5}}}) + "\n")
        M.meter(payload, ul=ul, cfg=cfg, root=tmp)
        _c2 = ul.load_cursor(ledger, "sess-1").get("cliCost")
        check("c2 a meter run records the CLI's cost-state on the session's "
              "saved cursor (perModel keyed by base model): %r" % (_c2,),
              isinstance(_c2, dict) and _c2.get("totalCostUSD") == 4.5
              and _c2.get("perModel") == {"claude-opus-5": 4.5}, _c2)

        # (d) master switch
        off = _config.load(tmp)
        off["usage"] = dict(off["usage"], enabled=False)
        with open(transcript, "a", encoding="utf-8") as fh:
            fh.write(entry("m4", 1000))
        check("d1 disabled config meters nothing",
              M.meter(payload, ul=ul, cfg=off, root=tmp) == 0)

        # (e) degraded inputs must never raise and never write
        check("e1 missing transcript_path -> 0",
              M.meter({"session_id": "x", "cwd": str(tmp)}, ul=ul, cfg=cfg,
                      root=tmp) == 0)
        check("e2 nonexistent transcript -> 0",
              M.meter({"session_id": "x", "cwd": str(tmp),
                       "transcript_path": str(tmp / "gone.jsonl")},
                      ul=ul, cfg=cfg, root=tmp) == 0)
        check("e3 empty payload -> 0", M.meter({}, ul=ul, cfg=cfg, root=tmp) == 0)

        # (f) a missing manifest degrades to unattributed, still recorded
        bare = Path(tempfile.mkdtemp(prefix="meter-usage-bare-"))
        try:
            bare_tr = bare / "sess-2.jsonl"
            bare_tr.write_text(entry("z1", 42), encoding="utf-8")
            bare_cfg = _config.load(bare)
            wrote = M.meter({"session_id": "sess-2", "cwd": str(bare),
                             "transcript_path": str(bare_tr)},
                            ul=ul, cfg=bare_cfg, root=bare)
            bare_rows = ul.read_ledger(str(_config.ledger_dir(bare, bare_cfg)))
            check("f1 no manifest -> still metered", wrote > 0)
            check("f2 no manifest -> unattributed bucket",
                  bare_rows and all(r["attr"] == "unattributed" for r in bare_rows))
        finally:
            shutil.rmtree(bare, ignore_errors=True)

        # (g) authorMode none drops the author entirely
        anon_root = Path(tempfile.mkdtemp(prefix="meter-usage-anon-"))
        try:
            anon_tr = anon_root / "sess-3.jsonl"
            anon_tr.write_text(entry("y1", 5), encoding="utf-8")
            anon_cfg = _config.load(anon_root)
            anon_cfg["usage"] = dict(anon_cfg["usage"], authorMode="none")
            M.meter({"session_id": "sess-3", "cwd": str(anon_root),
                     "transcript_path": str(anon_tr)},
                    ul=ul, cfg=anon_cfg, root=anon_root)
            anon_rows = ul.read_ledger(str(_config.ledger_dir(anon_root, anon_cfg)))
            check("g1 authorMode=none records no author",
                  anon_rows and all(r.get("author") is None for r in anon_rows))
        finally:
            shutil.rmtree(anon_root, ignore_errors=True)

        # (mt) ONE RUN, ONE READ, ONE PRICING. A SessionEnd that both crosses
        # the outlier band and closes the session says two things off the same
        # ledger; each used to read it and price it again for itself. A
        # counting copy of the ledger library tells one pass from two.
        _mt_root = Path(tempfile.mkdtemp(prefix="meter-usage-once-"))
        try:
            def _mt_run(with_kept):
                """Meter one SessionEnd over a seeded ledger; -> (notices,
                read_ledger calls, priced_at_read calls)."""
                proj = _mt_root / ("kept" if with_kept else "clean")
                (proj / "docs" / "audit").mkdir(parents=True, exist_ok=True)
                (proj / "docs" / "audit" / "audit-plan.json").write_text(
                    json.dumps({"meta": {"version": 2}, "phases": [{
                        "id": "P1", "title": "Alpha",
                        "claim": {"sessionId": "sess-mt"},
                        "tasks": [{"id": "T%d" % i, "status": "done"}
                                  for i in range(5)]
                        + [{"id": "P1.HOT", "status": "in_progress",
                            "startedAt": "2026-08-06T07:00:00Z"}]}]}),
                    encoding="utf-8")
                mcfg = _config.load(proj)
                seed = [{"ts": "2026-08-0%dT10" % (i + 1), "taskId": "T%d" % i,
                         "sessionId": "old", "model": "claude-opus-5",
                         "costUSD": 1.0 + i, "msgs": 1, "in": _in_for(1.0 + i),
                         "out": 0, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 0}
                        for i in range(5)]
                seed.append(dict(seed[0], taskId="P1.HOT", sessionId="sess-mt",
                                 costUSD=90.0, **{"in": _in_for(90.0)}))
                if with_kept:
                    # No token fields: it cannot be priced again, so it keeps
                    # the figure stored when it was written.
                    seed.append({"ts": "2026-08-06T07:10", "taskId": "P1.HOT",
                                 "sessionId": "sess-mt", "msgs": 1,
                                 "costUSD": 3.0})
                ul.append_rows(str(_config.ledger_dir(proj, mcfg)), seed)
                tr = proj / "sess-mt.jsonl"
                tr.write_text(entry("mt1", 40), encoding="utf-8")
                calls = {"read_ledger": 0, "priced_at_read": 0}

                def counted(name):
                    real = getattr(ul, name)

                    def call(*a, **kw):
                        calls[name] += 1
                        return real(*a, **kw)
                    return call
                spy = type(ul)("usage_ledger_spy")
                spy.__dict__.update(ul.__dict__)
                spy.read_ledger = counted("read_ledger")
                spy.priced_at_read = counted("priced_at_read")
                out = []
                M.meter({"session_id": "sess-mt", "cwd": str(proj),
                         "transcript_path": str(tr),
                         "hook_event_name": "SessionEnd"},
                        ul=spy, cfg=mcfg, root=proj, notices=out)
                return out, calls["read_ledger"], calls["priced_at_read"]

            _mt_notes, _mt_reads, _mt_prices = _mt_run(True)
            check("mt1 one meter run that says both things reads the ledger "
                  "once and prices it once (notes %r, reads %d, pricings %d)"
                  % (_mt_notes, _mt_reads, _mt_prices),
                  len(_mt_notes) == 2 and _mt_reads == 1 and _mt_prices == 1)
            _mt_adv = [n for n in _mt_notes if "not a gate" in n]
            _mt_sum = [n for n in _mt_notes if "this session:" in n]
            check("mt2 the outlier advisory names the ledger row that kept the "
                  "figure stored when written: %r" % (_mt_adv,),
                  len(_mt_adv) == 1 and "1 ledger row(s) keep the cost stored "
                  "when written" in _mt_adv[0])
            check("mt3 the session line names its row that kept the figure "
                  "stored when written: %r" % (_mt_sum,),
                  len(_mt_sum) == 1 and "1 row(s) at the cost stored when "
                  "written" in _mt_sum[0])
            # The second direction: a ledger every row of which was priced
            # again says nothing about stored figures - the clause is not
            # unconditional.
            _mt_clean, _r, _p = _mt_run(False)
            check("mt4 ...and neither note mentions a stored figure when every "
                  "row was priced again: %r" % (_mt_clean,),
                  len(_mt_clean) == 2
                  and not any("stored when written" in n for n in _mt_clean))
        finally:
            shutil.rmtree(_mt_root, ignore_errors=True)

        # (h) the outlier advisory — the only thing this hook ever says out loud.
        # Driven through `advise` directly so the bands are exact rather than
        # whatever a synthetic transcript happens to price out to.
        def band_man(n_done):
            return {"phases": [{"id": "P1", "tasks":
                    [{"id": "T%d" % i, "status": "done"} for i in range(n_done)]
                    + [{"id": "HOT", "status": "in_progress"}]}]}

        adv_root = Path(tempfile.mkdtemp(prefix="meter-usage-adv-"))
        try:
            adv_led = str(adv_root / "usage")
            # five cheap completed tasks clear the gate; HOT is far past p90
            # Every row's tokens are what the shipped table charges its stored
            # figure for (opus-5 input: $5 per million), since the advisory
            # prices them again at read time.
            cheap = [{"ts": "2026-08-0%dT10" % (i + 1), "taskId": "T%d" % i,
                      "model": "claude-opus-5", "costUSD": 1.0 + i, "msgs": 1,
                      "in": _in_for(1.0 + i), "out": 0, "cacheW5m": 0,
                      "cacheW1h": 0, "cacheR": 0}
                     for i in range(5)]
            hot = dict(cheap[0], taskId="HOT", costUSD=90.0, ts="2026-08-07T10",
                       **{"in": _in_for(90.0)})
            ul.append_rows(adv_led, cheap + [hot])

            cur = {}
            msg = M.advise(ul, _ld(adv_led), band_man(5), {"showCost": True}, cur, [hot])
            check("h1 an outlier task is called out, with the threshold stated",
                  msg and "HOT" in msg and "$90.00" in msg and "p90" in msg, msg)
            check("h2 the advisory says it is advice, not a gate",
                  msg and "not a gate" in msg and "nothing is blocked" in msg)
            check("h3 the warned task is recorded on the cursor",
                  cur.get("warnedTasks") == ["HOT"])
            # A warning that repeats every turn for the rest of a long task is a
            # warning nobody reads.
            again = M.advise(ul, _ld(adv_led), band_man(5), {"showCost": True}, cur, [hot])
            check("h4 it fires ONCE per task, not on every Stop", again is None)

            # A cheap task must never trip it.
            quiet = M.advise(ul, _ld(adv_led), band_man(5), {"showCost": True}, {},
                             [cheap[0]])
            check("h5 a typical task says nothing", quiet is None)

            # Below the gate there are no bands, so there is nothing to be past.
            few_led = str(adv_root / "few")
            ul.append_rows(few_led, [cheap[0], hot])
            check("h6 below the sample gate the advisory is silent",
                  M.advise(ul, _ld(few_led), band_man(1), {"showCost": True}, {}, [hot])
                  is None)

            # showCost=false must not leak a dollar figure.
            nc = M.advise(ul, _ld(adv_led), band_man(5), {"showCost": False}, {}, [hot])
            check("h7 showCost=false states a multiple, never a dollar amount",
                  nc and "$" not in nc and "x past" in nc, nc)

            # Rows with no task cannot be attributed to one.
            check("h8 spend with no task in flight says nothing",
                  M.advise(ul, _ld(adv_led), band_man(5), {"showCost": True}, {},
                           [dict(hot, taskId=None)]) is None
                  and M.advise(ul, _ld(adv_led), band_man(5), {"showCost": True},
                               {}, []) is None)

            # A garbled cursor must degrade, not raise — it is user-writable state.
            check("h9 a corrupt warnedTasks value is ignored, not fatal",
                  M.advise(ul, _ld(adv_led), band_man(5), {"showCost": True},
                           {"warnedTasks": "nonsense"}, [hot]) is not None)

            # (ab) the ABSOLUTE basis has no completed-task sample at all - a
            # configured threshold is an opinion the user already holds, and
            # reads no task's history. So a kept row sitting on some OTHER
            # task in the ledger must not inflate this advisory's count: only
            # the warned task's own rows are in scope here, never the whole
            # ledger's.
            ab_led = str(adv_root / "absolute")
            ab_hot = dict(cheap[0], taskId="HOT2", costUSD=60.0,
                          ts="2026-08-08T10", **{"in": _in_for(60.0)})
            ab_other_kept = {"ts": "2026-08-08T11", "taskId": "OTHER",
                             "msgs": 1, "costUSD": 9.0}
            ul.append_rows(ab_led, [ab_hot, ab_other_kept])
            ab_man = {"phases": [{"id": "P1", "tasks": [
                {"id": "HOT2", "status": "in_progress"},
                {"id": "OTHER", "status": "in_progress"}]}]}
            ab_cfg = {"showCost": True, "bands": {"highUSD": 10, "outlierUSD": 50}}
            ab_msg = M.advise(ul, _ld(ab_led), ab_man, ab_cfg, {}, [ab_hot])
            check("ab1 an absolute-band outlier is still called out",
                  ab_msg and "HOT2" in ab_msg and "$60.00" in ab_msg, ab_msg)
            check("ab2 a kept row on a DIFFERENT task does not inflate the "
                  "count on the absolute basis - there is no completed-task "
                  "sample for it to ride in on",
                  ab_msg and "keep the cost stored when written" not in ab_msg,
                  ab_msg)

            # An outlier task's cost has two causes with OPPOSITE repairs, and
            # the advisory has to say which: HOT above is dominated by NEW
            # tokens (in=1, cacheR=0 on every row), so it keeps the original
            # "split or re-scope" wording. HOT2 is the other shape — same
            # cost, dominated by RE-READS — and must get the other repair.
            def band_man2(n_done):
                return {"phases": [{"id": "P1", "tasks":
                        [{"id": "T%d" % i, "status": "done"}
                         for i in range(n_done)]
                        + [{"id": "HOT2", "status": "in_progress"}]}]}

            # Re-reads at opus-5's $0.50 per million: 180M of them cost $90.
            hot2 = dict(cheap[0], taskId="HOT2", costUSD=90.0,
                       ts="2026-08-07T10", **{"in": 1, "cacheR": 180000000})
            ul.append_rows(adv_led, [hot2])
            msg2 = M.advise(ul, _ld(adv_led), band_man2(5), {"showCost": True}, {},
                            [hot2])
            check("h10 a task whose cost is dominated by RE-READS gets the "
                  "opposite repair - hand it to a fresh executor - never the "
                  "'split or re-scope' wording an equally expensive but "
                  "NEW-work-dominated task (HOT, above) still gets: %r"
                  % (msg2,),
                  msg2 and "HOT2" in msg2 and "fresh executor" in msg2
                  and "splitting it or re-scoping" not in msg2)
            check("h11 ...and the ORIGINAL wording is untouched for the "
                  "new-work-dominated case - h1's message never mentions a "
                  "fresh executor",
                  msg and "fresh executor" not in msg
                  and "splitting it or re-scoping" in msg)

            # (i) session summary — said once at the end, in the place the work
            # happened, and silent when the session did nothing.
            sess_led = str(adv_root / "sess")
            ul.append_rows(sess_led, [
                dict(cheap[0], sessionId="S1", taskId="T1", costUSD=2.5,
                     **{"in": _in_for(2.5)}),
                dict(cheap[1], sessionId="S1", taskId="T2", costUSD=1.5,
                     **{"in": _in_for(1.5)}),
                dict(cheap[2], sessionId="OTHER", taskId="T9", costUSD=99.0,
                     **{"in": _in_for(99.0)})])
            summ = M.session_summary(ul, _ld(sess_led), {"showCost": True}, "S1")
            check("i1 the summary covers only THIS session", summ
                  and "~$4.00" in summ and "T1, T2" in summ and "99" not in summ,
                  summ)
            check("i2 tokens are compact, messages keep their separators",
                  summ and "tokens" in summ and "$" in summ, summ)
            check("i3 a session that recorded nothing says nothing",
                  M.session_summary(ul, _ld(sess_led), {"showCost": True}, "NOPE")
                  is None)
            check("i4 showCost=false drops the dollar figure entirely",
                  "$" not in (M.session_summary(
                      ul, _ld(sess_led), {"showCost": False}, "S1") or "$"))
            # (rt) A ledger stored at another table: both messages print what
            # the resolved table charges for the tokens, never the stored figure.
            rt_led = str(adv_root / "rt")
            ul.append_rows(rt_led, [dict(r, costUSD=r["costUSD"] * 7)
                                    for r in cheap + [hot]] + [
                dict(cheap[0], sessionId="RT", taskId="T0", costUSD=50.0,
                     **{"in": _in_for(1.25)})])
            rt_msg = M.advise(ul, _ld(rt_led), band_man(5), {"showCost": True}, {},
                              [hot])
            check("rt1 the outlier advisory names the resolved table's figure "
                  "for the task, not the one stored at another table: %r"
                  % (rt_msg,),
                  rt_msg and "$90.00" in rt_msg and "$630.00" not in rt_msg)
            rt_sum = M.session_summary(ul, _ld(rt_led), {"showCost": True}, "RT")
            check("rt2 the session line prices its rows at the resolved table "
                  "too: %r" % (rt_sum,),
                  rt_sum and "~$1.25" in rt_sum and "$50" not in rt_sum)
            # The second direction: a row with no token fields cannot be priced
            # again, so the line keeps its stored figure rather than a zero.
            ul.append_rows(rt_led, [
                {"ts": "2026-08-01T10", "sessionId": "RT2", "taskId": "T0",
                 "msgs": 1, "costUSD": 3.0},
                dict(cheap[0], sessionId="RT2", taskId="T0", costUSD=40.0,
                     **{"in": _in_for(1.0)})])
            rt_kept = M.session_summary(ul, _ld(rt_led), {"showCost": True}, "RT2")
            check("rt3 ...while a row with no token fields keeps the figure "
                  "stored when written, beside the priced row's 1.00: %r"
                  % (rt_kept,),
                  rt_kept and "~$4.00" in rt_kept)
            # A kept row recorded under some OTHER session must not inflate
            # THIS session's own kept-row count - `session_summary` already
            # scopes to `mine` before counting, so this locks that in rather
            # than fixing anything.
            ul.append_rows(rt_led, [
                {"ts": "2026-08-02T10", "sessionId": "ANOTHER", "taskId": "T0",
                 "msgs": 1, "costUSD": 77.0}])
            rt_scoped = M.session_summary(ul, _ld(rt_led), {"showCost": True},
                                          "RT2")
            check("rt4 a kept row under a DIFFERENT session does not inflate "
                  "this session's own kept-row count: %r" % (rt_scoped,),
                  rt_scoped
                  and "1 row(s) at the cost stored when written" in rt_scoped)
            check("i5 the compact formatter matches the other surfaces",
                  M._compact(3_230_000) == "3.2M" and M._compact(942) == "942"
                  and M._compact(2_000_000_000) == "2.0B")
        finally:
            shutil.rmtree(adv_root, ignore_errors=True)

        # (tf) SPEND IS ATTRIBUTED BY THE PLAN OF THE TREE THE SESSION IS IN.
        # The claim that names this session sits in the WORKTREE's manifest -
        # the orchestrator stamps it where the phase runs - so reading the main
        # checkout's copy left the whole phase's spend `unattributed`. The
        # ledger stays with the project: it is this machine's record of the
        # session, not a file of either tree.
        _tf_ok, _tf = _harness.attempt(_harness.worktree_pair, "meter-wt-")
        if not _tf_ok:
            check("tf0 the worktree fixture builds (%s)" % (_tf,), False)
        else:
            _tf_man = os.path.join(_tf["wt"], _tf["manifest_rel"])
            with open(_tf_man, "r", encoding="utf-8") as fh:
                _tf_doc = json.load(fh)
            for _ph in _tf_doc["phases"]:
                if _ph["id"] == "P48":
                    _ph["claim"] = {"sessionId": "sess-tf"}
                    _ph["tasks"][0]["startedAt"] = "2026-08-06T07:00:00Z"
            with open(_tf_man, "w", encoding="utf-8") as fh:
                json.dump(_tf_doc, fh)
            _tf_tr = Path(_tf["root"]) / "sess-tf.jsonl"
            _tf_tr.write_text(entry("w1", 11), encoding="utf-8")
            os.environ["CLAUDE_PROJECT_DIR"] = _tf["main"]
            try:
                _ok, _n = _harness.attempt(
                    M.meter, {"session_id": "sess-tf", "cwd": _tf["wt"],
                              "transcript_path": str(_tf_tr),
                              "hook_event_name": "Stop"}, ul=ul)
            finally:
                os.environ["CLAUDE_PROJECT_DIR"] = str(tmp)
            _tf_cfg = _config.load(Path(_tf["main"]))
            _tf_rows = ul.read_ledger(
                str(_config.ledger_dir(Path(_tf["main"]), _tf_cfg)))
            check("tf1 a session standing in a linked worktree is attributed "
                  "to the phase the WORKTREE's plan says it claimed",
                  _ok and _n and _tf_rows
                  and all(r.get("phaseId") == "P48" for r in _tf_rows),
                  repr((_n, [(r.get("phaseId"), r.get("attr"))
                             for r in _tf_rows])))
            check("tf2 ...and the ledger is the PROJECT's - nothing was written "
                  "into the worktree", not os.path.exists(os.path.join(
                      _tf["wt"], str(_config.usage_cfg(_tf_cfg)["ledgerDir"]))))

        # (ss) SessionStart: says ONE thing, and only when there is something
        # to act on - never silent and spurious, never silent when it should
        # not be. Each case gets its OWN project directory: the function
        # discovers "the previous session" as the most recently modified
        # sibling transcript, so two cases sharing one directory would have
        # the later case's file win every earlier one's lookup.
        ss_root = Path(tempfile.mkdtemp(prefix="meter-usage-sessionstart-"))
        try:
            (ss_root / "docs" / "audit").mkdir(parents=True, exist_ok=True)
            (ss_root / "docs" / "audit" / "audit-plan.json").write_text(
                json.dumps({"meta": {"version": 2}, "phases": []}),
                encoding="utf-8")
            ss_cfg = _config.load(ss_root)

            def _ss_case(name):
                """A fresh project dir for one (previous, new) session pair,
                and the SessionStart payload naming a new session that has
                not written anything into it yet."""
                proj = ss_root / "projects" / ("-ss-" + name)
                proj.mkdir(parents=True, exist_ok=True)
                prev_id = name + "-prev-1111-2222-333333333333"
                payload = {"session_id": name + "-new", "cwd": str(ss_root),
                           "hook_event_name": "SessionStart",
                           "transcript_path": str(proj / (name + "-new.jsonl"))}
                return proj, prev_id, payload

            # ss1: an unpriced model - the previous session's last assistant
            # turn names a model this project's table carries no row for.
            proj1, prev1, payload1 = _ss_case("unpriced")
            (proj1 / (prev1 + ".jsonl")).write_text(
                json.dumps({"type": "assistant", "message": {
                    "model": "some-future-model-nobody-priced",
                    "usage": {"input_tokens": 1, "output_tokens": 1}}}) + "\n",
                encoding="utf-8")
            msg = M.session_start_check(payload1, ul=ul, cfg=ss_cfg, root=ss_root)
            check("ss1 an unpriced model names itself and the config remedy, "
                  "in exactly one line: %r" % (msg,),
                  msg and "some-future-model-nobody-priced" in msg
                  and "usage.pricing" in msg and "\n" not in msg, msg)

            # ss1b: the host's synthetic turn is not a model with a price, so
            # it is never named; ss1 above is the other direction (a real
            # unknown id still is), which an always-silent check would fail.
            proj1b, prev1b, payload1b = _ss_case("synthetic")
            (proj1b / (prev1b + ".jsonl")).write_text(
                json.dumps({"type": "assistant", "message": {
                    "model": "<synthetic>",
                    "usage": {"input_tokens": 1, "output_tokens": 1}}}) + "\n",
                encoding="utf-8")
            msg1b = M.session_start_check(payload1b, ul=ul, cfg=ss_cfg,
                                          root=ss_root)
            check("ss1b a previous session whose last model id is <synthetic> "
                  "prints no unpriced-model notice, and one whose id is an "
                  "unknown real model still does: %r / %r" % (msg1b, msg),
                  msg1b is None and msg and "some-future-model-nobody-priced"
                  in msg, msg1b)

            # ss2: a priced model with no cost-state at all - silent.
            proj2, prev2, payload2 = _ss_case("quiet")
            (proj2 / (prev2 + ".jsonl")).write_text(
                json.dumps({"type": "assistant", "message": {
                    "model": "claude-opus-5",
                    "usage": {"input_tokens": 1, "output_tokens": 1}}}) + "\n",
                encoding="utf-8")
            msg2 = M.session_start_check(payload2, ul=ul, cfg=ss_cfg, root=ss_root)
            check("ss2 a priced model with no recorded cost-state says "
                  "nothing at all", msg2 is None, msg2)

            # ss3: a GENUINE cli-vs-plugin divergence beyond the tolerance -
            # independently confirmed via usage_ledger.cli_cost_divergences
            # on these exact rows, so this is not silent because the fixture
            # failed to diverge - still produces no line from
            # session_start_check. That second check was built and then
            # measured offline against two real projects' recorded
            # transcripts: most of the (model, session) pairs that diverged
            # this way had a CLI/plugin ratio that varied session to session
            # rather than holding to one constant factor, which a single
            # mispriced rate cannot produce - the shape
            # `usage_ledger.read_cost_state`'s own docstring already
            # documents (compaction trimming the retained transcript, or a
            # subagent spending outside it). So the check stays unwired
            # rather than shipped unreliable; see `session_start_check`'s
            # docstring and the task's return for the measurement.
            proj3, prev3, payload3 = _ss_case("divergent")
            (proj3 / (prev3 + ".jsonl")).write_text(
                json.dumps({"type": "assistant", "message": {
                    "model": "claude-opus-5",
                    "usage": {"input_tokens": 1, "output_tokens": 1}}}) + "\n"
                + json.dumps({"type": "cost-state", "totalCostUSD": 99.0,
                              "modelUsage": {"claude-opus-5": {
                                  "costUSD": 99.0}}}) + "\n",
                encoding="utf-8")
            _ss3_rows = [{"sessionId": prev3, "model": "claude-opus-5",
                         "costUSD": 1.0}]
            _ss3_cost_state = ul.read_cost_state(str(proj3 / (prev3 + ".jsonl")))
            _ss3_divergence = ul.cli_cost_divergences(_ss3_rows, _ss3_cost_state)
            check("ss3a the fixture really does diverge beyond the tolerance "
                  "- a positive control, so ss3b's silence is not an accident "
                  "of a fixture that never disagreed: %r" % (_ss3_divergence,),
                  _ss3_divergence
                  and _ss3_divergence["claude-opus-5"]["cliCostUSD"] == 99.0
                  and _ss3_divergence["claude-opus-5"]["pluginCostUSD"] == 1.0)
            msg3 = M.session_start_check(payload3, ul=ul, cfg=ss_cfg, root=ss_root)
            check("ss3b session_start_check stays silent on that same "
                  "divergence - the cost-state check is measured but "
                  "intentionally unwired", msg3 is None, msg3)

            # ss4: no previous session exists yet (the first ever opened in a
            # project directory) - nothing to compare against, silent.
            proj4, _prev4, payload4 = _ss_case("first-ever")
            msg4 = M.session_start_check(payload4, ul=ul, cfg=ss_cfg, root=ss_root)
            check("ss4 no previous session to compare against stays silent",
                  msg4 is None, msg4)

            # ss5: fails open - a previous transcript that cannot be opened
            # (a path that is a directory, not a file) prints nothing and
            # never raises; no network call is made anywhere in this path.
            proj5, prev5, payload5 = _ss_case("unreadable-transcript")
            (proj5 / (prev5 + ".jsonl")).mkdir()
            msg5 = M.session_start_check(payload5, ul=ul, cfg=ss_cfg, root=ss_root)
            check("ss5 a previous transcript that cannot be opened fails "
                  "open", msg5 is None, msg5)

            # ss6..ss10: the payload's own `model` is the NEW session's model
            # and wins whenever it is present; the previous session's last
            # model is read only when the payload names none, and says so.
            def _prev_turn(proj, prev_id, model):
                (proj / (prev_id + ".jsonl")).write_text(
                    json.dumps({"type": "assistant", "message": {
                        "model": model,
                        "usage": {"input_tokens": 1, "output_tokens": 1}}})
                    + "\n", encoding="utf-8")

            # ss6: the payload's model is unpriced while the previous
            # session's is priced - the old reading (previous only) is silent.
            proj6, prev6, payload6 = _ss_case("payload-unpriced")
            _prev_turn(proj6, prev6, "claude-opus-5")
            payload6 = dict(payload6, source="startup",
                            model="brand-new-model-nobody-priced")
            msg6 = M.session_start_check(payload6, ul=ul, cfg=ss_cfg, root=ss_root)
            check("ss6 a SessionStart payload naming an unpriced model is read "
                  "as THIS session's model and named, in one line: %r" % (msg6,),
                  bool(msg6) and "brand-new-model-nobody-priced" in msg6
                  and "this session's model" in msg6
                  and "previous" not in msg6 and "\n" not in msg6, msg6)

            # ss7: the payload's model is priced while the previous session's
            # is not - the payload wins, so nothing is said.
            proj7, prev7, payload7 = _ss_case("payload-priced")
            _prev_turn(proj7, prev7, "some-other-model-nobody-priced")
            payload7 = dict(payload7, source="startup", model="claude-opus-5")
            msg7 = M.session_start_check(payload7, ul=ul, cfg=ss_cfg, root=ss_root)
            check("ss7 a payload naming a priced model stays silent even when "
                  "the previous session's model is unpriced", msg7 is None, msg7)

            # ss8: no model in the payload - the previous session's model is
            # read as a LABELLED fallback. Same model id as ss1 on purpose: a
            # dedupe keyed on the model alone would silence this one.
            proj8, prev8, payload8 = _ss_case("payload-no-model")
            _prev_turn(proj8, prev8, "some-future-model-nobody-priced")
            msg8 = M.session_start_check(payload8, ul=ul, cfg=ss_cfg, root=ss_root)
            check("ss8 a payload carrying no model falls back to the previous "
                  "session's model and labels it a fallback: %r" % (msg8,),
                  bool(msg8) and "some-future-model-nobody-priced" in msg8
                  and "previous session" in msg8 and "fallback" in msg8
                  and "\n" not in msg8, msg8)

            # ss9: the same session starting again (a compact, a resume) with
            # the same model says nothing the second time; a different
            # unpriced model in that session still speaks (the other
            # direction - a dedupe keyed on the session alone would fail it).
            msg9 = M.session_start_check(dict(payload6, source="compact"),
                                         ul=ul, cfg=ss_cfg, root=ss_root)
            msg9b = M.session_start_check(
                dict(payload6, source="resume", model="yet-another-unpriced-one"),
                ul=ul, cfg=ss_cfg, root=ss_root)
            check("ss9 one line per (session, model): a compact of the same "
                  "session is silent, a new unpriced model in it is not: "
                  "%r / %r" % (msg9, msg9b),
                  msg9 is None and bool(msg9b)
                  and "yet-another-unpriced-one" in msg9b, (msg9, msg9b))

            # ss10: the fallback dedupes per (previous session, model) - a
            # second new session after the same previous one is silent.
            payload10 = dict(payload8, session_id="payload-no-model-new-2",
                             transcript_path=str(
                                 proj8 / "payload-no-model-new-2.jsonl"))
            msg10 = M.session_start_check(payload10, ul=ul, cfg=ss_cfg,
                                          root=ss_root)
            check("ss10 the fallback line is said once per (previous session, "
                  "model), not again for the next session started after it",
                  msg10 is None, msg10)
        finally:
            shutil.rmtree(ss_root, ignore_errors=True)
    finally:
        if prev_env is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = prev_env
        shutil.rmtree(tmp, ignore_errors=True)


# --- sw: the session-start sweep -----------------------------------------------
_SW_LIVE, _SW_GONE, _SW_PEER = ("live-0001", "gone-0002", "peer-0003")


def _sw_names(sid):
    """One file under each of the plugin's own per-session state names for
    `sid` - its subagents' keys and a pre-image slot included."""
    return ["plan-gate-%s.json" % sid, "tdd-reminder-%s.json" % sid,
            "bash-writes-%s.json" % sid, "bash-writes-plugin-%s.json" % sid,
            "running-plugin-%s.json" % sid, "call-start-%s.json" % sid,
            "call-start-%s-a1b2c3.json" % sid, "owner-note-%s.json" % sid,
            "journal-preimage-%s.0123456789ab.json" % sid,
            "journal-preimage-%s-a1b2c3.ba9876543210.json" % sid,
            "journal-preimage-%s.%s.json" % (sid, _config.CONFIG_PREIMAGE_DIGEST)]


def _sw_peer_kept_when_off(name):
    """A running peer's file the sweep keeps while calls are not recorded:
    everything but its pre-images, and of those its config slot, which its
    Post pass may still read to write the last will."""
    return (not name.startswith("journal-preimage-")
            or name.endswith(".%s.json" % _config.CONFIG_PREIMAGE_DIGEST))


# Names the sweep must leave whoever they seem to belong to: a name that is not
# the plugin's own, an ended id's longer neighbour, a non-json file, and a file
# inside a directory of the state tree.
_SW_FOREIGN = ["release-bypass-%s.json" % _SW_GONE, "notes-%s.json" % _SW_GONE,
               "writer-token.json", "plan-gate-%s9.json" % _SW_GONE,
               "plan-gate-%s.txt" % _SW_GONE, "plan-gate-no-session.json",
               os.path.join("briefs", "plan-gate-%s.json" % _SW_GONE)]


def _sw_project(root, name, config=None):
    proj = os.path.join(root, name)
    state = os.path.join(proj, ".claude", "state")
    os.makedirs(os.path.join(state, "briefs"))
    if config is not None:
        with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(config, fh)
    for sid in (_SW_LIVE, _SW_GONE, _SW_PEER):
        for name_ in _sw_names(sid):
            with open(os.path.join(state, name_), "w", encoding="utf-8") as fh:
                fh.write("{}")
    for name_ in _SW_FOREIGN:
        with open(os.path.join(state, name_), "w", encoding="utf-8") as fh:
            fh.write("{}")
    return proj, state


def _sw_main(proj, event, sid):
    """Drive the hook's own `main()` with one payload; -> what it printed."""
    import io
    real_in, real_out = sys.stdin, sys.stdout
    prev = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = proj
    cap = io.StringIO()
    try:
        sys.stdin = io.StringIO(json.dumps({
            "hook_event_name": event, "session_id": sid, "cwd": proj,
            "source": "startup", "reason": "other"}))
        sys.stdout = cap
        try:
            M.main()
        except SystemExit:
            pass
    finally:
        sys.stdin, sys.stdout = real_in, real_out
        if prev is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = prev
    return cap.getvalue()


def _sw_left(state):
    out = []
    for base, _dirs, files in os.walk(state):
        out.extend(os.path.relpath(os.path.join(base, f), state) for f in files)
    return sorted(n for n in out if n != ".gitignore")


def _sweep_cases(check):
    """A session's end is recorded by the hook at SessionEnd; the next
    SessionStart removes that session's state and every pre-image no call can
    read, and keeps the live session's. Nothing outside the plugin's own
    per-session names is touched, and the usage meter's cursors, which live
    outside the state directory, are not in its reach."""
    root = tempfile.mkdtemp(prefix="meter-sweep-")
    try:
        proj, state = _sw_project(root, "default")
        cursor = os.path.join(str(_config.ledger_dir(
            Path(proj), _config.load(proj))), ".cursors", "%s.json" % _SW_GONE)
        os.makedirs(os.path.dirname(cursor))
        with open(cursor, "w", encoding="utf-8") as fh:
            fh.write("{}")
        ended_out = _sw_main(proj, "SessionEnd", _SW_GONE)
        started_out = _sw_main(proj, "SessionStart", _SW_LIVE)
        want = sorted(
            _sw_names(_SW_LIVE)
            + [n for n in _sw_names(_SW_PEER) if _sw_peer_kept_when_off(n)]
            + _SW_FOREIGN)
        left = _sw_left(state)
        check("sw1 under the default configuration the session-start sweep "
              "removes every state file of a session whose end was recorded "
              "and every pre-image but the live session's and a running "
              "peer's config slot, keeps the live session's files and a "
              "running peer's, and removes no name "
              "that is not the plugin's own (extra %r, missing %r)"
              % (sorted(set(left) - set(want)), sorted(set(want) - set(left))),
              left == want)
        check("sw2 ...the meter's cursor for the ended session, outside the "
              "state directory, is untouched, and neither event printed a "
              "word: %r / %r" % (ended_out, started_out),
              os.path.isfile(cursor) and ended_out == "" and started_out == "")

        # The second direction: with the per-call recorder on, a running
        # peer's pre-image is its next diff's baseline and stays.
        proj_on, state_on = _sw_project(root, "on",
                                        {"journal": {"enabled": True}})
        _sw_main(proj_on, "SessionEnd", _SW_GONE)
        _sw_main(proj_on, "SessionStart", _SW_LIVE)
        want_on = sorted(_sw_names(_SW_LIVE) + _sw_names(_SW_PEER)
                         + _SW_FOREIGN)
        left_on = _sw_left(state_on)
        check("sw3 with journal.enabled true the ended session's files still "
              "go, and a running peer keeps its pre-image (extra %r, "
              "missing %r)" % (sorted(set(left_on) - set(want_on)),
                               sorted(set(want_on) - set(left_on))),
              left_on == want_on)

        # A resumed session starts under the id whose end was recorded: it is
        # the live one again and keeps everything.
        proj_re, state_re = _sw_project(root, "resumed")
        _sw_main(proj_re, "SessionEnd", _SW_LIVE)
        _sw_main(proj_re, "SessionStart", _SW_LIVE)
        # ...and stays live: a session started beside it later must not read
        # the end recorded before the resume.
        _sw_main(proj_re, "SessionStart", "later-0004")
        left_re = _sw_left(state_re)
        kept = [n for n in _sw_names(_SW_LIVE)
                if not n.startswith("journal-preimage-")]
        check("sw4 a session resumed under the id whose end was recorded is "
              "the live session again and keeps its state, also through the "
              "next session's start: missing %r"
              % (sorted(set(kept) - set(left_re)),),
              set(kept).issubset(left_re))

        # A resume AFTER another session started: that start read the end
        # marker and removed the ended session's state, so the resumed
        # session begins with none - a fresh session's view - and its own
        # start clears nothing of anyone else's.
        proj_rr, state_rr = _sw_project(root, "resumed-late")
        _sw_main(proj_rr, "SessionEnd", _SW_GONE)
        _sw_main(proj_rr, "SessionStart", _SW_LIVE)
        before = _sw_left(state_rr)
        resumed_out = _sw_main(proj_rr, "SessionStart", _SW_GONE)
        after = _sw_left(state_rr)
        gone_left = [n for n in after if _SW_GONE in n
                     and n not in _SW_FOREIGN]
        removed = sorted(set(before) - set(after))
        # The session that started in between is a running peer now, so of
        # its files the resumed start takes only what sw1 takes of a peer's.
        peer_taken = sorted(n for n in _sw_names(_SW_LIVE)
                            if not _sw_peer_kept_when_off(n))
        check("sw6 a session resumed after another session's start finds its "
              "state already removed and starts without it, and its own start "
              "removes only the pre-images sw1 removes of a running peer: "
              "left of it %r, removed %r" % (gone_left, removed),
              gone_left == [] and removed == peer_taken
              and set(after) <= set(before) and resumed_out == "")

        # The peer that DID record calls when its edit began: its Pre pass
        # ran with journal.enabled true and cached the config, the edit then
        # deleted the key, and a session started before its Post pass. The
        # sweep reads the config as it now stands - unset - and the Post
        # reads the cached config to write the last will.
        jw = _loader.load(os.path.join(_harness.HOOKS_DIR, "journal-writes.py"),
                          modname="journal_writes_for_sw5", cache=False)
        proj_f = os.path.join(root, "flip")
        os.makedirs(os.path.join(proj_f, ".claude"))
        cfg_f = os.path.join(proj_f, _config.CONFIG_REL)
        with open(cfg_f, "w", encoding="utf-8") as fh:
            json.dump({"journal": {"enabled": True}}, fh)
        edit = {"tool_name": "Edit", "session_id": _SW_PEER, "cwd": proj_f,
                "tool_input": {"file_path": _config.CONFIG_REL,
                               "old_string": "x", "new_string": "y"}}
        slot = jw.pre_cache(edit, cfg=_config.load(proj_f), root=proj_f)
        with open(cfg_f, "w", encoding="utf-8") as fh:
            json.dump({}, fh)
        swept = _sw_main(proj_f, "SessionStart", _SW_LIVE)
        rows = jw.post_entries(edit, cfg=_config.load(proj_f), root=proj_f)
        check("sw5 a running peer whose edit began with journal.enabled true "
              "and turned it off keeps its config pre-image through another "
              "session's start, so its Post pass still writes the last will: "
              "slot %r kept %r, rows %r"
              % (slot and os.path.basename(slot),
                 bool(slot) and os.path.isfile(slot), rows),
              bool(slot) and os.path.isfile(slot) and swept == ""
              and [r.get("summary") for r in rows]
              == ["journal.enabled true->unset"])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _subject_cases(check):
    """A runner-started session's spend lands on the task or phase it was
    started for, which the runner names in the environment."""
    ul = M._load_ledger_lib()
    name = _config.SESSION_SUBJECT_ENV
    held = os.environ.get(name)
    tmp = Path(tempfile.mkdtemp(prefix="meter-usage-subject-"))
    try:
        (tmp / "docs" / "audit").mkdir(parents=True)
        (tmp / "docs" / "audit" / "audit-plan.json").write_text(json.dumps({
            "meta": {"version": 2},
            "phases": [{"id": "P1", "title": "Alpha",
                        "tasks": [{"id": "P1.2", "status": "in_progress"}]}],
        }), encoding="utf-8")
        cfg = _config.load(tmp)
        ledger = str(_config.ledger_dir(tmp, cfg))

        def metered(sid, subject):
            transcript = tmp / ("%s.jsonl" % sid)
            transcript.write_text(json.dumps({
                "type": "assistant", "timestamp": "2026-08-06T07:20:10Z",
                "message": {"id": "m-" + sid, "model": "claude-opus-5",
                            "usage": {"input_tokens": 1, "output_tokens": 9}}})
                + "\n", encoding="utf-8")
            if subject is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = subject
            M.meter({"session_id": sid, "cwd": str(tmp),
                     "transcript_path": str(transcript),
                     "hook_event_name": "Stop"},
                    ul=ul, cfg=cfg, root=tmp)
            return [(r.get("attr"), r.get("phaseId"), r.get("taskId"))
                    for r in ul.read_ledger(ledger) if r.get("sessionId") == sid]

        got = metered("w-task", "P1.2")
        check("sj1 a writer session's transcript scanned with the subject P1.2 "
              "gives rows with attr session, taskId P1.2",
              got == [("session", "P1", "P1.2")], repr(got))
        got = metered("w-phase", "P1")
        check("sj2 a phase subject lands on the phase and names no task",
              got == [("session", "P1", None)], repr(got))
        # The other direction: it goes red if the mark is read as always set.
        got = metered("w-none", None)
        check("sj3 with no subject in the environment the row is attributed as "
              "before", got == [("unattributed", None, None)], repr(got))
    finally:
        if held is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = held
        shutil.rmtree(str(tmp), ignore_errors=True)


def _selftest():
    def body(check):
        _cases(check)
        _subject_cases(check)
        _sweep_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_meter_usage.py --selftest\n")
    raise SystemExit(2)
