#!/usr/bin/env python3
"""
Everything the Usage section plots, read straight from the ledger.

Split out of `_report_usage.py`. This is the only piece of that file that
touches a file at all - the other four take the dict this returns and give back
strings - which is the house rule about pushing I/O to the edges, applied to the
one section that had a read buried in the middle of its renderers.

Deliberately NOT taken from `audit-status.rollup`: the rollup is printed into a
model's context by /audit:status, so the bulky series (day x hour heatmap, daily
trend, phase x model cross-tab) are computed here in Python instead of being
carried through a JSON payload nobody reads.

Returns None when there is no ledger, and the section then renders as nothing at
all - which is the honest answer rather than an empty frame drawn to a scale
nobody measured.

THE COMPARISON WINDOW IS ANCHORED TO THE LEDGER'S OWN LAST DAY, not to the wall
clock, so a committed example report is byte-stable across re-renders and a
stale price table does not rot into a warning on its own.

This module carries no `--selftest` of its own; its cases live in
`tests/test__usage_load.py` - see `tests/_harness.py`.
"""
import os
import sys
import time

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

import _loader  # noqa: E402  (the one way scripts/ loads a sibling script)
import _report_html  # noqa: E402  (the task index, aliased rather than re-walked)
import _trail_audit  # noqa: E402  (places an unattributed row by its session's record)
import _usage_viz as _viz  # noqa: E402  (the section's token and share wording)


# --- the small derivations the load needs --------------------------------------
def _iso_day(epoch):
    g = time.gmtime(epoch)
    return "%04d-%02d-%02dT00:00:00Z" % (g.tm_year, g.tm_mon, g.tm_mday)


def _pricing_stale(as_of, until, max_days=90):
    """True when the price table predates the newest ledger day by more than
    `max_days`. A silently stale rate is worse than no rate — every cost figure in
    the report is derived from it, so the report has to say when it cannot be
    trusted. Compared against the LEDGER's last day, not the wall clock, so a
    committed example does not rot into a warning on its own."""
    try:
        ul = _loader.load_script("usage_ledger.py", modname="usage_ledger",
                                  cache=False)
        t_as_of = ul.parse_ts((as_of or "") + "T00:00:00Z")
        t_until = ul.parse_ts((until or "") + "T00:00:00Z")
        if t_as_of is None or t_until is None:
            return False
        return (t_until - t_as_of) > max_days * 86400
    except Exception:
        return False


def _project_pricing(manifest, manifest_path, project_dir, ul):
    """The project's price table and which place priced it - `usage_ledger.
    project_pricing`'s answer, `{table, basis, asOf, source}`.

    One resolver for every surface: the manifest's `meta.usage.pricing` when it
    declares one, else the config's `usage.pricing` laid over the shipped table
    model by model, else the shipped table. This module used to resolve the
    first two itself and hand `None` onward for the third, while
    `/audit:usage`, the panel and the meter each chose differently - so one
    project's spend read differently depending on which surface printed it.

    The project root is the one the ledger's own lookup places (`project_dir`
    when given, else the walk up from the manifest bounded by `.git`), so the
    config read is the file beside the ledger this report plots.
    """
    return ul.project_pricing(manifest, manifest_path, project_dir)


def _cli_cost(ul, ledger_dir, rows):
    """`(entries, reason)` from `ul.cli_cost_outcome`, the one wrapper the
    panel shares: None and why, never `[]`, when the comparison raised."""
    return ul.cli_cost_outcome(ledger_dir, rows)


# --- the unattributed bucket, stated once ---------------------------------------
# The spend with no phase behind it is not a phase. Drawn as one it sets the peak
# every real phase is scaled against, so the real phases shrink to slivers; the
# renderers leave it out of every bar and out of the scale and print THIS block
# beside the chart instead. The numbers are data here and the sentence is built
# once, so the page, the Markdown twin and the panel cannot word it three ways.
UNATTRIBUTED_POINTER = "/audit:usage --attr unattributed"


def plan_start(manifest, ul):
    """The day (`YYYY-MM-DD`, UTC) of the earliest `startedAt` any task of the
    plan records, or None when no task records one that reads as a time. Spend
    dated before it was recorded before the plan began tracking work."""
    epochs = [ul.parse_ts(t.get("startedAt"))
              for t in _report_html._tasks_by_id(manifest).values()
              if isinstance(t, dict)]
    epochs = [x for x in epochs if x is not None]
    return _iso_day(min(epochs))[:10] if epochs else None


def _unattributed_statement(b):
    """The one sentence block `unattributed_block` carries as `statement`."""
    parts = ["Unattributed spend (no phase) is %s tokens, %s of all spend: "
             "%s in the main loop, %s in subagents."
             % (_viz._fmt_tokens(b["tokens"]),
                _viz._hover_share(b["tokens"], b["allTokens"]),
                _viz._fmt_tokens(b["mainLoopTokens"]),
                _viz._fmt_tokens(b["subagentTokens"]))]
    if b.get("backfillTokens"):
        parts.append("%s of it is dated before %s, the plan's first recorded "
                     "task start - a first-run backfill of older transcripts."
                     % (_viz._fmt_tokens(b["backfillTokens"]),
                        b["backfillBefore"]))
    parts.append("It is not drawn as a bar, so it does not set the scale. "
                 "List it with %s." % b["pointer"])
    return " ".join(parts)


def unattributed_block(rows, start_day, ul):
    """The statement about spend with no phase, as data - None when there is
    none. `rows` are the ledger rows the rest of the section reads, `start_day`
    is `plan_start`'s answer.

    `allTokens` is the grand total WITH this bucket in it, because a share here
    means a share of all spend. The main-loop part is the rows with no `agentId`,
    the subagent part the rows with one. The backfill part exists only when a
    row of this bucket predates `start_day`; with no such row, or no start, the
    keys are absent rather than zero."""
    def tokens(r):
        return sum(int(r.get(k) or 0) for k in ul.TOKEN_KEYS)

    mine = [r for r in rows if not r.get("phaseId")]
    got = sum(tokens(r) for r in mine)
    if not got:
        return None
    block = {"tokens": got,
             "allTokens": sum(tokens(r) for r in rows),
             "mainLoopTokens": sum(tokens(r) for r in mine
                                   if not r.get("agentId")),
             "subagentTokens": sum(tokens(r) for r in mine
                                   if r.get("agentId")),
             "pointer": UNATTRIBUTED_POINTER}
    block["onlyUnattributed"] = block["tokens"] == block["allTokens"]
    early = sum(tokens(r) for r in mine if start_day
                and ul.bucket_date(r.get("ts"))
                and ul.bucket_date(r.get("ts")) < start_day)
    if early:
        block["backfillTokens"] = early
        block["backfillBefore"] = start_day
    block["statement"] = _unattributed_statement(block)
    return block


def _hourly(rows, ul):
    """rows -> {"YYYY-MM-DD": [24 ints]} — tokens per hour per calendar date.

    The ledger already keys rows by hour bucket (`YYYY-MM-DDTHH`), so this is a
    straight regrouping, not a new derivation. Days appear only when they carry
    at least one parseable row; absent days are absent keys, and the client
    treats a missing day as 24 zeros."""
    out = {}
    for row in rows:
        bucket = row.get("ts")
        day = ul.bucket_date(bucket)
        hour = ul.bucket_hour(bucket)
        if not day or hour is None:
            continue
        vec = out.get(day)
        if vec is None:
            vec = out[day] = [0] * 24
        vec[hour] += sum(int(row.get(k) or 0) for k in ul.TOKEN_KEYS)
    return out


# --- the load ------------------------------------------------------------------
def load_usage(manifest, manifest_path, project_dir=None):
    """Everything the Usage section plots, read straight from the ledger.

    Deliberately NOT taken from `audit-status.rollup`: the rollup is printed into a
    model's context by /audit:status, so the bulky series (day x hour heatmap,
    daily trend, phase x model cross-tab) are computed here in Python instead of
    being carried through a JSON payload nobody reads. Returns None when there is
    no ledger — the section then renders as nothing at all."""
    try:
        ul = _loader.load_script("usage_ledger.py", modname="usage_ledger",
                                  cache=False)
    except Exception:
        return None

    meta_usage = ((manifest or {}).get("meta") or {}).get("usage") or {}
    if not isinstance(meta_usage, dict):
        meta_usage = {}
    rel = meta_usage.get("ledgerDir") or os.path.join(".claude", "usage")
    ledger_dir = ul.find_ledger_dir(
        manifest_path, rel,
        project_dir or os.environ.get("CLAUDE_PROJECT_DIR"))
    if not ledger_dir:
        return None

    try:
        rows = ul.read_ledger(ledger_dir)
        if not rows:
            return None
        # Before every pass below, so each breakdown sees the same place.
        rows = _trail_audit.placed_for(manifest, manifest_path, rows,
                                       project_dir)

        # Resolved ONCE and shared by every pass below: the table, and which
        # place priced it. Every cost this section sums is `priced_at_read`'s
        # copy: a stamped row at its own stamp, an unstamped one at the
        # resolved table on its own date. How many of each, the rows that
        # kept the figure stored when written and the tokens no rate covers
        # are all carried into the basis the rate phrase is worded from.
        pricing = _project_pricing(manifest, manifest_path, project_dir, ul)
        resolved_pricing = pricing["table"]
        priced = ul.priced_at_read(rows, resolved_pricing)
        rows = priced["rows"]

        # One pass per dimension, hoisted. `aggregate` walks EVERY ledger row and
        # this dict asked for the same four dimensions more than once: `day` three
        # times (the token, cost and message series are three reads of one
        # aggregate) and phase/model/author twice each — once for the breakdown,
        # once for the orientation counts. Eleven full scans for six answers.
        # Sharing the dicts is safe because nothing here mutates one: `slim` builds
        # new dicts and the counts only measure key sets.
        by_day = ul.aggregate(rows, "day")
        by_phase = ul.aggregate(rows, "phase")
        by_model = ul.aggregate(rows, "model")
        by_author = ul.aggregate(rows, "author")

        def slim(agg):
            """The fields a breakdown renders, out of a finished aggregate.
            `unpricedTokens` travels with `costUSD` because a group whose
            tokens no rate covers has a cost of 0.0 that is not a price, and
            the renderer has to be able to say "unpriced" instead."""
            return {k: {"tokens": v["tokens"], "costUSD": v["costUSD"],
                        "msgs": v["msgs"], "unpricedTokens": v["unpricedTokens"]}
                    for k, v in agg.items()}

        # Who the LEDGER recorded working on each task, strongest first.
        #
        # This is the only per-task identity the plugin actually has. The manifest
        # carries no assignee, and `_report_html._detail_row` says why inventing
        # one there would be wrong - it would be a claim the file does not make.
        # A metered turn, though, records BOTH its author and its taskId, so this
        # answers "who did this" with evidence instead of with a field somebody
        # was supposed to remember to fill in.
        #
        # Ordered by spend rather than alphabetically: on a task two people
        # touched, the one who did most of it is the one to ask first.
        task_spend = {}
        for r in rows:
            tid = r.get("taskId")
            who = r.get("author")
            if not tid or not who:
                continue
            n = sum(int(r.get(k) or 0) for k in ul.TOKEN_KEYS)
            task_spend.setdefault(tid, {})
            task_spend[tid][who] = task_spend[tid].get(who, 0) + n
        task_authors = {}
        for tid, spend in task_spend.items():
            ranked = sorted(spend.items(), key=lambda kv: (-kv[1], kv[0]))
            task_authors[tid] = [who for who, _ in ranked]

        phase_model = {}
        for r in rows:
            pid = r.get("phaseId") or "--"
            model = r.get("model") or "unknown"
            n = sum(int(r.get(k) or 0) for k in ul.TOKEN_KEYS)
            phase_model.setdefault(pid, {})
            phase_model[pid][model] = phase_model[pid].get(model, 0) + n

        titles = {}
        for ph in ((manifest or {}).get("phases") or []):
            if isinstance(ph, dict) and ph.get("id"):
                titles[ph["id"]] = ph.get("title") or ""

        # Comparison window is anchored to the LEDGER's own last day, not the wall
        # clock, so a committed example report is byte-stable across re-renders.
        days = sorted({ul.bucket_date(r.get("ts")) for r in rows} - {""})
        until = days[-1] if days else None
        since = None
        if until:
            t = ul.parse_ts(until + "T00:00:00Z")
            since = ul.hour_bucket(_iso_day(t - 29 * 86400))[:10] if t else None
        cli_cost, cli_cost_reason = _cli_cost(ul, ledger_dir, rows)

        return {
            "totals": ul.totals(rows),
            "byPhase": slim(by_phase),
            # The '--' bucket of `byPhase`, stated once: the bars leave it out.
            "unattributed": unattributed_block(rows, plan_start(manifest, ul),
                                               ul),
            "byModel": slim(by_model),
            "byAuthor": slim(by_author),
            "byAgent": slim(ul.aggregate(rows, "agent")),
            "phaseModel": phase_model,
            "taskAuthors": task_authors,
            "phaseTitles": titles,
            # Through `_report_html._tasks_by_id`, which IS `_manifest_io`'s
            # index (aliased, not copied — a case in that file pins the identity).
            # Same truthy-id filter and same LAST-wins duplicate rule this
            # comprehension had, so a duplicated task id still labels rows with
            # the last title the plan gives it.
            "taskTitles": {tid: t.get("title") or ""
                           for tid, t in
                           _report_html._tasks_by_id(manifest).items()},
            "daily": {k: v["tokens"] for k, v in by_day.items()
                      if k != "unknown"},
            "dailyCost": {k: v["costUSD"] for k, v in by_day.items()
                          if k != "unknown"},
            "dailyMsgs": {k: v["msgs"] for k, v in by_day.items()
                          if k != "unknown"},
            # Per-date hour vectors (C1/C3): {"YYYY-MM-DD": [24 ints]}. The 7x24
            # heatmap aggregates AWAY the calendar, so it cannot be navigated by
            # day/week/month/year after the fact — this keeps the calendar. It is
            # embedded into the page (see _usage_payload) for the report's own
            # date-range and heatmap navigation, both of which run client-side in
            # a file with no server to ask.
            "hourly": _hourly(rows, ul),
            "heatmap": ul.heatmap(rows),
            # the analytics layer — every one of these carries its own honesty guard
            "compare": ul.compare(rows, since, until) if since else None,
            "compareWindow": {"since": since, "until": until},
            "cache": ul.cache_profile(rows, resolved_pricing),
            "unit": ul.unit_economics(manifest, rows),
            "bands": ul.cost_bands(manifest, rows, meta_usage),
            "budgets": ul.phase_budgets(manifest, rows),
            "retry": ul.retry_cost(manifest, rows),
            # Priced at the resolver's table - see `_project_pricing`.
            "routing": ul.routing(manifest, rows, resolved_pricing),
            "coverage": ul.coverage(rows),
            "monthly": ul.monthly_activity(manifest, rows),
            "seriesAuthorModel": {
                a: ul.series([r for r in rows if (r.get("author") or "unknown") == a],
                             "model")
                for a in sorted({r.get("author") or "unknown" for r in rows})},
            "showCost": bool(meta_usage.get("showCost", True)),
            # Which place priced every cost above, as data: one of
            # `ul.PRICING_BASES`, with that place's date and source, how
            # many rows kept the figure stored when written, and the rest of
            # the read's mix (`priced_at_read`'s `mix`: stamped, priced again,
            # unpriced). The ONLY date
            # this payload carries for the price table: the context line and
            # the stale notice both read it, so a page cannot date one table
            # twice. The resolver trims the declared date, so a blank one is
            # None here, never "rates as of" followed by nothing.
            "pricingBasis": dict(
                [(k, pricing[k]) for k in ("basis", "asOf", "source")]
                + [("pricedWhenWritten", priced["pricedWhenWritten"])],
                **priced["mix"]),
            # Dated from the table the resolver CHOSE. A manifest
            # `pricingAsOf` beside no manifest table dates nothing that priced
            # a row, so it cannot raise a notice either.
            "pricingStale": _pricing_stale(pricing["asOf"], until),
            # The CLI's own per-session figure beside the plugin's reading of
            # the same rows, wherever the two differ - the same entries the
            # panel ships, labelled from the ledger's one label home.
            # `cliCostReason` is None unless `cliCost` is, and then says why.
            "cliCost": cli_cost,
            "cliCostReason": cli_cost_reason,
            # Orientation, not metrics. These answer "how big is the thing I am
            # looking at" — a question the tiles cannot answer, and one that would
            # cost five more tiles to answer badly.
            "counts": {
                "phases": len([k for k in by_phase if k != "--"]),
                "people": len(by_author),
                "models": len(by_model),
                "sessions": len([k for k in ul.aggregate(rows, "session")
                                 if k != "unknown"]),
                "days": len(days),
                "from": days[0] if days else None,
                "to": until,
            },
        }
    except Exception:
        return None

# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
