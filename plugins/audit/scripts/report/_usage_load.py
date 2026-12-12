#!/usr/bin/env python3
"""
Everything the Usage section plots, read straight from the ledger - and, for
the per-author views alone, from the shared journal's sessions the ledger does
not hold (`person_rows`), with who did each task read from git
(`task_authors`).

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

import _commit_trail  # noqa: E402  (who made a task's commit, spelled as the ledger spells a person)
import _evidence_io  # noqa: E402  (this manifest's project and config: the git root, usage.authorMode)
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


# --- who spent it: this machine's ledger and the shared journal -----------------
# The ledger is local and uncommitted, so a fresh clone holds only its own
# person's rows; the journal's `session.ran` rows are committed with their
# author and tokens. The per-author views read both, through
# `_trail_audit.with_journal_sessions` - a session in both counts once, from
# the ledger - and every per-author figure says which of the two it came from.
# The totals, the trend and the phase and model charts stay ledger-only: the
# journal holds one total per session and model, which carries no turn, agent,
# hour or cache split for those charts to draw.
METERED_HERE = "metered on this machine"
FROM_JOURNAL = "from the shared journal"
AUTHOR_SCOPE_NOTE = (
    "The per-author views (By author, the author chips, each author by model "
    "and the Author select) count this machine's ledger and, for every session "
    "it does not hold, the shared journal's session.ran rows; each figure says "
    "which. The tiles, the trend and the phase and model charts read this "
    "machine's ledger only.")


def _row_tokens(row, ul):
    return sum(int(row.get(k) or 0) for k in ul.TOKEN_KEYS)


def basis_phrase(ledger, journal):
    """Which basis a per-author figure came from, and how much of it from each
    when both are present. None when neither holds a token: a figure of zero
    has no basis to state."""
    if ledger and journal:
        return "%s %s, %s %s" % (_viz._fmt_tokens(ledger), METERED_HERE,
                                 _viz._fmt_tokens(journal), FROM_JOURNAL)
    if ledger:
        return METERED_HERE
    return FROM_JOURNAL if journal else None


def author_basis(rows, ul):
    """`{author: {"ledger", "journal", "says"}}` over `person_rows`' rows: the
    tokens each basis gave that author, and `basis_phrase`'s sentence."""
    split = {}
    for row in rows:
        who = row.get("author") or "unknown"
        held = split.setdefault(who, {"ledger": 0, "journal": 0})
        key = ("journal" if row.get("basis") == _trail_audit.JOURNAL_BASIS
               else "ledger")
        held[key] += _row_tokens(row, ul)
    return dict((who, dict(n, says=basis_phrase(n["ledger"], n["journal"])))
                for who, n in split.items())


def person_rows(ledger_rows, journal, ul, table):
    """`(rows, combined)`: the priced ledger rows, each marked with the ledger
    basis, plus a priced row per model for every journal session the ledger
    does not hold that names an author - `combined` is
    `_trail_audit.with_journal_sessions`' answer, which says what it left out.
    A journal session with no author counts toward no person, so it adds no
    row here; it is never given the `unknown` bucket a ledger row without an
    author falls in."""
    combined = _trail_audit.with_journal_sessions(
        ledger_rows, _trail_audit.journal_sessions(journal))
    fresh = [row for row in combined["rows"]
             if row.get("basis") == _trail_audit.JOURNAL_BASIS
             and row.get("author")]
    priced = ul.priced_at_read(fresh, table)["rows"] if fresh else []
    return ([dict(row, basis=_trail_audit.LEDGER_BASIS)
             for row in ledger_rows] + priced), combined


def _spenders(rows, ul, basis):
    """`{task id: [author, ...]}` strongest spend first, over the rows of
    `basis`. Ordered by spend rather than alphabetically: on a task two people
    touched, the one who did most of it is the one to ask first."""
    spend = {}
    for row in rows:
        tid, who = row.get("taskId"), row.get("author")
        if tid and who and row.get("basis") == basis:
            held = spend.setdefault(tid, {})
            held[who] = held.get(who, 0) + _row_tokens(row, ul)
    return dict((tid, [who for who, _n in sorted(
        per.items(), key=lambda kv: (-kv[1], kv[0]))])
        for tid, per in spend.items())


def _no_commit_reason(task, off=False):
    """Why a task's cell falls back from git: the plan switched git authorship
    off, its recorded commit is not in this clone, or nothing records one."""
    if off:
        return "git authorship is switched off for this plan (meta.reportGitAuthors)"
    sha = task.get("commit") if isinstance(task, dict) else None
    if sha:
        return ("its recorded commit %s is not reachable in this clone"
                % (str(sha)[:12],))
    return "no commit of it is reachable"


def task_authors(manifest, by_git, rows, ul):
    """`{task id: {"authors", "basis", "says"}}` - who did each task.

    The git author of the task's commit (`by_git`, `_commit_trail.
    task_commit_authors`' map) when one is reachable, basis `git`. Else the
    authors this machine's ledger metered on it, basis `ledger`, and else the
    authors the shared journal records for it, basis `journal` - each saying
    why git gave no answer. A task none of the three names is absent: the cell
    is then left out rather than filled with a guess."""
    metered = _spenders(rows, ul, _trail_audit.LEDGER_BASIS)
    shared = _spenders(rows, ul, _trail_audit.JOURNAL_BASIS)
    off = git_authors_off(manifest)
    out = {}
    for tid, task in _report_html._tasks_by_id(manifest).items():
        commit = by_git.get(tid)
        if commit:
            how = ("the commit carrying its Audit-Task trailer"
                   if commit["via"] == "trailer" else "its commit")
            out[tid] = {"authors": [commit["author"]], "basis": "git",
                        "says": "git author of %s %s"
                                % (how, commit["sha"][:12])}
        elif metered.get(tid):
            out[tid] = {"authors": metered[tid], "basis": "ledger",
                        "says": "%s on this task; %s"
                                % (METERED_HERE, _no_commit_reason(task, off))}
        elif shared.get(tid):
            out[tid] = {"authors": shared[tid], "basis": "journal",
                        "says": "%s on this task; %s"
                                % (FROM_JOURNAL, _no_commit_reason(task, off))}
    return out


def _git_root(manifest, project):
    """Where git runs for this plan: `project`, joined with `meta.gitRoot` when
    the workspace nests its repository - the rule `_invariants.git_root_for`
    holds, which this layer may not import."""
    rel = ((manifest or {}).get("meta") or {}).get("gitRoot") or "."
    return os.path.abspath(project if rel == "." else os.path.join(project, rel))


def git_authors_off(manifest):
    """True when the plan has switched git authorship off for its report:
    `meta.reportGitAuthors` is the boolean False. Anything else - absent, null,
    a string - leaves it on, so only a plan that said so loses it.

    A plan that shares its report, or keeps it as a fixture in a repository
    whose history is not its own, names who did a task from the ledger and the
    journal alone; a SHA it records is then never looked up."""
    meta = (manifest or {}).get("meta") if isinstance(manifest, dict) else None
    return isinstance(meta, dict) and meta.get("reportGitAuthors") is False


def commit_authors(manifest, manifest_path, project_dir=None):
    """`_commit_trail.task_commit_authors` for this plan, under the project's
    `usage.authorMode` - the mode the ledger and the journal record authors
    in, so the three spell one person alike. `{}` when nothing could be read,
    or when the plan has switched git authorship off (`git_authors_off`):
    every task then falls back to its metered authors."""
    if not manifest or not manifest_path or git_authors_off(manifest):
        return {}
    project, config = _evidence_io.project_config_for(manifest_path,
                                                      project_dir=project_dir)
    usage = _loader.load_hooks_config().usage_cfg(config) or {}
    found, _why = _commit_trail.task_commit_authors(
        manifest, _git_root(manifest, project),
        usage.get("authorMode") or "email")
    return found or {}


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
        # Read once: it places the ledger's unattributed rows and gives the
        # per-author views the sessions this ledger does not hold.
        journal = (_trail_audit.journal_rows(manifest_path, project_dir)
                   if manifest and manifest_path else [])
        # Before every pass below, so each breakdown sees the same place.
        if manifest and manifest_path:
            rows = _trail_audit.placed_rows(rows, _trail_audit.session_subjects(
                [manifest], journal))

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

        def slim(agg):
            """The fields a breakdown renders, out of a finished aggregate.
            `unpricedTokens` travels with `costUSD` because a group whose
            tokens no rate covers has a cost of 0.0 that is not a price, and
            the renderer has to be able to say "unpriced" instead."""
            return {k: {"tokens": v["tokens"], "costUSD": v["costUSD"],
                        "msgs": v["msgs"], "unpricedTokens": v["unpricedTokens"]}
                    for k, v in agg.items()}

        # Who spent it: this ledger plus the journal's sessions it lacks.
        people, combined = person_rows(rows, journal, ul, resolved_pricing)
        by_author = ul.aggregate(people, "author")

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
            # Who did each task: its commit's git author, else the metered
            # authors - each entry carrying its basis (`task_authors`).
            "taskAuthors": task_authors(
                manifest, commit_authors(manifest, manifest_path, project_dir),
                people, ul),
            # Per author, how much of the figure each basis gave, and what the
            # journal's sessions left out of every per-person figure.
            "authorBasis": author_basis(people, ul),
            "authorJournal": {"basis": combined["basis"],
                              "noAuthor": combined["noAuthor"],
                              "noTokens": combined["noTokens"],
                              "note": "%s Read: %s." % (AUTHOR_SCOPE_NOTE,
                                                        combined["basis"])},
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
                a: ul.series([r for r in people
                              if (r.get("author") or "unknown") == a], "model")
                for a in sorted({r.get("author") or "unknown" for r in people})},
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
