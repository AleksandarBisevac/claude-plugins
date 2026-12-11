#!/usr/bin/env python3
"""
The cases for `_usage_markdown.py` — the Usage section's Markdown twin.

This table is not a summary of the charts and not decoration: three light-mode
categorical slots sit under 3:1 contrast, and this table IS the documented
relief for that. So the cases here are mostly about PARITY — the twin must hold
every number the charts encode in colour, must apply the same floors, and must
not know a month the page does not.

The floor matters more here than anywhere else, and for a reason that is easy to
get backwards: a `0%` printed here where the page prints `<1%` would make the
accessibility relief the *less* honest of the two documents.

Markdown carries the bare `<1%` and the bare `<$0.01` — no escaping — the way it
already carries every other formatter's output, and a case pins that, because
the HTML twin escapes both and a shared helper could quietly start escaping for
both.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _usage_markdown as M                        # noqa: E402
import _usage_viz as _viz                          # noqa: E402
import _ui_theme as _theme                         # noqa: E402
import _report_usage as _RU                        # noqa: E402
import _report_md as _RMD                          # noqa: E402
import _loader                                     # noqa: E402
import _usage_load as _load                        # noqa: E402

_UL = _loader.load_script("usage_ledger.py", modname="usage_ledger_for_cases")


def _u(**kw):
    u = {"totals": {"tokens": 1000, "costUSD": 1.0, "msgs": 10, "sessions": 2,
                    "cacheHitPct": 50.0},
         "showCost": True, "pricingAsOf": "2026-06-01",
         "pricingBasis": {"basis": "manifest", "asOf": "2026-06-01",
                          "source": None},
         "byPhase": {"P0": {"tokens": 600, "costUSD": 0.6, "msgs": 6}},
         "byModel": {"opus": {"tokens": 1000, "costUSD": 1.0, "msgs": 10}},
         "byAuthor": {}, "monthly": {}, "unit": {}, "retry": {},
         "cache": {}, "coverage": {}, "routing": {}}
    u.update(kw)
    return u


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- the cell escaper ---
    check("um1 a pipe is escaped and a newline is flattened - the only two "
          "metacharacters that would break a table row",
          M._md("a|b\nc") == "a\\|b c", M._md("a|b\nc"))
    check("um2 ...and None renders the em dash, so an absent value is a "
          "visible gap rather than the word 'None'", M._md(None) == "—",
          M._md(None))
    check("um3 ...and raw HTML passes through unescaped: this document is "
          "read by GitHub, and hardening is `render_html`'s job",
          M._md("<b>x</b>") == "<b>x</b>", M._md("<b>x</b>"))

    # --- the gate ---
    check("um4 no usage renders nothing at all",
          M._usage_md(None) == "" and M._usage_md({}) == "")
    check("um5 ...and a ledger with zero tokens renders nothing either: an "
          "empty table is not a measurement",
          M._usage_md({"totals": {"tokens": 0}}) == "")

    # --- the header line ---
    out = M._usage_md(_u())
    check("um6 the header carries the totals, the session count and the cache "
          "hit - the numbers the tiles show",
          "**Total:**" in out and "2 session(s)" in out
          and "cache hit 50%" in out, out.split("\n")[3])
    import usage_ledger as _ul
    import _usage_overview as _UO
    check("um7 ...and the rate basis, the SAME phrase the HTML context line "
          "states - one helper's words over one resolver answer",
          ("· %s" % _ul.rate_basis_phrase(_u()["pricingBasis"])) in out
          and "rates as of 2026-06-01" in out
          and _viz.e(_ul.rate_basis_phrase(_u()["pricingBasis"]))
          in _UO._usage_context(_u()), out.split("\n")[3])
    _shipped = {"basis": "shipped", "asOf": _ul.PRICING_AS_OF,
                "source": _ul.PRICING_SOURCE_URL}
    out_sh = M._usage_md(_u(pricingAsOf=None, pricingBasis=_shipped))
    check("um8 ...and when the shipped table priced the rows with no project "
          "date, it names the shipped table's date and source rather than "
          "calling the rates undated",
          ("rates as of %s" % _ul.PRICING_AS_OF) in out_sh
          and _ul.PRICING_SOURCE_URL in out_sh and "undated" not in out_sh,
          out_sh.split("\n")[3])
    out_nd = M._usage_md(_u(pricingAsOf=None, pricingBasis={
        "basis": "manifest", "asOf": None, "source": None}))
    check("um8a ...while the plan's own table with no date says so, rather "
          "than borrowing a date this project never chose",
          "rates undated" in out_nd and _ul.PRICING_AS_OF not in out_nd,
          out_nd.split("\n")[3])
    out_nc = M._usage_md(_u(showCost=False))
    check("um9 ...and with showCost off it carries neither the cost nor the "
          "rate basis: a basis with no claim beside it is noise here too",
          "equiv" in out and "equiv" not in out_nc and "rates" not in out_nc,
          "")

    # --- the breakdown tables ---
    # ONE author, not none: an empty byAuthor cannot tell `> 1` from `> 0`,
    # which is how the first version of this case survived that mutation.
    out_one = M._usage_md(_u(byAuthor={"a": {"tokens": 10, "costUSD": 1.0,
                                             "msgs": 10}}))
    check("um10 By phase and By model always render; By author only when "
          "there is more than one author to compare, the same gate the chips "
          "use - so a SINGLE author still gets no table",
          "### By phase" in out and "### By model" in out
          and "### By author" not in out_one, "")
    out_two = M._usage_md(_u(byAuthor={"a": {"tokens": 6, "costUSD": 0.1,
                                             "msgs": 1},
                                       "b": {"tokens": 4, "costUSD": 0.1,
                                             "msgs": 1}}))
    check("um11 ...and two authors do render it - the case that fails if the "
          "gate is dropped or inverted", "### By author" in out_two, "")
    out_basis = M._usage_md(_u(
        byAuthor={"a": {"tokens": 6, "costUSD": 0.1, "msgs": 1},
                  "b": {"tokens": 4, "costUSD": 0.1, "msgs": 1}},
        authorBasis={"a": {"says": "metered on this machine"},
                     "b": {"says": "from the shared journal"}},
        authorJournal={"note": "Per-author views read the journal too."}))
    check("um11d the twin's By author block reads the same combined data: a "
          "basis column naming each author's source, and the section's note",
          "| basis |" in out_basis
          and out_basis.count("from the shared journal |") == 1
          and out_basis.count("metered on this machine |") == 1
          and "Per-author views read the journal too." in out_basis,
          out_basis)
    out_unp = M._usage_md(_u(byModel={
        "claude-x-1": {"tokens": 400, "costUSD": 0.0, "msgs": 4,
                       "unpricedTokens": 400},
        "opus": {"tokens": 600, "costUSD": 1.0, "msgs": 6,
                 "unpricedTokens": 0}}))
    check("um11b (one model wholly unpriced) the By model table says "
          "'unpriced' in that model's cost cell, never $0.00, and keeps the "
          "priced model's figure: %r"
          % ([ln for ln in out_unp.splitlines() if ln.startswith("| claude")
              or ln.startswith("| opus")],),
          "| claude-x-1 | 400 | unpriced | 4 |" in out_unp
          and "| opus | 600 | $1.00 | 6 |" in out_unp
          and out_unp.count("unpriced") == 1)
    _rows = [{"ts": "2026-07-01T10", "in": 7000, "msgs": 1},
             {"ts": "2026-07-01T11", "in": 3000, "msgs": 1, "agentId": "a1"},
             {"ts": "2026-07-02T10", "in": 100, "msgs": 1, "phaseId": "P0"}]
    out_unc = M._usage_md(_u(
        byPhase={"--": {"tokens": 10000, "costUSD": 0.1, "msgs": 2},
                 "P0": {"tokens": 100, "costUSD": 0.1, "msgs": 1}},
        unattributed=_load.unattributed_block(_rows, None, _UL)))
    _tbl = out_unc.split("### By phase")[1].split("### By model")[0]
    check("um12 the By phase table has no unattributed row - not by word, not "
          "by storage key - and ONE statement follows it: tokens, share of "
          "all spend, the main-loop/subagent split and the pointer",
          "| P0 |" in _tbl and "| -- |" not in _tbl
          and _theme.UNCATEGORIZED not in _tbl
          and _tbl.count("Unattributed spend") == 1
          and "10.0K tokens, 99% of all spend" in _tbl
          and "7.0K in the main loop, 3.0K in subagents" in _tbl
          and "/audit:usage --attr unattributed" in _tbl
          and _tbl.index("| P0 |") < _tbl.index("Unattributed spend"), _tbl)
    out_all = M._usage_md(_u(
        byPhase={"--": {"tokens": 10000, "costUSD": 0.1, "msgs": 2}},
        unattributed=_load.unattributed_block(_rows[:2], None, _UL)))
    check("um12b ...and a ledger that is ALL unattributed prints the "
          "statement under the heading with no table at all",
          "### By phase" in out_all and "Unattributed spend" in out_all
          and "| phase |" not in out_all, out_all)
    check("um13 ...and the cost COLUMN disappears with showCost off, header "
          "separator included - a half-dropped column would misalign every row",
          "| tokens | cost | msgs |" in out
          and "| tokens | msgs |" in out_nc, "")

    # --- the floors, which is the whole reason this table is the relief ---
    out_tiny = M._usage_md(_u(cache={"hitPct": 0.4,
                                     "inputCostVsFreshPct": 100},
                              coverage={"attributedPct": 0.4,
                                        "taskLevelPct": 0.0}))
    check("um14 every rate is floored exactly as its HTML twin is: a `0%` "
          "printed here where the page prints `<1%` would make the documented "
          "relief the less honest of the two documents",
          "<1% hit" in out_tiny, "")
    check("um15 ...and it carries the BARE `<1%`, unescaped, the way it "
          "already carries `_fmt_cost`'s bare `<$0.01`",
          "&lt;" not in out_tiny, "")
    check("um16 ...while a genuine zero still prints `0%` - the case that "
          "fails if the floor becomes unconditional",
          "0% of spend attributed" in M._usage_md(
              _u(coverage={"attributedPct": 0.0, "taskLevelPct": 0.0})), "")

    # --- the analytics parity ---
    out_e = M._usage_md(_u(unit={"costPerTask": 0.5, "completed": 4, "gate": 5},
                           retry={"totalCost": 1.0, "retriedCost": 0.4,
                                  "retriedTasks": 2, "retriedPct": 40.0,
                                  "blockedCost": 0.1, "blockedTasks": 1}))
    check("um17 the Economics list carries the same caveat the page does - "
          "retried spend is not wasted spend, because the ledger buckets by "
          "hour and not by attempt",
          "### Economics" in out_e
          and "Not the same as wasted spend" in out_e, "")
    check("um18 ...and a projection below the sample gate is reported as "
          "SUPPRESSED with both numbers, never omitted silently",
          "suppressed — needs 5 completed tasks, has 4" in out_e, "")
    _proj_unit = {"costPerTask": 0.5, "completed": 9, "gate": 5,
                 "sufficient": True, "remaining": 3,
                 "projection": {"low": 1.0, "high": 3.0}}
    _retry = {"totalCost": 1.0, "retriedCost": 0.4, "retriedTasks": 2,
             "retriedPct": 40.0, "blockedCost": 0.1, "blockedTasks": 1}
    out_dollar = M._usage_md(_u(unit=_proj_unit, retry=_retry))
    check("um18b a projection past the sample gate and the retry/blocked "
          "facts are all dollar figures, and all three render with showCost "
          "on",
          "Projection" in out_dollar and "$1.00" in out_dollar
          and "Retried tasks" in out_dollar and "Blocked tasks" in out_dollar,
          out_dollar)
    out_nc = M._usage_md(_u(showCost=False, unit=_proj_unit, retry=_retry))
    check("um18c ...and all three are DROPPED ENTIRELY with showCost off, "
          "not reworded dollar-free and not misreported as sample-"
          "suppressed (this fixture IS sufficient - a widened `if` would "
          "have sent it into the sample-gate branch instead, claiming "
          "'needs 5, has 9' for a reason that is not why it is hidden)",
          "Projection" not in out_nc and "$1.00" not in out_nc
          and "Retried tasks" not in out_nc and "Blocked tasks" not in out_nc,
          out_nc)
    out_m = M._usage_md(_u(monthly={
        "months": ["2026-06", "2026-07"],
        "ledger": {"2026-06": {"tokens": 5, "costUSD": 0.1, "msgs": 1},
                   "2026-07": {"tokens": 6, "costUSD": 0.1, "msgs": 1}},
        "plan": {"2026-06": {"tasksCompleted": 1}, "2026-07": {}}}))
    check("um19 the monthly table shares the HTML's two-active-months gate "
          "and its derivation note, so the twin cannot know months the page "
          "does not",
          "### Month by month" in out_m and "completedAt" in out_m, "")
    check("um20 ...and one active month renders no monthly table here either",
          "### Month by month" not in M._usage_md(_u(monthly={
              "months": ["2026-06"],
              "ledger": {"2026-06": {"tokens": 5, "msgs": 1}},
              "plan": {}})), "")
    out_r = M._usage_md(_u(routing={
        "risks": ["high"],
        "byRisk": {"high": {"opus": {"tasks": 3, "costPerTask": 0.5,
                                     "meanAttempts": 1.2}}}}))
    check("um21 the routing table carries the WHY as well as the numbers: "
          "compared inside a band on purpose, because hard work is routed to "
          "the stronger model deliberately",
          "### Model cost within each risk band" in out_r
          and "would flag that working system as a fault" in out_r, "")

    # --- the coverage note beside every cost-per-task fact ---
    out_cov = M._usage_md(_u(unit={"costPerTask": 0.5, "completed": 3,
                                   "doneTaskCoverage": {"done": 5, "priced": 3}},
                             routing={"risks": ["high"],
                                      "byRisk": {"high": {
                                          "opus": {"tasks": 3,
                                                   "costPerTask": 0.5,
                                                   "meanAttempts": 1.2}}}}))
    check("um25 the 'Cost per completed task' fact carries the same coverage "
          "the HTML tile states, so the twin's claim has the same basis",
          "Cost per completed task" in out_cov
          and "5 done task(s), 3 are priced" in out_cov
          and "main-loop spend is not attributed to a task" in out_cov, out_cov)
    check("um26 ...and the 'Model cost within each risk band' section states "
          "it too, because its own cost/task column makes the same claim",
          out_cov.count("main-loop spend is not attributed to a task") == 2,
          out_cov)
    out_nocov = M._usage_md(_u(unit={"costPerTask": 0.5, "completed": 3}))
    check("um27 ...and with no done task in the plan at all, there is "
          "nothing to cover yet, so the fact carries no coverage sentence",
          "Cost per completed task" in out_nocov
          and "main-loop spend" not in out_nocov, out_nocov)

    # --- costPerTask dollar figures withheld with showCost off ---
    out_nc_cov = M._usage_md(_u(showCost=False,
                                unit={"costPerTask": 0.5, "completed": 3,
                                      "doneTaskCoverage": {"done": 5,
                                                           "priced": 3}},
                                routing={"risks": ["high"],
                                         "byRisk": {"high": {
                                             "opus": {"tasks": 3,
                                                      "costPerTask": 0.5,
                                                      "meanAttempts": 1.2}}}}))
    check("um28 the 'Cost per completed task' fact is a dollar figure derived "
          "from costPerTask, so it is withheld with showCost off - the same "
          "gate the HTML tile applies to the same figure",
          "Cost per completed task" not in out_nc_cov, out_nc_cov)
    check("um29 ...and its coverage note goes with it: a basis for a claim "
          "that is not on the page would be noise",
          "main-loop spend" not in out_nc_cov, out_nc_cov)
    check("um30 ...and the 'Model cost within each risk band' table's "
          "cost/task COLUMN disappears too, header and cells together, while "
          "the table itself still states tasks and mean attempts",
          "### Model cost within each risk band" in out_nc_cov
          and "cost/task" not in out_nc_cov
          and "| risk | model | tasks | mean attempts |" in out_nc_cov, out_nc_cov)
    check("um31 ...and with showCost on the SAME fixture carries every one of "
          "those costPerTask figures - the twin that fails if the gate "
          "becomes unconditional",
          "Cost per completed task" in out_cov
          and "cost/task" in out_cov
          and "main-loop spend" in out_cov, out_cov)

    # --- the aliases, and who reads this module ---
    check("um22 `_report_md` reads `_usage_md` from HERE, not through "
          "`_report_usage` - which is what keeps the report's Markdown "
          "renderer strictly below the Usage section's assembly instead of "
          "beside it", _RMD._usage_md is M._usage_md)
    check("um23 ...and `_report_usage` still re-exports both names, because "
          "its own suite and render-report read them off that module",
          _RU._usage_md is M._usage_md and _RU._md is M._md)
    _drift = [n for n in ("_fmt_cost", "_fmt_pct", "_fmt_tokens")
              if getattr(M, n) is not getattr(_viz, n)]
    check("um24 ...and every formatter it prints through is `_usage_viz`'s "
          "object, which is what makes the floor parity above structural "
          "rather than coincidental: %r" % (_drift,), _drift == [])

    _cli_cost_case(check)


def _cli_cost_case(check):
    """The CLI's own per-session figure in the Markdown twin.

    Two entries, so a twin that printed only the first disagrees with the
    count. The label is the one `usage_ledger.cli_basis` answers, and the
    line the twin prints must be the line the HTML block prints, unescaped -
    the twin is the relief for the page, so it may not word the comparison
    differently. Dollars off and an all-agreeing ledger print nothing, and a
    comparison that could not be made carries the same reason on both
    surfaces."""
    import usage_ledger as _ul
    label = _ul.cli_basis("meter")
    entries = [{"session": "sx", "model": "claude-opus-5", "cliCostUSD": 7.25,
                "pluginCostUSD": 5.0, "pluginUnpriced": False, "basis": label},
               {"session": "sy", "model": "mystery", "cliCostUSD": 0.4,
                "pluginCostUSD": None, "pluginUnpriced": True, "basis": label}]
    out = M._usage_md(_u(cliCost=entries))
    html = _RU._cli_cost_block(_u(cliCost=entries))
    want = ["session sx · claude-opus-5: CLI $7.25 (%s) vs plugin $5.00" % label,
            "session sy · mystery: CLI $0.40 (%s) vs plugin unpriced" % label]
    counts = [out.count(w) for w in want]
    in_html = [_viz.e(w) in html for w in want]
    off = M._usage_md(_u(cliCost=entries, showCost=False))
    agreed = M._usage_md(_u(cliCost=[]))
    why = "TypeError: a reason the comparison raised"
    failed_md = M._usage_md(_u(cliCost=None, cliCostReason=why))
    failed_html = _RU._cli_cost_block(_u(cliCost=None, cliCostReason=why))
    check("the Markdown twin carries the CLI's own figure beside the plugin's, "
          "under the same label (each differing session once, worded as the "
          "HTML block words it, the label `cli_basis('meter')` answers, "
          "nothing with dollars off or when every figure agreed, and the "
          "could-not-compare reason on both surfaces): %r"
          % ((counts, in_html, label),),
          label == "the CLI's estimate, recorded at meter time"
          and counts == [1, 1] and in_html == [True, True]
          and "CLI $" not in off and "CLI $" not in agreed
          and "could not be compared" in failed_md and why in failed_md
          and _viz.e(why) in failed_html)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__usage_markdown.py --selftest\n")
    raise SystemExit(2)
