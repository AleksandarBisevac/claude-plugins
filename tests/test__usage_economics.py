#!/usr/bin/env python3
"""
The cases for `_usage_economics.py` - what the work cost, and what the plan said
it could.

Written at U3.2, when `_usage_analytics.py` was cut on its own section markers.
These cases were the `unit` / `bands` / `budget` / `retry` groups of
`test__usage_analytics.py` and moved with their subject, labels unchanged; the
alias case at the foot is new, and pins the one thing the split could have
quietly broken. `M` is the module under test; see `test__cli_fmt.py` for why
that prefix and not a `from ... import` list.

`mkrow` and the fixture rows below are a COPY of the ones in the three sibling
suites this file was cut from, and deliberately so: a shared fixture module would
make one suite's edit reach into four others, which is the coupling the split was
undoing. What is shared here is the subject, not the scaffolding.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import os
import sys

import _harness                                   # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _usage_economics as M                       # noqa: E402


# --- cases --------------------------------------------------------------------
def _cases(check):
    def mkrow(day, model, author, task, phase, attr, cost, out_tok=100,
              cr=1000, cw=100, fin=10):
        return {"ts": "2026-08-%02dT10" % day, "model": model, "author": author,
                "taskId": task, "phaseId": phase, "attr": attr,
                "sessionId": "s1", "agentType": "audit-executor", "msgs": 1,
                "in": fin, "out": out_tok, "cacheW5m": cw, "cacheW1h": 0,
                "cacheR": cr, "costUSD": cost}

    man = {"phases": [{"id": "P1", "tasks": [
        {"id": "P1.1", "status": "done", "risk": "high", "attempts": 1},
        {"id": "P1.2", "status": "done", "risk": "high", "attempts": 3},
        {"id": "P1.3", "status": "done", "risk": "low", "attempts": 1},
        {"id": "P1.4", "status": "done", "risk": "low", "attempts": 1},
        {"id": "P1.5", "status": "done", "risk": "med", "attempts": 1},
        {"id": "P1.6", "status": "blocked", "risk": "med", "attempts": 3},
        {"id": "P1.7", "status": "pending", "risk": "low"},
    ]}]}
    ar = [
        mkrow(1, "claude-opus-5", "a@x", "P1.1", "P1", "task", 10.0),
        mkrow(2, "claude-opus-5", "a@x", "P1.2", "P1", "task", 30.0),
        mkrow(3, "claude-haiku-4-5", "b@x", "P1.3", "P1", "task", 1.0),
        mkrow(4, "claude-haiku-4-5", "b@x", "P1.4", "P1", "task", 2.0),
        mkrow(5, "claude-sonnet-5", "c@x", "P1.5", "P1", "task", 5.0),
        mkrow(6, "claude-sonnet-5", "c@x", "P1.6", "P1", "task", 7.0),
        mkrow(7, "claude-opus-5", "a@x", None, None, "unattributed", 4.0),
    ]

    # unit_economics: the sample gate
    few = M.unit_economics({"phases": [{"id": "P1", "tasks": [
        {"id": "P1.1", "status": "done"}]}]},
        [mkrow(1, "claude-opus-5", "a@x", "P1.1", "P1", "task", 5.0)])
    check("unit: projection SUPPRESSED below the sample gate",
          few["projection"] is None and few["sufficient"] is False
          and few["gate"] == M.MIN_TASKS_FOR_PROJECTION)
    ue = M.unit_economics(man, ar)
    check("unit: 5 completed tasks clears the gate", ue["sufficient"] is True)
    check("unit: projection is a p25-p75 RANGE, never a point estimate",
          ue["projection"] and ue["projection"]["low"] <= ue["projection"]["high"])
    check("unit: only DONE tasks count toward cost-per-task",
          ue["completed"] == 5)
    check("unit: remaining counts pending + in_progress + blocked",
          ue["remaining"] == 2)
    check("unit: most-expensive list carries attempts for context",
          ue["mostExpensive"] and len(ue["mostExpensive"][0]) == 3)

    # doneTaskCoverage: how many of the plan's done tasks the per-task figures priced.
    # Four done tasks, two of them with ledger rows - so a reading that counts
    # only tasks carrying rows says two of two, and the plan says two of four.
    _cov_man = {"phases": [{"id": "P1", "tasks": [
        {"id": "P1.%d" % i, "status": "done"} for i in range(1, 5)]
        + [{"id": "P1.5", "status": "pending"}]}]}
    _cov_rows = [mkrow(1, "claude-opus-5", "a@x", "P1.1", "P1", "task", 10.0),
                 mkrow(2, "claude-opus-5", "a@x", "P1.2", "P1", "task", 30.0),
                 mkrow(3, "claude-opus-5", "a@x", "P1.5", "P1", "task", 99.0)]
    ue_cov = M.unit_economics(_cov_man, _cov_rows)
    check("doneTaskCoverage: unit_economics reports two priced of FOUR done tasks in "
          "the plan, not two of two, and costPerTask averages only the two "
          "priced ones: %r" % (ue_cov.get("doneTaskCoverage"), ),
          ue_cov.get("doneTaskCoverage") == {"done": 4, "priced": 2}
          and ue_cov["costPerTask"] == 20.0)
    # The allow twin: a plan whose every done task carries tokens reads n of n,
    # so a coverage that always under-reports is caught too.
    ue_full = M.unit_economics(
        {"phases": [{"id": "P1", "tasks": [{"id": "P1.1", "status": "done"},
                                           {"id": "P1.2", "status": "done"}]}]},
        _cov_rows[:2])
    check("doneTaskCoverage: every done task priced reads two of two: %r"
          % (ue_full.get("doneTaskCoverage"), ),
          ue_full.get("doneTaskCoverage") == {"done": 2, "priced": 2})
    ue_none = M.unit_economics(
        {"phases": [{"id": "P1", "tasks": [{"id": "P1.1", "status": "pending"}]}]},
        [mkrow(1, "claude-opus-5", "a@x", "P1.1", "P1", "task", 10.0)])
    check("doneTaskCoverage: with no done task the coverage is ABSENT (None), never a "
          "zero-of-zero that reads as complete: %r" % (ue_none, ),
          "doneTaskCoverage" in ue_none and ue_none["doneTaskCoverage"] is None)
    _zero = dict(mkrow(4, "claude-opus-5", "a@x", "P1.3", "P1", "task", 0.0,
                       out_tok=0, cr=0, cw=0, fin=0))
    ue_zero = M.unit_economics(_cov_man, _cov_rows + [_zero])
    check("doneTaskCoverage: a done task whose rows carry zero tokens is not counted "
          "as priced: %r" % (ue_zero.get("doneTaskCoverage"), ),
          ue_zero.get("doneTaskCoverage") == {"done": 4, "priced": 2})
    cb_cov = M.cost_bands(_cov_man, _cov_rows)
    check("doneTaskCoverage: cost_bands carries the same done-task denominator beside "
          "its sample, from the same computation unit_economics reads: %r"
          % (cb_cov.get("doneTaskCoverage"), ),
          cb_cov.get("doneTaskCoverage") == {"done": 4, "priced": 2}
          and cb_cov.get("doneTaskCoverage") == ue_cov.get("doneTaskCoverage")
          and cb_cov["sample"] == 2)
    # The report payload already binds a top-level `coverage` key to a different
    # metric (spend attribution), so the done-task reading must not wear that name.
    check("doneTaskCoverage: neither return carries a bare `coverage` key that "
          "would collide with the report payload's spend-attribution one",
          "coverage" not in ue_cov and "coverage" not in cb_cov)
    cb_cov_abs = M.cost_bands(_cov_man, _cov_rows,
                              {"bands": {"highUSD": 5, "outlierUSD": 20}})
    check("doneTaskCoverage: the absolute basis carries the denominator too: %r"
          % (cb_cov_abs.get("doneTaskCoverage"), ),
          cb_cov_abs.get("doneTaskCoverage") == {"done": 4, "priced": 2})

    # coverage_sentence: the one wording every caller that prints a per-task
    # cost figure states beside it - None in (nothing yet to cover) gives None
    # out, never an empty string, so a caller's own `if note:` guard reads the
    # same whether the coverage is missing or absent.
    check("coverage_sentence: None in (no done task in the plan) gives None "
          "out, not an empty string a caller's `if note:` guard would also "
          "treat as absent but that a stricter `is None` check would not",
          M.coverage_sentence(None) is None)
    check("coverage_sentence: a known coverage renders the exact sentence, "
          "worded so 'of' never sits directly between the two numbers - the "
          "shape `_output._ratio_claim` refuses in a committed render",
          M.coverage_sentence({"done": 4, "priced": 2})
          == "Of the plan's 4 done task(s), 2 are priced; main-loop spend is "
             "not attributed to a task.")

    # rate_basis_phrase: the ONE phrase every surface prints beside a cost,
    # built from `resolve_pricing`'s answer and nothing else.
    _url = "https://example.invalid/pricing"
    _rb_shipped = M.rate_basis_phrase(
        {"basis": "shipped", "asOf": "2026-10-06", "source": _url})
    check("rb1 the shipped table's basis names its date AND its source: %r"
          % (_rb_shipped,),
          "rates as of 2026-10-06" in _rb_shipped and _url in _rb_shipped
          and "shipped" in _rb_shipped and "undated" not in _rb_shipped)
    _rb_rows = M.rate_basis_phrase(
        {"basis": "shipped", "asOf": "2026-10-10", "source": _url,
         "rowAsOf": {"claude-opus-5-6": "2026-12-23"}})
    check("rb1a a row the resolver dates apart is named beside the table's "
          "date, so the date is true of every row: %r" % (_rb_rows,),
          "rates as of 2026-10-10 (claude-opus-5-6 2026-12-23)," in _rb_rows)
    _rb_shipped_bare = M.rate_basis_phrase(
        {"basis": "shipped", "asOf": "2026-10-10", "source": _url})
    check("rb1b ...a shipped answer carrying no rowAsOf is read against the "
          "shipped rows' own dates, and a project's table is not: %r"
          % (_rb_shipped_bare,),
          "claude-opus-5-6 2026-12-23" in _rb_shipped_bare
          and "claude-sonnet-5-6 2026-12-23" in _rb_shipped_bare
          and "(" not in M.rate_basis_phrase(
              {"basis": "manifest", "asOf": "2026-10-10", "source": None})
          .split(";")[0]
          and "(" not in M.rate_basis_phrase(
              {"basis": "shipped", "asOf": "2026-12-23", "source": None,
               "rowAsOf": {"claude-opus-5-6": "2026-12-23"}}).split(";")[0])
    _rb_pub = M.rate_basis_phrase(
        {"basis": "published", "asOf": "2099-01-01",
         "source": "https://example.test/p", "rowAsOf": {},
         "published": "/cache/published-pricing.json"})
    check("rb1c a cached published table is named as that table, with its "
          "date, source and cache file, never as the plugin's shipped table: %r"
          % (_rb_pub,),
          _rb_pub.startswith("rates as of 2099-01-01, the published price table "
                             "(https://example.test/p, cached at "
                             "/cache/published-pricing.json); ")
          and "shipped" not in _rb_pub)
    _rb_pub_bare = M.rate_basis_phrase(
        {"basis": "published", "asOf": "2099-01-01",
         "source": "https://example.test/p"})
    check("rb1d ...a surface's {basis, asOf, source} copy of a published answer "
          "still names it, and dates no shipped row it cannot see: %r"
          % (_rb_pub_bare,),
          _rb_pub_bare.startswith("rates as of 2099-01-01, the published price "
                                  "table (https://example.test/p); ")
          and "the plugin's shipped table (%s)" % _url in _rb_shipped
          and "published" not in _rb_shipped)
    _rb_man = M.rate_basis_phrase(
        {"basis": "manifest", "asOf": "2026-08-06", "source": None})
    check("rb2 a plan's own table names its date and where it was declared: %r"
          % (_rb_man,),
          "rates as of 2026-08-06" in _rb_man
          and "meta.usage.pricing" in _rb_man and "shipped" not in _rb_man)
    _rb_cfg_nd = M.rate_basis_phrase(
        {"basis": "config", "asOf": None, "source": None})
    check("rb3 a project table declared with no date says so and names the "
          "key that dates it: %r" % (_rb_cfg_nd,),
          "rates undated" in _rb_cfg_nd and "usage.pricingAsOf" in _rb_cfg_nd
          and "audit.config.json" in _rb_cfg_nd and "rates as of" not in _rb_cfg_nd)
    _rb_blank = M.rate_basis_phrase(
        {"basis": "manifest", "asOf": "   ", "source": None})
    check("rb4 a whitespace-only date is no date, not 'rates as of' followed "
          "by nothing: %r" % (_rb_blank,),
          "rates undated" in _rb_blank and "rates as of" not in _rb_blank)
    check("rb5 no resolver answer at all is stated as unrecorded, never "
          "guessed into the shipped table's date: %r"
          % ([M.rate_basis_phrase(None), M.rate_basis_phrase({"basis": "x"})],),
          all(M.rate_basis_phrase(v) == "rate basis not recorded"
              for v in (None, {}, {"basis": "x", "asOf": "2026-01-01"}, "shipped")))

    # A row the read-time pricing could not price keeps the figure it was
    # written with, at a rate the ledger never recorded - the phrase says how
    # many, beside the table it names for the rest.
    _rb_kept = M.rate_basis_phrase(
        {"basis": "shipped", "asOf": "2026-10-06", "source": _url,
         "pricedWhenWritten": 3})
    check("rb6 rows priced when written are counted in the same phrase: %r"
          % (_rb_kept,),
          _rb_kept.startswith(_rb_shipped)
          and "3 row(s) keep the cost stored when written" in _rb_kept
          and "no recorded rate" in _rb_kept)
    # The second direction: a phrase that always appended would pass rb6.
    check("rb7 ...and a count of zero, or none given, leaves the phrase as it "
          "was: %r" % (M.rate_basis_phrase(
              {"basis": "shipped", "asOf": "2026-10-06", "source": _url,
               "pricedWhenWritten": 0}),),
          M.rate_basis_phrase(
              {"basis": "shipped", "asOf": "2026-10-06", "source": _url,
               "pricedWhenWritten": 0}) == _rb_shipped
          and "row(s)" not in _rb_shipped)

    # A ledger read is a mix: rows stamped with the rate they were written at
    # are summed from that stamp, and only the unstamped ones are priced again.
    # The phrase names the table, so it must say how many rows that table
    # actually priced. Counts chosen unequal so a swapped pair fails.
    _rb_mix = M.rate_basis_phrase(
        {"basis": "shipped", "asOf": "2026-10-06", "source": _url,
         "pricedWhenWritten": 1, "stamped": 2, "readPriced": 3})
    check("rb8 (stamped 2, priced again 3, kept 1) the phrase states the mix "
          "of rates behind the figure, ahead of the kept-row count: %r"
          % (_rb_mix,),
          _rb_mix.startswith(_rb_shipped)
          and "; 2 row(s) at the rate stamped when written, 3 priced again at "
              "the rate in effect on their date" in _rb_mix
          and _rb_mix.index("stamped when written")
          < _rb_mix.index("keep the cost stored"))
    # The second direction: a phrase that always stated a mix would pass rb8.
    check("rb9 ...and a caller that carried no counts, or counts of zero, gets "
          "no mix clause at all - zero rows of each is not a mix: %r"
          % (_rb_shipped,),
          "stamped when written" not in _rb_shipped
          and M.rate_basis_phrase(
              {"basis": "shipped", "asOf": "2026-10-06", "source": _url,
               "stamped": 0, "readPriced": 0}) == _rb_shipped)
    # Routing. The ledger keeps the transcript's token counts and its model,
    # never `usage.inference_geo`, so every rate is the global-routing one.
    # Measured on 2026-10-15 over this machine's transcripts with
    #   grep -oh '"inference_geo":"[^"]*"' ~/.claude/projects/*/*.jsonl \
    #     | sort | uniq -c
    # which printed 1047 "global" and 34782 "not_available": the field IS in
    # the transcript, so the phrase says the ledger does not read it rather
    # than that it is not there.
    _routing = ("rows are priced at global routing; the ledger does not read "
                "a request's inference geo")
    _recorded = [_rb_shipped, _rb_man, _rb_cfg_nd, _rb_blank, _rb_kept, _rb_mix]
    check("rb10 every recorded basis states the routing its rates assume, "
          "once: %r" % ([p.count(_routing) for p in _recorded],),
          all(p.count(_routing) == 1 for p in _recorded))
    check("rb11 ...and an unrecorded basis states none, because it names no "
          "rate at all (rb5 holds the exact words): %r"
          % (M.rate_basis_phrase(None),),
          _routing not in M.rate_basis_phrase(None))
    import io as _io
    import os as _os
    import _output as _out
    with _io.open(_os.path.join(_out.PLUGIN_ROOT, "README.md"),
                  encoding="utf-8") as _fh:
        _readme = _fh.read()
    check("rb11b (the README's Token usage section) the README states the same "
          "routing basis the phrase prints, in its words, exactly once",
          M.ROUTING_BASIS == _routing and _readme.count(M.ROUTING_BASIS) == 1)
    # The tokens no rate covers, worded by the one helper every surface uses.
    _rb_unp = M.rate_basis_phrase(
        {"basis": "shipped", "asOf": "2026-10-06", "source": _url,
         "unpricedTokens": 2500000, "unpricedModels": ["claude-nonesuch-1"]})
    check("rb12 (2.5M tokens on one unpriced model) the phrase says how many "
          "tokens its cost leaves out, and on which model, in the words "
          "unpriced_phrase builds: %r" % (_rb_unp,),
          _rb_unp == _rb_shipped + "; 2.5M tokens unpriced (claude-nonesuch-1)"
          and M.unpriced_phrase(2500000, ["claude-nonesuch-1"])
          == "2.5M tokens unpriced (claude-nonesuch-1)"
          and M.unpriced_phrase(2500000) == "2.5M tokens unpriced")
    check("rb13 ...and no unpriced tokens is no clause, for zero, None, a bool "
          "or a negative count - and an unrecorded basis still says it: %r"
          % ([M.unpriced_phrase(v) for v in (0, None, True, -5)],),
          all(M.unpriced_phrase(v) == "" for v in (0, None, True, -5))
          and "tokens unpriced" not in _rb_shipped
          and M.rate_basis_phrase({"unpricedTokens": 1500})
          == "rate basis not recorded; 1.5K tokens unpriced")
    # all_unpriced: the one rule for when a cost cell says the word instead of
    # a figure. Partly priced keeps its figure; the total says the rest.
    check("rb14 a group is all-unpriced only when every one of its tokens is, "
          "and a group of no tokens is not",
          M.all_unpriced({"tokens": 5, "unpricedTokens": 5}) is True
          and M.all_unpriced({"tokens": 5, "unpricedTokens": 2}) is False
          and M.all_unpriced({"tokens": 0, "unpricedTokens": 0}) is False
          and M.all_unpriced({"tokens": 5}) is False)

    _default_basis_case(check)

    # cost_bands: the same sample gate, and a name that does not collide
    cb = M.cost_bands(man, ar)
    check("bands: 5 completed tasks clears the gate on the relative basis",
          cb["basis"] == "relative" and cb["sufficient"] is True
          and cb["sample"] == 5)
    _ti = M.task_index(man)
    _done_cost = {}
    for _r in ar:
        _t = _r.get("taskId")
        if _t and (_ti.get(_t) or {}).get("status") == "done":
            _done_cost[_t] = _done_cost.get(_t, 0.0) + _r["costUSD"]
    _dc = list(_done_cost.values())
    check("bands: thresholds ARE the project's own median and p90 "
          "(computed from completed tasks only)",
          cb["high"] == round(M._percentile(_dc, 50), 4)
          and cb["outlier"] == round(M._percentile(_dc, 90), 4)
          and cb["high"] <= cb["outlier"])
    check("bands: every classified task lands in exactly one band",
          sum(cb["counts"].values()) == len(cb["byTask"])
          and set(cb["byTask"].values()) <= set(M.BAND_ORDER))
    # COST_BAND_PARAMS is the ONE place the relative basis's shape is stated —
    # panel-server.py JSON-dumps this exact dict into the page as
    # __COST_BAND_PARAMS__, and panel.js reads it back instead of restating the
    # numbers. Pinned against LITERAL values (not re-derived through the
    # constant itself) so a skewed boundary here goes red by name instead of
    # trivially agreeing with itself.
    check("bands: COST_BAND_PARAMS is exactly {gate:5, high:p50, outlier:p90} "
          "— the values panel.js's __COST_BAND_PARAMS__ is generated from",
          M.COST_BAND_PARAMS == {"gate": 5, "percentileHigh": 50,
                                "percentileOutlier": 90})
    # And cost_bands() actually SOURCES its gate/percentiles from that constant
    # rather than a second copy of the numbers: recomputing the same run's
    # thresholds with literal 50/90 must match what cost_bands() returned.
    check("bands: gate and percentiles used ARE COST_BAND_PARAMS, not a "
          "restated copy — this is the constant the JS mirror is generated from",
          cb["gate"] == M.COST_BAND_PARAMS["gate"] == M.MIN_TASKS_FOR_PROJECTION
          and cb["high"] == round(M._percentile(_dc, 50), 4)
          and cb["outlier"] == round(M._percentile(_dc, 90), 4))
    cb_few = M.cost_bands({"phases": [{"id": "P1", "tasks": [
        {"id": "P1.1", "status": "done"}]}]},
        [mkrow(1, "claude-opus-5", "a@x", "P1.1", "P1", "task", 5.0)])
    check("bands: SUPPRESSED below the gate — no basis, no classification",
          cb_few["basis"] is None and cb_few["sufficient"] is False
          and cb_few["byTask"] == {}
          and cb_few["gate"] == M.MIN_TASKS_FOR_PROJECTION)
    check("bands: band_of returns None while suppressed, so callers cannot "
          "accidentally render a band that was never computed",
          M.band_of(cb_few, "P1.1") is None and M.band_of(None, "P1.1") is None)
    # A configured threshold is an opinion the user already holds, so it needs
    # no sample — but a malformed one must never classify anything.
    cb_abs = M.cost_bands(cb_few and {"phases": [{"id": "P1", "tasks": [
        {"id": "P1.1", "status": "done"}]}]},
        [mkrow(1, "claude-opus-5", "a@x", "P1.1", "P1", "task", 40.0)],
        {"bands": {"highUSD": 5, "outlierUSD": 20}})
    check("bands: an absolute basis needs no sample and is labelled as such",
          cb_abs["basis"] == "absolute" and cb_abs["sufficient"] is True
          and cb_abs["byTask"]["P1.1"] == "outlier")
    for bad in ({"highUSD": "x", "outlierUSD": 20}, {"highUSD": 50, "outlierUSD": 10},
                {"highUSD": 0, "outlierUSD": 10}, {"highUSD": 5}):
        got = M.cost_bands(man, ar, {"bands": bad})
        if got["basis"] != "relative":
            break
    else:
        bad = None
    check("bands: a garbled or inverted threshold pair falls back to the "
          "relative basis instead of classifying wrongly", bad is None)
    check("bands: the word 'risk' is not reused — that axis already exists",
          "risk" not in cb and set(M.BAND_ORDER) == {"typical", "high", "outlier"})

    # phase_budgets: an absent budget is "—", never 0% and never 100%.
    # Explicit rows, so the assertions do not silently depend on what some
    # other fixture happens to price out to.
    _brows = [mkrow(1, "claude-opus-5", "a@x", "P1.1", "P1", "task", 10.0),
              mkrow(2, "claude-opus-5", "a@x", "P2.1", "P2", "task", 13.0),
              mkrow(3, "claude-opus-5", "a@x", None, "P3", "phase", 99.0)]
    pb = M.phase_budgets({"phases": [
        {"id": "P1", "title": "Alpha", "budgetUSD": 40, "tasks": []},
        {"id": "P2", "title": "Beta", "budgetUSD": 10, "tasks": []},
        {"id": "P3", "title": "Gamma", "tasks": []}]}, _brows)
    _byid = {p["id"]: p for p in pb["phases"]}
    check("budget: a phase without one reports None, not zero",
          _byid["P3"]["budget"] is None and _byid["P3"]["pct"] is None
          and _byid["P3"]["over"] is False and _byid["P3"]["spent"] == 99.0)
    check("budget: spend is summed per phase from the ledger",
          _byid["P1"]["spent"] == 10.0 and _byid["P1"]["pct"] == 25.0
          and _byid["P1"]["over"] is False)
    check("budget: pct is uncapped so an overrun reads as an overrun",
          _byid["P2"]["pct"] == 130.0 and _byid["P2"]["over"] is True)
    check("budget: totals cover only the phases that declared a budget "
          "(P3's 99.0 must not inflate them)",
          pb["budgeted"] == 2 and pb["totalBudget"] == 50.0
          and pb["totalSpent"] == 23.0 and pb["anyOver"] is True)
    check("budget: a zero, negative, boolean or string budget is no budget",
          all(M.phase_budgets({"phases": [dict(
              {"id": "P1", "tasks": []}, budgetUSD=bad)]},
              ar)["phases"][0]["budget"] is None
              for bad in (0, -5, True, False, "40", None)))
    _signed = {"id": "P1", "status": "in_progress", "budgetUSD": 40,
               "review": {"status": "passed"},
               "tasks": [{"id": "P1.1", "status": "done"}]}
    _bs = M.phase_budgets({"phases": [_signed]}, _brows)["phases"][0]["status"]
    _bu = M.phase_budgets({"phases": [dict(_signed, review={"status": "pending"})]},
                          _brows)["phases"][0]["status"]
    check("budget: a row carries the phase's DERIVED status - a signed-off phase "
          "reads done beside its spend, as it does in the rollup; unsigned it "
          "still reads in_progress: %r" % ((_bs, _bu),),
          _bs == "done" and _bu == "in_progress")
    check("budget: no budgets anywhere -> totals are None, not 0",
          M.phase_budgets({"phases": [{"id": "P1", "tasks": []}]},
                        ar)["totalBudget"] is None)

    # retry_cost: retried and blocked reported apart, never summed
    rc = M.retry_cost(man, ar)
    check("retry: retried and blocked are SEPARATE figures",
          rc["retriedCost"] == 37.0 and rc["blockedCost"] == 7.0)
    check("retry: no combined 'waste' key exists to be misread",
          not any("waste" in k.lower() for k in rc))
    check("retry: the overlap between the two sets is stated, not hidden",
          rc["overlaps"] == 1)
    check("retry: percentages are of total spend",
          abs(rc["retriedPct"] - 100.0 * 37.0 / 59.0) < 0.2)

    # The alias, not a second definition - see test__usage_spend.py's note.
    import _usage_core as _core
    check("alias: _cost and task_index ARE _usage_core's, not same-named copies "
          "- the split moved them down a layer, so there is still exactly one "
          "definition of each",
          M._cost is _core._cost and M.task_index is _core.task_index)

    # gate_catches: the ledger's tally, folded into a verdict paired with cost -
    # never one figure without the other.
    tallies = {
        "lint": {"ran": 5, "failed": 2,
                 "lastFailedAt": "2026-01-05T00:00:00Z", "costMs": 4500},
        "typecheck": {"ran": 5, "failed": 0, "lastFailedAt": None,
                      "costMs": 900},
        "flaky-new": {"ran": 1, "failed": 0, "lastFailedAt": None,
                      "costMs": None},
    }
    gc = M.gate_catches(tallies, 2)
    # `.get(...)` throughout rather than `[...]`: this evidence has to fail
    # the CHECK it names when a key goes missing under a broken build, never
    # raise past it and take the cases after it down too - the four outcomes
    # a mutation can produce are told apart by which line prints, and an
    # unguarded index turns "the case failed" into "the suite never finished
    # reading the rest of its own cases".
    _byname = dict((g.get("name"), g) for g in gc)
    _lint = _byname.get("lint") or {}
    _typecheck = _byname.get("typecheck") or {}
    _flaky = _byname.get("flaky-new") or {}
    check("gate_catches: a gate that has caught something reports WHAT (the "
          "failed count) and WHEN (lastFailedAt), beside what it cost: %r"
          % (_lint,),
          _lint.get("verdict") == "catches"
          and _lint.get("failed") == 2
          and _lint.get("lastFailedAt") == "2026-01-05T00:00:00Z"
          and _lint.get("costMs") == 4500)
    check("gate_catches: an entry that has never caught anything is reported "
          "as such (neverCaught), not as a zero indistinguishable from one "
          "the ledger cannot speak to yet: %r" % ((_typecheck, _flaky),),
          _typecheck.get("verdict") == "neverCaught"
          and _typecheck.get("failed") == 0
          and _typecheck.get("verdict") != _flaky.get("verdict"))
    check("gate_catches: a ledger too short to support either claim says the "
          "question could not be answered (insufficient), never rounded up "
          "into a clean bill: %r" % (_flaky,),
          _flaky.get("verdict") == "insufficient"
          and _flaky.get("ran") is not None and _flaky.get("ran") < 2)
    check("gate_catches: every entry carries a `costMs`, even when it is None "
          "- a catch number never travels without a cost figure beside it, "
          "which is the whole point of pairing the two: %r" % (gc,),
          all("costMs" in g for g in gc) and all("failed" in g for g in gc))
    check("gate_catches: sorted by name, so a caller gets a stable order "
          "rather than whatever order the tallies dict happened to iterate",
          [g["name"] for g in gc] == ["flaky-new", "lint", "typecheck"])

    # gate_scope_comparison: a task's own narrowed gate against its phase's,
    # on the SAME task - answerable only when a task was measured both ways.
    _ev_one_scope_each = [
        {"taskId": "P1.1", "gateSource": "phase", "durationMs": 4000,
         "runId": "r1"},
        {"taskId": "P1.2", "gateSource": "task", "durationMs": 500,
         "runId": "r2"},
    ]
    scope_refused = M.gate_scope_comparison(_ev_one_scope_each)
    check("scope: refuses when no task in the history was ever measured "
          "under both its own narrowed gate and its phase's",
          scope_refused["verdict"] == M.CANNOT_COMPARE
          and scope_refused["tasksRecorded"] == 2)
    _ev_both_scopes = [
        {"taskId": "P1.1", "gateSource": "phase", "durationMs": 4000,
         "runId": "r1"},
        {"taskId": "P1.1", "gateSource": "task", "durationMs": 500,
         "runId": "r2"},
        {"taskId": "P1.1", "gateSource": "task", "durationMs": 700,
         "runId": "r3"},
        {"taskId": "P1.2", "gateSource": "phase", "durationMs": 300,
         "runId": "r4"},
        # noise this reading must survive without being fooled by it:
        {"taskId": "P1.1", "gateSource": "task", "durationMs": True,
         "runId": "bool-not-a-duration"},
        {"taskId": "P1.1", "gateSource": None, "durationMs": 900,
         "runId": "no-scope-declared"},
        "not-a-row-at-all",
    ]
    scope_cmp = M.gate_scope_comparison(_ev_both_scopes)
    check("scope: answers only for the task actually measured under both "
          "scopes - P1.2 never took its narrowed path and is left out",
          scope_cmp["verdict"] == "compared" and len(scope_cmp["tasks"]) == 1
          and scope_cmp["tasks"][0]["taskId"] == "P1.1")
    check("scope: durations are the mean of each scope's own runs, and a "
          "boolean durationMs is dropped rather than read as one",
          scope_cmp["tasks"][0]["narrowedRuns"] == 2
          and scope_cmp["tasks"][0]["narrowedMeanMs"] == 600.0
          and scope_cmp["tasks"][0]["phaseRuns"] == 1
          and scope_cmp["tasks"][0]["phaseMeanMs"] == 4000.0
          and scope_cmp["tasks"][0]["savedMs"] == 3400.0)

    # gate_reuse_comparison: a run that reused a verdict against the run it
    # repeated - answerable only when a reuseKey carries BOTH.
    _ev_no_shared_key = [
        {"reuseKey": "k1", "verdictSource": "reused", "durationMs": 50,
         "runId": "rA", "phaseId": "P1", "taskId": "P1.1"},
        {"reuseKey": "k2", "verdictSource": None, "durationMs": 900,
         "runId": "rB", "phaseId": "P1", "taskId": "P1.2"},
    ]
    reuse_refused = M.gate_reuse_comparison(_ev_no_shared_key)
    check("reuse: refuses when no reused row shares an identity with a "
          "row this history actually measured",
          reuse_refused["verdict"] == M.CANNOT_COMPARE
          and reuse_refused["reusedRowsSeen"] == 1)
    _ev_shared_key = [
        {"reuseKey": "k1", "verdictSource": None, "durationMs": 1200,
         "runId": "measured-1", "phaseId": "P1", "taskId": "P1.1"},
        {"reuseKey": "k1", "verdictSource": None, "durationMs": 1400,
         "runId": "measured-2", "phaseId": "P1", "taskId": "P1.1"},
        {"reuseKey": "k1", "verdictSource": "reused", "durationMs": 40,
         "runId": "reused-1", "phaseId": "P1", "taskId": "P1.1"},
        # noise: no identity at all, and a boolean duration
        {"reuseKey": None, "verdictSource": "reused", "durationMs": 10,
         "runId": "orphan-reuse"},
        {"reuseKey": "k1", "verdictSource": "reused", "durationMs": True,
         "runId": "bool-not-a-duration"},
    ]
    reuse_cmp = M.gate_reuse_comparison(_ev_shared_key)
    check("reuse: pairs the reused run against the mean of the measured "
          "runs sharing its identity, naming the run it came from",
          reuse_cmp["verdict"] == "compared" and len(reuse_cmp["runs"]) == 1
          and reuse_cmp["runs"][0]["runId"] == "reused-1"
          and reuse_cmp["runs"][0]["measuredMeanMs"] == 1300.0
          and reuse_cmp["runs"][0]["avoidedRunMs"] == 40.0
          and reuse_cmp["runs"][0]["savedMs"] == 1260.0)

    # sibling_spend_comparison: one task's spend against its phase-mates' -
    # reuses cost_bands' own sample floor, scoped to one phase.
    sib_manifest = {"phases": [
        {"id": "PA", "tasks": [{"id": "PA.%d" % i, "status": "done"}
                               for i in range(1, 6)]},
        {"id": "PB", "tasks": [{"id": "PB.1", "status": "done"},
                               {"id": "PB.2", "status": "done"}]},
    ]}
    sib_rows = (
        [mkrow(i, "claude-opus-5", "a@x", "PA.%d" % i, "PA", "task", cost)
         for i, cost in enumerate((10.0, 20.0, 30.0, 40.0, 50.0), start=1)]
        + [mkrow(i, "claude-opus-5", "a@x", "PB.%d" % i, "PB", "task", cost)
           for i, cost in enumerate((5.0, 7.0), start=1)])
    sib_cmp = M.sibling_spend_comparison(sib_manifest, sib_rows)
    check("sibling: PA clears the sample floor and is answered, PB does not "
          "and is named rather than silently missing",
          sib_cmp["verdict"] == "compared" and sib_cmp["gate"] == M.SIBLING_GATE
          and "PB" in sib_cmp["shortPhases"]
          and all(tid.startswith("PA.") for tid in sib_cmp["tasks"]))
    _pa30 = sib_cmp["tasks"]["PA.3"]           # its own cost is 30.0
    _pa_siblings = [10.0, 20.0, 40.0, 50.0]    # every OTHER PA task's cost
    check("sibling: the spread quoted for one task is its OWN phase-mates, "
          "excluding itself, matching the project's own percentile reader",
          _pa30["costUSD"] == 30.0 and _pa30["siblingCount"] == 4
          and _pa30["siblingMedianUSD"] == round(M._percentile(_pa_siblings, 50), 4)
          and _pa30["siblingP25USD"] == round(M._percentile(_pa_siblings, 25), 4)
          and _pa30["siblingP75USD"] == round(M._percentile(_pa_siblings, 75), 4))
    sib_all_short = M.sibling_spend_comparison(
        {"phases": [{"id": "PB", "tasks": [{"id": "PB.1", "status": "done"},
                                           {"id": "PB.2", "status": "done"}]}]},
        [mkrow(1, "claude-opus-5", "a@x", "PB.1", "PB", "task", 5.0),
         mkrow(2, "claude-opus-5", "a@x", "PB.2", "PB", "task", 7.0)])
    check("sibling: refuses, naming the gate and every phase that fell "
          "short of it, when NO phase in the history clears the floor",
          sib_all_short["verdict"] == M.CANNOT_COMPARE
          and sib_all_short["gate"] == M.SIBLING_GATE
          and sib_all_short["shortPhases"] == ["PB"])
    sib_no_data = M.sibling_spend_comparison(sib_manifest, [])
    check("sibling: a history with no cost-attributed task at all names "
          "THAT gap - never 'fell short', which would claim a phase was "
          "even in the running",
          sib_no_data["verdict"] == M.CANNOT_COMPARE
          and sib_no_data["shortPhases"] == []
          and "no usage ledger data" in sib_no_data["reason"])

    # plan_cost_claim: the three comparisons together, and never a fourth
    # field that folds them into the single ratio this whole design refuses.
    pc = M.plan_cost_claim(sib_manifest, sib_rows, _ev_both_scopes)
    check("planCost: assembles the three named comparisons, each independently "
          "verdicted, and nothing else",
          set(pc.keys()) == {"gateScope", "gateReuse", "siblingSpend"}
          and pc["gateScope"]["verdict"] == "compared"
          and pc["siblingSpend"]["verdict"] == "compared")


def _default_basis_case(check):
    """A table declaring its own `_default`, read end to end: the meter's scan
    writes the stamp and the phrase reads the count `priced_at_read` takes off
    it.

    The fixture's choices are what make it able to fail. Two models no named
    entry answers and one that a named entry does, so a stamp written on every
    row and a stamp written on none both disagree with the expected count. The
    table handed to `priced_at_read` carries NO `_default`, so the count can
    only come from the stamp the scan wrote, never from re-resolving the row
    against the table at read time. And the second phrase is built from a mix
    with no such rows, which is the twin: a clause that always fires prints
    `_default` there."""
    import json
    import shutil
    import tempfile
    import usage_ledger as ul

    rate = {"in": 5.0, "out": 25.0, "cacheW5m": 6.25, "cacheW1h": 10.0,
            "cacheR": 0.5}
    table = {"claude-opus-5": dict(rate), "_default": dict(rate, out=50.0)}

    def entry(mid, ts, model):
        return json.dumps({
            "type": "assistant", "timestamp": ts, "gitBranch": "main",
            "message": {"id": mid, "model": model, "usage": {
                "input_tokens": 10, "output_tokens": 20,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0}}})

    tmp = tempfile.mkdtemp(prefix="usage-economics-default-")
    try:
        main = os.path.join(tmp, "sess-default.jsonl")
        with open(main, "w", encoding="utf-8") as fh:
            for line in (entry("m1", "2026-09-01T10:00:00Z", "claude-opus-5"),
                         entry("m2", "2026-09-01T10:05:00Z", "claude-nonesuch-1"),
                         entry("m3", "2026-09-01T11:00:00Z", "claude-nonesuch-1"),
                         entry("m4", "2026-09-01T11:05:00Z", "claude-mystery-2")):
                fh.write(line + "\n")
        rows, _cur = ul.scan_transcripts(
            main, "sess-default", {}, {},
            {"backfillOnFirstRun": True, "pricing": table,
             "pricingAsOf": "2026-09-01"})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    stamped = sorted((r.get("model"), r.get("rateVia")) for r in rows)
    named_only = {"claude-opus-5": dict(rate)}
    mix = ul.priced_at_read(rows, named_only)["mix"]
    phrase = M.rate_basis_phrase(dict(
        {"basis": "config", "asOf": "2026-09-01", "source": None}, **mix))
    clean = M.rate_basis_phrase(dict(
        {"basis": "config", "asOf": "2026-09-01", "source": None},
        **ul.priced_at_read([r for r in rows
                             if r.get("model") == "claude-opus-5"],
                            named_only)["mix"]))
    check("a row priced by a declared _default is stamped so and the rate "
          "basis names how many rows and which models it priced (three rows "
          "over two unnamed models carry rateVia, the named one carries none, "
          "and a ledger no _default priced says nothing of it): %r"
          % ((stamped, phrase, clean),),
          stamped == [("claude-mystery-2", "_default"),
                      ("claude-nonesuch-1", "_default"),
                      ("claude-nonesuch-1", "_default"),
                      ("claude-opus-5", None)]
          and "rateVia" not in [r for r in rows
                                if r.get("model") == "claude-opus-5"][0]
          and phrase.count("_default") == 1
          and "3 row(s) priced at the table's declared _default rate" in phrase
          and "(claude-mystery-2, claude-nonesuch-1)" in phrase
          and "_default" not in clean)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__usage_economics.py --selftest\n")
    raise SystemExit(2)
