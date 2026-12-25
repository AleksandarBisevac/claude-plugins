#!/usr/bin/env python3
"""
`/audit:usage` — token spend, attributed.

THIS SCRIPT RENDERS ITS OWN FINAL OUTPUT. The command file prints stdout verbatim
and is forbidden from re-formatting it. That is deliberate: having the model read a
JSON rollup and lay out a table costs tokens on every invocation, and a usage tool
that is itself expensive is self-defeating. Everything below is plain ASCII — no box
drawing, no ANSI, no emoji — matching the convention the rest of the plugin already
follows so it reads in any terminal.

    audit-usage.py [<manifestPath>] [--by phase|task|model|author|agent|day|hour|
                                          month|session|branch|attr]
                   [--phase ID] [--task ID] [--model NAME] [--author WHO]
                   [--area TAG] [--attr task|phase|window|unattributed]
                   [--since 7d|YYYY-MM-DD] [--until YYYY-MM-DD]
                   [--top N] [--no-cost] [--json]
                   [--backfill] [--place-sessions [--state-dir DIR]]
                   [--project-dir DIR] [--ledger-dir DIR]

With `--by`, one focused table. Without it, the full dashboard.

`--backfill` re-reads every transcript for this project from offset 0 and rebuilds
the affected monthly files. It is the repair path for a lost cursor or a drifted
ledger, and it is idempotent — running it twice leaves identical totals. It and
`--place-sessions` are the only paths that rewrite, and the backfill lock both take
excludes only another rewrite. The metering hook appends under a per-month lock that a rewrite holds
only across its replace, so appending goes on during the rebuild and each month's
rewrite carries the rows appended to it meanwhile (`usage_ledger.rewrite_month`).

`--place-sessions` places the unattributed rows of sessions plugin 3.6-3.9 ran,
which wrote no `session.ran` row, on the task their stream file under
`<stateDir>/sessions/` names - once; a second run places nothing and says so.

Exit codes: 0 ok - 1 a backfill or a placement left a month file not rewritten
cleanly - 2 usage error / unreadable ledger.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test_audit_usage.py`, byte-identical labels and all - see
`tests/_harness.py`.
"""
import argparse
import json
import os
import pathlib
import re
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

import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _loader  # noqa: E402  (the one way scripts/ loads a sibling script as a library)
import _locks  # noqa: E402  (take/give back the backfill lock)
import _fmt  # noqa: E402  (the one token/cost formatter)
import _areas  # noqa: E402  (phase_tags: the read-time area join the ledger receives)
import _cli_fmt  # noqa: E402  (the one place CLI color lives - mode resolution + paint)
import _ui_theme as _theme  # noqa: E402  (the one place a machine value gets its words)
import _evidence_io  # noqa: E402  (the OTHER ledger `planCost` reads - gate scope + reuse)
import _trail_audit  # noqa: E402  (places an unattributed row by its session's record)
from _usage_economics import (  # noqa: E402  (the one coverage sentence, the one rate basis)
    all_unpriced, coverage_sentence, rate_basis_phrase, unpriced_phrase)


def _load(name, filename):
    return _loader.load_script(filename, modname=name)


ul = _load("usage_ledger", "usage_ledger.py")
mio = _load("_manifest_io", "_manifest_io.py")
_fr = _load("_filed_returns", "_filed_returns.py")

DEFAULT_LEDGER = os.path.join(".claude", "usage")


# --- formatting -----------------------------------------------------------------
# Thin re-exports of _fmt.py (the one token/cost formatter — see its docstring for
# the difference table between this CLI's shapes and render-report's). audit-status.py
# imports _fmt directly for these rather than reaching them through this
# module's loader; these wrappers stay as this CLI's own call shape (and in case any
# other consumer still loads this module for them).
#
# `bar(fraction, width)` used to live here too — the boxed share bar, the copy
# _fmt's docstring names first. It is gone rather than re-exported: it took a
# PRE-DIVIDED fraction, and every caller therefore did the divide itself behind
# a `grand = tot["tokens"] or 1` that turned "there is no total" into a confident
# 0% (and 5-of-0 into 500%). `_fmt.fmt_bar(part, whole, width)` takes the pair so
# the divide happens once, under `share_pct`'s guard. Its golden values are the
# ones frozen from THIS function — see _fmt._selftest's `fmt_bar: golden bar(...)`
# rows — so the pins moved with the code rather than being dropped.
def fmt_tokens(n):
    """Compact, right-alignable token counts (CLI shape: always one decimal)."""
    return _fmt.fmt_tokens(n)


def fmt_cost(x, show=True):
    return _fmt.fmt_cost(x, show=show)


def cost_cell(totals_row, show=True):
    """One grouped row's cost cell: `fmt_cost` unless EVERY token in the
    group is unpriced, in which case the word itself - a dollar figure built
    only from the priced remainder of a fully-unpriced group would print a
    confident `$0.00` for spend that was never zero, just never priced."""
    if not show:
        return ""
    if all_unpriced(totals_row):
        return "unpriced"
    return fmt_cost(totals_row.get("costUSD"))


def fmt_int(n):
    return _fmt.fmt_int(n)


def _md_cell(v):
    """A `|` inside a cell is a column break to a markdown parser."""
    return str(v).replace("|", "\\|")


def table(rows, headers, aligns=None, indent="  ", fmt="ascii"):
    """Fixed-width ASCII table, or a markdown pipe table when `fmt` is "md".

    md exists because the /audit:usage command echoes this output verbatim
    into a markdown renderer, where the ASCII shape dies twice: runs of
    spaces fold, and adjacent lines merge into one paragraph. The same
    `aligns` drive both shapes (`>` becomes `---:`)."""
    if not rows:
        return []
    cols = len(headers)
    aligns = aligns or (["<"] + [">"] * (cols - 1))
    if fmt == "md":
        out = ["| " + " | ".join(_md_cell(h) for h in headers) + " |",
               "|" + "|".join("---:" if aligns[i] == ">" else "---"
                              for i in range(cols)) + "|"]
        for row in rows:
            out.append("| " + " | ".join(_md_cell(c) for c in row) + " |")
        return out
    widths = [len(h) for h in headers]
    for row in rows:
        for i in range(cols):
            widths[i] = max(widths[i], len(str(row[i])))
    out = [indent + "  ".join(
        ("%-*s" if aligns[i] == "<" else "%*s") % (widths[i], headers[i])
        for i in range(cols)).rstrip()]
    for row in rows:
        out.append(indent + "  ".join(
            ("%-*s" if aligns[i] == "<" else "%*s") % (widths[i], str(row[i]))
            for i in range(cols)).rstrip())
    return out


# --- dates ----------------------------------------------------------------------
_REL_RE = re.compile(r"^(\d+)\s*([dwm])$", re.I)


def resolve_since(value, now=None):
    """`7d` / `2w` / `3m` / `YYYY-MM-DD` -> `YYYY-MM-DD`. None passes through."""
    if not value:
        return None
    m = _REL_RE.match(str(value).strip())
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        days = n * {"d": 1, "w": 7, "m": 30}[unit]
        t = (now if now is not None else time.time()) - days * 86400
        g = time.gmtime(t)
        return "%04d-%02d-%02d" % (g.tm_year, g.tm_mon, g.tm_mday)
    return str(value).strip()[:10]


def today(now=None):
    g = time.gmtime(now if now is not None else time.time())
    return "%04d-%02d-%02d" % (g.tm_year, g.tm_mon, g.tm_mday)


# --- ledger location ------------------------------------------------------------
def resolve_project(args):
    return os.path.abspath(
        args.project_dir or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def resolve_manifest(args, project):
    """`_manifest_io.resolve_manifest` - argument, else config `manifestPath`,
    else `docs/audit/audit-plan.json` - asked with this CLI's own argument.

    The config term matters here more than anywhere: a project keeping its
    manifest elsewhere would otherwise load NO manifest and read every project
    value off `{}`, `meta.usage.showCost: false` included, and print the dollars
    that setting exists to keep off the screen. The shipped example is exactly
    that project.

    The manifest stays the commands' source for project values and the config is
    read for one key only. That does not cross the standing manifest/hooks split
    - finding the manifest is not the same act as reading it.
    """
    return mio.resolve_manifest(project, args.manifest)


def _config_named_a_plan(resolved):
    """True when the config, not the default, is why no plan was found: it could
    not be read, or its `manifestPath` points at nothing. Either way the project
    said which plan it has, so rendering without one is not this project's
    answer."""
    return bool(resolved["problem"]) or resolved["source"] == "config"


def resolve_ledger(args, project, manifest):
    """`--ledger-dir` > manifest `meta.usage.ledgerDir` > `.claude/usage`.

    The manifest is the commands' source for project values (the hooks read their
    own copy from `.claude/audit.config.json`) — the plugin's standing split."""
    if args.ledger_dir:
        return os.path.abspath(args.ledger_dir)
    rel = DEFAULT_LEDGER
    try:
        meta_usage = ((manifest or {}).get("meta") or {}).get("usage") or {}
        if isinstance(meta_usage, dict) and meta_usage.get("ledgerDir"):
            rel = meta_usage["ledgerDir"]
    except Exception:
        pass
    # When a manifest was named, search upward from IT — pointing at another
    # project's manifest from this cwd must not silently read this project's spend.
    if args.manifest and not args.project_dir \
            and not os.environ.get("CLAUDE_PROJECT_DIR"):
        found = ul.find_ledger_dir(args.manifest, rel)
        if found:
            return found
    return os.path.join(project, rel)


def load_manifest(path):
    """(manifest, refusal). No path is the one case that renders without a plan
    (`main` has already said so); a path that resolved but does not load or is
    not an object is refused, in the words /audit:status and /audit:report print
    for the same load. Reading it as `{}` instead would default showCost to on
    for a plan that may have turned it off."""
    if not path:
        return {}, None
    try:
        manifest = mio.load_manifest(path)
    except Exception as exc:
        return None, "ERROR: cannot read/parse %s: %s" % (path, exc)
    if not isinstance(manifest, dict):
        return None, ("ERROR: %s is not a JSON object (got %s)"
                      % (path, type(manifest).__name__))
    return manifest, None


def titles_of(manifest):
    """(phase id -> title, task id -> title) for labelling rows."""
    phases = {}
    for ph in ((manifest or {}).get("phases") or []):
        if isinstance(ph, dict) and ph.get("id"):
            phases[ph["id"]] = ph.get("title") or ""
    # The task half is a whole-manifest traversal, so it is the shared one. The
    # phase half is not - a phase with no tasks still needs its title here, and
    # `iter_tasks` yields nothing for one.
    tasks = {t["id"]: t.get("title") or ""
             for _, t in mio.iter_tasks(manifest) if t.get("id")}
    return phases, tasks


# --- filtering ------------------------------------------------------------------
def apply_filters(rows, args, tags_by_phase=None):
    def keep(row):
        if args.phase and row.get("phaseId") != args.phase:
            return False
        if args.task and row.get("taskId") != args.task:
            return False
        if args.model and args.model not in (row.get("model") or ""):
            return False
        if args.author and args.author not in (row.get("author") or ""):
            return False
        if args.attr and row.get("attr") != args.attr:
            return False
        return True
    kept = [r for r in rows if keep(r)]
    if getattr(args, "area", None):
        # The SAME join aggregate_area uses (usage_ledger.rows_for_area), so a
        # filtered dashboard and the BY AREA table cannot disagree about which
        # rows an area owns. `--area untagged` selects the untagged bucket.
        kept = ul.rows_for_area(kept, tags_by_phase or {}, args.area)
    return kept


def project_pricing(manifest, manifest_path, project_dir):
    """The project's price table and which place priced it, `{table, basis,
    asOf, source}` - `usage_ledger.project_pricing`, the resolver the report,
    the panel and the meter hook ask too, so this command prices a project at
    the table every other surface prices it at.

    `project_dir` None means "walk up from the manifest", the rule
    `pricing_root` applies for a manifest named from another directory."""
    return ul.project_pricing(manifest, manifest_path, project_dir)


def pricing_root(args, project):
    """Where the project's config is looked for: `project`, unless a manifest
    was named with no `--project-dir` or CLAUDE_PROJECT_DIR - then None, so the
    lookup walks up from that manifest. The same rule `resolve_ledger` applies,
    so the config read is the one beside the ledger this command reads."""
    if args.manifest and not args.project_dir \
            and not os.environ.get("CLAUDE_PROJECT_DIR"):
        return None
    return project


# --- rendering ------------------------------------------------------------------
def rate_basis(usage):
    """`meta.usage.pricingAsOf` as the manifest declares it, trimmed, or None.

    The `--json` payload's `pricingAsOf`: what the PLAN says about its rates,
    kept for consumers that read it. The basis printed beside a cost is not
    this value but `rate_basis_phrase` over the resolver's answer, which also
    knows when the shipped table priced the rows.

    THE TRIM IS THE POINT. The plan schema asks only that this key be
    non-empty, so a string of spaces validates; a whitespace-only setting is a
    typo rather than a declaration and collapses to None, the shape absence
    already has. The parameter is named for the block it takes, which is what
    lets `_deps.config_read_violations` see the read and compare it against the
    other modules that read this key; `_usage_core._declared_as_of` is the
    trim the resolver applies to both the manifest's and the config file's
    copy before a rate phrase dates anything.

    `isinstance` before `.strip()`, because a hand-edited manifest may carry a
    number here and a raise inside a render is a report that does not print.
    """
    value = (usage or {}).get("pricingAsOf")
    return (value.strip() or None) if isinstance(value, str) else None


def cli_cost_lines(rows, cli_cost, pricing, md=False):
    """Lines comparing the CLI's own `cost-state` reading against the
    plugin's own, one model per line, over every session named in
    `cli_cost` (`{sessionId: cost_state or None}`).

    A model where the two AGREE prints one figure - naming both would read
    as a disagreement that is not there. A model where they differ by more
    than rounding, or where only one side has a reading, prints BOTH figures
    with their own basis - 'the CLI's estimate' for the CLI's side, saying
    whether it was recorded at meter time or read from the transcript when
    `collect_cli_cost` tagged it, 'the plugin's table, <source> as of
    <date>' for the plugin's - and neither is ever called the bill. A session
    with no `cost_state` (no `cost-state` entry was recorded for it)
    contributes no line at all."""
    lines = []
    by_session = {}
    for row in rows:
        by_session.setdefault(row.get("sessionId"), []).append(row)
    basis = rate_basis_phrase(pricing)
    for sid, cost_state in sorted((cli_cost or {}).items()):
        if not cost_state:
            continue
        compared = ul.cli_cost_compare(by_session.get(sid) or [], cost_state)
        # Where the figure came from, when `collect_cli_cost` tagged it, in
        # the words `ul.cli_basis` keeps for every surface.
        cli_basis = ul.cli_basis(cost_state.get("source"))
        for model in sorted(compared):
            pair = compared[model]
            cli_usd, plugin_usd = pair["cliCostUSD"], pair["pluginCostUSD"]
            prefix = ("- " if md else "  ") + "session %s  %s: " % (sid, model)
            if pair["agrees"]:
                lines.append(prefix + "%s" % fmt_cost(plugin_usd))
            elif cli_usd is not None and plugin_usd is not None:
                lines.append(prefix + "CLI %s (%s) vs plugin %s (%s)" % (
                    fmt_cost(cli_usd), cli_basis, fmt_cost(plugin_usd), basis))
            elif cli_usd is not None:
                lines.append(prefix + "CLI %s (%s); the plugin's own table "
                             "has no reading for it"
                             % (fmt_cost(cli_usd), cli_basis))
            else:
                lines.append(prefix + "plugin %s (%s); the CLI's own "
                             "reading has no model for it"
                             % (fmt_cost(plugin_usd), basis))
    return lines


# The flags that cut a view down to part of what the ledger holds. The CLI's
# cost-state is a session's CUMULATIVE figure, so beside any of these the two
# sides of the comparison would measure different things.
NARROWING_FLAGS = (("since", "--since"), ("until", "--until"),
                   ("phase", "--phase"), ("task", "--task"),
                   ("model", "--model"), ("author", "--author"),
                   ("area", "--area"), ("attr", "--attr"))


def narrowing_flags(args):
    """The flags of `NARROWING_FLAGS` this run was given, spelled as typed -
    `[]` for a view of every row the ledger holds."""
    return [flag for dest, flag in NARROWING_FLAGS if getattr(args, dest, None)]


def cli_cost_withheld_line(flags, md=False):
    """The line that stands where the CLI-vs-plugin comparison would, naming the
    flags that withheld it and why."""
    return ("- " if md else "  ") + (
        "withheld under %s: the CLI's figure is each session's cumulative "
        "cost and this view holds only part of the ledger's rows, so the two "
        "would not measure the same thing - run without a filter to compare"
        % ", ".join(flags))


def collect_cli_cost(sessions, ledger_dir, transcripts):
    """`{sessionId: cost_state or None}` for every session in `sessions` -
    the CLI's own per-session cost reading, each tagged with `source`.

    `meter`: the figure the meter recorded on the session's cursor as it
    scanned (`ul.recorded_cost_state`), preferred because it needs no
    transcript on disk. `transcript`: read from the session's main transcript
    now (`ul.read_cost_state`), only for a session whose cursor holds none -
    one metered before the field existed, or never metered at all. None when
    neither has a reading, which `cli_cost_lines` prints nothing for. Never
    fatal: a transcript that cannot be read is a None, not a raise."""
    by_sid = dict((os.path.splitext(os.path.basename(p))[0], p)
                  for p in (transcripts or []))
    out = {}
    for sid in sorted(sessions):
        state = ul.recorded_cost_state(ledger_dir, sid)
        source = "meter"
        if state is None and sid in by_sid:
            try:
                state = ul.read_cost_state(by_sid[sid])
            except Exception:
                state = None
            source = "transcript"
        out[sid] = dict(state, source=source) if state else None
    return out


def render(rows, args, manifest, window, show_cost, pt=None, pricing=None,
          cli_cost=None, cli_withheld=None, journal=None):
    """The dashboard. `pricing` is `project_pricing`'s answer, `{table, basis,
    asOf, source}`: its table prices the routing advice and the rest is the
    rate basis printed beside the costs. None resolves it from the manifest
    alone (no config read). `rows` are summed as handed in: `main` hands
    `ul.priced_at_read`'s copies, priced at that same table. `cli_cost` is
    `{sessionId: cost_state}` - the CLI's own per-session read, as
    `collect_cli_cost` gathers it (the meter's recorded figure, else the
    transcript's); absent by default; see `cli_cost_lines`. `cli_withheld` is
    the list of flags that narrowed this view (`narrowing_flags`): when it is
    non-empty the comparison is replaced by the line saying why it is not
    there, because a CLI figure is a whole session's and these rows are not.
    `journal` is the plan's journal rows; given them, `--by phase` adds the
    session-record column (`_trail_audit.trail_cost`), and None leaves it
    out."""
    if pricing is None:
        pricing = ul.resolve_pricing(manifest, None)
    phase_titles, task_titles = titles_of(manifest)
    tot = ul.totals(rows)
    repo = next((r.get("repo") for r in rows if r.get("repo")), "-")
    out = []

    fmt = getattr(args, "format", "ascii") or "ascii"
    md = fmt == "md"
    # `pt` is a _cli_fmt.Painter; None (every pre-color caller) means plain.
    # md NEVER colors regardless of the flag: a markdown surface is not a
    # terminal, and the /audit:usage command echoes this output into a
    # renderer that would print the escapes as garbage.
    if pt is None or md:
        pt = _cli_fmt.PLAIN

    # The md header is a bullet list because markdown merges adjacent plain
    # lines into one paragraph — three aligned lines would render as a blob.
    out.append(("**USAGE**  repo %s - window %s" % (repo, window)) if md
               else pt.paint("USAGE  repo %s   window %s" % (repo, window),
                             "header"))
    out.append("")
    sep = " - " if md else "   "
    head = ("- **Total** %s tokens" if md
            else "  Total   %s tokens") % fmt_tokens(tot["tokens"])
    if show_cost:
        head += sep + "~%s equiv" % fmt_cost(tot["costUSD"])
        # Said beside the dollar figure, never silently folded into it: an
        # unpriced model's tokens are excluded from `costUSD` entirely (never
        # priced at a guess), so the total above understates spend by exactly
        # this many tokens unless a reader is told so.
        if unpriced_phrase(tot.get("unpricedTokens")):
            head += sep + unpriced_phrase(tot["unpricedTokens"])
    head += sep + "%s msgs" % fmt_int(tot["msgs"]) + sep + \
        "%s sessions" % tot["sessions"]
    if tot["authors"] > 1:
        head += sep + "%d authors" % tot["authors"]
    out.append(head)
    out.append(("- " if md else "          ")
               + "in %s - out %s - cache write %s - cache read %s%s"
               "(cache hit %.0f%%)" % (
                   fmt_tokens(tot["in"]), fmt_tokens(tot["out"]),
                   fmt_tokens(tot["cacheW5m"] + tot["cacheW1h"]),
                   fmt_tokens(tot["cacheR"]), " " if md else "   ",
                   tot["cacheHitPct"]))
    # The rate table behind every dollar above: its date and source, as the one
    # phrase every surface prints (`rate_basis_phrase`), built from the same
    # resolver answer that priced the routing advice below - never a second
    # resolution, so the line cannot name a table other than the one in use.
    if show_cost and rows:
        out.append(("- " if md else "          ") + "costs priced at %s"
                   % rate_basis_phrase(pricing))
    if show_cost and rows and cli_cost:
        # Under a narrowing filter the readings are not compared at all; the
        # line saying so appears only when there was a reading to withhold.
        if cli_withheld:
            cc_lines = ([cli_cost_withheld_line(cli_withheld, md=md)]
                        if any(cli_cost.values()) else [])
        else:
            cc_lines = cli_cost_lines(rows, cli_cost, pricing, md=md)
        if cc_lines:
            out.append("")
            out.append(("**CLI vs plugin cost**" if md
                       else pt.paint("  CLI vs plugin cost", "header")))
            out.extend(cc_lines)
            if not cli_withheld:
                out.append(("- " if md else "  ") + "note: "
                           + ul.CLI_COST_UNRECORDED)
    if not rows:
        out.append("")
        out.append(pt.paint("  No usage recorded for this window.", "warn"))
        out.append("  Metering starts once the plugin's hooks have run at least "
                   "one turn; `/audit:usage --backfill` reads existing transcripts.")
        return "\n".join(out)

    def label_for(by, key):
        # uc: one word for the empty bucket, shared with the report and
        # the panel. It used to be spelled twice here alone ("--   unattributed"
        # and "--      (no task)") and differently again on the other two
        # surfaces; the storage key stays "--" in the ledger and in --attr.
        if key == "--":
            return _theme.UNCATEGORIZED
        if by == "phase":
            return ("%-4s %s" % (key, phase_titles.get(key, ""))).rstrip()
        if by == "task":
            return ("%-7s %s" % (key, task_titles.get(key, ""))).rstrip()
        # `--by attr` groups on the attribution bucket itself, whose "not
        # attributed" member is the SAME fact under its other key.
        return _theme.label(key) if by == "attr" else key

    shown_tasks = []

    def group_table(by, title, limit=None, extra=None):
        agg = ul.aggregate(rows, by)
        if not agg:
            return []
        items = sorted(agg.items(), key=lambda kv: -kv[1]["tokens"])
        if limit:
            items = items[:limit]
        if by == "task":
            shown_tasks[:] = [key for key, _ in items]
        # The REAL total, not `... or 1`. That guard did not prevent a bad answer,
        # it manufactured one: a zero total rendered every row's share as "0%",
        # which is indistinguishable from a measured zero. _fmt.share_pct owns the
        # divide now and says "?" when there is nothing to divide by.
        grand = tot["tokens"]
        headers = [title, "tokens"]
        aligns = ["<", ">"]
        if show_cost:
            headers.append("cost")
            aligns.append(">")
        headers += ["msgs", "share"]
        aligns += [">", "<"]
        if extra:
            headers.append(extra[0])
            aligns.append("<")
        body = []
        for key, v in items:
            row = [label_for(by, key), fmt_tokens(v["tokens"])]
            if show_cost:
                row.append(cost_cell(v))
            row += [fmt_int(v["msgs"]),
                    "%s %4s" % (_fmt.fmt_bar(v["tokens"], grand),
                                _fmt.fmt_share(v["tokens"], grand))]
            if extra:
                row.append(extra[1](key, v))
            body.append(tuple(row))
        rendered = table(body, headers, aligns, fmt=fmt)
        if rendered and not md:
            rendered[0] = pt.paint(rendered[0], "header")
        return [""] + rendered

    if args.by:
        recorded = (phase_session_costs(manifest, journal)
                    if args.by == "phase" and show_cost and journal is not None
                    else {})
        shown_phases = []

        def session_record(key, _totals):
            shown_phases.append(key)
            return session_record_cell(recorded.get(key))

        out += group_table(args.by, args.by.upper(), limit=args.top,
                           extra=(("session record", session_record)
                                  if recorded else None))
        out += session_record_lines(recorded, shown_phases, fmt=fmt, pt=pt)
        if args.by == "task" and show_cost:
            meta_usage = ((manifest or {}).get("meta") or {}).get("usage") or {}
            bands = ul.cost_bands(manifest, rows,
                                  meta_usage if isinstance(meta_usage, dict) else {})
            cov = coverage_sentence(bands.get("doneTaskCoverage"))
            if cov:
                out.append(("" if md else "  ") + pt.paint(cov, "dim"))
        out += session_cost_lines(manifest, shown_tasks, show_cost,
                                  fmt=fmt, pt=pt)
        return "\n".join(out)

    out += group_table("phase", "BY PHASE")
    out += render_by_area(manifest, rows, tot, show_cost, fmt=fmt, pt=pt)
    if ul.aggregate(rows, "author") and tot["authors"] > 0:
        out += group_table("author", "BY AUTHOR")
    out += group_table("model", "BY MODEL")
    out += group_table("agent", "BY AGENT")
    tasks_agg = ul.aggregate(rows, "task")
    if [k for k in tasks_agg if k != "--"]:
        # Same derivation the report uses: commands read project values from the
        # manifest, hooks read .claude/audit.config.json.
        meta_usage = ((manifest or {}).get("meta") or {}).get("usage") or {}
        bands = ul.cost_bands(manifest, rows,
                              meta_usage if isinstance(meta_usage, dict) else {})
        if bands.get("sufficient"):
            out += group_table("task", "TOP TASKS", limit=args.top,
                               extra=("band", lambda k, v:
                                      (bands["byTask"].get(k) or "-")))
        else:
            out += group_table("task", "TOP TASKS", limit=args.top)
        out.append("")
        out.append(("" if md else "  ")
                   + pt.paint(band_note(bands, show_cost), "dim"))
        if show_cost:
            cov = coverage_sentence(bands.get("doneTaskCoverage"))
            if cov:
                out.append(("" if md else "  ") + pt.paint(cov, "dim"))
        out += session_cost_lines(manifest, shown_tasks, show_cost,
                                  fmt=fmt, pt=pt)
        out += routing_advice_lines(
            ul.routing(manifest, rows, pricing["table"]).get("advice") or [],
            fmt=fmt, pt=pt, show_cost=show_cost)
    out += render_monthly(manifest, rows, show_cost, fmt=fmt, pt=pt)
    out += render_trend(rows, fmt=fmt, pt=pt)
    return "\n".join(out)


def render_by_area(manifest, rows, tot, show_cost, fmt="ascii", pt=None):
    """BY AREA table: ledger spend joined to `phase.area` tags at read time
    (usage_ledger.aggregate_area over _areas.phase_tags), rendered only when the
    plan tags anything at all — a project that never wrote an area keeps today's
    dashboard byte for byte.

    A multi-tag phase counts its rows under EACH of its tags, so area rows can
    sum PAST the total line; when such a phase exists the footer says so rather
    than letting the columns quietly disagree with the header. `untagged` (no
    tags, unknown phase, or no phase on the row) always sorts last - it is a
    residue, not an area."""
    tags_by_phase = _areas.phase_tags(manifest)
    if not any(tags_by_phase.values()):
        return []
    agg = ul.aggregate_area(rows, tags_by_phase)
    if not agg:
        return []
    items = sorted(agg.items(),
                   key=lambda kv: (kv[0] == ul.UNTAGGED_AREA, -kv[1]["tokens"]))
    grand = tot["tokens"]       # the real total — see group_table on the `or 1`
    headers = ["BY AREA", "tokens"]
    aligns = ["<", ">"]
    if show_cost:
        headers.append("cost")
        aligns.append(">")
    headers += ["msgs", "phases", "share"]
    aligns += [">", ">", "<"]
    body = []
    for key, v in items:
        row = [key, fmt_tokens(v["tokens"])]
        if show_cost:
            row.append(cost_cell(v))
        row += [fmt_int(v["msgs"]), str(v["phases"]),
                "%s %4s" % (_fmt.fmt_bar(v["tokens"], grand),
                            _fmt.fmt_share(v["tokens"], grand))]
        body.append(tuple(row))
    pt = pt or _cli_fmt.PLAIN
    rendered = table(body, headers, aligns, fmt=fmt)
    if rendered and fmt != "md":
        rendered[0] = pt.paint(rendered[0], "header")
    out = [""] + rendered
    if any(len(tags) > 1 for tags in tags_by_phase.values()):
        note = ("a phase tagged with several areas counts under each of "
                "its tags, so area rows can sum past the total")
        out += ["", "*%s*" % note] if fmt == "md" \
            else ["  " + pt.paint(note, "dim")]
    return out


def render_monthly(manifest, rows, show_cost, fmt="ascii", pt=None):
    """Calendar-month table: ledger spend beside plan progress, one row per
    month, from usage_ledger.monthly_activity — the same computation site the
    report table and the panel card read, so the three surfaces cannot drift.

    Rendered only when the rows in view span at least two calendar months: a
    one-month table would restate the totals line. The ledger columns follow
    the CLI filters (they are computed from the filtered rows); the plan
    columns count the whole project by event month, and the footer says so."""
    months_seen = {ul.bucket_month(r.get("ts")) for r in rows} - {"unknown"}
    if len(months_seen) < 2:
        return []
    ma = ul.monthly_activity(manifest, rows)
    if not ma["months"]:
        return []
    headers = ["MONTHLY", "tokens"]
    aligns = ["<", ">"]
    if show_cost:
        headers.append("cost")
        aligns.append(">")
    headers += ["msgs", "tasks done", "bugs", "fixed", "merged"]
    aligns += [">"] * 5
    body = []
    for m in ma["months"]:
        led, plan = ma["ledger"][m], ma["plan"][m]
        row = [m, fmt_tokens(led["tokens"])]
        if show_cost:
            row.append(fmt_cost(led["costUSD"]))
        row += [fmt_int(led["msgs"]), str(plan["tasksCompleted"]),
                str(plan["bugsReported"]), str(plan["bugsFixed"]),
                str(plan["phasesMerged"])]
        body.append(tuple(row))
    pt = pt or _cli_fmt.PLAIN
    rendered = table(body, headers, aligns, fmt=fmt)
    if rendered and fmt != "md":
        rendered[0] = pt.paint(rendered[0], "header")
    out = [""] + rendered
    note = ("plan columns count the whole project by event month (task "
            "completed, bug reported, linked fix task completed, phase "
            "merged) - they do not follow the filters above")
    out += ["", "*%s*" % note] if fmt == "md" \
        else ["  " + pt.paint(note, "dim")]
    return out


def routing_advice_lines(advice, fmt="ascii", pt=None, show_cost=True):
    """The one recommendation the CLI makes. Silent unless the ledger's own
    evidence clears every gate — which on a well-routed project is normal.
    md nests the two evidence lines under their advice bullet; markdown
    would otherwise merge all three into one paragraph.

    With `show_cost` off the re-priced figures are dollars like any other, so
    the saving is stated as a share alone and the line says the dollars are
    withheld rather than dropping the basis the advice stands on."""
    if not advice:
        return []
    md = fmt == "md"
    pt = pt or _cli_fmt.PLAIN
    out = ["", "**WHAT THE EVIDENCE SUPPORTS**" if md
           else pt.paint("  WHAT THE EVIDENCE SUPPORTS", "header")]
    if md:
        out.append("")
    for a in advice:
        out.append(("- " if md else "  ")
                   + "%s work is running on %s - %d task(s) at %.1f mean attempts"
                   % (a["risk"], a["from"], a["tasks"], a["fromMeanAttempts"] or 0))
        if show_cost:
            priced = ("those same tokens cost %s at %s rates vs %s  ->  %s less "
                      "(%.0f%%)" % (fmt_cost(a["atToRates"]), a["to"],
                                    fmt_cost(a["atFromRates"]),
                                    fmt_cost(a["saving"]), a["savingPct"]))
        else:
            priced = ("those same tokens cost %.0f%% less at %s rates (dollar "
                      "figures withheld: showCost is off)"
                      % (a["savingPct"], a["to"]))
        out.append(("  - " if md else "    ") + priced)
        out.append(("  - " if md else "    ")
                   + "%s has already run %d task(s) in this band here, at %.1f "
                   "mean attempts" % (a["to"], a["evidenceTasks"],
                                      a["evidenceAttempts"] or 0))
    caveat = ("upper bound, not a forecast: the same tokens re-priced at the "
              "other model's rates")
    out += ["", "*%s*" % caveat] if md else ["  " + pt.paint(caveat, "dim")]
    return out


def session_cost_lines(manifest, task_ids, show_cost=True, fmt="ascii", pt=None):
    """The block under a task table naming what each listed task's SESSIONS
    recorded as their cost - the CLI's own figure per session, kept on the task
    (`usage_ledger.session_cost`) - beside the table's cost, which is priced
    from tokens. One line per task in `task_ids` whose current start carries
    session records, each with its basis; a cost the record cannot give whole
    is written `unknown`, never as the partial sum. A task with no session of
    its current start has no line: the table's reading is all it has. Nothing
    is returned, not even the heading, when no task has one or costs are
    hidden. The figure is the whole start's whatever window the table above
    covers: no window or filter reaches this block, and the heading says so."""
    if not show_cost:
        return []
    by_id = {t["id"]: t for _, t in mio.iter_tasks(manifest) if t.get("id")}
    found = []
    for tid in task_ids:
        task = by_id.get(tid)
        if task is None:
            continue
        got = ul.session_cost(task.get("sessions"),
                              _fr.return_start_key(task.get("startedAt")))
        if got["sessions"]:
            found.append((tid, got))
    if not found:
        return []
    md = fmt == "md"
    pt = pt if pt is not None and not md else _cli_fmt.PLAIN
    head = ("session-record cost - what each task's sessions recorded as their "
            "cost, over the whole start, not the window (--since and the "
            "filters do not narrow it), beside the table's token-priced cost:")
    out = ["", ("" if md else "  ") + pt.paint(head, "dim")]
    for tid, got in found:
        cost = fmt_cost(got["cost"]) if got["cost"] is not None else "unknown"
        out.append(("- %s: %s - %s" if md else "    %-7s %-8s %s")
                   % (tid, cost, got["basis"]))
    return out


def phase_session_costs(manifest, journal):
    """`{phaseId: _trail_audit.trail_cost answer}` for the plan's phases."""
    return dict((str(phase.get("id")), _trail_audit.trail_cost(journal, phase))
                for phase in (manifest or {}).get("phases") or []
                if isinstance(phase, dict))


def session_record_cell(got):
    """One cell of the session-record column: a dash for a phase with no
    session recorded (or a row naming no phase of the plan), `unknown` for a
    cost the records cannot give whole, else the figure."""
    if not got or not got["sessions"]:
        return "-"
    return "unknown" if got["cost"] is None else fmt_cost(got["cost"])


def session_record_lines(recorded, phase_ids, fmt="ascii", pt=None):
    """What the session-record column is, and why each listed phase marked
    `unknown` in it is. Nothing when no column was printed."""
    if not phase_ids:
        return []
    md = fmt == "md"
    pt = pt if pt is not None and not md else _cli_fmt.PLAIN
    head = ("session record - what the phase's sessions, review included, "
            "recorded as their cost in the journal, each session once, over "
            "the whole phase: --since and the filters do not narrow it.")
    out = ["", ("" if md else "  ") + pt.paint(head, "dim")]
    for pid in phase_ids:
        got = recorded.get(pid)
        if got and got["sessions"] and got["cost"] is None:
            out.append(("- %s" if md else "    %s") % got["basis"])
    return out


def band_note(bands, show_cost=True):
    """One line saying where the band thresholds came from, or why there are none.

    "This task is an outlier" is a claim, and a claim whose basis is invisible
    cannot be checked. On a young project this line is the entire content: it says
    the band is waiting for a sample rather than leaving a blank column.

    The thresholds are dollar figures, so with `show_cost` off the line keeps the
    basis and says the thresholds are withheld rather than printing them."""
    if not bands.get("sufficient"):
        return ("band: not calibrated yet - needs %d completed tasks, there are %d "
                "(or set usage.bands.highUSD / outlierUSD for a fixed budget)"
                % (bands.get("gate", 5), bands.get("sample", 0)))
    basis = ("configured thresholds" if bands.get("basis") == "absolute"
             else "this project's completed tasks (median / p90)")
    if not show_cost:
        return ("band: %s - thresholds withheld: showCost is off" % basis)
    return ("band: %s - typical <= %s, high <= %s, outlier above"
            % (basis, fmt_cost(bands.get("high")), fmt_cost(bands.get("outlier"))))


def render_trend(rows, width=28, fmt="ascii", pt=None):
    """Daily column chart plus the peak/quiet read the trend is actually for.
    md renders it as a day/tokens/trend table — a bare `#` column would lose
    its leading alignment in a markdown renderer and the bars would float."""
    daily = ul.aggregate(rows, "day")
    days = sorted(k for k in daily if k != "unknown")
    if not days:
        return []
    md = fmt == "md"
    pt = pt or _cli_fmt.PLAIN
    # The real peak, not `... or 1`. `bar_cells(min_fill=True)` is the sparkline's
    # own arithmetic — a day with real tokens gets at least one cell, a true zero
    # gets none — and it returns 0 cells when there is no peak to measure against.
    # The `peak and` in `_is_peak` is what the `or 1` was silently doing: with a
    # divisor forced to 1, `n == peak` could never hold on an all-zero ledger, so
    # no day was labelled. Naming every zero day "peak 0" would manufacture a
    # high-water mark out of nothing, which is the same defect one line up.
    peak = max(daily[d]["tokens"] for d in days)
    if md:
        out = ["", "**TREND**  daily tokens", ""]
        body = []
        for d in days[-30:]:
            n = daily[d]["tokens"]
            body.append((d[5:], fmt_tokens(n),
                         "#" * _fmt.bar_cells(n, peak, width, min_fill=True)
                         + (" peak" if _is_peak(n, peak) else "")))
        out += table(body, ["day", "tokens", "trend"], ["<", ">", "<"],
                     fmt="md")
    else:
        out = ["", pt.paint("  TREND  daily tokens", "header")]
        for d in days[-30:]:
            n = daily[d]["tokens"]
            marker = "   peak %s" % fmt_tokens(n) if _is_peak(n, peak) else ""
            out.append("  %s  %s%s" % (
                d[5:],
                "#" * _fmt.bar_cells(n, peak, width, min_fill=True),
                marker))

    hourly = {}
    for row in rows:
        h = ul.bucket_hour(row.get("ts"))
        if h is None:
            continue
        hourly[h] = hourly.get(h, 0) + sum(
            int(row.get(k) or 0) for k in ul.TOKEN_KEYS)
    bits = []
    if hourly:
        busiest = max(hourly, key=lambda h: hourly[h])
        quietest = min(hourly, key=lambda h: hourly[h])
        bits.append("peak hour %02d:00-%02d:00" % (busiest, (busiest + 1) % 24))
        bits.append("quietest %02d:00" % quietest)
    delta = _trend_delta(daily, days)
    if delta is not None:
        bits.append("last 7 active days %+.0f%% vs prior 7" % delta)
    if bits:
        out += ["", " - ".join(bits)] if md else ["  " + " - ".join(bits)]
    return out


def _is_peak(n, peak):
    """Is this day the trend's high-water mark? A ledger of nothing has none —
    every day ties at zero, and labelling them all "peak 0" would invent a
    measurement, the same way `share = tokens / (total or 1)` invented one."""
    return bool(peak) and n == peak


def _trend_delta(daily, days):
    """Percent change over the last 7 days THAT HAVE DATA vs the 7 before them.
    Deliberately not calendar days: on a sparse ledger those differ, and calling
    it "last 7d" would overclaim. None when there is no prior period to compare
    against (a fabricated 'up 100%' helps nobody)."""
    last = days[-7:]
    prior = days[-14:-7]
    if not prior:
        return None
    a = sum(daily[d]["tokens"] for d in last)
    b = sum(daily[d]["tokens"] for d in prior)
    if not b:
        return None
    return 100.0 * (a - b) / b


# --- backfill -------------------------------------------------------------------
def project_slug_candidates(project):
    """Claude Code stores transcripts under a slugified absolute path. The observed
    scheme replaces path separators with '-'; the looser variant is a fallback for
    paths containing characters the strict form leaves alone."""
    p = os.path.abspath(project)
    strict = p.replace(os.sep, "-").replace("/", "-")
    loose = re.sub(r"[^A-Za-z0-9]", "-", p)
    return [s for s in dict.fromkeys([strict, loose]) if s]


def find_transcripts(project, explicit=None):
    """Main-session transcript paths for this project (subagents are discovered
    from each main transcript by usage_ledger.scan_transcripts)."""
    if explicit:
        base = os.path.abspath(explicit)
        return sorted(p for p in _jsonl_in(base))
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(
        os.path.expanduser("~"), ".claude")
    for slug in project_slug_candidates(project):
        base = os.path.join(home, "projects", slug)
        if os.path.isdir(base):
            return sorted(_jsonl_in(base))
    return []


def _jsonl_in(base):
    try:
        return [os.path.join(base, n) for n in os.listdir(base)
                if n.endswith(".jsonl") and os.path.isfile(os.path.join(base, n))]
    except OSError:
        return []


LOCK_NAME = "usage"
LOCK_NOTE = "usage backfill"
NO_SCHEME = ("this project has no lock scheme, so nothing here stopped a second "
             "backfill running beside this one")


def _lockmod():
    """`_locks` -- where this lock is taken, judged and given back.

    A plain import rather than a `_loader.load_script("audit-lock.py")`: that was
    this file loading another entry point, one of the edges `_deps.KNOWN_LAYER_DEBT`
    recorded. Still a function, because `acquire_lock` below reads it as "the
    module that owns the verdict" and there is one caller for a reason."""
    return _locks


def _quiet(*_args, **_kwargs):
    """The lock's terminal lines are dropped: this command answers with one
    message its caller prints, and those lines name a host."""


def _session():
    """This backfill's lock identity -- one PROCESS, and never a whole run.

    `acquire` answers a caller that already holds the claim, and it decides that
    on the session id it is given. A backfill lending it the RUN's id would then
    be handed a lock a second backfill in the same session is holding, and both
    would rewrite the same month files believing the lock was theirs -- the one
    state this lock exists to prevent, reached through the door built for a
    command that calls another command. A pid is the identity whose death ends
    this hold, so it is the identity the claim is compared by; the only case it
    makes re-entrant is two backfills inside one process, and the rewrite is a
    leaf with nothing nested in it.
    """
    return "usage-backfill-%d" % os.getpid()


def acquire_lock(project):
    """Take the backfill lock -> `({"held", "release", "why"}, None)` or
    `(None, refusal)`.

    Backfill rewrites monthly ledger files, so it locks against another
    backfill; the hook only appends and never takes it, which is why the
    rewrite carries the rows appended during it rather than relying on this.

    THE SHARED CLAIM, NOT A LOCAL ONE OF THE SAME SHAPE. This wrote its own file
    into the very directory the lock library owns, and it wrote it the way the
    library used to: ask whether the name is there, judge the holder, then open
    the path. Two backfills can pass that judgement between the read and the
    write, and the second overwrites a claim that is by then live -- the window
    `_locks._claim` was rebuilt to close, which never reached the one taker that
    was not calling it. `acquire` decides the name by an exclusive create and
    tells the loser it lost.

    A CRASHED BACKFILL STILL DOES NOT KEEP THE NEXT ONE OUT, which was this
    lock's own reason for being written and is why the retake is here rather
    than left to a human. ONE call takes it: `reclaim` takes over, inside the
    acquire that judged it, a claim the library reads as not live, removing it
    only while it is still that claim -- so a run that took the name in between
    is refused instead of overwritten. Answering `E_STALE` with a second call
    under `takeover` did not do that: the second call judged again, and
    `takeover` takes over whatever it finds, a live run that won the name in
    the gap included. A LIVE holder is never taken over: that is the answer
    this lock exists to give.

    `available()` FIRST, because `acquire` says `E_ERR` both for a project with
    no lock scheme and for a claim it could not write. There is nothing to
    coordinate with in the first case and the backfill says so rather than
    inventing a second mechanism; the second is a refusal.
    """
    lock = _lockmod()
    if not lock.available(project):
        return {"held": False, "release": False, "why": NO_SCHEME}, None
    code = lock.acquire(project, LOCK_NAME, note=LOCK_NOTE,
                        session=_session(), reclaim=True, out=_quiet)
    if not lock.held(code):
        return None, lock.refusal(code, LOCK_NAME)
    # `took`, not `held`: a claim this run already had is not this call's to
    # hand back, and releasing on it would drop the lock out from under the hold
    # still using it.
    return {"held": True, "release": lock.took(code), "why": None}, None


def release_lock(project, handle):
    """Give the backfill lock back -> the sentence when the lock DECLINED, else
    None.

    A DECLINED RELEASE IS THE ONLY NEWS OF A TAKEOVER THIS RUN GETS: the lock
    refuses to let a run hand back a claim that is no longer its own, and a
    backfill that finished under a claim somebody else now holds rewrote month
    files beside another writer. So it is a value the caller carries into its
    own message rather than a line nobody prints.
    """
    if not handle or not handle.get("release"):
        return None
    lock = _lockmod()
    code = lock.release(project, LOCK_NAME, session=_session(), out=_quiet)
    return None if code == 0 else lock.release_refusal(code, LOCK_NAME)


def backfill(args, project, ledger_dir, manifest, pricing, pricing_as_of=None,
            pricing_source=None, pricing_basis=None):
    """Re-scan every transcript from offset 0 and rebuild the affected months.

    Rows carry `sessionId`, so a rebuild drops exactly the sessions it re-reads and
    keeps everything else — which is what makes running it twice a no-op.
    `pricing_as_of`/`pricing_source`/`pricing_basis` are the resolved table's
    own date, page and `PRICING_BASES` member - stamped onto every row this
    rebuild writes, alongside the rate itself."""
    transcripts = find_transcripts(project, args.transcript_dir)
    if not transcripts:
        return 2, ("no transcripts found for %s\n"
                   "  looked under %s/projects/<slug>; pass --transcript-dir to "
                   "point at them explicitly." % (
                       project, os.environ.get("CLAUDE_CONFIG_DIR")
                       or os.path.join(os.path.expanduser("~"), ".claude")))

    lock, err = acquire_lock(project)
    if err:
        return 2, err
    refused = None
    try:
        fresh, sessions, cursors, failed = [], set(), {}, []
        for path in transcripts:
            sid = os.path.splitext(os.path.basename(path))[0]
            rows, cursor = ul.scan_transcripts(
                path, sid, {"author": ul.resolve_author(project, args.author_mode)},
                manifest,
                {"repo": os.path.basename(project) or "repo", "pricing": pricing,
                 "pricingAsOf": pricing_as_of, "pricingSource": pricing_source,
                 "pricingBasis": pricing_basis,
                 "backfillOnFirstRun": True, "maxScanBytes": float("inf")})
            fresh += rows
            cursors[sid] = cursor
            sessions.add(sid)

        existing = ul.read_ledger(ledger_dir)
        months = {ul.bucket_month(r.get("ts")) for r in fresh}
        months |= {ul.bucket_month(r.get("ts")) for r in existing
                   if r.get("sessionId") in sessions}
        # Each month is re-read just before its rewrite, through a descriptor
        # the rewrite keeps: the metering hook goes on appending during the
        # rebuild, and a row it appended after the read above would otherwise
        # be erased by the replace. The read above only decides WHICH months
        # to rebuild.
        for month in sorted(m for m in months if m and m != "unknown"):
            keep, tail = ul.open_month(ledger_dir, month, sessions)
            add = [r for r in fresh if ul.bucket_month(r.get("ts")) == month]
            if not ul.rewrite_month(ledger_dir, month, keep + add, tail=tail):
                failed.append(month)
        # A cursor claims its session's rows are in the ledger, and the next
        # metering pass resumes from it. A session whose every month failed to
        # rewrite keeps its old cursor, which matches the ledger when the
        # replaces were refused. A session with rows in a month that WAS
        # rewritten gets its new cursor: that month already holds all of the
        # session's rows, and an old cursor would have the metering hook append
        # them there a second time. The price is the failed months of such a
        # session, which miss its rows past the old cursor until the next
        # --backfill - the one the answer below exits non-zero asking for.
        spans = {}
        for r in fresh + existing:
            if r.get("sessionId") in sessions:
                spans.setdefault(r.get("sessionId"), set()).add(
                    ul.bucket_month(r.get("ts")))
        held_back = {sid for sid, spanned in spans.items()
                     if spanned and spanned <= set(failed)}
        for sid, cursor in cursors.items():
            if sid not in held_back:
                ul.save_cursor(ledger_dir, sid, cursor)
    finally:
        refused = release_lock(project, lock)

    tot = ul.totals(fresh)
    # WHAT GUARDED THIS RUN RIDES WITH ITS ANSWER. A project with no lock scheme
    # and a release the lock declined are both facts about everything the line
    # above reports, and a reader who is told the row counts without either of
    # them is reading a stronger sentence than the one that is true.
    notes = [n for n in (lock.get("why"), refused) if n]
    if failed:
        return 1, ("[FAIL] backfill: month file(s) %s were not rewritten cleanly "
                   "- either left as they were or missing rows carried during "
                   "the rewrite; cursors of the %d session(s) with rows only "
                   "there were not saved; a session also in a rewritten month "
                   "had its cursor saved, so its rows in these months wait for "
                   "the next backfill. Run --backfill again.\n     ledger %s%s" % (
                       ", ".join(failed), len(held_back), ledger_dir,
                       "".join("\n     note: %s" % (n,) for n in notes)))
    return 0, ("[OK] backfill: %d transcript(s), %d session(s), %s rows, "
               "%s tokens\n     ledger %s%s" % (
                   len(transcripts), len(sessions), fmt_int(len(fresh)),
                   fmt_tokens(tot["tokens"]), ledger_dir,
                   "".join("\n     note: %s" % (n,) for n in notes)))


# --- placing sessions run by plugin 3.6-3.9 ----------------------------------------
# A FROZEN HISTORICAL FORMAT. Plugin 3.6.0 through 3.9.0 wrote no `session.ran` row:
# a writer or reviewer session left only its stream, named
# `<task>.<role>.<stamp>.<pid>.jsonl` under `<stateDir>/sessions/`
# (`run-agent-session.py` `_stream_path` at those tags), the task id with every
# character outside `[A-Za-z0-9._-]` turned into `_`. This parser reads that shape
# and nothing else. It does not import the current `run-agent-session.py`: that
# file's naming is free to change, and these files already exist and will not.
LEGACY_ROLES = ("writer", "reviewer")
LEGACY_STREAM_RE = re.compile(
    r"^(?P<subject>.+)\.(?P<role>%s)\.(?P<stamp>\d{8}T\d{6}Z)\.(?P<pid>\d+)\.jsonl$"
    % "|".join(LEGACY_ROLES))

NO_SESSION_ID = "no session_id in the stream"
NOT_IN_PLAN = "task not in the plan"
CLAIMED_TWICE = "session claimed by two places"
NO_LEDGER_ROWS = "no ledger rows for it"
NO_TIMESTAMP = "ledger rows carry no timestamp, so no month file holds them"
UNREADABLE = "the stream could not be read"
NOT_LEGACY_NAME = "name is not the 3.6-3.9 stream format"


def parse_legacy_stream_name(name):
    """`{"subject", "role", "stamp", "pid"}` for a 3.6-3.9 stream file name, else
    None. Read from the right, because a task id holds dots of its own."""
    found = LEGACY_STREAM_RE.match(name)
    return found.groupdict() if found else None


def stream_session_ids(path):
    """The `session_id`s a stream's events carry -> `(sorted ids, None)`, or
    `(None, reason)` when the file cannot be read. A line that is not a JSON
    object is skipped: the CLI's stream may end on a torn line."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError as exc:
        return None, "%s (%s)" % (UNREADABLE, exc)
    ids = set()
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and isinstance(event.get("session_id"), str) \
                and event["session_id"]:
            ids.add(event["session_id"])
    return sorted(ids), None


def plan_places(manifest):
    """`{id: (phaseId, taskId)}` for every phase and task the plan holds - a
    phase's own entry carries taskId None, which is the subject of a
    phase-review stream."""
    places = {}
    for phase in (manifest or {}).get("phases") or []:
        if not isinstance(phase, dict):
            continue
        pid = str(phase.get("id"))
        places[pid] = (pid, None)
        for task in phase.get("tasks") or []:
            if isinstance(task, dict):
                places[str(task.get("id"))] = (pid, str(task.get("id")))
    return places


def read_legacy_streams(sessions_dir, places):
    """Every `*.jsonl` under `sessions_dir` -> `{"claims": {sessionId: set of
    (place, file)}, "unplaced": [(file, reason)], "read": n}`. A file the 3.6-3.9
    format does not name, one naming no place in the plan and one carrying no
    session id are each named with that reason rather than skipped."""
    try:
        names = sorted(n for n in os.listdir(sessions_dir) if n.endswith(".jsonl"))
    except OSError:
        names = []
    claims, unplaced = {}, []
    for name in names:
        parsed = parse_legacy_stream_name(name)
        if parsed is None:
            unplaced.append((name, NOT_LEGACY_NAME))
            continue
        place = places.get(parsed["subject"])
        if place is None:
            unplaced.append((name, "%s (%s)" % (NOT_IN_PLAN, parsed["subject"])))
            continue
        ids, why = stream_session_ids(os.path.join(sessions_dir, name))
        if why or not ids:
            unplaced.append((name, why or NO_SESSION_ID))
            continue
        for sid in ids:
            claims.setdefault(sid, set()).add((place, name))
    return {"claims": claims, "unplaced": unplaced, "read": len(names)}


def _stampless(row):
    """True for a ledger row no month file holds: its `ts` buckets to no month."""
    return ul.bucket_month(row.get("ts")) in (None, "", "unknown")


def placement_plan(streams, claimed, ledger_rows):
    """What a placement run would do, decided off one ledger read ->
    `{"subjects": {sessionId: place}, "unplaced": [(file, reason)],
    "skipped": [file], "settled": [file]}`.

    `claimed` is `_trail_audit.claimed_sessions`, `{sessionId: set of places}`,
    read before its single-place filter. A session the plan's `sessions[]` or
    the journal claim for one place is skipped: its rows are placed at read time
    already, and a stream must not argue with the record. One they claim for
    two places is named rather than skipped - the readers leave it out, so it
    is not placed already - and is given to neither. A session two streams name
    for different places is named likewise. A session whose unattributed rows
    all carry no timestamp is named with that reason (`_stampless`), and one
    with some such rows names how many stay. `settled` are the streams whose
    session's rows all carry a place already - the state a second run finds."""
    by_session = {}
    for row in ledger_rows:
        by_session.setdefault(row.get("sessionId"), []).append(row)
    subjects, unplaced, skipped, settled = {}, [], [], []
    for sid in sorted(streams["claims"]):
        entries = streams["claims"][sid]
        files = sorted(name for _place, name in entries)
        if len(claimed.get(sid) or ()) > 1:
            unplaced += [(name, "%s (%s)" % (CLAIMED_TWICE, ", ".join(
                sorted(p[1] or p[0] for p in claimed[sid])))) for name in files]
            continue
        if sid in claimed:
            skipped += files
            continue
        places = set(place for place, _name in entries)
        if len(places) > 1:
            unplaced += [(name, "%s (%s)" % (CLAIMED_TWICE, ", ".join(
                sorted(p[1] or p[0] for p in places)))) for name in files]
            continue
        rows = by_session.get(sid) or []
        if not rows:
            unplaced += [(name, NO_LEDGER_ROWS) for name in files]
            continue
        if all((r.get("attr") or "unattributed") != "unattributed" for r in rows):
            settled += files
            continue
        open_rows = [r for r in rows
                     if (r.get("attr") or "unattributed") == "unattributed"]
        loose = [r for r in open_rows if _stampless(r)]
        if loose:
            unplaced += [(name, "%s (%d row(s))" % (NO_TIMESTAMP, len(loose)))
                         for name in files]
        if len(loose) < len(open_rows):
            subjects[sid] = next(iter(places))
    return {"subjects": subjects, "unplaced": unplaced, "skipped": skipped,
            "settled": settled}


def _changed(before, after):
    """The rows `after` placed that `before` held unplaced, in order."""
    return [new for old, new in zip(before, after) if new is not old]


def legacy_sessions_dir(args, project, manifest_path):
    """`--state-dir`, else the project's configured `stateDir`, resolved by the
    hooks' own `state_dir` (the one the drive hands `run-agent-session.py`),
    each with `sessions/` under it."""
    if args.state_dir:
        return os.path.join(os.path.abspath(args.state_dir), "sessions")
    root, config = _evidence_io.project_config_for(
        manifest_path, project_dir=pricing_root(args, project))
    hc = _loader.load_hooks_config(modname="audit__config")
    return os.path.join(str(hc.state_dir(pathlib.Path(root), config)), "sessions")


def place_sessions(args, project, ledger_dir, manifest, manifest_path):
    """Place the unattributed ledger rows of sessions run by plugin 3.6-3.9 on
    the task (or phase) their stream file names -> `(exit code, message)`.

    Rewritten the way `--backfill` rewrites: under the same backfill lock, one
    month at a time through `usage_ledger.open_month` / `rewrite_month`, and
    shaped by `_trail_audit.placed_rows`, the function every reader places a
    row with at read time. Nothing is dropped from a month: every row of it is
    read and handed back, the placed ones as their placed copies, so a row the
    meter appends during the rewrite is carried as it came. A run that finds
    nothing to place opens no month, so a second run leaves the ledger's bytes
    as they were."""
    if not manifest or not manifest_path:
        return 2, ("place-sessions needs the plan: a session is placed on a task "
                   "the plan holds, and no plan was resolved")
    sessions_dir = legacy_sessions_dir(args, project, manifest_path)
    streams = read_legacy_streams(sessions_dir, plan_places(manifest))
    journal = _trail_audit.journal_rows(manifest_path, pricing_root(args, project))
    claimed = _trail_audit.claimed_sessions([manifest], journal)

    lock, err = acquire_lock(project)
    if err:
        return 2, err
    refused, placed, failed = None, [], []
    try:
        ledger = ul.read_ledger(ledger_dir)
        decided = placement_plan(streams, claimed, ledger)
        subjects = decided["subjects"]
        # The read above only decides WHICH months to rewrite, as in
        # `backfill`; each is re-read through `open_month` just before its
        # rewrite. A row with no stamp buckets as "unknown", a name no month
        # file has, so it is left where it is rather than given a new file.
        months = sorted(set(
            ul.bucket_month(r.get("ts")) for r in ledger
            if r.get("sessionId") in subjects and not _stampless(r)
            and (r.get("attr") or "unattributed") == "unattributed"))
        for month in months:
            keep, tail = ul.open_month(ledger_dir, month, set())
            after = _trail_audit.placed_rows(keep, subjects)
            if ul.rewrite_month(ledger_dir, month, after, tail=tail):
                placed += _changed(keep, after)
            else:
                failed.append(month)
    finally:
        refused = release_lock(project, lock)
    return _placement_answer(streams, decided, placed, failed, sessions_dir,
                             ledger_dir, [n for n in (lock.get("why"), refused) if n])


def _placement_answer(streams, decided, placed, failed, sessions_dir, ledger_dir,
                      notes):
    """The message `place_sessions` prints: per task, the sessions, rows and
    tokens placed; every stream it could not place with the reason; and,
    when nothing was placed, that sentence rather than an empty table."""
    by_place = {}
    for row in placed:
        by_place.setdefault(row.get("taskId") or row.get("phaseId"), []).append(row)
    lines = ["  %s  %d session(s), %s row(s), %s tokens" % (
        subject, len(set(r.get("sessionId") for r in rows)), fmt_int(len(rows)),
        fmt_tokens(ul.totals(rows)["tokens"]))
        for subject, rows in sorted(by_place.items())]
    lines += ["  not placed: %s - %s" % (name, why)
              for name, why in sorted(decided["unplaced"] + streams["unplaced"])]
    if decided["skipped"]:
        lines.append("  skipped %d stream(s): the plan's sessions[] or the journal "
                     "already claim their session" % (len(decided["skipped"]),))
    if decided["settled"]:
        lines.append("  %d stream(s) already placed: their session's rows carry a "
                     "place" % (len(decided["settled"]),))
    lines += ["  ledger %s" % (ledger_dir,), "  streams %s" % (sessions_dir,)]
    lines += ["  note: %s" % (n,) for n in notes]
    if failed:
        return 1, ("[FAIL] place-sessions: month file(s) %s were not rewritten "
                   "cleanly - either left as they were or missing rows carried "
                   "during the rewrite; their sessions stay unplaced there. Run "
                   "--place-sessions again.\n%s" % (", ".join(failed),
                                                    "\n".join(lines)))
    if not placed:
        named = len(decided["unplaced"]) + len(streams["unplaced"])
        head = ("[OK] place-sessions: placed nothing - %d stream file(s) read, %s"
                % (streams["read"], "%d named below as not placed" % (named,)
                   if named else "no unattributed row of an unclaimed session "
                   "left to place"))
    else:
        head = ("[OK] place-sessions: placed %s row(s) of %d session(s), %s tokens"
                % (fmt_int(len(placed)),
                   len(set(r.get("sessionId") for r in placed)),
                   fmt_tokens(ul.totals(placed)["tokens"])))
    return 0, head + "\n" + "\n".join(lines)


# --- main -----------------------------------------------------------------------
def build_parser():
    p = argparse.ArgumentParser(
        prog="audit-usage.py", add_help=True,
        description="Token spend for this project, attributed by phase/task/"
                    "model/author.")
    p.add_argument("manifest", nargs="?", default=None,
                   help="manifest path (for phase/task titles and meta.usage)")
    p.add_argument("--by", choices=sorted(ul.GROUP_KEYS), default=None,
                   help="render a single grouped table instead of the dashboard")
    p.add_argument("--phase")
    p.add_argument("--task")
    p.add_argument("--model")
    p.add_argument("--author")
    p.add_argument("--area", default=None,
                   help="only spend whose phase carries this area tag "
                        "('untagged' selects spend no area owns)")
    p.add_argument("--attr", choices=["task", "phase", "window", "unattributed"])
    p.add_argument("--since", default=None, help="7d | 2w | 3m | YYYY-MM-DD")
    p.add_argument("--until", default=None, help="YYYY-MM-DD")
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--format", choices=["ascii", "md"], default="ascii",
                   help="md renders pipe tables and bullets for surfaces that "
                        "display markdown (the /audit:usage command passes it); "
                        "ascii is the terminal/pipe shape")
    p.add_argument("--color", choices=list(_cli_fmt.MODES), default="auto",
                   help="ANSI color for the ascii render (auto colors only a "
                        "TTY and respects NO_COLOR; --format md and --json "
                        "never color)")
    p.add_argument("--no-cost", action="store_true",
                   help="tokens only; omit equivalent cost")
    p.add_argument("--json", action="store_true", dest="as_json")
    p.add_argument("--backfill", action="store_true",
                   help="re-scan all transcripts and rebuild the ledger")
    p.add_argument("--place-sessions", action="store_true",
                   help="place the unattributed rows of sessions run by plugin "
                        "3.6-3.9 on the task their stream file names, and say "
                        "what was placed")
    p.add_argument("--state-dir", default=None,
                   help="where --place-sessions looks for sessions/ (default: "
                        "the config's stateDir)")
    p.add_argument("--author-mode", default="email",
                   choices=["email", "name", "hash", "none"],
                   help="author attribution for --backfill")
    p.add_argument("--project-dir", default=None)
    p.add_argument("--ledger-dir", default=None)
    p.add_argument("--transcript-dir", default=None,
                   help="override transcript discovery for --backfill")
    return _claude_home.attach_usage_hint(p)


def main(argv):
    args = build_parser().parse_intermixed_args(argv)
    project = resolve_project(args)
    resolved = resolve_manifest(args, project)
    manifest_path = resolved["path"]
    if manifest_path is None and _config_named_a_plan(resolved):
        # The config is unreadable, or names a plan that is not there. Rendering
        # without a plan would read meta.usage off nothing - showCost included -
        # and print the dollars a plan turned off, so this refuses exactly as
        # /audit:status and /audit:report do.
        sys.stderr.write(mio.describe_unresolved(resolved) + "\n")
        return 2
    if manifest_path is None:
        # Nothing configured and no plan at the default: the ledger renders
        # without one, so this is a note - it says why titles and meta.usage
        # are absent.
        sys.stderr.write("note: rendering without the plan's titles and "
                         "meta.usage - %s\n" % (mio.describe_unresolved(resolved),))
    manifest, refusal = load_manifest(manifest_path)
    if refusal:
        sys.stderr.write(refusal + "\n")
        return 2
    ledger_dir = resolve_ledger(args, project, manifest)

    meta_usage = ((manifest or {}).get("meta") or {}).get("usage") or {}
    show_cost = not args.no_cost and bool(
        meta_usage.get("showCost", True) if isinstance(meta_usage, dict) else True)

    resolved = project_pricing(manifest, manifest_path,
                               pricing_root(args, project))
    pricing = resolved["table"]

    if args.backfill:
        code, message = backfill(args, project, ledger_dir, manifest, pricing,
                                 resolved.get("asOf"), resolved.get("source"),
                                 resolved.get("basis"))
        (sys.stdout if code == 0 else sys.stderr).write(message + "\n")
        return code

    if args.place_sessions:
        code, message = place_sessions(args, project, ledger_dir, manifest,
                                       manifest_path)
        (sys.stdout if code == 0 else sys.stderr).write(message + "\n")
        return code

    since = resolve_since(args.since)
    tags_by_phase = _areas.phase_tags(manifest)
    # Every cost below is summed off these copies: a stamped row at its own
    # stamp, an unstamped one at the resolved table on its own date. The
    # read's mix and the rows that kept the figure stored when written ride
    # in the answer the phrase is worded from. After the filters, so the
    # counts are of the rows this run shows.
    # Placed BEFORE the filters, so --task, --phase, --area and --attr select
    # on the same place the tables print.
    placed = _trail_audit.placed_for(
        manifest, manifest_path,
        ul.read_ledger(ledger_dir, since, args.until),
        pricing_root(args, project))
    priced = ul.priced_at_read(
        apply_filters(placed, args, tags_by_phase), pricing)
    rows = priced["rows"]
    resolved = dict(resolved, pricedWhenWritten=priced["pricedWhenWritten"],
                    **priced["mix"])
    window = "all time" if not (since or args.until) else "%s -> %s" % (
        since or "start", args.until or today())

    if args.as_json:
        payload = {
            # A render setting, not derived data - the schema describes it as
            # rendering equivalent cost alongside token counts. --json keeps the
            # cost fields regardless, so a consumer honouring this itself needs
            # the plan's own setting beside them rather than losing it to
            # whatever --no-cost happened to do on this invocation.
            "showCost": bool(
                meta_usage.get("showCost", True) if isinstance(meta_usage, dict)
                else True),
            "window": {"since": since, "until": args.until},
            "ledgerDir": ledger_dir,
            "pricingAsOf": rate_basis(meta_usage),
            # Which place priced these rows, and the phrase every surface
            # prints for it - the resolver's answer as data, beside the words.
            "pricingBasis": {k: resolved[k] for k in
                             ("basis", "asOf", "source", "pricedWhenWritten")
                             + tuple(priced["mix"])},
            "rateBasis": rate_basis_phrase(resolved),
            "totals": ul.totals(rows),
            "byPhase": ul.aggregate(rows, "phase"),
            "byTask": ul.aggregate(rows, "task"),
            "byModel": ul.aggregate(rows, "model"),
            "byAuthor": ul.aggregate(rows, "author"),
            "byAgent": ul.aggregate(rows, "agent"),
            "byDay": ul.aggregate(rows, "day"),
            "byMonth": ul.aggregate(rows, "month"),
            "byArea": ul.aggregate_area(rows, tags_by_phase),
            "byAttribution": ul.aggregate(rows, "attr"),
            "heatmap": ul.heatmap(rows),
            "monthly": ul.monthly_activity(manifest, rows),
            "bands": ul.cost_bands(
                manifest, rows, meta_usage if isinstance(meta_usage, dict) else {}),
            "routing": ul.routing(manifest, rows, pricing),
            # The claim `plugins/audit/README.md`'s Token usage section makes
            # about the plan itself, re-derived from THIS project's own two
            # ledgers rather than asserted: `_evidence_io.read_rows` is the
            # SAME reader `/audit:doctor` and `verify-invariants.py` use, so a
            # torn or unreadable row is counted there exactly as it would be
            # here. Unfiltered by `--since`/`--phase`/etc - the three
            # comparisons this folds together are already narrow, and a
            # window on top would only thin them further. A TALLY OF WHAT
            # RAN, so each run is counted under the work it measured, a run
            # withheld from its subject included, and a row standing for a
            # record that would not read is no run (`measured_rows`).
            "planCost": ul.plan_cost_claim(
                manifest, rows, _evidence_io.measured_rows(
                    _evidence_io.read_rows(
                        project, manifest_path=(
                            manifest_path if manifest_path is not None
                            # No plan resolved: the configured path, which
                            # holds no plan file and so no record - the
                            # ledger alone.
                            else _evidence_io.plan_file_of(project)))
                    ["rows"])),
        }
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0

    sessions_in_view = set(r.get("sessionId") for r in rows if r.get("sessionId"))
    cli_cost = (collect_cli_cost(sessions_in_view, ledger_dir,
                                 find_transcripts(project, args.transcript_dir))
                if sessions_in_view else {})

    journal = (_trail_audit.journal_rows(manifest_path,
                                         pricing_root(args, project))
               if args.by == "phase" and manifest and manifest_path else None)
    print(render(rows, args, manifest, window, show_cost, journal=journal,
                 pt=_cli_fmt.painter(args.color), pricing=resolved,
                 cli_cost=cli_cost, cli_withheld=narrowing_flags(args)))
    return 0


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    raise SystemExit(main(sys.argv[1:]))
