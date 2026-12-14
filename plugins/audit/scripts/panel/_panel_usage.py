#!/usr/bin/env python3
"""
The Usage tab's payload: the ledger folded into compact positional facts the
browser re-aggregates, plus the small slice of plan the analytics need.

Split out of `_panel_state.py` (U3.1). It sits above `_panel_paths`, and it
runtime-loads `usage_ledger`, a layer-mate of that one.

Stdlib only, Python 3.8 compatible.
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

import _manifest_io as _mio   # noqa: E402  (dual-format loader; single-file OR index+shards)
import _areas                 # noqa: E402  (meta.areas registry + shared resolution)
import _evidence_io           # noqa: E402  (the ledger's own gate tally)
import _manifest_vocab        # noqa: E402  (the ledger-read sentence the evidence tab uses)
import _panel_paths as _paths  # noqa: E402  (the shared base)
import _trail_audit               # noqa: E402  (journal sessions: who spent it where the ledger has no row)

# Carried by module-level alias so every body below reads exactly as it did in
# `_panel_state`, where these were siblings rather than imports.
_load = _paths._load
_manifest_path = _paths._manifest_path
read_config = _paths.read_config


# --- the Usage tab's payload ------------------------------------------------------
# WHY THIS IS A SET OF PIECES AND NOT ONE FUNCTION. `usage_state` had two returns
# -- an `empty` dict for the no-data path and a populated one at the end -- and
# they spelled the SAME eighteen keys twice with nothing comparing them. A key
# added to one and forgotten in the other is an `undefined` in the panel that
# appears only on a repo with no ledger yet: only on a FRESH INSTALL, i.e. only
# for a new user and never for anyone in a position to notice it. Three of the
# cases in tests/ (monthlyPlan, phaseAreas, areaOwners) exist because that
# happened three times, and each of them pins ONE key by name. `_usage_shape` is
# the general answer: both branches now return it, so the two cannot disagree by
# construction rather than by three cases and a comment.
_MAX_FACTS = 20000

# The positional columns of a `facts` row, in order. The client reads its rows
# against this list, so the two travel together in the payload.
# `unpriced` is the tokens of the fact no rate covers: their `cost` is 0.0
# because nothing priced them, and the client must be able to tell that apart
# from a priced zero. Appended last so every index before it stays where it was.
# `basis` is where the fact's figure was read from: `ledger` (per-turn metering)
# or `journal` (one total per session and model off a `session.ran` row, with ONE
# timestamp and no per-turn split). Appended after `unpriced` for the same reason.
_FACT_FIELDS = ("ts", "phase", "task", "model", "author", "agent", "attr",
                "tokens", "cost", "msgs", "unpriced", "basis")

# What each basis is, in the words the tab prints beside a person's figure. Served
# in the payload so the client shows them as written here.
_BASIS_WORDS = {
    _trail_audit.LEDGER_BASIS: "the usage ledger: metered per turn on a machine "
                               "that ran the session",
    _trail_audit.JOURNAL_BASIS: "the journal's session.ran rows: one total per "
                                "session and model, one timestamp, no per-turn "
                                "split",
}


def _usage_shape(**overrides):
    """The /api/usage payload: ONE key list, with what an empty project gets.

    Every branch of `usage_state` returns this, so "the key set" is a thing that
    exists in one place instead of being an agreement between two dict literals.
    `counts` comes from `_ledger_counts([])` rather than a second literal of its
    own -- the same eight keys were also spelled twice, one level down.

    RAISES on an override this shape has no key for, and that is the point: a
    typo'd override (`phaseTitle` for `phaseTitles`) is exactly the defect this
    function exists to make impossible, and silently accepting it would put the
    key back in one branch only. The overrides are spelled in this file, never
    derived from data, so the only way to reach the raise is an edit -- which
    the suite fails on before it can ship.

    The dict is rebuilt per call on purpose: a module-level template would hand
    every caller the SAME `{}` for `phaseTitles`, and one caller writing to a
    payload it was handed would poison the next request's.
    """
    shape = {
        "enabled": True,
        "ledgerDir": "",
        "showCost": True,
        # Which place priced the ledger's rows (`resolve_pricing`'s `{basis,
        # asOf, source}`) and the phrase every other cost surface prints for
        # it, so the tab shows those words rather than retyping them. None on
        # the exits with no rows: there is no cost on screen to give a basis.
        # Its `asOf` is the only date the payload carries: the merged config's
        # `pricingAsOf` is the shipped default whenever the project set none,
        # so serving it would date a table that may not have priced anything.
        "pricingBasis": None,
        "rateBasis": None,
        "facts": [],
        # Empty on the no-ledger path even though the populated branch ships
        # `_FACT_FIELDS`: there are no rows to read against them. Same KEY,
        # different value -- which is the distinction that matters to a client
        # reading `payload.fields.length`.
        "fields": [],
        "phaseTitles": {},
        "taskMeta": {},
        # The day (`YYYY-MM-DD`) of the plan's first recorded task start, or
        # None: the client names spend dated before it as a first-run backfill.
        # Computed here, never again in JavaScript.
        "planStart": None,
        "phaseBudgets": {},
        "routingAdvice": [],
        "monthlyPlan": {},
        "phaseAreas": {},
        "areaOwners": {},
        "bands": {},
        # Per task: what was read for the first time versus what was
        # re-read out of cache, and the highest single-turn context any of
        # its runs reached — `_usage_economics.context_shape`. Empty here for
        # the same reason `bands` is: nothing has been read yet on this exit.
        "contextShape": {},
        "counts": _ledger_counts([]),
        "rolled": False,
        "totalRows": 0,
        # What the gates CAUGHT, beside what they cost - read off the evidence
        # ledger, which is independent of the usage ledger this shape is
        # otherwise built from. `[]` on every path that has not computed it
        # yet, exactly like `facts` above (empty but READABLE); `_gate_catches_payload` is the one
        # place that fills it.
        "gateCatches": {"catches": [], "readError": None},
        # The CLI's own per-session figure where it differs from the plugin's
        # reading of the same session - `_cli_cost_payload`. `[]` on the exits
        # with no rows, where there is no plugin reading to differ from.
        "cliCost": [],
        # Why `cliCost` is None when the comparison raised; None otherwise.
        "cliCostReason": None,
        # Which sessions the facts came from, by basis: `{"words": {basis:
        # phrase}, "sessions": the combiner's sentence, "readError": None | why
        # the journal could not be read}`. None where no facts were built.
        "factBasis": None,
    }
    unknown = sorted(k for k in overrides if k not in shape)
    if unknown:
        raise KeyError(
            "_usage_shape(): %s is not a key of the /api/usage payload. Add it "
            "to the shape above -- adding it here only would put it in one "
            "branch, which is the `undefined` on a fresh install this function "
            "exists to prevent." % ", ".join(repr(k) for k in unknown))
    shape.update(overrides)
    return shape


def _ledger_counts(rows):
    """The orientation counts for the tab's context line.

    Computed over the WHOLE ledger on purpose -- they describe the shape of the
    data you are looking at, not the current filter. `sessionId` is counted here
    and deliberately never enters `facts`, where it would multiply row
    cardinality for a number shown once.

    `_ledger_counts([])` is the empty answer, which is why `_usage_shape` calls
    it for its default instead of writing the same eight keys a second time.
    """
    days = sorted({(r.get("ts") or "")[:10] for r in rows} - {""})
    return {
        "phases": len({r.get("phaseId") for r in rows if r.get("phaseId")}),
        "tasks": len({r.get("taskId") for r in rows if r.get("taskId")}),
        "models": len({r.get("model") for r in rows if r.get("model")}),
        "authors": len({r.get("author") for r in rows if r.get("author")}),
        "sessions": len({r.get("sessionId") for r in rows if r.get("sessionId")}),
        "days": len(days),
        "from": days[0] if days else None,
        "to": days[-1] if days else None,
    }


def _usage_facts(rows, token_keys, rolled):
    """`(facts, seen)` -- ledger rows folded onto the fact key, then flattened.

    FACTS RATHER THAN FINISHED TABLES: compact positional arrays the browser
    re-aggregates on every filter change, so switching model/author/phase/range
    is instant and never round-trips. `rolled` folds the timestamp to a DAY
    instead of an hour, which is what keeps the payload bounded on a long-lived
    ledger; the caller reports that it happened rather than truncating silently.

    `seen` is counted here rather than taken as `len(rows)` because it is the
    number of ledger rows that reached the fold, and a future filter in this
    loop would make the two differ without anything saying so.
    """
    facts, seen = {}, 0
    for r in rows:
        seen += 1
        ts = r.get("ts") or ""
        # `basis` is part of the key so a ledger fact and a journal fact that
        # agree on everything else stay two facts, each with its own basis. A
        # journal row has no agent type: it reads `session`, never the
        # `orchestrator` a ledger row without one is taken to be.
        basis = r.get("basis") or _trail_audit.LEDGER_BASIS
        key = (ts[:10] if rolled else ts, r.get("phaseId") or "--",
               r.get("taskId") or "--", r.get("model") or "unknown",
               r.get("author") or "unknown",
               r.get("agentType")
               or ("session" if basis == _trail_audit.JOURNAL_BASIS
                   else "orchestrator"),
               r.get("attr") or "unattributed", basis)
        slot = facts.get(key)
        if slot is None:
            slot = facts[key] = [0, 0.0, 0, 0]
        tokens = sum(int(r.get(k) or 0) for k in token_keys)
        slot[0] += tokens
        slot[1] += float(r.get("costUSD") or 0.0)
        slot[2] += int(r.get("msgs") or 0)
        # `priced_at_read`'s marker, the same one `_usage_core.totals` sums.
        if r.get("unpriced"):
            slot[3] += tokens
    return ([list(k[:7]) + [v[0], round(v[1], 6), v[2], v[3], k[7]]
             for k, v in sorted(facts.items())], seen)


def _with_journal(project, manifest_path, rows):
    """`(rows, fact_basis)` - the ledger's rows plus ledger-shaped rows for the
    sessions only the journal's `session.ran` rows hold
    (`_trail_audit.with_journal_sessions`), each row carrying its `basis`.

    A session in both is counted once, from the ledger. A journal that cannot be
    read gives the ledger's rows unchanged and the reason in `readError`: the
    tab then says the journal was not read rather than showing a ledger-only
    figure as if it were the whole one. Never raises."""
    try:
        records = _trail_audit.journal_sessions(
            _trail_audit.journal_rows(manifest_path, project))
        got = _trail_audit.with_journal_sessions(rows, records)
    except Exception as exc:
        return (rows, {"words": dict(_BASIS_WORDS), "sessions": None,
                       "readError": "%s: %s" % (type(exc).__name__, exc)})
    return (got["rows"], {"words": dict(_BASIS_WORDS),
                          "sessions": got["basis"], "readError": None})


def _usage_manifest_slice(manifest):
    """`(titles, task_meta, budgets)` -- the small slice of plan the analytics need.

    Shipped so EVERY panel recomputes client-side under the current filter. The
    alternative (server-computed metrics) would leave half the tab silently
    ignoring the filter bar, which is worse than a slightly larger payload.

    `titles`/`budgets` are per-PHASE and must cover a phase with no tasks (it
    still has a name and can still declare a budget), so that half stays a phase
    walk; the task half is `_mio.iter_tasks`. Three id-keyed dicts, so the split
    costs nothing: the same document order still decides the same last-wins
    winner it did when the two walks were nested.

    All three reset together on a shape surprise -- a half-built slice would let
    the tab label some tasks and not others with no way to tell which happened.
    """
    titles, task_meta, budgets = {}, {}, {}
    try:
        for ph in (manifest.get("phases") or []):
            if not isinstance(ph, dict) or not ph.get("id"):
                continue
            titles[ph["id"]] = ph.get("title") or ""
            # Same rule the validator enforces: 0, negative, boolean and
            # non-numeric all mean "no budget", never a budget of zero.
            b = ph.get("budgetUSD")
            if isinstance(b, (int, float)) and not isinstance(b, bool) and b > 0:
                budgets[ph["id"]] = float(b)
        for _ph, t in _mio.iter_tasks(manifest):
            if t.get("id"):
                # The RECORDED count, zero included, and `null` when the task
                # records nothing - the same three answers
                # `_usage_routing.recorded_attempts` gives, because the panel's
                # JavaScript computes the same mean from this field and the two
                # must agree. `or 1` here reported one attempt for every task the
                # manifest says has none, which is what `audit-task.py` writes for
                # every new one. The budget field two lines up already makes this
                # distinction ("non-numeric all mean no budget, never a budget of
                # zero") - in the opposite direction, and for the same reason.
                _att = t.get("attempts")
                if isinstance(_att, bool) or not isinstance(_att, int):
                    _att = None
                task_meta[t["id"]] = {
                    "status": t.get("status"), "risk": t.get("risk") or "unrated",
                    "attempts": _att,
                    "title": t.get("title") or ""}
    except Exception:
        return ({}, {}, {})
    return (titles, task_meta, budgets)


def _plan_start(ul, manifest):
    """The day (`YYYY-MM-DD`, UTC) of the earliest `startedAt` any task of the
    plan records, or None when none reads as a time - the rule
    `_usage_load.plan_start` applies for the report, which sits in this file's
    own layer and so cannot be imported from here; a case in
    `tests/test__panel_usage.py` holds the two to one answer. The client names
    spend dated before it a first-run backfill and never recomputes it.

    The tasks are read through `_mio.tasks_by_id`, as the report reads them: a
    task with no id is not one, and of two tasks sharing an id the last is the
    one that counts - walking every task would date the plan from a row the
    report never sees."""
    try:
        epochs = [ul.parse_ts(t.get("startedAt"))
                  for t in _mio.tasks_by_id(manifest).values()
                  if isinstance(t, dict)]
    except Exception:
        return None
    epochs = [x for x in epochs if x is not None]
    if not epochs:
        return None
    g = time.gmtime(min(epochs))
    return "%04d-%02d-%02d" % (g.tm_year, g.tm_mon, g.tm_mday)


def _usage_pricing(ul, manifest, config):
    """The project's price table and which place priced it, `{table, basis,
    asOf, source}` - `usage_ledger.resolve_pricing` over the manifest and the
    RAW config this tab already read, the resolver the report, `/audit:usage`
    and the meter hook ask too. The config must be the file as written:
    `usage_cfg`'s merge fills in the shipped table, and the basis could then
    not tell a project that declared one from a project that declared none."""
    return ul.resolve_pricing(manifest, config)


def _usage_derived(ul, manifest, rows, pricing):
    """The blocks that need the assembled MANIFEST, keyed by payload key.

    `pricing` is the resolved rate table (`_usage_pricing(...)["table"]`).

    Returned as payload keys so the caller hands them straight to `_usage_shape`
    and no name is spelled twice on the way. Each is independently fail-soft:
    one of these going wrong must cost the tab that one card, never the tab.
    """
    # Needs the assembled manifest and the per-tier counts, so it cannot be done
    # on the client. Fail-soft: no advice is the normal outcome anyway.
    try:
        advice = ul.routing(manifest, rows, pricing).get("advice") or []
    except Exception:
        advice = []

    # The Monthly card's plan half. Its ledger half is recomputed client-side
    # under the current filters; this half needs the manifest, so it ships from
    # here and the card labels it project-wide. Rows are deliberately NOT passed:
    # the client owns the month axis (its months union this dict's keys), and
    # the plan half's months are the plan's own events.
    try:
        monthly_plan = ul.monthly_activity(manifest, []).get("plan") or {}
    except Exception:
        monthly_plan = {}

    # The Usage tab's area filter joins each row's phaseId to the plan's tags at
    # READ time — area is a property of the plan, not of the moment of spend, so
    # re-tagging a phase re-attributes its whole ledger history with no backfill.
    # The join map ships with the facts; the client does the join per row.
    try:
        phase_areas = _areas.phase_tags(manifest)
    except Exception:
        phase_areas = {}

    # The advisory owner per registered area (v0.34 D3): {tag: owner}, only
    # for tags that DECLARE a non-null owner - an explicit null ("nobody") and
    # an undeclared owner read the same to the UI, which only ever displays.
    # panel.js joins UF.author against the VALUES for the person header's
    # "owns:" line, and titles the area select's options with them.
    try:
        area_owners = {}
        for _tag, _entry in _areas.registry(manifest).items():
            _o = _entry.get("owner")
            if isinstance(_o, str) and _o.strip():
                area_owners[_tag] = _o.strip()
    except Exception:
        area_owners = {}

    # Per task: read-once vs re-read tokens, and the highest single-turn
    # context any of its runs reached — the split a plain cost total cannot
    # make, and the two causes of an expensive task have opposite repairs.
    # Fail-soft like every other block here: one card going quiet is not the
    # same failure as the whole tab failing to load.
    try:
        context_shape = ul.context_shape(manifest, rows)
    except Exception:
        context_shape = {}

    return {"routingAdvice": advice, "monthlyPlan": monthly_plan,
            "phaseAreas": phase_areas, "areaOwners": area_owners,
            "contextShape": context_shape}


# --- the CLI's own figure beside the plugin's -------------------------------------
def _cli_cost_payload(ul, ledger_dir, rows):
    """`ul.cli_cost_entries` - the CLI's own recorded figure beside the
    plugin's reading, one entry per session and model where they differ,
    labelled from `ul.cli_basis`. The report carries the same list, so the two
    surfaces cannot disagree about which sessions differ or what the CLI's
    side is called.

    Returns `(entries, reason)` from `ul.cli_cost_outcome`, the wrapper the
    report shares: when the comparison raised, `entries` is None and `reason`
    says why. `[]` is reserved for "every recorded figure agreed"."""
    return ul.cli_cost_outcome(ledger_dir, rows)


# --- what the gates caught, from a DIFFERENT ledger than the rest of this file ---
def _gate_catches_payload(project, config):
    """What every recorded gate CAUGHT, paired with what it cost - the other
    half of a tab that was, until this existed, a page of cost figures with no
    argument for the other side of the trade.

    Reads the EVIDENCE ledger, which is independent of the usage ledger the
    rest of this file is built from - so this is computed here, ahead of the
    usage-ledger read below, and folded into `declared` rather than into the
    populated-only branch: a project with no token spend recorded yet can
    still have gate history, and a tab that showed this only when the usage
    ledger also had rows would hide it on exactly the fresh-install case where
    an operator most needs to see it.

    THE TALLY IS `_evidence_io`'s, REUSED AND NOT RE-DERIVED - the same reading
    `propose-gates.py` and `_doctor_trail.check_gate_patterns` already fold
    this ledger into. `_usage_economics.gate_catches` cannot read the ledger
    itself (`_evidence_io` sits at its own layer), so the counts are fetched
    here and handed down as plain data.

    Returns `{"catches": [...], "readError": None | {"error", "basis"}}`. A card
    that cannot answer is not the same failure as a tab that cannot load, but it
    is not an empty history either: a read that raises, or one that lost a file
    or a line, ships `readError` (the evidence tab's own shape and sentence) and
    NO catches, because a tally over rows that were partly lost is a wrong tally."""
    try:
        ul = _load("audit_usage_ledger", "usage_ledger.py")
        manifest_path = _manifest_path(project, config)
        eproject, econfig = _evidence_io.project_config_for(
            manifest_path, project_dir=project)
        read = _evidence_io.read_rows(eproject, econfig,
                                      manifest_path=manifest_path)
        if read.get("unreadable"):
            return _gate_catches_read_error(
                "%s ledger file(s) or line(s) could not be read"
                % (read["unreadable"],))
        rows = read.get("rows") or []
        tallies = {}
        for name in _evidence_io.gate_names_seen(rows):
            ran, failed = _evidence_io.gate_tally(rows, name)
            tallies[name] = {
                "ran": ran, "failed": failed,
                "lastFailedAt": _evidence_io.gate_last_caught(rows, name),
                "costMs": _evidence_io.gate_cost_ms(rows, name)}
        return {"catches": ul.gate_catches(tallies,
                                           _evidence_io.MIN_HISTORY_RUNS),
                "readError": None}
    except Exception as exc:
        return _gate_catches_read_error(exc)


def _gate_catches_read_error(why):
    """The no-catches payload that says WHY, in `_evidence_view`'s shape."""
    return {"catches": [],
            "readError": {"error": "%s" % (why,),
                          "basis": _manifest_vocab.LEDGER_READ_FAILED
                          % (why,)}}


def usage_state(project):
    """Payload for the Usage tab.

    Ships FACTS rather than finished tables — compact positional arrays the browser
    re-aggregates on every filter change, so switching model/author/phase/range is
    instant and never round-trips. Beyond _MAX_FACTS hourly rows the facts are rolled
    up to daily first, which keeps the payload bounded on a long-lived ledger; the
    response says so via `rolled` rather than silently truncating.

    THE THREE EXITS ALL GO THROUGH `_usage_shape`, which is the whole reason the
    pieces above exist: an unreadable ledger, an empty one and a populated one
    cannot ship different key sets, because none of them writes a dict literal.

    Read-only: no lock, no writes, nothing that can collide with a running phase."""
    cfg_mod = _paths.hooks_config()
    config = read_config(project)
    ucfg = cfg_mod.usage_cfg(config)
    ledger_dir = str(cfg_mod.ledger_dir(project, config))
    # What the CONFIG says, which is answerable with no ledger at all and so is
    # true of every exit below.
    declared = {"enabled": bool(ucfg.get("enabled", True)),
                "ledgerDir": ledger_dir,
                "showCost": bool(ucfg.get("showCost", True)),
                "bands": ucfg.get("bands") or {},
                "gateCatches": _gate_catches_payload(project, config)}
    try:
        ul = _load("audit_usage_ledger", "usage_ledger.py")
        ledger_rows = ul.read_ledger(ledger_dir)
    except Exception:
        return _usage_shape(**declared)
    # The journal's own sessions join here, before anything is priced or folded,
    # so a person who metered nothing on this machine still has facts.
    rows, fact_basis = _with_journal(
        project, _manifest_path(project, config), ledger_rows)
    if not rows:
        # Nothing to show either way. The basis rides only when the journal
        # could not be read: an empty tab that hid that would read as "no
        # usage" when it is "usage not read".
        return _usage_shape(**dict(
            declared, factBasis=fact_basis if fact_basis["readError"] else None))

    # ONE read for the five consumers below. They each used to call
    # `load_manifest_safe(mpath)` for themselves, which on a sharded manifest is
    # 1 index + 1 file per phase EVERY TIME: measured at 100 file opens and 5 JSON
    # parse passes for a 19-phase plan, per GET /api/usage, to answer five
    # questions about one document. Reading once is also the more correct answer:
    # five reads could straddle a concurrent manifest write and ship five
    # mutually inconsistent views of it. It sits outside every guard because
    # `load_manifest_safe` is TOTAL -- it returns {} on any error and never
    # raises -- so the try blocks below still cover exactly what they covered
    # before the hoist: the CONSUMERS, not the read.
    manifest = _mio.load_manifest_safe(_manifest_path(project, config))
    titles, task_meta, budgets = _usage_manifest_slice(manifest)

    # Every cost this tab ships - the facts the browser sums and the derived
    # blocks - is `priced_at_read`'s copy: a stamped row at its own stamp, an
    # unstamped one at the resolved table on its own date. The read's mix and
    # the rows that kept the figure stored when written are carried into the
    # basis the phrase beside them is worded from.
    pricing = _usage_pricing(ul, manifest, config)
    priced = ul.priced_at_read(rows, pricing["table"])
    rows = priced["rows"]
    pricing = dict(pricing, pricedWhenWritten=priced["pricedWhenWritten"],
                   **priced["mix"])
    rolled = len(rows) > _MAX_FACTS
    facts, seen = _usage_facts(rows, ul.TOKEN_KEYS, rolled)

    # `facts` carries costUSD regardless of `showCost` - unlike a CSV a reader
    # saves to disk and hands around, this payload never leaves the page: it is
    # read over a token-protected localhost connection by the same browser tab
    # that is about to render it, so withholding the figure here would only
    # cost the client a second round trip to learn what it is not allowed to
    # show. `showCost` is honoured where it was always meant to be - by what
    # the tab DRAWS and by what a save-to-disk export carries out of the page.
    payload = dict(declared)
    # The derived blocks and the CLI comparison read per-turn facts (context,
    # attempts per tier, the CLI's per-session figure) a journal row does not
    # carry, so they stay over the ledger's own rows.
    metered = [r for r in rows if r.get("basis") != _trail_audit.JOURNAL_BASIS]
    payload.update(_usage_derived(ul, manifest, metered, pricing["table"]))
    cli_cost, cli_cost_reason = _cli_cost_payload(ul, ledger_dir, metered)
    payload.update({
        "pricingBasis": {k: pricing[k] for k in
                         ("basis", "asOf", "source", "pricedWhenWritten")
                         + tuple(priced["mix"])},
        "rateBasis": ul.rate_basis_phrase(pricing),
        "cliCost": cli_cost, "cliCostReason": cli_cost_reason})
    payload["planStart"] = _plan_start(ul, manifest)
    payload.update({"fields": list(_FACT_FIELDS), "facts": facts,
                    "phaseTitles": titles, "taskMeta": task_meta,
                    "phaseBudgets": budgets, "counts": _ledger_counts(rows),
                    "rolled": rolled, "totalRows": seen,
                    "factBasis": fact_basis})
    return _usage_shape(**payload)


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
