#!/usr/bin/env python3
"""
The cases for `_usage_load.py` — the Usage section's only read.

Everything else in the section takes the dict this builds and returns a string;
this is the one piece that touches a file, so the cases here are about what it
does when the file is not what it hoped for. `load_usage` returns **None** on
every one of those paths, and None is the answer that makes the section render
as nothing at all rather than as an empty frame.

THE COMPARISON WINDOW IS ANCHORED TO THE LEDGER'S OWN LAST DAY. That is what
makes a committed example report byte-stable across re-renders, and it is what
keeps `_pricing_stale` from turning a shipped fixture into a warning as the wall
clock moves. Both are pinned, and the staleness case is pinned in **both**
directions — a detector that always fires is as useless as one that never does.

`_hourly` regroups rows the ledger already keys by hour bucket. A day appears
only when it carries at least one parseable row; the client treats a missing day
as 24 zeros, so an absent key and a zero vector must stay distinguishable here.

Fixtures are built in a `tempfile.mkdtemp()` and deleted in `finally` — nothing
here is committed.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _usage_load as M                            # noqa: E402
import _loader                                     # noqa: E402
import _report_html                                # noqa: E402
import _report_usage as _RU                        # noqa: E402

_UL = _loader.load_script("usage_ledger.py", modname="usage_ledger_for_cases")


def _write_project(root, rows, meta_usage=None):
    """A project with a manifest and a one-file ledger."""
    mdir = os.path.join(root, "docs", "audit")
    ldir = os.path.join(root, ".claude", "usage")
    os.makedirs(mdir)
    os.makedirs(ldir)
    meta = {"version": 2, "repo": "x"}
    if meta_usage is not None:
        meta["usage"] = meta_usage
    manifest = {"meta": meta,
                "phases": [{"id": "P0", "title": "P", "status": "pending",
                            "tasks": [{"id": "P0.1", "title": "T",
                                       "status": "done"}]}]}
    mpath = os.path.join(mdir, "audit-plan.json")
    with io.open(mpath, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(manifest))
    with io.open(os.path.join(ldir, "2026-07.jsonl"), "w", encoding="utf-8",
                 newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return manifest, mpath


def _row(ts, tokens=100, **kw):
    r = {"ts": ts, "model": "opus", "author": "a@x.example",
         "phaseId": "P0", "taskId": "P0.1", "msgs": 1,
         "in": tokens, "out": 0, "costUSD": 0.01}
    r.update(kw)
    return r


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- _hourly, the regrouping ---
    rows = [{"ts": "2026-07-01T03", "in": 5, "out": 0},
            {"ts": "2026-07-01T03", "in": 7, "out": 0},
            {"ts": "2026-07-02T00", "in": 1, "out": 0},
            {"ts": "junk", "in": 99, "out": 0}]
    got = M._hourly(rows, _UL)
    check("ul1 rows are regrouped into a 24-slot vector per calendar date, "
          "and two rows in one hour ADD rather than replace",
          got["2026-07-01"][3] == 12, got.get("2026-07-01"))
    check("ul2 ...and a day with no parseable row is an ABSENT key, not a "
          "vector of zeros - the client treats a missing day as 24 zeros, so "
          "the two must stay distinguishable",
          sorted(got) == ["2026-07-01", "2026-07-02"], sorted(got))
    check("ul3 ...and an unparseable bucket is skipped rather than counted "
          "into some default hour: 99 tokens appear nowhere",
          sum(sum(v) for v in got.values()) == 13,
          sum(sum(v) for v in got.values()))
    check("ul4 every emitted vector is 24 long",
          all(len(v) == 24 for v in got.values()))

    # --- _pricing_stale, both directions ---
    # --- the unattributed block ---
    _rows = [_row("2026-06-20T01", tokens=4000, phaseId=None, taskId=None),
             _row("2026-07-02T01", tokens=1000, phaseId=None, taskId=None,
                  agentId="a1"),
             _row("2026-07-02T02", tokens=500)]
    _b = M.unattributed_block(_rows, "2026-07-01", _UL)
    check("ul4a the unattributed block carries the tokens, the grand total WITH "
          "the bucket in it, and the main-loop / subagent split (rows with no "
          "agentId vs with one)",
          _b["tokens"] == 5000 and _b["allTokens"] == 5500
          and _b["mainLoopTokens"] == 4000 and _b["subagentTokens"] == 1000
          and _b["pointer"] == "/audit:usage --attr unattributed", _b)
    check("ul4b ...and the part dated before the plan's first task start is "
          "named a first-run backfill of older transcripts, with that date as "
          "its basis",
          _b["backfillTokens"] == 4000 and _b["backfillBefore"] == "2026-07-01"
          and "first-run backfill of older transcripts" in _b["statement"]
          and "dated before 2026-07-01" in _b["statement"], _b["statement"])
    _c = M.unattributed_block(_rows, "2026-06-01", _UL)
    check("ul4c ...and with no row before that date there is NO backfill part "
          "- derived, not always printed",
          "backfillTokens" not in _c and "backfill" not in _c["statement"], _c)
    check("ul4d ...nor is one named when the plan records no task start",
          "backfillTokens" not in M.unattributed_block(_rows, None, _UL))
    check("ul4e ...and a ledger with no unattributed spend has no block",
          M.unattributed_block(_rows[2:], "2026-07-01", _UL) is None)
    _plan = {"phases": [{"id": "P0", "tasks": [
        {"id": "P0.1", "startedAt": "2026-07-03T10:00:00Z"},
        {"id": "P0.2", "startedAt": "2026-07-01T09:00:00Z"},
        {"id": "P0.3", "startedAt": "garbage"}, {"id": "P0.4"}]}]}
    check("ul4f the plan's start is the EARLIEST readable task start, as a day; "
          "None when no task records one",
          M.plan_start(_plan, _UL) == "2026-07-01"
          and M.plan_start({"phases": [{"id": "P0", "tasks": [
              {"id": "P0.1"}]}]}, _UL) is None)

    check("ul5 a price table more than max_days older than the ledger's "
          "NEWEST day is stale",
          M._pricing_stale("2026-01-01", "2026-07-01") is True)
    check("ul6 ...and one inside the window is not - the case that fails if "
          "the comparison is inverted or the threshold collapses to zero",
          M._pricing_stale("2026-06-25", "2026-07-01") is False)
    check("ul7 ...and it is compared against the LEDGER's last day, never the "
          "wall clock, so a committed example does not rot into a warning: "
          "the same as_of is fresh against a later `until` and stale against "
          "an earlier one",
          M._pricing_stale("2026-01-01", "2026-01-02") is False
          and M._pricing_stale("2026-01-01", "2026-07-01") is True)
    check("ul8 ...and an undated or unparseable table is NOT reported stale: "
          "'no date' is a different statement from 'an old date', and the "
          "context line is what says the first one",
          M._pricing_stale(None, "2026-07-01") is False
          and M._pricing_stale("nope", "2026-07-01") is False)

    # --- load_usage, against real projects ---
    root = tempfile.mkdtemp(prefix="audit-usage-load-")
    try:
        manifest, mpath = _write_project(
            os.path.join(root, "p1"),
            [_row("2026-07-01T03"), _row("2026-07-02T04", tokens=200)])
        u = M.load_usage(manifest, mpath, os.path.join(root, "p1"))
        check("ul9 a project with a ledger yields the payload the section "
              "plots, with the totals the ledger recorded",
              isinstance(u, dict) and u["totals"]["tokens"] == 300,
              (u or {}).get("totals"))
        check("ul10 ...and the comparison window is anchored to the ledger's "
              "own last day, which is what makes a committed example report "
              "byte-stable across re-renders",
              u["compareWindow"]["until"] == "2026-07-02",
              u["compareWindow"])
        check("ul11 ...and `counts` orients the reader in the data rather "
              "than measuring it: days, people, models, the span",
              u["counts"]["days"] == 2 and u["counts"]["from"] == "2026-07-01"
              and u["counts"]["to"] == "2026-07-02", u["counts"])
        check("ul12 ...and the per-date hour vectors ride along, because the "
              "7x24 heatmap aggregates the calendar AWAY and the report has "
              "no server to ask for it back",
              sorted(u["hourly"]) == ["2026-07-01", "2026-07-02"],
              sorted(u["hourly"]))
        check("ul13 ...and taskTitles comes through `_report_html._tasks_by_id` "
              "- the manifest index, aliased rather than re-walked here",
              u["taskTitles"] == {"P0.1": "T"}, u["taskTitles"])

        # One row on a model no table prices, beside one the shipped table
        # does, both carrying every token field so both are priced at read.
        _full = dict((k, 0) for k in _UL.TOKEN_KEYS)
        pu = os.path.join(root, "p-unpriced")
        mu, mpu = _write_project(pu, [
            _row("2026-07-01T03", model="claude-nonesuch-1",
                 **dict(_full, out=7000)),
            _row("2026-07-01T04", model="claude-opus-5",
                 **dict(_full, **{"in": 3000}))])
        uu = M.load_usage(mu, mpu, pu) or {}
        _bm = uu.get("byModel") or {}
        check("ul13b (7000 tokens on an unpriced model) byModel carries each "
              "model's unpriced tokens, so a renderer can say 'unpriced' "
              "beside them: %r" % (_bm,),
              (_bm.get("claude-nonesuch-1") or {}).get("unpricedTokens") == 7000
              and (_bm.get("claude-opus-5") or {}).get("unpricedTokens") == 0)
        _pbu = uu.get("pricingBasis") or {}
        check("ul13c ...and pricingBasis carries the read's mix, so the rate "
              "phrase states what priced the figure and what it leaves out: %r"
              % (_pbu,),
              _pbu.get("readPriced") == 1 and _pbu.get("stamped") == 0
              and _pbu.get("unpriced") == 1
              and _pbu.get("unpricedTokens") == 7000
              and _pbu.get("unpricedModels") == ["claude-nonesuch-1"]
              and _pbu.get("pricedWhenWritten") == 0)

        empty = os.path.join(root, "p2")
        _m2, mp2 = _write_project(empty, [])
        check("ul14 a ledger with no rows returns None, so the section "
              "renders as nothing rather than as an empty frame",
              M.load_usage(_m2, mp2, empty) is None)

        bare = os.path.join(root, "p3")
        os.makedirs(os.path.join(bare, "docs", "audit"))
        mp3 = os.path.join(bare, "docs", "audit", "audit-plan.json")
        with io.open(mp3, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({"meta": {"version": 2}, "phases": []}))
        check("ul15 ...and a project with NO ledger directory at all returns "
              "None too - the same answer, which is what lets the caller have "
              "one branch instead of two", M.load_usage({}, mp3, bare) is None)

        p4 = os.path.join(root, "p4")
        m4, mp4 = _write_project(p4, [_row("2026-07-01T03")],
                                 meta_usage={"showCost": False})
        u4 = M.load_usage(m4, mp4, p4)
        check("ul16 `meta.usage.showCost` is carried into the payload, so "
              "every renderer reads one decision instead of re-reading the "
              "manifest", u4["showCost"] is False, u4["showCost"])
        # The second direction: showCost defaults to ON, so ul16 would pass on
        # a version that hard-coded False.
        u1 = M.load_usage(manifest, mpath, os.path.join(root, "p1"))
        check("ul17 ...and it defaults to True when the manifest says nothing "
              "- the case that fails if the flag is hard-coded either way",
              u1["showCost"] is True, u1["showCost"])

        # --- the rate basis, trimmed at the door ----------------------------
        # The plan schema asks only `minLength: 1`, so a string of spaces
        # VALIDATES and every renderer downstream tests this value for truth.
        # Untrimmed it printed "rates as of" followed by nothing - a basis with
        # no content. The date reaches the payload ONLY as `pricingBasis.asOf`,
        # the resolver's, so each fixture declares a table for it to date.
        _tbl = {"opus": {"in": 1.0, "out": 2.0, "cacheW5m": 1.0,
                         "cacheW1h": 1.0, "cacheR": 0.1}}
        p5 = os.path.join(root, "p5")
        m5, mp5 = _write_project(p5, [_row("2026-07-01T03")],
                                 meta_usage={"pricing": _tbl,
                                             "pricingAsOf": "   "})
        u5 = M.load_usage(m5, mp5, p5)
        check("ul20 a whitespace-only `meta.usage.pricingAsOf` reaches the "
              "payload as None - the shape absence already has, so no renderer "
              "has to learn a second kind of empty and none can print a basis "
              "with nothing in it: %r" % (u5["pricingBasis"],),
              u5["pricingBasis"]["basis"] == "manifest"
              and u5["pricingBasis"]["asOf"] is None)
        p6 = os.path.join(root, "p6")
        m6, mp6 = _write_project(p6, [_row("2026-07-01T03")],
                                 meta_usage={"pricing": _tbl,
                                             "pricingAsOf": " 2026-07-01 "})
        u6 = M.load_usage(m6, mp6, p6)
        # A PADDED date, not a blank one, and it is the fixture that separates
        # trimming from merely refusing the blank: a version testing
        # `value.strip()` for truth while carrying `value` through passes ul20
        # and fails here.
        check("ul21 ...and a padded one is carried through TRIMMED rather than "
              "rejected - the padding is a typo, the date is a declaration: %r"
              % (u6["pricingBasis"],),
              u6["pricingBasis"]["asOf"] == "2026-07-01")
        p7 = os.path.join(root, "p7")
        m7, mp7 = _write_project(p7, [_row("2026-07-01T03")],
                                 meta_usage={"pricing": _tbl,
                                             "pricingAsOf": 20260701})
        u7 = M.load_usage(m7, mp7, p7)
        check("ul22 ...and a hand-edited NUMBER is None rather than a raise: "
              "a raise would escape into the payload builder's own `except` "
              "and take the whole Usage section down, which is a missing "
              "report where a wrong date was the complaint: %r"
              % (u7 if u7 is None else u7["pricingBasis"],),
              u7 is not None and u7["pricingBasis"]["asOf"] is None)
        # THE OTHER-DIRECTION CASE, and it is the vacuous-looking one: it
        # is the only case that fails if the trim becomes an unconditional
        # None and every project is told its rates are undated.
        p8 = os.path.join(root, "p8")
        m8, mp8 = _write_project(p8, [_row("2026-07-01T03")],
                                 meta_usage={"pricing": _tbl,
                                             "pricingAsOf": "2026-06-30"})
        u8 = M.load_usage(m8, mp8, p8)
        check("ul23 ...and a declared date survives untouched, so the repair "
              "cannot have been 'never report a basis': %r"
              % (u8["pricingBasis"],),
              u8["pricingBasis"]["asOf"] == "2026-06-30")
        check("ul24 ...and the payload carries no second date for the table: "
              "`pricingBasis.asOf` is the one the context line and the stale "
              "notice both read, so a manifest key cannot reach the page "
              "beside it under another name",
              "pricingAsOf" not in u8)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # --- routing re-prices from the PROJECT'S table, never the shipped
    # DEFAULT_PRICING, when the manifest declares none of its own -----------
    # Two models, same risk band, same token volume, so the only thing that
    # can move the RECOMMENDED DIRECTION is which rate table priced them.
    # Under the shipped table sonnet is cheaper than opus; the project's own
    # config below prices sonnet as the costlier model instead - so a version
    # that still reached DEFAULT_PRICING would recommend the OPPOSITE move.
    def _routing_rows(risk_pid, opus_tid_fmt, sonnet_tid_fmt):
        tasks, rows = [], []
        for i in range(3):
            otid, stid = opus_tid_fmt % i, sonnet_tid_fmt % i
            tasks.append({"id": otid, "title": "o", "status": "done",
                          "risk": "high", "attempts": 1})
            tasks.append({"id": stid, "title": "s", "status": "done",
                          "risk": "high", "attempts": 1})
            rows.append(_row("2026-07-01T03", model="claude-opus-5",
                             taskId=otid, **{"in": 10000, "out": 200000}))
            rows.append(_row("2026-07-01T03", model="claude-sonnet-5",
                             taskId=stid, **{"in": 10000, "out": 200000}))
        return tasks, rows

    def _write_routing_project(proj_root, pid, meta_usage, config_pricing):
        os.makedirs(os.path.join(proj_root, "docs", "audit"))
        os.makedirs(os.path.join(proj_root, ".claude", "usage"))
        tasks, rows = _routing_rows(pid, "O%d", "S%d")
        meta = {"version": 2, "repo": "x"}
        if meta_usage is not None:
            meta["usage"] = meta_usage
        manifest = {"meta": meta, "phases": [
            {"id": pid, "title": "P", "status": "pending", "tasks": tasks}]}
        mpath = os.path.join(proj_root, "docs", "audit", "audit-plan.json")
        with io.open(mpath, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(manifest))
        with io.open(os.path.join(proj_root, ".claude", "usage",
                                  "2026-07.jsonl"), "w", encoding="utf-8",
                    newline="\n") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
        if config_pricing is not None:
            with io.open(os.path.join(proj_root, ".claude",
                                      "audit.config.json"), "w",
                        encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"usage": {"pricing": config_pricing}}))
        return manifest, mpath, rows

    hooks_cfg = _loader.load_hooks_config(modname="hooks_cfg_for_routing_case")
    expensive_sonnet = {"in": 300.0, "out": 1500.0, "cacheW5m": 375.0,
                       "cacheW1h": 600.0, "cacheR": 30.0}

    root2 = tempfile.mkdtemp(prefix="audit-usage-load-routing-")
    try:
        # --- deny twin: no meta.usage.pricing, so the PROJECT's own
        # .claude/audit.config.json table is what routing must price at ---
        p9 = os.path.join(root2, "p9")
        m9, mp9, rows9 = _write_routing_project(
            p9, "P9", {}, {"claude-sonnet-5": expensive_sonnet})
        u9 = M.load_usage(m9, mp9, p9)
        expected9 = hooks_cfg.usage_cfg(
            {"usage": {"pricing": {"claude-sonnet-5": expensive_sonnet}}}
        ).get("pricing")
        check("ur1 routing re-prices from the PROJECT's own declared "
              "usage.pricing when the manifest carries none - the advice "
              "RECOMMENDS AWAY FROM THE MODEL THE PROJECT'S OWN TABLE PRICES "
              "HIGHEST, which the shipped DEFAULT_PRICING cannot reproduce "
              "because under it sonnet is the CHEAPER model: %r"
              % (u9["routing"]["advice"][:1],),
              bool(u9["routing"]["advice"])
              and u9["routing"]["advice"][0]["from"] == "claude-sonnet-5"
              and u9["routing"]["advice"][0]["to"] == "claude-opus-5")
        check("ur2 ...and it matches a direct call to ul.routing() with that "
              "SAME merged table - not a coincidence of direction only",
              u9["routing"] == _UL.routing(m9, rows9, expected9),
              u9["routing"])
        check("ur3 ...and the vacuous direction: a version that still reached "
              "DEFAULT_PRICING for this same ledger recommends the OPPOSITE "
              "move, which is what proves ur1 is not reading the shipped "
              "table under another name", _UL.routing(m9, rows9, None)
              ["advice"][0]["from"] == "claude-opus-5")

        # --- allow twin: the manifest DOES declare meta.usage.pricing, and a
        # DIFFERENT table sits in the project's config - the manifest's own
        # value must still win, unchanged from before this fallback existed ---
        p10 = os.path.join(root2, "p10")
        cheap_sonnet_in_config = {"in": 0.01, "out": 0.01, "cacheW5m": 0.01,
                                  "cacheW1h": 0.01, "cacheR": 0.01}
        # A FULL table, not a bare override: `_has_rates` treats a model
        # absent from the table as an unpriced guess and routing then has no
        # evidence to compare it against, so a manifest-declared table has to
        # name both models the same way a real project's would.
        manifest_declared9 = hooks_cfg.usage_cfg(
            {"usage": {"pricing": {"claude-sonnet-5": expensive_sonnet}}}
        ).get("pricing")
        m10, mp10, rows10 = _write_routing_project(
            p10, "P10", {"pricing": manifest_declared9},
            {"claude-sonnet-5": cheap_sonnet_in_config})
        u10 = M.load_usage(m10, mp10, p10)
        check("ur4 a manifest that DOES declare meta.usage.pricing keeps "
              "winning over the project's own config table, exactly as "
              "before this fallback existed - the config here prices sonnet "
              "as the CHEAP model, so a version that let it win would "
              "recommend the other direction: %r"
              % (u10["routing"]["advice"][:1],),
              bool(u10["routing"]["advice"])
              and u10["routing"]["advice"][0]["from"] == "claude-sonnet-5"
              and u10["routing"]["advice"][0]["to"] == "claude-opus-5")
    finally:
        shutil.rmtree(root2, ignore_errors=True)

    # --- spend left unattributed, placed by the session's record ---
    root3 = tempfile.mkdtemp(prefix="ul-session-place-")
    try:
        manifest, mpath = _write_project(root3, [_row(
            "2026-07-01T03", tokens=40, sessionId="s-ran", phaseId=None,
            taskId=None, attr="unattributed")])
        jdir = os.path.join(root3, "docs", "audit", "journal")
        os.makedirs(jdir)
        with io.open(os.path.join(jdir, "2026-07.a.jsonl"), "w",
                     encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(
                {"action": "session.ran", "ts": "2026-07-01T03:00:00Z",
                 "details": {"session": "s-ran", "taskId": "P0.1"}}) + "\n")
        got = M.load_usage(manifest, mpath, root3)
        check("ul30 the report's load places an unattributed row on the task "
              "its session.ran row names",
              sorted(got["byPhase"]) == ["P0"]
              and got["taskAuthors"]["P0.1"]["authors"] == ["a@x.example"]
              and got["coverage"]["byAttr"] == {"session": 100.0},
              (got["byPhase"], got["taskAuthors"], got["coverage"]))
    finally:
        shutil.rmtree(root3, ignore_errors=True)

    # --- the per-author views: this ledger plus the journal's sessions ---
    root4 = tempfile.mkdtemp(prefix="ul-journal-authors-")
    try:
        manifest, mpath = _write_project(root4, [_row(
            "2026-07-01T03", tokens=400, sessionId="s-a")])
        jdir = os.path.join(root4, "docs", "audit", "journal")
        os.makedirs(jdir)

        def ran(session, author, tokens):
            return json.dumps({
                "action": "session.ran", "ts": "2026-07-02T05:00:00Z",
                "actor": {"author": author},
                "details": {"session": session, "taskId": "P0.1",
                            "modelTokens": {"opus": dict(
                                (k, tokens if k == "in" else 0)
                                for k in _UL.TOKEN_KEYS)}}})
        with io.open(os.path.join(jdir, "2026-07.b.jsonl"), "w",
                     encoding="utf-8", newline="\n") as fh:
            # B ran a session this ledger lacks; the second row is A's own
            # session, which the ledger already holds, told with another
            # figure so a double count would show in A's tokens.
            fh.write(ran("s-b", "b@y.example", 250) + "\n")
            fh.write(ran("s-a", "a@x.example", 9000) + "\n")
        got = M.load_usage(manifest, mpath, root4)
        authors = got["byAuthor"]
        check("ul31 a ledger holding only A and a journal session.ran row by "
              "B, for a session the ledger lacks, give byAuthor both A and B, "
              "B marked as from the shared journal and A as metered here: %r"
              % ((sorted(authors), got["authorBasis"]),),
              sorted(authors) == ["a@x.example", "b@y.example"]
              and authors["b@y.example"]["tokens"] == 250
              and got["authorBasis"]["b@y.example"]["says"] == M.FROM_JOURNAL
              and got["authorBasis"]["a@x.example"]["says"] == M.METERED_HERE
              and sorted(got["seriesAuthorModel"])
              == ["a@x.example", "b@y.example"])
        check("ul32 a session in both the ledger and the journal counts once, "
              "from the ledger - A holds its ledger 400 tokens, not the "
              "journal's 9000 and not their sum: %r" % (authors["a@x.example"],),
              authors["a@x.example"]["tokens"] == 400
              and got["authorBasis"]["a@x.example"] == {
                  "ledger": 400, "journal": 0, "says": M.METERED_HERE})
        check("ul33 ...and the totals, the phase and the model charts stay "
              "ledger-only: the journal's session adds nothing to them: %r"
              % ((got["totals"]["tokens"], got["byPhase"]["P0"]["tokens"]),),
              got["totals"]["tokens"] == 400
              and got["byPhase"]["P0"]["tokens"] == 400
              and got["byModel"]["opus"]["tokens"] == 400
              and got["authorJournal"]["note"].startswith(M.AUTHOR_SCOPE_NOTE)
              and "1 from the journal" in got["authorJournal"]["note"])
        check("ul34 a figure both bases feed says how much came from each",
              M.basis_phrase(1000, 500).count(M.METERED_HERE) == 1
              and M.FROM_JOURNAL in M.basis_phrase(1000, 500)
              and M.basis_phrase(0, 0) is None)
        check("ul35 with no reachable commit the task's authors are the ledger's "
              "metered ones, saying so and why git gave none: %r"
              % (got["taskAuthors"],),
              got["taskAuthors"]["P0.1"]["authors"] == ["a@x.example"]
              and got["taskAuthors"]["P0.1"]["basis"] == "ledger"
              and "no commit of it is reachable"
              in got["taskAuthors"]["P0.1"]["says"])
    finally:
        shutil.rmtree(root4, ignore_errors=True)

    # --- a plan that keeps git out of "worked by" ---
    root5 = _harness.fixture_root("qg-ul-git-authors-")
    try:
        def _g(*a):
            return subprocess.run(
                ["git", "-C", root5, "-c", "user.email=own@fixture.example",
                 "-c", "user.name=Own"] + list(a), stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL)
        _g("init", "-q")
        with io.open(os.path.join(root5, "f.txt"), "w", encoding="utf-8") as fh:
            fh.write("x")
        _g("add", "-A")
        _g("commit", "-q", "-m", "c")
        sha = _g("rev-parse", "HEAD").stdout.decode().strip()

        manifest, mpath = _write_project(
            root5, [_row("2026-07-01T03", tokens=400, sessionId="s-a")])
        manifest["phases"][0]["tasks"][0]["commit"] = sha

        def _load(**meta):
            plan = dict(manifest, meta=dict(manifest["meta"], **meta))
            return M.load_usage(plan, mpath, root5)["taskAuthors"]["P0.1"]
        on = _load()
        check("ul36 a plan that records a reachable commit names the commit's "
              "author, saying it is git's: %r" % (on,),
              on["basis"] == "git" and on["authors"] == ["own@fixture.example"])
        off = _load(reportGitAuthors=False)
        check("ul37 ...and with meta.reportGitAuthors false the same commit is "
              "never looked up: the metered author, and the cell says WHY git "
              "was not read rather than that the commit is unreachable: %r"
              % (off,),
              off["basis"] == "ledger" and off["authors"] == ["a@x.example"]
              and "switched off" in off["says"]
              and "not reachable" not in off["says"])
        check("ul38 only the boolean false switches it off - null, true and a "
              "string leave git authorship on: %r"
              % ([M.git_authors_off({"meta": {"reportGitAuthors": v}})
                  for v in (None, True, "false", 0)],),
              not any(M.git_authors_off({"meta": {"reportGitAuthors": v}})
                      for v in (None, True, "false", 0))
              and M.git_authors_off({"meta": {"reportGitAuthors": False}}))
    finally:
        _harness.remove_tree(root5)

    # --- the aliases ---
    _names = ("load_usage", "_iso_day", "_pricing_stale", "_hourly")
    _forked = [n for n in _names if getattr(_RU, n) is not getattr(M, n)]
    check("ul18 every name `_report_usage` re-exports from here IS this "
          "module's function - render-report reads `load_usage` off that "
          "module and must reach this one: %r" % (_forked,), _forked == [])
    check("ul19 ...and the task index it reads is `_report_html`'s, not a "
          "second walk of the manifest",
          M._report_html._tasks_by_id is _report_html._tasks_by_id)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__usage_load.py --selftest\n")
    raise SystemExit(2)
