#!/usr/bin/env python3
"""
Prices, timestamps and roll-ups — the arithmetic every other usage module stands on.

Split out of `usage_ledger.py` because the two halves above it (the transcript
scanner in `usage_ledger.py`, the presentation analytics that were then one file)
both need this and neither needs the other. Nothing here reads a file, spawns a
process or knows what a transcript is: every function takes values and returns
values, which is why its cases need no fixture directory at all.

What lives here, and the reason each is HERE rather than beside its caller:

  pricing      - a rate table and the cost of a bag of tokens. `hooks/_config.py`
                 keeps its own copy (hooks may import nothing from scripts/) and
                 `pricing_divergences()` is what keeps the two honest.
  timestamps   - one ISO parse and one hour-bucket rule. Two parsers would be two
                 answers to 'which hour did this land in', and the ledger's whole
                 shape is that bucket.
  aggregation  - `totals` / `aggregate` / `aggregate_area` / `heatmap`, the
                 roll-ups the CLI, the report and the panel all read. One home, so
                 three surfaces cannot disagree about a number. `priced_at_read`
                 prices the rows they sum at the resolved table first.
  rows + plan  - `task_index`, `_tokens`, `_cost`: one row's tokens, one row's
                 cost, and the plan's tasks by id. They arrived with the U3.2
                 split and the LAYER is why they are here rather than in a base
                 module of their own - the four analytics passes that read them
                 are layer-mates, and a module may not import a layer-mate.
                 See their section lower in this file.
  session      - `_session_sum`: what a list of session records cost, each
  records        session counted once by its last entry. `usage_ledger` reads it
                 for a task and `_trail_audit` for a phase.

`usage_ledger.py` re-exports every public name defined here, so no call site names
this module: the split is a structural change, not an API change.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test__usage_core.py`, byte-identical labels and all - see
`tests/_harness.py`.
"""
import calendar
import copy
import json
import os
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

import _loader  # noqa: E402  (hooks/_config.py, loaded by path off the one anchor)

# --- pricing --------------------------------------------------------------------
# USD per MILLION tokens. DERIVED from hooks/_config.py DEFAULTS["usage"]["pricing"],
# not a second literal: hooks/ may import nothing from scripts/, so hooks/_config.py
# stays the one place the shipped table is WRITTEN, and this module reads it back
# by path. `tests/test__usage_core.py`'s `dp` case holds the derivation to account -
# an edit to hooks/_config.py ALONE moves this copy, by running
# `_load_hooks_config_module` and `_shipped_pricing_from` over a scratch file.
#
# LOADED THROUGH `_loader`, the one way scripts/ loads a file by path. `_loader`
# reaches nothing but `_output`, so `_deps.LAYERS` gives it a layer directly
# above the anchor and below this module - which sits under `_journal_io`,
# because the journal reads a row's moment through `parse_ts`. Uncached
# (`cache=False`): this runs once, at import time, and the constants below are
# what every later reader uses, so a process-wide entry would only be a second
# module object nobody asks for.
#
# Every rate is copied from the page, not derived: the cache writes follow the
# published 1.25x (5-minute TTL) and 2x (1-hour TTL) multipliers off base input,
# but the read multiplier is not uniform - the page prices some models' cache read
# below the usual 0.1x, so a row computed from base input would overcharge them.
#
# Resolution is EXACT on the model id - see `_resolve_entry`, which states the
# rule. No `_default` row ships: an unrecognized model is UNPRICED, not priced
# at a guess - `rates_for()` answers None for it, `price()` follows, and
# `unpriced_reason()` says which id was missing from which table. A project
# that declares its own `usage.pricing._default` is still honoured, because the
# lookup reads whatever `_default` the TABLE carries, never a module constant.
def _load_hooks_config_module(path=None):
    """`hooks/_config.py`, through `_loader` and never cached process-wide,
    because this runs exactly once, at import time, and the constants below
    are what every later reader actually uses. `path` exists so a suite can
    run THIS function over a scratch copy and watch the constants it feeds
    move; nothing else passes it."""
    if path is None:
        return _loader.load_hooks_config(
            modname="audit_usage_core_hooks_config", cache=False)
    return _loader.load(path, modname="audit_usage_core_hooks_config",
                        cache=False)


def _shipped_pricing_from(mod):
    """`(table copy, asOf, source url)` read off a loaded hooks config module.
    The table is a deep copy, not the module's own dict: a caller building a
    drifted table off DEFAULT_PRICING for a test must not corrupt the module."""
    usage = mod.DEFAULTS["usage"]
    return (copy.deepcopy(usage["pricing"]), usage["pricingAsOf"].strip(),
            mod.PRICING_SOURCE_URL)


def _shipped_row_as_of_from(mod):
    """The shipped rows' own as-of dates off a loaded hooks config module: a
    copy of `PRICING_ROW_AS_OF`, `{model id: "YYYY-MM-DD"}`, holding only the
    rows dated apart from the table."""
    return dict((model, day.strip())
                for model, day in mod.PRICING_ROW_AS_OF.items())


_hooks_config = _load_hooks_config_module()
DEFAULT_PRICING, PRICING_AS_OF, PRICING_SOURCE_URL = _shipped_pricing_from(
    _hooks_config)
PRICING_ROW_AS_OF = _shipped_row_as_of_from(_hooks_config)

TOKEN_KEYS = ("in", "out", "cacheW5m", "cacheW1h", "cacheR")


# The date suffix (`claude-haiku-4-5-20251001`) and the long-context tier
# suffix (`claude-opus-5-5[1m]`) the CLI appends to a model id.
_DATE_SUFFIX_RE = re.compile(r"-\d{8}$")
_TIER_SUFFIX_RE = re.compile(r"\[[^\]]*\]$")


def _lookup_keys(model):
    """The names `model` may be priced under, most specific first: the id as
    given, then (for a `[1m]`-style tier) the tier kept on the dated-stripped
    id so a tiered row wins where one exists, then the id with the tier and
    the date suffix stripped. Only suffixes the CLI adds are removed - never a
    version component - so `claude-opus-5-7` never becomes `claude-opus-5`."""
    tier_m = _TIER_SUFFIX_RE.search(model)
    tier = tier_m.group(0) if tier_m else ""
    base = model[:len(model) - len(tier)] if tier else model
    bare = _DATE_SUFFIX_RE.sub("", base)
    keys = []
    for key in (model, bare + tier if tier else None, base, bare):
        if key and key not in keys:
            keys.append(key)
    return keys


def _entry_key(model, table):
    """The name of the row of `table` that prices `model` by exact name -
    `_lookup_keys` order - or None. A `_default` answer has no such name."""
    if isinstance(model, str) and model:
        for key in _lookup_keys(model):
            if not key.startswith("_") and table.get(key) is not None:
                return key
    return None


def _resolve_entry(model, table):
    """The pricing table ENTRY for `model`, or None.

    THE RULE: resolution is EXACT. The id is looked up as given, then with
    the suffixes the CLI adds stripped (`_lookup_keys`: a date suffix, and a
    `[1m]` tier, which keeps its own tiered row where the table has one);
    when no row names it exactly, the TABLE's own `_default` answers if it
    declares one, and otherwise nothing does. There is no family or prefix
    fallback, on purpose: a point release priced on its family's row is
    priced at another model's rate with no warning (Opus 5.6 on Opus 5's row
    overcharged every 5.6 session), and the next release would be mispriced
    the same way. A model with no row is UNPRICED and `unpriced_reason` says
    so. Shared by `rates_for` and `rate_for_stamp`."""
    key = _entry_key(model, table)
    return table[key] if key is not None else table.get("_default")


def _dated_apart_clause():
    """`; <id> <date>, ...` for the shipped rows dated apart from the table,
    or "" when none is - so a date printed beside the shipped table is true
    of every row in it."""
    return "".join("; %s %s" % (model, day)
                   for model, day in sorted(PRICING_ROW_AS_OF.items()))


def unpriced_reason(model, pricing=None, table_name=None):
    """None when `model` resolves to a row (named or the table's `_default`),
    else the sentence a surface prints in place of a cost: the id, the
    suffix-stripped names it was also looked up under, and the table.
    `table_name` names the table for the reader; without it the shipped
    table is named with its as-of date, and any other table as the one in
    use."""
    table = pricing if isinstance(pricing, dict) and pricing else DEFAULT_PRICING
    if _resolve_entry(model, table) is not None:
        return None
    if table_name is None:
        table_name = ("the shipped pricing table (hooks/_config.py, as of %s%s)"
                      % (PRICING_AS_OF, _dated_apart_clause())
                      if table is DEFAULT_PRICING
                      else "the pricing table in use")
    if not isinstance(model, str) or not model:
        return "no model id to price, so no row in %s answers it" % table_name
    keys = _lookup_keys(model)
    tried = (" (also looked up as %s)" % ", ".join(keys[1:])) if keys[1:] else ""
    return ("%s is unpriced: no row for it in %s%s, and the table declares no "
            "_default - a family's rate is never used" % (model, table_name, tried))


def _dated_row_with_from(entry, at):
    """One flat/dated `entry` resolved to `(rates dict or None, effectiveFrom
    or None)` on `at` (`YYYY-MM-DD`, default today). A flat dict means 'in
    effect always' (the legacy shape, still accepted - COMPATIBILITY.md) and
    carries no `effectiveFrom` of its own, so the second value is None. A list
    of `{"effectiveFrom", "rates"}` rows picks the LATEST row whose
    `effectiveFrom` is on or before `at`, falling back to the earliest row
    when `at` precedes every one (an `at` set before the first recorded rate
    still prices SOMETHING, which is less wrong than pricing nothing). `(None,
    None)` when the entry is neither shape, or a list with no usable row."""
    if isinstance(entry, dict):
        return entry, None
    if not isinstance(entry, list):
        return None, None
    rows = sorted(
        (r for r in entry
         if isinstance(r, dict) and isinstance(r.get("rates"), dict)
         and isinstance(r.get("effectiveFrom"), str) and r["effectiveFrom"]),
        key=lambda r: r["effectiveFrom"])
    if not rows:
        return None, None
    at = at or time.strftime("%Y-%m-%d", time.gmtime())
    chosen = rows[0]
    for row in rows:
        if row["effectiveFrom"] <= at:
            chosen = row
        else:
            break
    return chosen["rates"], chosen["effectiveFrom"]


def _dated_row(entry, at):
    """`_dated_row_with_from`'s rate dict alone - every caller that has no use
    for which dated row answered, which is every caller except
    `rate_for_stamp`."""
    return _dated_row_with_from(entry, at)[0]


def rates_for(model, pricing=None, at=None):
    """Resolve the price row for `model`, in effect on `at` (`YYYY-MM-DD`,
    default today), by the exact rule `_resolve_entry` states. None when
    nothing matches - an unknown model is UNPRICED, never priced at a guess
    or at its family's rate; `unpriced_reason` says why. Never raises.

    An entry (named or `_default`) may be a flat rate row or a list of
    dated rows; see `_dated_row`."""
    table = pricing if isinstance(pricing, dict) and pricing else DEFAULT_PRICING
    entry = _resolve_entry(model, table)
    if entry is None:
        return None
    return _dated_row(entry, at)


def _rate_via(model, pricing=None):
    """`"_default"` when the entry that answers `model` is the TABLE's own
    `_default` - no named row matched - else None. The shipped
    table carries no `_default`, so this is only ever a project's own
    declaration; a row priced through it is priced at a rate nobody named for
    that model, which every surface must be able to say."""
    table = pricing if isinstance(pricing, dict) and pricing else DEFAULT_PRICING
    if table.get("_default") is None:
        return None
    named = dict((k, v) for k, v in table.items() if k != "_default")
    return "_default" if _resolve_entry(model, named) is None else None


def rate_for_stamp(model, pricing=None, at=None):
    """`rates_for`'s answer, plus which DATED row (if any) answered `at` -
    `(rate dict or None, effectiveFrom or None)`. `rates_for` itself throws
    the date away because no other reader needs it; a WRITTEN ledger row's
    stamp needs to name exactly what it was priced at, so this is the one
    place that keeps it."""
    table = pricing if isinstance(pricing, dict) and pricing else DEFAULT_PRICING
    entry = _resolve_entry(model, table)
    if entry is None:
        return None, None
    return _dated_row_with_from(entry, at)


def _price_at_rate(counts, rate):
    """USD for one bag of token counts AT a resolved rate dict directly - no
    model lookup, no table. `price()` is this plus `rates_for`'s lookup; a
    STAMPED ledger row already carries its own rate dict and must be priced
    from it, at the exact rate it was written with, never re-resolved against
    whatever table a later reader hands in."""
    if rate is None:
        return None
    total = 0.0
    for k in TOKEN_KEYS:
        try:
            total += float(counts.get(k) or 0) * float(rate.get(k) or 0)
        except (TypeError, ValueError, AttributeError):
            continue
    return total / 1_000_000.0


def price(counts, model, pricing=None, at=None):
    """USD for one bag of token counts, or None when `model` carries no row at
    all - never a fallback figure. `counts` uses the TOKEN_KEYS names."""
    return _price_at_rate(counts, rates_for(model, pricing, at))


# --- long-prompt tiers ------------------------------------------------------
# Haiku 5.5's published rate depends on the size of the PROMPT one message
# carried, not just its model id - a request over LONG_PROMPT_THRESHOLD_TOKENS
# (in + cacheW5m + cacheW1h + cacheR, the same sum `usage_ledger._context_of`
# reads) is billed at a materially higher rate, cache read five times over.
# Kept OUT of DEFAULT_PRICING/hooks/_config.py's table on purpose: that table
# is pinned byte-for-byte against hooks/_config.py (`pp8` below), and the
# shipped page's long-prompt row has no sibling there to drift against - a
# model whose family is not listed here is never tiered, long prompt or not.
LONG_PROMPT_SUFFIX = ":long-prompt"
LONG_PROMPT_THRESHOLD_TOKENS = 100_000
# Transcribed from the published page (tests/fixtures/pricing-page-2026-10-10.md,
# "Prompts over 100,000 tokens"), keyed by the model family it tiers.
LONG_PROMPT_RATES = {
    "claude-haiku-5-5": {"in": 0.50, "out": 2.50, "cacheW5m": 0.625,
                         "cacheW1h": 1.0, "cacheR": 0.05},
}


def tiered_model_key(model, context_tokens):
    """The name a message's tokens are grouped and priced under: `model`
    unchanged, unless this message's own prompt (`context_tokens`) crossed
    `LONG_PROMPT_THRESHOLD_TOKENS` AND `model`, with the CLI's suffixes
    stripped (`_lookup_keys`), is exactly a model `LONG_PROMPT_RATES` tiers. Returning a DISTINCT string
    is what keeps one hour bucket from averaging a cheap short-prompt message
    into the same row as an expensive long-prompt one - `rates_for` then
    resolves the suffixed name through its ordinary exact-match lookup once
    `resolve_pricing` has laid the tiered row into the table (see
    `_with_long_prompt_tiers`); nothing in `rates_for` itself changed."""
    if not isinstance(model, str) or not model:
        return model
    if context_tokens is None or context_tokens <= LONG_PROMPT_THRESHOLD_TOKENS:
        return model
    for key in _lookup_keys(model):
        if key in LONG_PROMPT_RATES:
            return key + LONG_PROMPT_SUFFIX
    return model


def _with_long_prompt_tiers(table):
    """`table`, plus a `<model>LONG_PROMPT_SUFFIX` row for every model
    `LONG_PROMPT_RATES` names - laid in UNDER whatever `table` already
    carries, so a project that declares its own override for that exact key
    still wins. A model `LONG_PROMPT_RATES` does not name gets no such row."""
    out = dict(table)
    for model, rates in LONG_PROMPT_RATES.items():
        key = model + LONG_PROMPT_SUFFIX
        if key not in out:
            out[key] = dict(rates)
    return out


def pricing_divergences(mine, theirs, mine_name="mine", theirs_name="theirs"):
    """Every field-level disagreement between two pricing tables, sorted. `[]`
    means the two agree completely.

    Named rather than boolean because DEFAULT_PRICING above and
    `hooks/_config.py DEFAULTS["usage"]["pricing"]` must be kept identical BY
    HAND: hooks/ may import nothing from scripts/ and has to price a model with
    no config file present, so the table cannot be merged into one home. Each
    file carried a comment saying it mirrored the other and nothing read either
    comment. A checker that only says "the tables differ" hands the reader every
    rate of both tables to diff, which is why every difference is named down to
    `model.rate: <value> vs <value>`.

    A table that is not a dict is REPORTED, never treated as empty-and-therefore-
    equal: the caller's most likely non-dict is a load that failed, and a failed
    load must not read as "they agree"."""
    if not isinstance(mine, dict):
        return ["%s is not a pricing table (%s)" % (mine_name, type(mine).__name__)]
    if not isinstance(theirs, dict):
        return ["%s is not a pricing table (%s)" % (theirs_name, type(theirs).__name__)]
    out = []
    for model in sorted(set(mine) | set(theirs)):
        if model not in mine:
            out.append("%s: absent from %s" % (model, mine_name))
            continue
        if model not in theirs:
            out.append("%s: absent from %s" % (model, theirs_name))
            continue
        row_a, row_b = mine[model], theirs[model]
        if not isinstance(row_a, dict) or not isinstance(row_b, dict):
            out.append("%s: rate row is not a dict (%s=%s, %s=%s)"
                       % (model, mine_name, type(row_a).__name__,
                          theirs_name, type(row_b).__name__))
            continue
        for rate in sorted(set(row_a) | set(row_b)):
            if rate not in row_a:
                out.append("%s.%s: absent from %s (%s has %r)"
                           % (model, rate, mine_name, theirs_name, row_b[rate]))
            elif rate not in row_b:
                out.append("%s.%s: absent from %s (%s has %r)"
                           % (model, rate, theirs_name, mine_name, row_a[rate]))
            elif row_a[rate] != row_b[rate]:
                out.append("%s.%s: %s %r vs %s %r"
                           % (model, rate, mine_name, row_a[rate],
                              theirs_name, row_b[rate]))
    return out


_PROVENANCE_KEYS = ("pricingAsOf", "source")


def _blank_field(value):
    return not isinstance(value, str) or not value.strip()


def pricing_provenance_divergences(mine, theirs, mine_name="mine",
                                   theirs_name="theirs"):
    """Every disagreement between two `{pricingAsOf, source}` provenances,
    worded the way `pricing_divergences()` words a rate. `[]` means both name
    the same date and the same page.

    The date and the URL are mirrored for the same reason the rates are, and
    drift the same way: a table corrected in both files with its date bumped in
    one prints a basis the other copy's numbers did not come from.

    A blank or missing field is reported on its own side even when the other
    side is blank too - two empty dates agree, and say nothing. A provenance
    that is not a dict is reported, never read as agreement."""
    if not isinstance(mine, dict):
        return ["%s is not a pricing provenance (%s)" % (mine_name, type(mine).__name__)]
    if not isinstance(theirs, dict):
        return ["%s is not a pricing provenance (%s)"
                % (theirs_name, type(theirs).__name__)]
    out = []
    for key in _PROVENANCE_KEYS:
        a, b = mine.get(key), theirs.get(key)
        blanks = [name for name, value in ((mine_name, a), (theirs_name, b))
                  if _blank_field(value)]
        if blanks:
            out.extend("%s: blank in %s" % (key, name) for name in blanks)
        elif a != b:
            out.append("%s: %s %r vs %s %r" % (key, mine_name, a, theirs_name, b))
    return out


# Which place a project's table came from priced it. Data, not
# a sentence: a surface that names its basis words it from these.
PRICING_BASES = ("manifest", "config", "published", "shipped")


def _declared_table(block):
    """`block["pricing"]` when it is a non-empty dict, else None. An empty table
    declares nothing: it would price every model at the zero row a lookup with
    nothing in it falls back past."""
    if not isinstance(block, dict):
        return None
    table = block.get("pricing")
    return table if isinstance(table, dict) and table else None


def _declared_as_of(block):
    """`block["pricingAsOf"]` trimmed, or None - a whitespace-only date is no
    date, the same normalisation every reader of this key applies."""
    value = block.get("pricingAsOf") if isinstance(block, dict) else None
    return (value.strip() or None) if isinstance(value, str) else None


def _shipped_rows_kept(declared):
    """`PRICING_ROW_AS_OF` without the rows a project's `declared` table names:
    those rows are the project's, not the ones transcribed on that day."""
    return dict((model, day) for model, day in PRICING_ROW_AS_OF.items()
                if model not in declared)


def rate_as_of(model, pricing_basis=None):
    """The date the rate `model` is priced at was read from the page.

    `pricing_basis` is `resolve_pricing`'s answer (None asks for the shipped
    one). A row the answer's `rowAsOf` dates apart answers its own date, and
    every other model - a row dated with its table, a `_default`, an id no
    row prices - answers the answer's `asOf`, which is the table's date and
    is None for a project table that gives none. The row is found the way
    `rates_for` finds it, by exact name after the CLI's suffixes are
    stripped, so `claude-opus-5-6-20261201[1m]` is dated as `claude-opus-5-6`
    is."""
    basis = pricing_basis if isinstance(pricing_basis, dict) \
        else resolve_pricing(None, None)
    table = basis.get("table")
    key = _entry_key(model, table if isinstance(table, dict) else {})
    row_as_of = basis.get("rowAsOf")
    if key is not None and isinstance(row_as_of, dict) and key in row_as_of:
        return row_as_of[key]
    return basis.get("asOf")


# --- the published table ------------------------------------------------------
# `/audit:version` fetches the repository's `pricing.json` and stores it here,
# under the per-user Claude home, so a model priced after the release that
# shipped DEFAULT_PRICING is priced without a new release. This module only
# reads the file; nothing on a hook's path asks the network.
PUBLISHED_PRICING_FILE = "published-pricing.json"
_AS_OF_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RATE_KEYS = ("in", "out", "cacheW5m", "cacheW1h", "cacheR")


def published_pricing_path(home=None):
    """Where the fetched published table is cached: `<home>/audit/` with
    `home` the Claude home (`CLAUDE_CONFIG_DIR`, else `~/.claude`)."""
    if not home:
        home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(
            os.path.expanduser("~"), ".claude")
    return os.path.join(home, "audit", PUBLISHED_PRICING_FILE)


def _rate_row_problem(model, row):
    if not isinstance(row, dict):
        return "row %r is not an object" % (model,)
    bad = [k for k in _RATE_KEYS if not isinstance(row.get(k), (int, float))
           or isinstance(row.get(k), bool) or row.get(k) < 0]
    return ("row %r has no non-negative number for %s" % (model, ", ".join(bad))
            if bad else None)


def published_table_problem(doc):
    """Why `doc` is not a published pricing table, or None when it is one:
    `{"pricingAsOf": "YYYY-MM-DD", "source": url, "pricing": {model: row}}`
    with every row carrying all five rates."""
    if not isinstance(doc, dict):
        return "not a JSON object"
    as_of = doc.get("pricingAsOf")
    if not isinstance(as_of, str) or not _AS_OF_RE.match(as_of.strip()):
        return "pricingAsOf is not a YYYY-MM-DD date"
    if not isinstance(doc.get("source"), str) or not doc["source"].strip():
        return "source names no page"
    table = doc.get("pricing")
    if not isinstance(table, dict) or not table:
        return "pricing is not a non-empty object"
    problems = [p for p in (_rate_row_problem(m, r) for m, r in sorted(table.items()))
                if p]
    return problems[0] if problems else None


def read_published_pricing(path=None):
    """`(doc, None)` when the cached published table is usable, else
    `(None, why)` - missing, unreadable, malformed, or dated no later than
    the shipped table (PRICING_AS_OF), which then prices instead."""
    path = path or published_pricing_path()
    if not os.path.isfile(path):
        return None, "no published table cached at %s" % path
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, "the cached published table %s does not parse (%s)" % (path, exc)
    problem = published_table_problem(doc)
    if problem:
        return None, "the cached published table %s is malformed: %s" % (path, problem)
    as_of = doc["pricingAsOf"].strip()
    if as_of <= PRICING_AS_OF:
        return None, ("the cached published table %s is dated %s, no later than "
                      "the shipped table's %s" % (path, as_of, PRICING_AS_OF))
    return doc, None


def pricing_table_name(basis):
    """Which table priced a cost, in the words `rate_basis_phrase` prints
    after the date, off `resolve_pricing`'s answer or a surface's copy of its
    `{basis, source, published}`. A published answer is named apart from the
    shipped table, with its source and, when the answer carries it, the cache
    file: a cached table is a file outside the release, and a figure it priced
    must say so. None for a basis `PRICING_BASES` does not hold."""
    pb = basis if isinstance(basis, dict) else {}
    where = pb.get("basis")
    source = pb.get("source")
    source = source.strip() if isinstance(source, str) else ""
    if where in ("manifest", "config"):
        return _PROJECT_TABLE_NAMES[where] + _published_under(pb)
    if where == "published":
        cached = pb.get("published")
        detail = [part for part in (
            source, "cached at %s" % cached if isinstance(cached, str) and cached
            else "") if part]
        return "the published price table" + (
            " (%s)" % ", ".join(detail) if detail else "")
    if where == "shipped":
        return "the plugin's shipped table" + (" (%s)" % source if source else "")
    return None


_PROJECT_TABLE_NAMES = {
    "manifest": "the plan's own table in meta.usage.pricing",
    "config": "the project's usage.pricing in .claude/audit.config.json",
}


def _published_under(pb):
    """The clause naming the published table beneath a project's own rows,
    "" when the answer carries none: the rows the project does not name were
    priced by that table, and a name for the project's table alone would
    claim them too."""
    cached = pb.get("published")
    if not isinstance(cached, str) or not cached:
        return ""
    source = pb.get("publishedSource")
    source = source.strip() if isinstance(source, str) else ""
    as_of = pb.get("publishedAsOf")
    as_of = as_of.strip() if isinstance(as_of, str) else ""
    detail = [part for part in (
        "dated %s" % as_of if as_of else "", source, "cached at %s" % cached)
        if part]
    return (", over the published price table (%s) for every model it does "
            "not name" % ", ".join(detail))


def _copy_table(table):
    return dict((k, dict(v) if isinstance(v, dict) else v)
                for k, v in table.items())


def resolve_pricing(manifest, config, published_path=None):
    """The one price table a project is priced at, and which place it came from.

    -> {"table":  the rate table, a copy the caller may keep,
        "basis":  one of PRICING_BASES,
        "asOf":   the date the declaring place gives its rates, or None,
        "source": the page the rates were read from, or None,
        "rowAsOf": {model id: date} of the shipped rows dated apart,
        "rowBasis": {model id: the one of PRICING_BASES whose table priced
                     that row},
        "published": the cached published table's path when it priced a row,
        "publishedAsOf", "publishedSource": that table's date and page, on a
                     project answer it priced rows under,
        "publishedWhy": why it priced none, when no published table is usable}

    The table is layered model by model, each layer replacing the rows it
    names whole and leaving every other row as the layer below priced it:
      * `shipped`  - DEFAULT_PRICING, dated PRICING_AS_OF from
        PRICING_SOURCE_URL;
      * `published` - the cached published table
        (`read_published_pricing(published_path)`), when that table is
        dated later than the shipped one;
      * the project's own rows - the plan's `meta.usage.pricing` when it
        declares any, else `usage.pricing` of the RAW
        `.claude/audit.config.json` (as parsed, not merged with defaults).

    So each model is priced by the most specific table holding it: a project
    naming one model keeps the published rows for every other model, rather
    than falling back to the shipped ones. `basis` is the top layer that
    declared anything - `manifest`, `config`, `published`, else `shipped` -
    and `rowBasis` names the layer each row came from. That is
    `hooks/_config.usage_cfg`'s merge for the config, and the plan's table
    gets the same one so a model it does not name is never priced at a
    `_default` the plan may not declare.

    `asOf` is the declaring place's own `pricingAsOf`, None when it gives
    none - an overlay's unnamed rows come from the layers below, but the
    date names what the project declared. `rowAsOf` is the shipped rows'
    own dates (`PRICING_ROW_AS_OF`) that still hold - every one for the
    shipped table, and otherwise all but the rows a layer above replaced,
    because a replaced row is no longer the one transcribed on that day -
    and, on a project answer, the published table's date for each row that
    table priced beneath the project's.
    `rate_as_of()` reads it. Only the shipped and published tables carry a source; a
    project's own table answers to whatever page it was copied from, which
    neither file names.

    The config must be the raw file: a config already merged with defaults
    always carries a table, and the basis would read `config` for a project
    that declared nothing. Never raises."""
    meta = (manifest or {}).get("meta") if isinstance(manifest, dict) else None
    meta_usage = meta.get("usage") if isinstance(meta, dict) else None
    cfg_usage = config.get("usage") if isinstance(config, dict) else None
    table = _with_long_prompt_tiers(_copy_table(DEFAULT_PRICING))
    row_basis = dict((model, "shipped") for model in table)
    row_as_of = dict(PRICING_ROW_AS_OF)
    doc, why = read_published_pricing(published_path)
    published = None
    if doc is not None:
        published = {"asOf": doc["pricingAsOf"].strip(),
                     "source": doc["source"].strip(),
                     "path": published_path or published_pricing_path()}
        rows = doc["pricing"]
        table.update(_copy_table(rows))
        row_basis.update((model, "published") for model in rows)
        row_as_of = _shipped_rows_kept(rows)
    project = _project_table(meta_usage, cfg_usage)
    if project is not None:
        where, block, declared = project
        table.update(_copy_table(declared))
        row_basis.update((model, where) for model in declared)
        kept = dict((model, day) for model, day in row_as_of.items()
                    if model not in declared)
        answer = {"table": table, "basis": where,
                  "asOf": _declared_as_of(block), "source": None,
                  "rowAsOf": kept, "rowBasis": row_basis}
        if published is None:
            answer["publishedWhy"] = why
            return answer
        under = sorted(m for m, b in row_basis.items() if b == "published")
        answer["rowAsOf"].update((model, published["asOf"]) for model in under)
        if under:
            answer.update({"published": published["path"],
                           "publishedAsOf": published["asOf"],
                           "publishedSource": published["source"]})
        return answer
    if published is None:
        return {"table": table, "basis": "shipped", "asOf": PRICING_AS_OF,
                "source": PRICING_SOURCE_URL, "rowAsOf": row_as_of,
                "rowBasis": row_basis, "publishedWhy": why}
    return {"table": table, "basis": "published",
            "asOf": published["asOf"], "source": published["source"],
            "rowAsOf": row_as_of, "rowBasis": row_basis,
            "published": published["path"]}


def _project_table(meta_usage, cfg_usage):
    """`(basis, block, table)` for the project's own declared rows - the
    plan's `meta.usage` first, else the raw config's `usage` - or None when
    neither declares a row."""
    for where, block in (("manifest", meta_usage), ("config", cfg_usage)):
        declared = _declared_table(block)
        if declared is not None:
            return where, block, declared
    return None


def _row_pricing_basis(model, pricing_basis):
    """The one of PRICING_BASES whose table priced `model` in
    `resolve_pricing`'s answer, found the way `rates_for` finds the row; None
    for an id no row of the table prices or an answer with no `rowBasis`."""
    pb = pricing_basis if isinstance(pricing_basis, dict) else {}
    table = pb.get("table")
    rows = pb.get("rowBasis")
    if not isinstance(table, dict) or not isinstance(rows, dict):
        return None
    return rows.get(_entry_key(model, table))


# --- timestamps -----------------------------------------------------------------
# Hand-rolled so the parse is identical on Python 3.8+ (datetime.fromisoformat only
# learned to accept a trailing `Z` in 3.11, and is picky about fractional digits).
_TS_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})"
    r"(?:\.(\d+))?(Z|z|[+-]\d{2}:?\d{2})?$")


# Why a stamp names no moment - the sentences `stamp_problem` answers with.
_STAMP_UNPARSEABLE = "unparseable: not an ISO-8601 date and time"
_STAMP_IMPOSSIBLE = "impossible date: the calendar has no such date or time"
_STAMP_NO_ZONE = ("no zone: it ends in neither Z nor an offset, so it names no "
                 "one moment")


def _is_calendar_moment(fields):
    """Do `(year, month, day, hour, minute, second)` exist as written?

    `calendar.timegm` rolls an out-of-range field into the next one, so the
    answer is whether `time.gmtime` gives the same fields back. The trip is made
    in a year from 2000 on with the same place in the calendar's 400-year cycle,
    because windows' `gmtime` refuses a moment well before the epoch."""
    twin = (2000 + fields[0] % 400,) + fields[1:]
    try:
        back = time.gmtime(calendar.timegm(twin + (0, 0, 0)))
    except ValueError:
        return False
    return tuple(back[:6]) == twin


def _read_stamp(value):
    """`(epoch, None)` for a stamp naming a moment, else `(None, why)`."""
    m = _TS_RE.match(value.strip()) if isinstance(value, str) else None
    if not m:
        return None, _STAMP_UNPARSEABLE
    fields = tuple(int(part) for part in m.groups()[:6])
    frac, tz = m.groups()[6:]
    # Year zero has a twin in the cycle and no date of its own.
    if fields[0] < 1 or not _is_calendar_moment(fields):
        return None, _STAMP_IMPOSSIBLE
    if not tz:
        return None, _STAMP_NO_ZONE
    epoch = float(calendar.timegm(fields + (0, 0, 0)))
    if frac:
        epoch += float("0." + frac)
    if tz not in ("Z", "z"):
        sign = 1 if tz[0] == "+" else -1
        body = tz[1:].replace(":", "")
        epoch -= sign * (int(body[:2]) * 3600 + int(body[2:4]) * 60)
    return epoch, None


def parse_ts(value):
    """ISO-8601 with a zone -> epoch seconds (float, UTC). None otherwise, and
    `stamp_problem` says why. A stamp with no zone is refused rather than read
    as UTC: set against an offset stamp, that guess moves a window by the whole
    offset and nothing says so."""
    return _read_stamp(value)[0]


def stamp_problem(value):
    """The sentence saying why `parse_ts` reads no moment from `value`, or None
    when it reads one."""
    return _read_stamp(value)[1]


def hour_bucket(value):
    """ISO-8601 -> `YYYY-MM-DDTHH` in UTC. None when unparseable.

    Rows are keyed by this, which is what gives the report an exact day x hour
    heatmap and keeps a full backfill shaped like incremental metering."""
    epoch = parse_ts(value)
    if epoch is None:
        return None
    g = time.gmtime(epoch)
    return "%04d-%02d-%02dT%02d" % (g.tm_year, g.tm_mon, g.tm_mday, g.tm_hour)


def bucket_month(bucket):
    """`YYYY-MM-DDTHH` -> `YYYY-MM` (the ledger file it belongs in)."""
    return bucket[:7] if isinstance(bucket, str) and len(bucket) >= 7 else "unknown"


def bucket_date(bucket):
    return bucket[:10] if isinstance(bucket, str) and len(bucket) >= 10 else ""


def bucket_hour(bucket):
    """`YYYY-MM-DDTHH` -> int hour, or None."""
    try:
        return int(bucket[11:13])
    except (TypeError, ValueError, IndexError):
        return None


# --- aggregation ----------------------------------------------------------------
_SET_FIELDS = ("sessions", "authors", "models", "tasks", "phases")


def _blank():
    slot = {k: 0 for k in TOKEN_KEYS}
    slot["msgs"] = 0
    slot["costUSD"] = 0.0
    slot["unpricedTokens"] = 0
    for f in _SET_FIELDS:
        slot["_" + f] = set()
    return slot


def _add(slot, row):
    for k in TOKEN_KEYS:
        try:
            slot[k] += int(row.get(k) or 0)
        except (TypeError, ValueError):
            pass
    try:
        slot["msgs"] += int(row.get("msgs") or 0)
    except (TypeError, ValueError):
        pass
    try:
        slot["costUSD"] += float(row.get("costUSD") or 0.0)
    except (TypeError, ValueError):
        pass
    # `unpriced` is `priced_at_read`'s own marker: a row whose model carries no
    # rate at all, so its tokens contributed nothing to `costUSD` above. Summed
    # here rather than re-derived by a renderer, so every caller of `totals`/
    # `aggregate` can say how many tokens a dollar figure silently leaves out.
    if row.get("unpriced"):
        slot["unpricedTokens"] += _tokens(row)
    for field, key in (("sessions", "sessionId"), ("authors", "author"),
                       ("models", "model"), ("tasks", "taskId"),
                       ("phases", "phaseId")):
        value = row.get(key)
        if value:
            slot["_" + field].add(value)


def _finish(slot):
    out = {k: slot[k] for k in TOKEN_KEYS}
    out["msgs"] = slot["msgs"]
    out["costUSD"] = round(slot["costUSD"], 6)
    out["unpricedTokens"] = slot["unpricedTokens"]
    out["tokens"] = sum(slot[k] for k in TOKEN_KEYS)
    for f in _SET_FIELDS:
        out[f] = len(slot["_" + f])
    cached = out["cacheR"]
    billed = out["in"] + out["cacheW5m"] + out["cacheW1h"] + cached
    out["cacheHitPct"] = round(100.0 * cached / billed, 1) if billed else 0.0
    return out


GROUP_KEYS = {
    "phase": lambda r: r.get("phaseId") or "--",
    "task": lambda r: r.get("taskId") or "--",
    "model": lambda r: r.get("model") or "unknown",
    "author": lambda r: r.get("author") or "unknown",
    "agent": lambda r: r.get("agentType") or "orchestrator",
    "day": lambda r: bucket_date(r.get("ts")) or "unknown",
    "month": lambda r: bucket_month(r.get("ts")),
    "hour": lambda r: r.get("ts") or "unknown",
    "session": lambda r: r.get("sessionId") or "unknown",
    "branch": lambda r: r.get("branch") or "--",
    "attr": lambda r: r.get("attr") or "unattributed",
}


def _priceable(row):
    """True when every TOKEN_KEYS field is a number, so the row can be priced
    again whole. A row missing one cannot: pricing the absent field at zero
    would print a figure lower than anything the row ever cost."""
    return all(isinstance(row.get(k), (int, float))
               and not isinstance(row.get(k), bool) for k in TOKEN_KEYS)


def priced_at_read(rows, table):
    """Every row's `costUSD`, priced at the rate in effect ON ITS OWN DATE.

    -> {"rows": copies of `rows`, each priceable row's `costUSD` replaced,
        "pricedWhenWritten": how many rows kept their stored figure,
        "mix": {"stamped": rows summed from their own stamp,
                "readPriced": unstamped rows priced again against `table`,
                "unpriced": rows no rate covers,
                "unpricedTokens": the tokens on those rows,
                "unpricedModels": their models, sorted}}

    The three row counts in `mix` and `pricedWhenWritten` add up to the rows
    read, one kind per row. `mix` is shaped to be laid straight over
    `resolve_pricing`'s answer, which is how `rate_basis_phrase` comes to
    state the mix: the table it names priced only the `readPriced` rows.

    A row carrying a `rate` STAMP (written by `usage_ledger.scan_transcripts`
    only when a rate priced the row) is priced from that stamp directly
    (`_price_at_rate`) - never re-resolved against `table`, which is what
    keeps a rate change from rewriting history: re-pricing a stamped row
    after the table changes returns the SAME figure it was written with.

    An UNSTAMPED row - written before the stamp existed, or carrying a `rate`
    of None or no `rate` at all, as a row for a model the table did not price
    when it was metered does - is
    priced against `table` at the rate in effect on the row's OWN hour bucket
    (`bucket_date(row["ts"])`), not at the moment this function runs - a
    project whose dated rate changed between when an old row was written and
    today must not have that old row silently repriced at the CURRENT rate
    rather than the one that was actually in effect when it was recorded.
    A row priced this way carries `priceKind` "table" and `priceAt`, the date
    its rate was looked up at; a stamped row carries `priceKind` "stamped".
    A stored `unpriced` marker is dropped from a row that now prices, so a
    renderer counting the marker leaves no tokens out of a figure that has them.

    The surfaces print a cost beside a phrase naming the resolved table, while
    a row's stored `costUSD` was priced when it was written, at a rate the
    ledger never recorded (or, for a stamped row, at exactly the rate its own
    stamp names). So each surface sums these copies rather than the rows it
    read, and every roll-up below inherits the resolved table. The rows
    handed in are not touched: the ledger stays as written. Each figure is
    rounded the way the writer rounds one, so a ledger written at the resolved
    table sums to exactly what it stored.

    A row that cannot be priced again (`_priceable`, and unstamped) keeps its
    stored figure, and the count of those is returned for the rate phrase to
    state - never left as a silent mix of two tables.

    A row whose MODEL carries no row at all in the table it is priced against
    is a third case, not either of the other two: `price()`/`_price_at_rate`
    answer None rather than a fallback figure, so `costUSD` is set to None and
    `unpriced` is True - a renderer sums these with the same `or 0.0` guard
    `_cost()` already applies, and prints "unpriced" rather than a fabricated
    dollar amount."""
    out, kept = [], 0
    counts = {"stamped": 0, "readPriced": 0, "unpriced": 0, "unpricedTokens": 0}
    unpriced_models = set()
    via_default, via_models = 0, set()
    for row in rows:
        copy = dict(row)
        stamped_rate = row.get("rate")
        if stamped_rate is not None:
            kind = "stamped"
            usd = _price_at_rate(row, stamped_rate) \
                if isinstance(stamped_rate, dict) else None
        elif _priceable(row):
            kind = "readPriced"
            at = bucket_date(row.get("ts"))
            usd = price(row, row.get("model"), table, at=at)
        else:
            kept += 1
            out.append(copy)
            continue
        if usd is None:
            copy["costUSD"] = None
            copy["unpriced"] = True
            counts["unpriced"] += 1
            counts["unpricedTokens"] += _tokens(row)
            unpriced_models.add(row.get("model") or "unknown")
        else:
            copy["costUSD"] = round(usd, 6)
            # A marker written beside a stored None cost no longer holds.
            copy.pop("unpriced", None)
            copy["priceKind"] = "stamped" if kind == "stamped" else "table"
            if kind == "readPriced":
                copy["priceAt"] = at
            counts[kind] += 1
            via = row.get("rateVia") if kind == "stamped" else _rate_via(
                row.get("model"), table)
            if via == "_default":
                via_default += 1
                via_models.add(row.get("model") or "unknown")
        out.append(copy)
    mix = dict(counts, unpricedModels=sorted(unpriced_models))
    # Present only when a declared `_default` priced something: a mix without
    # the key has no such rows, and a reader that never asks sees the shape it
    # always saw.
    if via_default:
        mix["viaDefault"] = via_default
        mix["viaDefaultModels"] = sorted(via_models)
    return {"rows": out, "pricedWhenWritten": kept, "mix": mix}


def totals(rows):
    slot = _blank()
    for row in rows:
        _add(slot, row)
    return _finish(slot)


def aggregate(rows, by):
    """Group rows by one of GROUP_KEYS -> {key: finished totals}. Unknown `by`
    raises KeyError, which the CLI turns into a usage error."""
    # The accumulator is fetched, not `setdefault`-ed, ON PURPOSE. `setdefault`
    # evaluates `_blank()` EAGERLY, so a dict plus five `set()` objects were
    # built and thrown away for every row whose key already existed: 20,000
    # `_blank()` calls to fill 50 day buckets, and `aggregate` runs 11 times per
    # report and per panel usage request. Calling `keyfn` once instead of twice
    # is the rest of it. Measured 30.0 ms -> 18.4 ms over 20,000 rows.
    # `_blank()` never returns None, so a `None` from `.get` means "absent".
    keyfn = GROUP_KEYS[by]
    acc = {}
    for row in rows:
        key = keyfn(row)
        slot = acc.get(key)
        if slot is None:
            slot = _blank()
            acc[key] = slot
        _add(slot, row)
    return {k: _finish(v) for k, v in acc.items()}


# Where spend with no area lands. NOT a GROUP_KEYS entry: every GROUP_KEYS
# dimension reads a field the row itself carries, while area is a property of
# the PLAN joined in at read time — so re-tagging a phase re-attributes its
# whole ledger history on the next read, with no backfill and no row rewriting.
UNTAGGED_AREA = "untagged"


def _row_area_tags(row, tags_by_phase):
    """The area tags one row counts under — [UNTAGGED_AREA] when its phase has
    none, is unknown to the plan, or the row never carried a phase at all."""
    tags = (tags_by_phase or {}).get(row.get("phaseId") or "")
    return tags if tags else [UNTAGGED_AREA]


def aggregate_area(rows, tags_by_phase):
    """Ledger spend by area tag -> {tag: finished totals}.

    `tags_by_phase` is {phaseId: [tags]}, built by `_areas.phase_tags` and passed
    in ready-made — this module stays stdlib-only and does not import _areas.

    A multi-tag phase counts its rows under EACH of its tags, so per-tag figures
    can sum PAST the ledger total; every renderer that shows per-area numbers
    must say so. Rows that resolve to no tag land in `untagged`."""
    # Lazy accumulator for the same reason `aggregate` uses one - see the comment
    # there. This one allocated once per (row x tag), which is WORSE: a two-tag
    # phase paid for two discarded `_blank()`s per row.
    acc = {}
    for row in rows:
        for tag in _row_area_tags(row, tags_by_phase):
            slot = acc.get(tag)
            if slot is None:
                slot = _blank()
                acc[tag] = slot
            _add(slot, row)
    return {k: _finish(v) for k, v in acc.items()}


def rows_for_area(rows, tags_by_phase, tag):
    """The subset of rows aggregate_area counts under `tag` — the ONE statement
    of the join, shared with the CLI's --area filter so a filtered dashboard and
    the BY AREA table can never disagree. `untagged` selects the untagged bucket."""
    want = (tag or "").strip()
    return [r for r in rows if want in _row_area_tags(r, tags_by_phase)]


def heatmap(rows):
    """7x24 day-of-week x hour token grid. grid[0] is Monday, matching
    `time.gmtime().tm_wday`."""
    grid = [[0] * 24 for _ in range(7)]
    for row in rows:
        bucket = row.get("ts")
        epoch = parse_ts((bucket or "") + ":00:00Z")
        hour = bucket_hour(bucket)
        if epoch is None or hour is None:
            continue
        wday = time.gmtime(epoch).tm_wday
        grid[wday][hour] += sum(int(row.get(k) or 0) for k in TOKEN_KEYS)
    return grid


# --- rows and plan --------------------------------------------------------------
# The three readers every analytics pass starts from: one row's tokens, one row's
# cost, and the plan's tasks by id. They arrived here with the U3.2 split of
# `_usage_analytics.py`, and the layer is the reason. The four passes that file
# was cut into are layer-mates below `usage_ledger` so that it can import
# them, and a module may not import a layer-mate - so anything more than one
# of them needs has to live a layer below them, which is where this module
# already was. `_tokens` also needs `TOKEN_KEYS`, defined above, so a new module
# in this layer could not have held it without importing this one, which is the same
# peer edge one layer down.
def task_index(manifest):
    """{taskId: task dict} across every phase."""
    out = {}
    for ph in ((manifest or {}).get("phases") or []):
        if not isinstance(ph, dict):
            continue
        for t in (ph.get("tasks") or []):
            if isinstance(t, dict) and t.get("id"):
                out[t["id"]] = t
    return out


def _tokens(row):
    return sum(int(row.get(k) or 0) for k in TOKEN_KEYS)


def _cost(row):
    try:
        return float(row.get("costUSD") or 0.0)
    except (TypeError, ValueError):
        return 0.0


# --- session records ------------------------------------------------------------
# One rule for what a list of session records cost, read by a task's figure
# (`usage_ledger.session_cost`) and a phase's (`_trail_audit.trail_cost`).
def _recorded_cost(entry):
    """The cost a session entry recorded, as a number, or None when it holds
    none a sum can use: absent, not a number, a bool, negative or nan. A
    recorded zero is a cost."""
    cost = entry.get("cost")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        return None
    return cost if cost == cost and cost >= 0 else None


def _order_key(entry):
    """Where an entry sits in its session's own history: its `seq`, then its
    `round`, a field that is no non-negative number reading as 0."""
    def num(value):
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        return value if ok and value == value else 0
    return (num(entry.get("seq")), num(entry.get("round")))


def _last_per_session(held):
    """One entry per session of `held`, the last it recorded, in the order the
    sessions first appear. Entries sharing a `sessionId` are one session - the
    drive writes an entry per outcome and a resumed run keeps the id - and an
    entry with no usable `sessionId` is a session of its own, never merged with
    another that lacks one. A tie on (seq, round) goes to the later-held entry."""
    last, order = {}, []
    for index, entry in enumerate(held):
        sid = entry.get("sessionId")
        key = sid if isinstance(sid, str) and sid else ("anonymous", index)
        if key not in last:
            order.append(key)
        elif _order_key(entry) < _order_key(last[key]):
            continue
        last[key] = entry
    return [last[key] for key in order]


def _session_sum(held):
    """`{"cost", "recorded", "sessions", "unknown"}` for the session entries
    `held`, each session counted once by its last entry (`_last_per_session`).
    `recorded` sums the last entries that hold a cost, None when none does;
    `unknown` is the last entries that hold none; `cost` is `recorded` only
    when there is no such entry, else None."""
    final = _last_per_session(held)
    costs = [_recorded_cost(e) for e in final]
    known = [c for c in costs if c is not None]
    recorded = sum(known) if known else None
    unknown = [e for e, c in zip(final, costs) if c is None]
    return {"cost": None if unknown else recorded, "recorded": recorded,
            "sessions": len(final), "unknown": unknown}
