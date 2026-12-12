#!/usr/bin/env python3
"""
The Usage section's Markdown twin - the same numbers as a table.

Split out of `_report_usage.py`. This is not decoration and not a summary of the
charts: three light-mode categorical slots sit under 3:1 contrast, and the
documented relief for that is a table carrying the same numbers - so this file
has to hold every figure the charts encode in colour, and a gate it did not
share with the HTML would make the relief the less honest of the two.

Every rate here is floored through `_fmt_pct` exactly as its HTML twin is, and
Markdown carries the bare `<1%` the way it already carries `_fmt_cost`'s bare
`<$0.01`. The monthly table keeps the same two-active-months gate and the same
derivation note, because the twin must not know months the page does not.

`_report_md.py` reads `_usage_md` from HERE rather than through
`_report_usage`, which is what keeps the report's Markdown renderer strictly
below the Usage section's assembly instead of beside it.

This module carries no `--selftest` of its own; its cases live in
`tests/test__usage_markdown.py` - see
`tests/_harness.py`.
"""
import os
import sys

# The path bootstrap: byte-identical in every `.py` under `scripts/`, counted by
# `_output.path_preamble_violations()`. It walks UP to the directory holding
# `_output.py` instead of counting `dirname()` calls, so it does not encode how deep
# this file sits and keeps working if the file is moved into a subdirectory.
# `install_path()` then adds that directory AND every subdirectory of it holding a
# `.py`: the folders are LABELS, NOT NAMESPACES, and every sibling below is still
# reached by a bare basename.
_anchor_dir = os.path.dirname(os.path.abspath(__file__))
while not os.path.isfile(os.path.join(_anchor_dir, "_output.py")):
    _anchor_up = os.path.dirname(_anchor_dir)
    if _anchor_up == _anchor_dir:
        raise ImportError("audit plugin: walked to the filesystem root from %s "
                          "without finding _output.py - the scripts/ anchor is "
                          "gone and no sibling can be imported" % (__file__,))
    _anchor_dir = _anchor_up
if _anchor_dir not in sys.path:
    sys.path.insert(0, _anchor_dir)

import _output  # noqa: E402  (the anchor: install_path, py_files, safe_stdio)

_output.install_path()


import _usage_viz as _viz  # noqa: E402  (the section's number formatting and marks)
from _usage_economics import (  # noqa: E402  (the one coverage sentence, the one rate basis)
    all_unpriced, coverage_sentence, rate_basis_phrase)

# Thin module-level aliases, not copies: the bodies below were moved out of
# `_report_usage.py` unchanged, and an alias keeps them reading the same names
# while there is still exactly one definition of each. A case pins the identity.
_fmt_cost = _viz._fmt_cost
_fmt_pct = _viz._fmt_pct
_fmt_tokens = _viz._fmt_tokens


# --- the cell escaper ----------------------------------------------------------
def _md(v):
    """Markdown cell escaper — same contract as render_md's local `cell`: only the
    metacharacters that would break a pipe table."""
    return str(v if v is not None else "—").replace("|", "\\|").replace("\n", " ")


# --- the CLI's own figure beside the plugin's ----------------------------------
def _cli_cost_text(u):
    """The CLI comparison as plain lines, for this twin and for the HTML
    block in `_report_usage`, which escapes them - one wording on both.

    `[]` with dollars off, with no comparison in the payload, or when every
    recorded figure agreed (`cliCost == []`). A comparison that could not be
    made (`cliCost` None) is one sentence carrying `cliCostReason`, and says
    that no reason was recorded when the payload holds none. Otherwise a
    header and one line per entry, each naming the CLI side by the `basis`
    the entry carries - `usage_ledger.cli_basis`'s label, the one home for
    those words - and the plugin's side at the rate basis stated above."""
    if not u.get("showCost", True) or "cliCost" not in u:
        return []
    entries = u.get("cliCost")
    if entries is None:
        return ["The CLI's own per-session figure could not be compared with "
                "the plugin's reading for this ledger: %s."
                % (u.get("cliCostReason") or "no reason was recorded")]
    if not entries:
        return []

    def side(usd):
        return "no reading" if usd is None else _fmt_cost(usd)

    def plugin_side(c):
        return "unpriced" if c.get("pluginUnpriced") else side(
            c.get("pluginCostUSD"))

    return (["Where the CLI's own figure differs from the plugin's (plugin: "
             "at the rate basis above):"]
            + ["session %s · %s: CLI %s (%s) vs plugin %s" % (
                c.get("session") or "", c.get("model") or "",
                side(c.get("cliCostUSD")), c.get("basis") or "",
                plugin_side(c))
               for c in entries])


# --- the table view ------------------------------------------------------------
def _usage_md(u):
    """The table view of the Usage section. This is not decoration: three light-mode
    categorical slots sit under 3:1 contrast, and the documented relief for that is
    a table carrying the same numbers. It also keeps the Markdown twin honest."""
    if not u or not u.get("totals", {}).get("tokens"):
        return ""
    t = u["totals"]
    show_cost = u.get("showCost", True)
    lines = ["", "## Usage", ""]
    head = "**Total:** %s tokens" % _fmt_tokens(t["tokens"])
    if show_cost:
        head += " · ~%s equiv" % _fmt_cost(t["costUSD"])
    head += " · %s msgs · %d session(s) · cache hit %s" % (
        "{:,}".format(t["msgs"]), t["sessions"], _fmt_pct(t["cacheHitPct"]))
    if show_cost:                       # the same phrase _usage_context prints
        head += " · %s" % rate_basis_phrase(u.get("pricingBasis"))
    lines += [head, ""]
    # Under the head line, as the HTML block sits under the context line its
    # "rate basis above" points at; a list, so each entry keeps its own line.
    cli = _cli_cost_text(u)
    if cli:
        lines += [cli[0]] + ["- %s" % line for line in cli[1:]] + [""]

    def block(title, data, key_label, by_phase=False, basis=None):
        """One table. For the By phase table the spend with no phase is no row:
        `u["unattributed"]`'s statement follows the table instead, or stands
        under the heading alone when nothing else is left to rank."""
        stated = u.get("unattributed") if by_phase else None
        after = ([stated["statement"], ""] if stated else [])
        if by_phase:
            data = {k: v for k, v in (data or {}).items() if k != "--"}
        if not data:
            return (["### %s" % title, ""] + after) if after else []
        cols = "| %s | tokens | %smsgs |%s" % (
            key_label, "cost | " if show_cost else "",
            " basis |" if basis is not None else "")
        sep = "|---|---:|%s---:|%s" % ("---:|" if show_cost else "",
                                       "---|" if basis is not None else "")
        rows = []
        for k, v in sorted(data.items(), key=lambda kv: -kv[1]["tokens"]):
            # One decimal, matching the ranked list this table mirrors. The
            # two-decimal form is the hover affordance, and Markdown has no hover.
            cells = [k, _fmt_tokens(v["tokens"])]
            if show_cost:
                # The word, not $0.00, for a group no rate covers at all.
                cells.append("unpriced" if all_unpriced(v)
                             else _fmt_cost(v["costUSD"]))
            cells.append("{:,}".format(v["msgs"]))
            if basis is not None:
                # Where the figure came from, as the page words it.
                cells.append((basis.get(k) or {}).get("says") or "")
            rows.append("| %s |" % " | ".join(_md(c) for c in cells))
        return ["### %s" % title, "", cols, sep] + rows + [""] + after

    lines += block("By phase", u["byPhase"], "phase", by_phase=True)
    lines += block("By model", u["byModel"], "model")
    if len(u.get("byAuthor") or {}) > 1:
        # The same combined data the page's per-author views read: this
        # machine's ledger plus the shared journal's sessions it lacks.
        lines += block("By author", u["byAuthor"], "author",
                       basis=u.get("authorBasis") or {})
        note = (u.get("authorJournal") or {}).get("note")
        if note:
            lines += [note, ""]

    # The monthly overview, same gate and same derivation note as the HTML —
    # the twin must not know months the page does not, or vice versa.
    _ma = u.get("monthly") or {}
    _mm = _ma.get("months") or []
    _mled = _ma.get("ledger") or {}
    _mplan = _ma.get("plan") or {}
    if len([m for m in _mm
            if (_mled.get(m) or {}).get("tokens")
            or (_mled.get(m) or {}).get("msgs")]) >= 2:
        cols = ("| month | tokens | %smsgs | tasks done | bugs | fixed | "
                "merged |" % ("cost | " if show_cost else ""))
        sep = "|---|---:|%s---:|---:|---:|---:|---:|" % (
            "---:|" if show_cost else "")
        lines += ["### Month by month", "",
                  "Plan columns count the whole project by event month (task "
                  "completedAt, bug reportedAt, the linked task's completedAt "
                  "for a fix, phase mergedAt).", "", cols, sep]
        for m in _mm:
            lg = _mled.get(m) or {}
            pl = _mplan.get(m) or {}
            cells = [m, _fmt_tokens(lg.get("tokens", 0))]
            if show_cost:
                cells.append(_fmt_cost(lg.get("costUSD", 0.0)))
            cells += ["{:,}".format(lg.get("msgs", 0)),
                      str(pl.get("tasksCompleted", 0)),
                      str(pl.get("bugsReported", 0)),
                      str(pl.get("bugsFixed", 0)),
                      str(pl.get("phasesMerged", 0))]
            lines.append("| %s |" % " | ".join(_md(c) for c in cells))
        lines.append("")

    # The analytics carry the same honesty caveats as the HTML. This is not a
    # summary of the charts — for the three light-mode palette slots that sit under
    # 3:1 contrast, this table IS the documented relief, so it has to hold every
    # number the charts encode in colour.
    unit, retry = u.get("unit") or {}, u.get("retry") or {}
    cache, cov = u.get("cache") or {}, u.get("coverage") or {}
    # Every rate here is floored through `_fmt_pct`, exactly as its HTML twin is:
    # this table IS the documented relief for the light-mode palette slots, so a
    # `0%` it prints where the page prints `<1%` would make the relief the less
    # honest of the two. Markdown carries the bare `<1%` the way it already
    # carries `_fmt_cost`'s bare `<$0.01`.
    facts = []
    if cache:
        facts.append("- **Cache:** %s hit; the input side bills at %s of "
                     "fresh-token rates."
                     % (_fmt_pct(cache.get("hitPct", 0)),
                        _fmt_pct(cache.get("inputCostVsFreshPct", 100))))
        if cache.get("worstPhase"):
            facts.append("- **Lowest cache phase:** %s at %s."
                         % (_md(cache["worstPhase"][0]),
                            _fmt_pct(cache["worstPhase"][1])))
    if cov:
        facts.append("- **Attribution:** %s of spend attributed (%s to a "
                     "specific task)." % (_fmt_pct(cov.get("attributedPct", 0)),
                                          _fmt_pct(cov.get("taskLevelPct", 0))))
    # Gated on show_cost too, not merely on there being a figure to show: this
    # fact is a dollar figure derived from `costPerTask`, the same one the HTML
    # tile withholds when showCost is off, and a basis note with no claim
    # beside it would be noise.
    if show_cost and unit.get("costPerTask") is not None:
        fact = ("- **Cost per completed task:** %s across %d task(s)."
               % (_fmt_cost(unit["costPerTask"]), unit.get("completed", 0)))
        note = coverage_sentence(unit.get("doneTaskCoverage"))
        if note:
            fact += " %s" % note
        facts.append(fact)
    # The dollar fact is gated on show_cost INSIDE its own branch, never by
    # widening the `if`: widening it would send a SUFFICIENT sample into the
    # `elif` below, printing "suppressed — needs 5, has 9" for a projection
    # that is not suppressed by sample size at all, just by showCost — a
    # false claim about why nothing rendered. Silence is the honest answer
    # when showCost is what withheld it; the suppressed-sample notice stays
    # only for the case it actually describes, and it carries no dollar.
    if unit.get("sufficient") and unit.get("projection"):
        if show_cost:
            facts.append(
                "- **Projection:** remaining %d task(s) at the p25-p75 rate = "
                "%s to %s." % (unit["remaining"],
                               _fmt_cost(unit["projection"]["low"]),
                               _fmt_cost(unit["projection"]["high"])))
    elif unit.get("completed") is not None:
        facts.append("- **Projection:** suppressed — needs %d completed tasks, has "
                     "%d." % (unit.get("gate", 5), unit.get("completed", 0)))
    # Gated the same way: both facts are dollar-first, and the caveat that
    # would otherwise follow them (retried spend is not wasted spend) has
    # nothing to caveat with no dollar figure on the page.
    if show_cost and retry.get("totalCost"):
        facts.append("- **Retried tasks:** %s across %d task(s) (%s of spend). "
                     "Not the same as wasted spend — the ledger buckets by hour, "
                     "not by attempt."
                     % (_fmt_cost(retry["retriedCost"]), retry["retriedTasks"],
                        _fmt_pct(retry["retriedPct"])))
        facts.append("- **Blocked tasks:** %s across %d task(s) — spend with no "
                     "outcome." % (_fmt_cost(retry["blockedCost"]),
                                   retry["blockedTasks"]))
    if facts:
        lines += ["### Economics", ""] + facts + [""]

    rt = u.get("routing") or {}
    if rt.get("risks"):
        lines += ["### Model cost within each risk band", "",
                  "Compared inside a band on purpose: hard work is routed to the "
                  "stronger model deliberately, so a raw spend-per-task comparison "
                  "across bands would flag that working system as a fault.", ""]
        # The cost/task COLUMN disappears with showCost off, header and cells
        # together, the same pattern the monthly table already uses — a
        # half-dropped column would misalign every row, and the coverage note
        # is the basis for a cost cell that is not there to carry.
        if show_cost:
            note = coverage_sentence(unit.get("doneTaskCoverage"))
            if note:
                lines += [note, ""]
        lines += ["| risk | model | tasks | %smean attempts |"
                  % ("cost/task | " if show_cost else ""),
                  "|---|---|---:|%s---:|" % ("---:|" if show_cost else "")]
        for risk in rt["risks"]:
            for model, c in sorted(rt["byRisk"][risk].items()):
                cost_cell = ("%s | " % _fmt_cost(c["costPerTask"])) if show_cost else ""
                lines.append("| %s | %s | %d | %s%.1f |" % (
                    _md(risk), _md(model), c["tasks"],
                    cost_cell, c["meanAttempts"] or 0))
        lines.append("")
    return "\n".join(lines)

# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
