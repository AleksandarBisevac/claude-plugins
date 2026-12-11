#!/usr/bin/env python3
"""
The cases for `_usage_detail.py` — everything the Usage section folds behind
its `Detail` disclosure.

These six blocks are the ones that make CLAIMS rather than merely showing
numbers, so most of these cases are about what each of them refuses to say:

  * the routing table compares models WITHIN a risk band only, because hard
    work is routed to the stronger model on purpose and a cross-band
    spend-per-task comparison would flag that working system as a fault;
  * the routing ADVICE renders nothing unless the ledger's own evidence clears
    every gate, and on a well-routed project that is the normal outcome rather
    than a gap;
  * the cost band says where its thresholds came from — or, on a young
    project, that it is waiting for a sample. A band whose definition is
    invisible is a number nobody can argue with;
  * retried spend is not wasted spend, and the paragraph says so.

Each gate is pinned in both directions: the case that fails if it never fires,
and the case that fails if it always does. The second reads vacuous and is the
only one that catches an unconditional block.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (REPO_ROOT, SCRIPTS_DIR: the example and its renderer)
from _output import safe_stdio                     # noqa: E402
import _usage_detail as M                          # noqa: E402
import _usage_viz as _viz                          # noqa: E402
import _report_usage as _RU                        # noqa: E402


def _u(**kw):
    u = {"showCost": True, "phaseTitles": {}, "taskTitles": {},
         "phaseModel": {}, "seriesAuthorModel": {}, "monthly": {},
         "routing": {}, "unit": {}, "retry": {}, "bands": {}, "heatmap": [],
         "daily": {}}
    u.update(kw)
    return u


def _months(n):
    months = ["2026-0%d" % (i + 1) for i in range(n)]
    return {"months": months,
            "ledger": dict((m, {"tokens": 100, "costUSD": 1.0, "msgs": 5})
                           for m in months),
            "plan": dict((m, {"tasksCompleted": 1, "bugsReported": 0,
                              "bugsFixed": 0, "phasesMerged": 0})
                         for m in months)}


# --- the chip rows of a whole document -----------------------------------------
# The classes a filter toggle wears. A row of them is a set of choices, so the
# element holding them is announced as a group with a name of its own.
CHIP_CLASSES = ("fchip", "tf-chip", "auchip")
# Elements with no end tag: never pushed, so they cannot become a parent.
_VOID = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input",
                   "link", "meta", "source", "track", "wbr"))


class _ChipRows(HTMLParser):
    """Every element with a chip button as a DIRECT child, read off the markup
    with a parent stack. A class because `HTMLParser` is one; it holds the
    state of one parse and nothing else."""

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.stack = []
        self.rows = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "button" and self.stack and set(
                (a.get("class") or "").split()) & set(CHIP_CLASSES):
            parent = self.stack[-1]
            if not any(r is parent for r in self.rows):
                self.rows.append(parent)
        if tag not in _VOID:
            self.stack.append({"tag": tag, "attrs": a})

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                return


def chip_rows(html):
    """`[(name, role, label)]` for every chip row in `html`, in document order;
    `name` is the row's id, else its tag and class, so a finding says which."""
    p = _ChipRows()
    p.feed(html)
    p.close()
    return [("#" + r["attrs"]["id"] if r["attrs"].get("id")
             else "%s.%s" % (r["tag"], r["attrs"].get("class") or ""),
             r["attrs"].get("role"), (r["attrs"].get("aria-label") or "").strip())
            for r in p.rows]


def _render_example():
    """`(html, why)` - the worked example's report, rendered by the shipped
    renderer into a scratch directory the way `examples/report.sh` renders the
    committed one (its ledger found through CLAUDE_PROJECT_DIR); `html` None
    beside why when it could not be rendered."""
    project = os.path.join(_output.REPO_ROOT, "examples", "acme-store")
    manifest = os.path.join(project, "audit-plan.json")
    if not os.path.isfile(manifest):
        return None, "no %s in this tree" % manifest
    out = tempfile.mkdtemp(prefix="ud-chiprows-")
    try:
        r = subprocess.run(
            [sys.executable, os.path.join(_output.SCRIPTS_DIR, "report",
                                          "render-report.py"),
             manifest, "--out-dir", out, "--format", "html", "--basename", "r"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
            env=dict(os.environ, CLAUDE_PROJECT_DIR=project))
        path = os.path.join(out, "r.html")
        if r.returncode != 0 or not os.path.isfile(path):
            return None, "render exited %d: %s" % (r.returncode, _harness.tail_bytes(
                (r.stdout + r.stderr).decode("utf-8", "replace"), 600))
        with open(path, encoding="utf-8") as fh:
            return fh.read(), ""
    finally:
        shutil.rmtree(out, ignore_errors=True)


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- month by month ---
    check("ud1 one active month renders nothing: a one-month table restates "
          "the tiles above it", M._monthly_block(_u(monthly=_months(1))) == "")
    out = M._monthly_block(_u(monthly=_months(2)))
    check("ud2 ...and two do - the case that fails if the gate is dropped and "
          "every ledger gets a table", "<table class=\"data\">" in out, out[:80])
    check("ud3 ...and the caption names the derivation FIELD BY FIELD, because "
          "'3 bugs fixed in June' is a claim and its basis is not guessable "
          "from the number",
          "completedAt" in out and "reportedAt" in out and "mergedAt" in out,
          "")
    check("ud4 ...and each row carries its own month key, because the global "
          "date range hides months wholly outside it client-side",
          out.count('data-um=') == 2, out.count('data-um='))
    nc = M._monthly_block(_u(monthly=_months(2), showCost=False))
    check("ud5 ...and the cost column disappears with showCost off, header "
          "and cells together",
          "<th>cost</th>" in out and "<th>cost</th>" not in nc, "")

    # --- routing ---
    check("ud6 no risk bands renders nothing",
          M._routing_table(_u(routing={"risks": []})) == "")
    rt = {"risks": ["high"],
          "byRisk": {"high": {"opus": {"tasks": 3, "costPerTask": 0.5,
                                       "meanAttempts": 1.2}}}}
    out = M._routing_table(_u(routing=rt))
    check("ud7 ...and a band that HAS data draws, with the caption stating "
          "why the comparison is inside a band: hard work is routed to the "
          "stronger model deliberately",
          "<tr><td>high</td>" in out and "routed to the stronger model" in out,
          out[:120])
    check("ud8 ...and no advice is rendered when the ledger's evidence "
          "supports none - the normal outcome on a well-routed project, not a "
          "gap", "What the evidence supports" not in out, "")
    rt2 = dict(rt)
    rt2["advice"] = [{"risk": "high", "from": "opus", "to": "sonnet",
                      "tasks": 3, "fromMeanAttempts": 1.2, "atToRates": 0.2,
                      "atFromRates": 0.5, "saving": 0.3, "savingPct": 60.0,
                      "evidenceTasks": 4, "evidenceAttempts": 1.1}]
    out2 = M._routing_table(_u(routing=rt2))
    check("ud9 ...and when it does, the caveat rides WITH it: an upper bound, "
          "not a forecast, because a different model would not emit the same "
          "tokens", "upper bound, not a forecast" in out2, "")
    check("ud10 ...and both figures are stated so the reader has the whole "
          "divide beside the percentage - which is why savingPct is not "
          "floored", "60%" in out2 and "$0.20" in out2 and "$0.50" in out2, "")
    out2_nc = M._routing_table(_u(showCost=False, routing=rt2))
    check("ud9b ...and the advice block is DROPPED ENTIRELY with showCost "
          "off, not reworded: savingPct's only stated basis is the two "
          "dollar figures in the same sentence, so hiding them would leave "
          "the percent with nothing beside it to show it is true",
          "What the evidence supports" not in out2_nc
          and "$0.20" not in out2_nc and "60%" not in out2_nc, out2_nc)
    check("ud9c ...and with showCost on the SAME fixture the advice still "
          "renders - the twin that fails if the gate becomes unconditional",
          "What the evidence supports" in out2, "")
    out3 = M._routing_table(_u(routing=rt,
                               unit={"doneTaskCoverage": {"done": 5,
                                                          "priced": 3}}))
    check("ud10b ...and the table states the coverage beside its cost/task "
          "column, the same basis note the first-paint tile and the "
          "Markdown twin carry for the same figure",
          "5 done task(s), 3 are priced" in out3
          and "main-loop spend is not attributed to a task" in out3, out3)
    out4 = M._routing_table(_u(routing=rt, unit={}))
    check("ud10c ...and with no doneTaskCoverage recorded there is nothing "
          "to state, so no coverage sentence renders at all",
          "main-loop spend" not in out4, out4)
    out_nc = M._routing_table(_u(showCost=False, routing=rt,
                                 unit={"doneTaskCoverage": {"done": 5,
                                                            "priced": 3}}))
    check("ud10d ...and the cost/task COLUMN is a dollar figure derived from "
          "costPerTask, so it is withheld with showCost off, header and cells "
          "together, the same rule the monthly table already follows",
          "<th>cost/task</th>" not in out_nc and "$0.50" not in out_nc
          and "<tr><td>high</td>" in out_nc, out_nc)
    check("ud10e ...and its coverage note goes with it: a basis for a cost "
          "cell that is not on the page would be noise",
          "main-loop spend" not in out_nc, out_nc)
    check("ud10f ...and with showCost on the SAME fixture carries the column "
          "and its basis - the twin that fails if the gate becomes "
          "unconditional",
          "<th>cost/task</th>" in out3 and "main-loop spend" in out3, out3)

    # --- economics + the band note ---
    check("ud11 no unit economics and no retry data renders nothing",
          M._economics_block(_u()) == "")
    # The projection is PRESENT in the fixture and `sufficient` is not: a
    # fixture with no projection at all cannot tell "gated" from "ungated",
    # which is how the first version of this case survived that mutation.
    out = M._economics_block(_u(unit={"completed": 2, "gate": 5,
                                      "remaining": 3,
                                      "projection": {"low": 1.0,
                                                     "high": 3.0}}))
    check("ud12 ...and a project below the sample gate SAYS the projection is "
          "suppressed and names both numbers, rather than showing a forecast "
          "off a sample too small to mean anything",
          "needs 5 completed tasks" in out and "there are 2" in out
          and "$1.00" not in out, out)
    _proj_fixture = {"completed": 9, "gate": 5, "sufficient": True,
                     "remaining": 3, "projection": {"low": 1.0, "high": 3.0}}
    out = M._economics_block(_u(unit=_proj_fixture))
    check("ud13 ...and past the gate it projects a RANGE from the p25-p75 "
          "per-task rate, never a single number",
          "$1.00" in out and "$3.00" in out and "p25" in out, out[:200])
    out_nc = M._economics_block(_u(showCost=False, unit=_proj_fixture))
    check("ud13b ...and the projection is DROPPED ENTIRELY with showCost "
          "off, not reworded as a dollar-free range AND not misreported as "
          "sample-suppressed (this fixture IS sufficient - a widened `if` "
          "would have sent it into the sample-gate `elif` instead, claiming "
          "'needs 5, has 9' for a reason that is not why it is hidden)",
          "$1.00" not in out_nc and "project to" not in out_nc
          and "needs 5 completed tasks" not in out_nc, out_nc)
    check("ud13c ...and with showCost on the SAME fixture the projection "
          "still renders - the twin that fails if the gate becomes "
          "unconditional", "project to" in out, "")
    _retry_fixture = {"totalCost": 1.0, "retriedCost": 0.4, "retriedTasks": 2,
                      "retriedPct": 0.4, "blockedCost": 0.1, "blockedTasks": 1}
    out = M._economics_block(_u(retry=_retry_fixture))
    check("ud14 ...and the retry paragraph says retried spend is NOT wasted "
          "spend - the ledger buckets by hour, not by attempt - while naming "
          "the blocked figure as the one with no outcome",
          "not the same as wasted spend" in out
          and "spend with no outcome" in out, "")
    check("ud15 ...and its share is floored, because the total it is a share "
          "OF sits in the tiles far above rather than in this sentence",
          "&lt;1% of spend" in out, out[-400:])
    out_nc = M._economics_block(_u(showCost=False, retry=_retry_fixture))
    check("ud15b ...and BOTH retry facts are DROPPED ENTIRELY with showCost "
          "off, the caveat paragraph included: it caveats a dollar figure "
          "that is no longer on the page",
          "$0.40" not in out_nc and "not the same as wasted spend" not in out_nc
          and "spend with no outcome" not in out_nc, out_nc)
    check("ud15c ...and with showCost on the SAME fixture both facts still "
          "render - the twin that fails if the gate becomes unconditional",
          "not the same as wasted spend" in out, "")
    _me_fixture = {
        "unit": {"mostExpensive": [("P1.1", 5.0, 2)]},
        "bands": {"byTask": {"P1.1": "high"}, "sufficient": True}}
    out = M._economics_block(_u(**_me_fixture))
    check("ud15d the 'Most expensive tasks' table renders with its cost "
          "column", "Most expensive tasks" in out and "$5.00" in out, out)
    out_nc = M._economics_block(_u(showCost=False, **_me_fixture))
    check("ud15e ...and it is DROPPED ENTIRELY with showCost off: its own "
          "ranking criterion is dollar cost, so with no dollars there is no "
          "table left to show",
          "Most expensive tasks" not in out_nc and "$5.00" not in out_nc,
          out_nc)

    check("ud16 an absent bands block renders no note at all",
          M._band_note({}) == "")
    out = M._band_note({"sufficient": False, "gate": 5, "sample": 2})
    check("ud17 ...and on a young project the note IS the content: it says "
          "the feature is waiting for a sample, and names the escape hatch",
          "needs 5" in out and "usage.bands.highUSD" in out, out)
    out = M._band_note({"sufficient": True, "basis": "absolute", "high": 1.0,
                        "outlier": 5.0})
    check("ud18 ...and a calibrated band says where its thresholds came from, "
          "so 'this task is an outlier' is a checkable claim",
          "configured thresholds" in out and "$1.00" in out, out)
    out = M._band_note({"sufficient": True, "basis": "sample", "high": 1.0,
                        "outlier": 5.0})
    check("ud19 ...and the sample basis names itself differently - the case "
          "that fails if the two bases print the same sentence",
          "median / p90" in out, out)

    # --- the coverage sentence beside the projection and the band note ---
    # Done and priced differ in the fixture, so a sentence with the two counts
    # swapped or dropped fails; the expectation is the one helper's own text.
    import usage_ledger as _ul
    _cov = {"done": 6, "priced": 4}
    _sentence = M.e(_ul.coverage_sentence(_cov))
    out = M._economics_block(_u(unit=dict(_proj_fixture,
                                          doneTaskCoverage=_cov)))
    check("ud19a the projection carries the coverage sentence: it projects "
          "from the done tasks the ledger priced, and says how many of the "
          "plan's done tasks that is",
          out.count(_sentence) == 1 and out.index("project to")
          < out.index(_sentence), out)
    out_nc = M._economics_block(_u(showCost=False, unit=dict(
        _proj_fixture, doneTaskCoverage=_cov)))
    check("ud19b ...and leaves with the projection when showCost drops it - a "
          "basis for a figure no longer on the page is noise",
          "main-loop spend" not in out_nc, out_nc)
    check("ud19c ...and a plan with no done task adds nothing beside it",
          "main-loop spend" not in M._economics_block(_u(unit=dict(
              _proj_fixture, doneTaskCoverage=None))))
    for _label, _bands in (
            ("calibrated", {"sufficient": True, "basis": "sample", "high": 1.0,
                            "outlier": 5.0, "doneTaskCoverage": _cov}),
            ("waiting", {"sufficient": False, "gate": 5, "sample": 2,
                         "doneTaskCoverage": _cov})):
        out = M._band_note(_bands)
        check("ud19d the %s band note closes with the coverage sentence, "
              "because its sample is the priced done tasks" % _label,
              out.count(_sentence) == 1, out)
    check("ud19e ...and a band note with no coverage reading carries none",
          "main-loop spend" not in M._band_note(
              {"sufficient": True, "basis": "sample", "high": 1.0,
               "outlier": 5.0}))

    # --- phase composition ---
    check("ud20 no phase/model cross-tab renders nothing",
          M._phase_stacks(_u(), {}, []) == "")
    slots = {"opus": 1, "sonnet": 2}
    u = _u(phaseModel={"P0": {"opus": 60, "sonnet": 40},
                       "--": {"opus": 10}},
           phaseTitles={"P0": "First"})
    out = M._phase_stacks(u, slots, ["opus", "sonnet"])
    check("ud21 ...and a stacked bar carries a LEGEND when more than one "
          "model is plotted: an interior segment has no free end for a label, "
          "so identity must never come from colour alone",
          '<div class="legend">' in out, out[:120])
    check("ud22 ...and with ONE model there is no legend, because the ranked "
          "'By model' list above direct-labels instead",
          '<div class="legend">' not in M._phase_stacks(
              _u(phaseModel={"P0": {"opus": 5}}), {"opus": 1}, ["opus"]))
    check("ud23 ...and the phase with no id is no stack: it wears neither the "
          "shared word nor its storage key, because it is not drawn at all",
          "Uncategorized" not in out and '<span class="mono">--</span>' not in out
          and out.count('class="uphase"') == 1, out[-300:])
    big = _u(phaseModel={"P0": {"opus": 100}, "P1": {"opus": 40},
                         "--": {"opus": 40000}},
             phaseTitles={"P0": "First", "P1": "Second"})
    out = M._phase_stacks(big, {"opus": 1}, ["opus"])
    check("ud23b a '--' bucket 400x the largest phase does not set the scale: "
          "the largest phase's stack is drawn at 100%% width, the next at "
          "40%%, and no row is labelled with the unattributed word",
          'class="stack" style="width:100.0%"' in out
          and 'class="stack" style="width:40.0%"' in out
          and "Uncategorized" not in out and ">--<" not in out
          and out.count('class="uphase"') == 2, out)
    out = M._phase_stacks(_u(phaseModel={"--": {"opus": 50}}),
                          {"opus": 1}, ["opus"])
    check("ud23c ...and a ledger that is ALL unattributed draws no stack and "
          "says so, never an empty chart",
          'class="uphase"' not in out and "No phase stacks" in out, out)

    # --- small multiples ---
    check("ud24 one author renders no small-multiples grid: there is nothing "
          "to compare against", M._small_multiples(
              _u(seriesAuthorModel={"a": {"buckets": ["d1"],
                                          "entities": [{"key": "opus",
                                                        "values": [5]}]}}),
              slots) == "")
    sam = {"a": {"buckets": ["d1", "d2"],
                 "entities": [{"key": "opus", "values": [5, 1]}]},
           "b": {"buckets": ["d2", "d3"],
                 "entities": [{"key": "opus", "values": [2, 9]}]}}
    out = M._small_multiples(_u(seriesAuthorModel=sam), slots)
    check("ud25 ...and two authors on DIFFERENT day ranges are re-projected "
          "onto the union, so the same x position is the same date in every "
          "panel - a shared frame is the only thing that makes them comparable",
          "d1 to d3" in out, out[:400])
    check("ud26 ...and the caption STATES both the shared axis and the shared "
          "scale, because a shared frame the reader cannot see is one they "
          "cannot trust",
          "shares one axis" in out and "one scale (peak" in out, "")
    check("ud27 ...and it explains the hairline, so 'too small to draw' is "
          "not read as zero",
          "below this chart's resolution" in out, "")
    check("ud28 ...and every author's cell is in the DOCUMENT, with the top "
          "ones marked - so a chip can reveal one without a re-render, and "
          "paper still shows only the default set",
          out.count('class="smcell"') == 2 and 'data-top="1"' in out, "")

    out = M._small_multiples(_u(seriesAuthorModel=sam, authorBasis={
        "a": {"says": "metered on this machine"},
        "b": {"says": "1.0k metered on this machine, 2.0k from the shared "
                      "journal"}}), slots)
    check("ud28b ...and each author's panel names where its spend came from, "
          "how much from each basis when both fed it",
          out.count("(metered on this machine)") == 1
          and out.count("(1.0k metered on this machine, 2.0k from the shared "
                        "journal)") == 1, out[:600])

    # --- heatmap ---
    check("ud29 a grid that is not 7 rows renders nothing",
          M._usage_heatmap(_u(heatmap=[[0] * 24] * 3)) == "")
    check("ud30 ...and an all-zero grid renders nothing rather than a frame "
          "drawn to a scale nobody measured",
          M._usage_heatmap(_u(heatmap=[[0] * 24 for _ in range(7)])) == "")
    grid = [[0] * 24 for _ in range(7)]
    grid[0][9] = 100
    out = M._usage_heatmap(_u(heatmap=grid, daily={"2026-07-01": 100}))
    check("ud31 ...and a real grid draws 7x24 cells with a scale key, so the "
          "encoding is readable rather than guessed",
          out.count("<td>") == 7 * 24 and 'class="hmkey"' in out,
          out.count("<td>"))
    check("ud32 ...and BOTH navigation arrows start disabled: at 'all data' "
          "there is no previous period to step to, and an arrow that cannot "
          "act must say so rather than do nothing",
          out.count("disabled") == 2, out.count("disabled"))
    check("ud33 ...and the PNG button is gated on the per-day payload, "
          "because report.js redraws from it and without it the button would "
          "download nothing",
          'data-png="heatmap"' in out
          and 'data-png="heatmap"' not in M._usage_heatmap(
              _u(heatmap=grid, daily={})), "")
    _gran = chip_rows(out)
    check("ud33a ...and its granularity chips are a labelled group named for "
          "the period the arrows beside it step through: %r" % (_gran,),
          _gran == [("#audit-hm-gran", "group", "Heatmap period")])

    # --- every chip row in a rendered report ---
    # The invariant, not a list of the rows somebody fixed: a row added later
    # is held to it the day it renders, with nobody having to name it here.
    _probe = chip_rows(
        '<div id="ok" role="group" aria-label="Ok">'
        '<button class="fchip">a</button><button class="fchip">b</button></div>'
        '<p><span class="tf-chips"><b><button class="tf-chip">c</button></b>'
        '<button class="tf-chip">d</button></span>'
        '<button class="btn">not a chip</button></p>'
        '<div id="blank" role="group" aria-label=" ">'
        '<input type="checkbox"><button class="auchip x">e</button></div>')
    check("ud36 the scanner names the DIRECT parent of a chip, once per row, and "
          "nothing for a button that is not a chip - so a row it misses is not "
          "a row it never looked at: %r" % (_probe,),
          _probe == [("#ok", "group", "Ok"), ("b.", None, ""),
                     ("span.tf-chips", None, ""), ("#blank", "group", "")])
    html, why = _render_example()
    if html is None:
        _harness.could_not_run(check, "ud37 every chip row in the rendered "
                               "example is a labelled group", why)
    else:
        rows = chip_rows(html)
        bad = [r for r in rows if r[1] != "group" or not r[2]]
        names = [r[0] for r in rows]
        check("ud37 every chip row in the rendered example report is "
              "role=group with a non-empty aria-label - unlabelled: %r (of %r)"
              % (bad, names),
              bad == [] and "#audit-hm-gran" in names
              and "#audit-phase-status" in names)

    # --- the aliases ---
    _names = ("_small_multiples", "_monthly_block", "_routing_table",
              "_routing_advice_block", "_economics_block", "_band_note",
              "_phase_stacks", "_usage_heatmap")
    _forked = [n for n in _names if getattr(_RU, n) is not getattr(M, n)]
    check("ud34 every fragment `_report_usage` re-exports from here IS this "
          "module's function: %r" % (_forked,), _forked == [])
    _shared = ("TOP_N", "e", "_bin_days", "_fill_pct", "_fmt_cost", "_fmt_pct",
               "_fmt_tokens", "_spark")
    _drift = [n for n in _shared if getattr(M, n) is not getattr(_viz, n)]
    check("ud35 ...and every primitive it draws with is `_usage_viz`'s "
          "object, the same ones the first-paint half uses: %r" % (_drift,),
          _drift == [])


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__usage_detail.py --selftest\n")
    raise SystemExit(2)
