#!/usr/bin/env python3
"""
The cases for `_usage_overview.py` — what the Usage section shows on first
paint.

Every fragment here has a "renders nothing" branch, and half these cases are
about that branch rather than about the markup: the trend refuses to plot a
ledger whose peak is zero, the budget block refuses to draw "0 of 0", the author
chips refuse to compare a set of one. Each of those is a place where an empty
frame drawn to a scale nobody measured would look exactly like a measurement,
and each therefore gets **both** directions — the refusal, and the case that
would fail if the refusal became unconditional.

THE CONTEXT LINE IS WHERE THE BASIS LIVES. A cost is a claim, and the rate date
and source behind every dollar on screen render beside them. The phrase is
`rate_basis_phrase` over the payload's `pricingBasis` - the shared resolver's
answer - so the shipped table's own date and page are named when the shipped
table priced the rows, and "rates undated" is said only of a project table
that carries no date. A payload with no resolver answer says the basis is not
recorded rather than guessing one. And it is gated on there being spend to
price at all: a basis announced over an empty usage block is a basis for a
claim nobody made.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import calendar
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _usage_load as _load                        # noqa: E402
import _usage_overview as M                        # noqa: E402
import _usage_viz as _viz                          # noqa: E402
import _report_usage as _RU                        # noqa: E402

_UL = _loader.load_script("usage_ledger.py", modname="usage_ledger_for_cases")


def _u(**kw):
    u = {"totals": {"tokens": 1000, "costUSD": 1.0, "msgs": 10, "sessions": 1,
                    "cacheHitPct": 50.0},
         "counts": {"phases": 1, "people": 1, "models": 1, "sessions": 1,
                    "days": 2, "from": "2026-07-01", "to": "2026-07-02"},
         "showCost": True, "pricingStale": False,
         "cache": {"hitPct": 50.0, "inputCostVsFreshPct": 20.0},
         "coverage": {"attributedPct": 90.0, "taskLevelPct": 80.0},
         "unit": {}, "byAuthor": {}, "byPhase": {}, "byModel": {},
         "phaseTitles": {}, "daily": {}, "dailyCost": {}, "budgets": {}}
    u.update(kw)
    return u


def _day_after(day, n):
    """`day` (YYYY-MM-DD) moved `n` days on, as YYYY-MM-DD."""
    t = calendar.timegm(time.strptime(day, "%Y-%m-%d")) + n * 86400
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def _loaded_page(root, name, meta_usage, ledger_day):
    """The context line and the notices for a project on disk: a manifest
    carrying `meta_usage`, and a one-row ledger on `ledger_day`. Loaded through
    `_usage_load.load_usage`, so the staleness and the basis are the ones a
    real render computes, not ones a fixture dict asserts."""
    proj = os.path.join(root, name)
    mdir = os.path.join(proj, "docs", "audit")
    ldir = os.path.join(proj, ".claude", "usage")
    os.makedirs(mdir)
    os.makedirs(ldir)
    manifest = {"meta": {"version": 2, "repo": "x", "usage": meta_usage},
                "phases": [{"id": "P0", "title": "P", "status": "pending",
                            "tasks": [{"id": "P0.1", "title": "T",
                                       "status": "done"}]}]}
    mpath = os.path.join(mdir, "audit-plan.json")
    with io.open(mpath, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(manifest))
    row = {"ts": ledger_day + "T03", "model": "claude-opus-5",
           "author": "a@x.example", "phaseId": "P0", "taskId": "P0.1",
           "msgs": 1, "in": 1000, "out": 1000, "costUSD": 0.01}
    with io.open(os.path.join(ldir, ledger_day[:7] + ".jsonl"), "w",
                 encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row) + "\n")
    u = _load.load_usage(manifest, mpath, proj)
    return u, M._usage_context(u), M._usage_notices(u)


def _dates(html):
    return set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", html))


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- the context line: the basis for every dollar below it ---
    import usage_ledger as _ul
    _shipped = {"basis": "shipped", "asOf": _ul.PRICING_AS_OF,
                "source": _ul.PRICING_SOURCE_URL}
    out = M._usage_context(_u(pricingBasis={"basis": "manifest",
                                            "asOf": "2026-06-01",
                                            "source": None}))
    check("uo1 the context line names the rate date and where the table was "
          "declared, because every cost figure below is derived from it",
          "rates as of 2026-06-01" in out and "meta.usage.pricing" in out,
          out)
    out = M._usage_context(_u(pricingAsOf=None, pricingBasis=_shipped))
    check("uo1a ...and when the SHIPPED table priced the rows and the project "
          "declared no date, it names the shipped table's own date and source "
          "rather than calling the rates undated",
          ("rates as of %s" % _ul.PRICING_AS_OF) in out
          and _viz.e(_ul.PRICING_SOURCE_URL) in out
          and "undated" not in out, out)
    check("uo1b ...and the phrase is the one helper's, not a second wording "
          "of it", _viz.e(_ul.rate_basis_phrase(_shipped)) in out, out)
    out = M._usage_context(_u(pricingAsOf=None,
                              pricingBasis={"basis": "manifest", "asOf": None,
                                            "source": None}))
    check("uo2 ...and when the plan's OWN table priced them with NO date "
          "declared it says so, rather than borrowing the shipped table's "
          "date for a table that is not the shipped one",
          "rates undated" in out and "usage.pricingAsOf" in out
          and _ul.PRICING_AS_OF not in out, out)
    out = M._usage_context(_u())
    check("uo2a ...and a payload that carries no resolver answer says the "
          "basis is unrecorded rather than guessing one",
          "rate basis not recorded" in out and "rates as of" not in out, out)
    out = M._usage_context(_u(showCost=False, pricingAsOf=None,
                              pricingBasis=_shipped))
    check("uo3 ...and it is withheld entirely when showCost is off: a basis "
          "with no claim beside it is noise",
          "rate" not in out, out)
    out = M._usage_context(_u(totals={"tokens": 0, "costUSD": 0.0, "msgs": 0},
                              pricingAsOf=None, pricingBasis=_shipped))
    check("uo4 ...and it is gated on there being SPEND to price, not merely "
          "on showCost - 'rates undated' announced over an empty usage block "
          "is a basis for a claim nobody made", "rate" not in out, out)
    check("uo5 ...and a context with nothing to say renders as the empty "
          "string, not as an empty paragraph",
          M._usage_context({"showCost": False}) == "")

    # --- tiles ---
    out = M._usage_tiles(_u())
    check("uo6 the metric strip is five tiles at most - the restraint the "
          "whole section is built on, not everything that can be computed",
          out.count('class="tile"') <= 5 and out.count('class="tile"') >= 3,
          out.count('class="tile"'))
    out_nc = M._usage_tiles(_u(showCost=False))
    check("uo7 ...and the cost tile disappears with showCost off, so a page "
          "that shows no dollars really shows none",
          "equivalent cost" in out and "equivalent cost" not in out_nc, "")
    out = M._usage_tiles(_u(cache={"hitPct": 0.4, "inputCostVsFreshPct": 100}))
    check("uo8 ...and a tile value is FLOORED: a real 0.4% cache hit rendered "
          "`0%` would say the cache never hits, and a tile value stands alone",
          "&lt;1%" in out, out)

    # --- notices ---
    check("uo9 a healthy report has no notices at all",
          M._usage_notices(_u()) == "")
    _stale_pb = {"basis": "manifest", "asOf": "2026-06-01", "source": None}
    out = M._usage_notices(_u(pricingStale=True, pricingBasis=_stale_pb))
    check("uo10 ...and a stale price table is named with its date and its "
          "place in `rate_basis_phrase`'s own words, because every cost "
          "figure below is derived from it",
          "more than 90 days older" in out
          and _viz.e(_ul.rate_basis_phrase(_stale_pb)) in out, out)

    # --- the stale notice and the context line date ONE table ---
    # Loaded from disk rather than handed a dict, because the defect lived
    # between the two halves: the load dated the notice from the manifest's
    # `pricingAsOf` while the context line dated the table the resolver chose,
    # so a plan carrying a date and no table printed two dates for one table
    # and warned about a table that priced nothing.
    _root = tempfile.mkdtemp(prefix="audit-usage-overview-stale-")
    try:
        _near = _day_after(_ul.PRICING_AS_OF, 10)
        # The shipped table's phrase names its date and, beside it, the dates
        # of the rows dated apart: still one table, and every date it prints
        # is true of the rows it covers.
        _shipped_dates = {_ul.PRICING_AS_OF} | set(
            _ul.PRICING_ROW_AS_OF.values())
        _u32, _ctx32, _nt32 = _loaded_page(
            _root, "dated-no-table", {"pricingAsOf": "2025-01-01"}, _near)
        check("uo32 a manifest `pricingAsOf` with NO manifest table dates "
              "nothing: the page names one date for the price table - the "
              "table that priced the rows - and raises no stale notice about "
              "a table that priced nothing: dates %r, notices %r"
              % (sorted(_dates(_ctx32 + _nt32) - {_near}), _nt32),
              _u32 is not None and _u32["pricingBasis"]["basis"] == "shipped"
              and _dates(_ctx32 + _nt32) - {_near} == _shipped_dates
              and "more than 90 days older" not in _nt32)
        _old_table = {"claude-opus-5": {"in": 1.0, "out": 2.0, "cacheW5m": 1.0,
                                        "cacheW1h": 1.0, "cacheR": 0.1}}
        _u33, _ctx33, _nt33 = _loaded_page(
            _root, "old-own-table",
            {"pricing": _old_table, "pricingAsOf": "2025-01-01"}, _near)
        check("uo33 ...while an old DATED table the resolver chose still "
              "raises the notice, once, naming the same date and the same "
              "place as the context line - one date for the table across "
              "the page: dates %r, notices %r"
              % (sorted(_dates(_ctx33 + _nt33) - {_near}), _nt33),
              _u33 is not None and _u33["pricingBasis"]["basis"] == "manifest"
              and _nt33.count("more than 90 days older") == 1
              and _viz.e(_ul.rate_basis_phrase(_u33["pricingBasis"])) in _nt33
              and _dates(_ctx33 + _nt33) - {_near} == {"2025-01-01"})
        _far = _day_after(_ul.PRICING_AS_OF, 200)
        _u34, _ctx34, _nt34 = _loaded_page(_root, "old-shipped", {}, _far)
        check("uo34 ...and so does the SHIPPED table, when it is the one that "
              "priced the rows and the ledger has outrun it - the notice "
              "follows the resolver's date, not a manifest key: notices %r"
              % (_nt34,),
              _u34 is not None and _u34["pricingBasis"]["basis"] == "shipped"
              and _nt34.count("more than 90 days older") == 1
              and _viz.e(_ul.rate_basis_phrase(_u34["pricingBasis"])) in _nt34
              and _dates(_ctx34 + _nt34) - {_far} == _shipped_dates)
    finally:
        shutil.rmtree(_root, ignore_errors=True)
    out = M._usage_notices(_u(coverage={"attributedPct": 0.4,
                                        "taskLevelPct": 0.0, "warn": True}))
    check("uo11 ...and the low-coverage notice floors its share: it fires "
          "precisely when coverage is low, so it is the sentence most likely "
          "to land in the 0-to-1 window, and 'Only 0% is attributed' "
          "contradicts the breakdowns it introduces", "&lt;1%" in out, out)

    # --- the one dominant chart ---
    check("uo12 the trend needs at least two days to be a trend",
          M._usage_trend(_u(daily={"2026-07-01": 5})) == "")
    check("uo13 ...and a peak of ZERO plots nothing rather than a flat 1px "
          "baseline under an axis reading '1' - the `or 1` this section "
          "refuses, in the place it would have been least visible",
          M._usage_trend(_u(daily={"2026-07-01": 0, "2026-07-02": 0})) == "")
    out = M._usage_trend(_u(daily={"2026-07-01": 5, "2026-07-02": 10}))
    check("uo14 ...and a real series does plot, which is the case that fails "
          "if either refusal becomes unconditional",
          '<svg class="cols"' in out and 'class="col"' in out, out[:80])
    # Judged over what is INSIDE the <svg>, not over document order: the first
    # version of this case compared two `.index()` values and passed happily
    # when the two format placeholders were merely swapped. What has to be true
    # is that no tick span is inside the scaled coordinate system at all.
    _inside = out[out.index("<svg"):out.index("</svg>")]
    check("uo15 ...and NO axis label is inside the SVG - they are HTML at the "
          "same percentage offsets, because the columns stretch to fill the "
          "width and anything drawn inside a non-uniformly scaled coordinate "
          "system stretches with them (labels came out 49% too wide)",
          '<div class="xts">' in out and 'class="xt"' not in _inside
          and out.count('class="xt"') >= 2, _inside[-120:])
    check("uo16 ...and every column carries its own day, because the global "
          "date range dims the ones outside it client-side",
          out.count('data-d="2026-07-01"') >= 1, "")

    # --- budget ---
    check("uo17 no phase with a budget renders NOTHING: an empty frame "
          "reading '0 of 0' is worse than silence",
          M._budget_block(_u(budgets={"phases": [{"id": "P0", "title": "t",
                                                  "budget": 0, "pct": 0,
                                                  "over": False,
                                                  "spent": 0}]})) == "")
    out = M._budget_block(_u(budgets={
        "phases": [{"id": "P0", "title": "t", "budget": 40.0, "pct": 130.0,
                    "over": True, "spent": 52.0},
                   {"id": "P1", "title": "u", "budget": 0, "pct": 0,
                    "over": False, "spent": 1.0}]}))
    check("uo18 ...while a declared budget draws, the fill CAPS at 100% "
          "because a bar cannot draw past its track, and the number beside it "
          "does not - so the overrun stays visible",
          "width:100.0%" in out and ">130%<" in out, out[:200])
    check("uo19 ...and an unbudgeted phase is COUNTED and named as a "
          "footnote, never drawn as a 0% bar: an unbudgeted phase is not a "
          "phase at zero",
          "1 phase(s) have no" in out and out.count('class="nm"') == 1, out[-260:])
    _budget_fixture = {"phases": [{"id": "P0", "title": "t", "budget": 40.0,
                                   "pct": 130.0, "over": True, "spent": 52.0}]}
    out_nc = M._budget_block(_u(showCost=False, budgets=_budget_fixture))
    check("uo19b ...and the WHOLE block is DROPPED ENTIRELY with showCost "
          "off, gated INSIDE this function because its caller "
          "(_report_usage.py) calls it unconditionally: a budget bar IS a "
          "spend-versus-budget comparison, so with no dollars to compare "
          "there is no claim left to make, not a dollar-free reword",
          out_nc == "", out_nc)
    check("uo19c ...and with showCost on the SAME fixture the block still "
          "draws - the twin that fails if the gate becomes unconditional",
          M._budget_block(_u(budgets=_budget_fixture)) != "", "")

    # --- author chips ---
    check("uo20 one author renders no chips: a set of one has nothing to "
          "compare", M._author_chips(_u(byAuthor={"a": {"tokens": 1,
                                                        "costUSD": 0.1,
                                                        "msgs": 1}})) == "")
    out = M._author_chips(_u(byAuthor={"a": {"tokens": 3, "costUSD": 0.1,
                                             "msgs": 1},
                                       "b": {"tokens": 1, "costUSD": 0.1,
                                             "msgs": 1}}))
    check("uo21 ...and two do, ranked by spend, each carrying its own "
          "pre-formatted totals so report.js writes the summary off the page "
          "rather than through a second implementation of the arithmetic",
          out.count('class="fchip"') == 2 and 'data-tokens=' in out
          and out.index('data-au="a"') < out.index('data-au="b"'), "")
    check("uo22 ...and the note says exactly what the chips scope, because "
          "tasks record no author and the chips must not claim the task table",
          "records no author" in out, "")
    out = M._author_chips(_u(byAuthor={"a": {"tokens": 0, "costUSD": 0.0,
                                             "msgs": 0},
                                       "b": {"tokens": 0, "costUSD": 0.0,
                                             "msgs": 0}}))
    check("uo23 ...and with every author at zero the share is `?`, not a "
          "confident `0%`: no `or 1` fabricating a denominator here either",
          'data-share="?"' in out, out[:200])

    # --- each author's figure carries its basis ---
    _two = {"a": {"tokens": 3, "costUSD": 0.1, "msgs": 1},
            "b": {"tokens": 1, "costUSD": 0.1, "msgs": 1}}
    _basis = {"a": {"ledger": 3, "journal": 0, "says": "metered on this machine"},
                 "b": {"ledger": 0, "journal": 1,
                       "says": "from the shared journal"}}
    _ub = _u(byAuthor=_two, authorBasis=_basis,
             authorJournal={"note": "Per-author views read both."})
    out = M._author_chips(_ub)
    check("uo23b each author chip carries the basis of its figure, so the "
          "note report.js writes says where it came from",
          out.count('data-basis="metered on this machine"') == 1
          and out.count('data-basis="from the shared journal"') == 1, out[:300])
    out = M._ranked(_ub, "byAuthor", "By author", row_attr="data-author")
    check("uo23c a By author row the journal fed is marked journal and its "
          "hover names the basis; a row metered here is not marked: %r"
          % (out[:600],),
          out.count("&middot; journal") == 1
          and "basis\tfrom the shared journal" in out
          and "basis\tmetered on this machine" in out)
    out = M._author_note(_ub)
    check("uo23d the author section's note is rendered from the payload, and "
          "not at all with no author list to annotate",
          "Per-author views read both." in out
          and M._author_note(_u(authorJournal={"note": "x"})) == "")

    # --- ranked lists ---
    check("uo24 a ranked list over no data renders nothing",
          M._ranked(_u(), "byPhase", "By phase") == "")
    data = dict(("p%d" % i, {"tokens": 100 - i, "costUSD": 0.1, "msgs": 1})
                for i in range(12))
    out = M._ranked(_u(byPhase=data), "byPhase", "By phase")
    check("uo25 ...and past TOP_N the tail is FOLDED and SAID, never silently "
          "cut: a categorical palette cannot keep adjacent pairs "
          "distinguishable past that, so folding is a correctness bound",
          out.count('class="rank"') == M.TOP_N + 1 and "other (4)" in out,
          out.count('class="rank"'))
    # The unattributed bucket is stated once and never ranked.
    _rows = [{"ts": "2026-07-01T10", "in": 7000, "msgs": 1},
             {"ts": "2026-07-01T11", "in": 3000, "msgs": 1, "agentId": "a1"},
             {"ts": "2026-07-02T10", "in": 100, "msgs": 1, "phaseId": "P0"},
             {"ts": "2026-07-02T11", "in": 50, "msgs": 1, "phaseId": "P1"}]
    _un = _load.unattributed_block(_rows, "2026-07-02", _UL)
    _bp = {"--": {"tokens": 10000, "costUSD": 0.1, "msgs": 2},
           "P0": {"tokens": 100, "costUSD": 0.1, "msgs": 1},
           "P1": {"tokens": 50, "costUSD": 0.1, "msgs": 1}}
    out = M._ranked(_u(byPhase=_bp, unattributed=_un,
                       phaseTitles={"P0": "a", "P1": "b"}),
                    "byPhase", "By phase")
    check("uo26 the By phase list scales among phases: the largest phase is "
          "drawn at 100%% width and no row is the unattributed bucket, by "
          "word or by key",
          out.count('class="rank"') == 2 and "width:100.0%" in out
          and "width:50.0%" in out and "Uncategorized" not in out
          and '<span class="nm">--</span>' not in out, out)
    check("uo26b ...and ONE statement follows the bars: tokens, share of ALL "
          "spend (the grand total keeps the bucket), the main-loop/subagent "
          "split, and the pointer",
          out.count('class="muted small unattr"') == 1
          and "10.0K tokens, 99% of all spend" in out
          and "7.0K in the main loop, 3.0K in subagents" in out
          and "/audit:usage --attr unattributed" in out
          and "of all spend, this included" in out, out)
    out = M._ranked(_u(byPhase={"--": _bp["--"]},
                       unattributed=_load.unattributed_block(_rows[:2], None,
                                                          _UL)),
                    "byPhase", "By phase")
    check("uo26c ...and a ledger that is ALL unattributed draws no bar and "
          "says so, never an empty chart",
          'class="rank"' not in out and "No phase bars" in out, out)
    out = M._ranked(_u(byPhase={"a": {"tokens": 1, "costUSD": 0.1, "msgs": 1},
                                "b": {"tokens": 10000, "costUSD": 0.1,
                                      "msgs": 1}}), "byPhase", "By phase")
    check("uo27 ...and a real-but-tiny row is floored to a visible 0.8% "
          "track: a row at 0.08% of the peak paints an empty bar, which reads "
          "as 'no data' rather than 'a little'", "width:0.8%" in out, out[:400])
    # An unpriced model's cost is not $0.00: no rate covers it, so the cost
    # cell says so, in the row and in its hover. A partly priced model keeps
    # its figure - the rate line beside the total counts the rest.
    out = M._ranked(_u(byModel={
        "claude-x-1": {"tokens": 500, "costUSD": 0.0, "msgs": 2,
                       "unpricedTokens": 500},
        "claude-opus-5": {"tokens": 900, "costUSD": 0.25, "msgs": 3,
                          "unpricedTokens": 100}}), "byModel", "By model")
    _unp_row = [r for r in out.split('<div class="rank"') if "claude-x-1" in r]
    check("uo35 (a model with every token unpriced) its row reads 'unpriced' "
          "beside its tokens, in the row and in the hover, and never $0.00: %r"
          % (_unp_row,),
          len(_unp_row) == 1 and "500 &middot; unpriced" in _unp_row[0]
          and _unp_row[0].count("unpriced") == 2
          and "$0.00" not in _unp_row[0])
    _part_row = [r for r in out.split('<div class="rank"')
                 if "claude-opus-5" in r]
    check("uo36 ...while a partly priced model keeps its dollar figure - the "
          "case that fails if every row with an unpriced token says the word",
          len(_part_row) == 1 and "unpriced" not in _part_row[0]
          and "$0.25" in _part_row[0])

    # --- the cost-per-task tile's coverage note ---
    out = M._usage_tiles(_u(unit={"costPerTask": 0.5, "completed": 3,
                                  "doneTaskCoverage": {"done": 5, "priced": 3}}))
    check("uo30 the cost-per-task tile's sub-line names priced versus done "
          "tasks, and says main-loop spend is never attributed to a task - "
          "the basis for a figure that could otherwise be read as covering "
          "every finished task",
          "5 done task(s), 3 are priced" in out
          and "main-loop spend is not attributed to a task" in out, out)
    out_nc = M._usage_tiles(_u(showCost=False,
                               unit={"costPerTask": 0.5, "completed": 3,
                                     "doneTaskCoverage": {"done": 5,
                                                          "priced": 3}}))
    check("uo31 ...and with showCost off the tile AND its coverage basis are "
          "both absent - a basis with no claim beside it is noise",
          "cost per task" not in out_nc and "done task(s) priced" not in out_nc,
          out_nc)

    # --- the aliases ---
    _names = ("_usage_context", "_usage_tiles", "_usage_notices",
              "_usage_trend", "_budget_block", "_author_chips", "_ranked")
    _forked = [n for n in _names if getattr(_RU, n) is not getattr(M, n)]
    check("uo28 every fragment `_report_usage` re-exports from here IS this "
          "module's function: %r" % (_forked,), _forked == [])
    _shared = ("TOP_N", "e", "_delta", "_fill_pct", "_fmt_cost", "_fmt_pct",
               "_fmt_tokens", "_hover_share", "_tile", "_tip")
    _drift = [n for n in _shared if getattr(M, n) is not getattr(_viz, n)]
    check("uo29 ...and every primitive it draws with is `_usage_viz`'s "
          "object, so the divide rule has one implementation across both "
          "halves of the section: %r" % (_drift,), _drift == [])


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__usage_overview.py --selftest\n")
    raise SystemExit(2)
