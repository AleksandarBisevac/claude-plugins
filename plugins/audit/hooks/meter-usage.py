#!/usr/bin/env python3
"""
Stop / SubagentStop / SessionEnd meter — records token usage, blocks nothing.
Also answers SessionStart: whether the new session's model - off the payload,
or the previous session's as a labelled fallback - is priced at all (see
`session_start_check`) - no network call, silent when it is.
And keeps the state directory from growing for ever: SessionEnd records that
the session ended, and SessionStart removes what every session whose end was
recorded left there, plus every pre-image no call can read - which spares a
running session's copy of the config, the last will's baseline
(`sweep_ended_state`). Both are silent.

Claude Code hands hooks a `transcript_path` but no token counts. The transcript
JSONL has them: every `assistant` entry carries `message.model` and a
`message.usage` block. This hook tails that file (plus the session's subagent
transcripts) from a saved byte offset, attributes each message to a phase/task,
and appends aggregated rows to the usage ledger.

All three events are just "go tail now" triggers — the scan is driven by file
offsets, not by the payload, so it stays correct regardless of which event fired
and regardless of whether SubagentStop ever names the subagent that finished:

  Stop         after each main-agent turn  -> near-real-time metering
  SubagentStop after a Task/Agent finishes -> picks up that subagent's transcript
  SessionEnd   final flush

Config: `.claude/audit.config.json` -> `usage` (see _config.DEFAULTS):
  enabled             bool — master switch (default true)
  ledgerDir           str  — where the ledger and its cursors live
  authorMode          str  — email (default) | name | hash | none
  backfillOnFirstRun  bool — scan a transcript's history the first time it is seen
  maxScanBytes        int  — ceiling on that first-sight scan, so this hook's 10s
                             timeout is never at risk. `/audit:usage --backfill`
                             does the unbounded pass instead.
  pricing             obj  — USD per million tokens; cost is computed and stored
                             at write time so a later rate change cannot rewrite
                             history, and this hook's two messages price the
                             rows again at read time. The table is the one every surface prices
                             this project at (`_pricing` below): the manifest's
                             `meta.usage.pricing` when declared, else this key
                             laid over the shipped table model by model.

State: `<ledgerDir>/.cursors/<session_id>.json` — per-file offsets plus the
resolved author. Deliberately NOT under `stateDir`: that tree is GC'd after 7 days
by detect-plan-skip.py, and a lost cursor would re-scan from offset 0 and
double-count. The author is resolved once per session and cached here, so the
single `git config` subprocess never lands in the hot path.

PRIVACY: rows carry counts, model ids, timestamps, branch and author — never
prompt or response CONTENT. Transcripts are opened read-only.

Contract: ALWAYS exits 0 and NEVER emits a decision. Any unexpected input or
exception also exits 0 — metering must never break legitimate work. Registered in
hooks.json with the `open` (fail-silent) launcher mode for the same reason.

The only exceptions to "prints nothing" are three messages, none of which is a
decision:

  * when the task in flight passes the project's own outlier cost band, said once
    while there is still time to act — and worded for WHICH of two causes
    tripped it, since they take opposite repairs (`_outlier_action` below):
    a lot of new work narrows by scoping the task down, while a long-lived
    run re-paying for context it already read is fixed by handing what is
    left to a fresh agent instead;
  * on SessionEnd, one line saying what the session cost;
  * on SessionStart, one line, once per session and model, when the session's
    model has no price row in this project's table (`session_start_check`) —
    rides
    `additionalContext` rather than `systemMessage`, the one place this
    hook's output is meant to be read by the model and not only the user, and
    is absent entirely on a quiet start.

All are advice and block nothing — and a Stop hook could not block even if it
wanted to, since `decision: "block"` there means "do not stop, keep going". A real
spend gate would belong on PreToolUse, like require-plan.py.

This hook carries no `--selftest` of its own any more; its cases live in
`tests/test_meter_usage.py` (hyphens become underscores - a
hyphenated name is not importable). A test of a hook may import from `scripts/`
even though the hook itself may not; see `tests/_harness.py`.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _config  # noqa: E402

# --- loading ------------------------------------------------------------------
def _load_ledger_lib():
    """Load `usage_ledger.py` by path, wherever it sits under `scripts/`.

    THE DIRECTORY IS NOT SPELLED HERE ANY MORE. It was
    `join(dirname(dirname(__file__)), "scripts")` plus a flat join with the
    filename, which is this hook's own depth AND the assumption that `scripts/` is
    flat, written down twice. `_config.find_script()` is the one resolver on this
    side of the layer wall — `hooks/` may not import `scripts/`, so `_output`'s
    anchors are out of reach, and one copy in `hooks/` is the fewest there can be.
    `_config` is already a hard module-level dependency of this file, so leaning on
    it adds no failure mode.

    A missing file raises here rather than returning None, which is the existing
    contract: `meter()` calls this only after `usage_enabled(cfg)` says the feature
    is on, and a ledger that is switched on but unloadable is worth a traceback.
    """
    path = _config.find_script("usage_ledger.py")
    spec = importlib.util.spec_from_file_location("usage_ledger", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pricing(ul, manifest, root):
    """The project's price table and which place priced it, `{table, basis,
    asOf, source}` - `usage_ledger.project_pricing`, the resolver the report,
    `/audit:usage` and the panel ask too.

    Reached through the `usage_ledger` this hook already loads by path, so the
    layer wall is crossed exactly where it already was and no import is added.
    The config is re-read RAW from `root` rather than taken from `_config.load`:
    that merge fills in the shipped table, so a project that declared nothing
    would read as one that declared a table."""
    return ul.project_pricing(manifest, None, str(root))


# --- advisory + session summary -----------------------------------------------
def _outlier_action(ul, manifest, all_rows, tid):
    """Which of two OPPOSITE repairs the outlier advisory below should say.

    A task crossing the cost band answers one of two different questions and
    a plain total cannot tell them apart: did it do a lot of NEW work, or did
    it live long enough to keep re-paying for context it had already read?
    The first is narrowed by scoping the task down; the second is not fixed
    by that at all — the fix is to stop paying for the old context, which
    means handing what is left to a fresh agent rather than continuing this
    one. `_usage_economics.context_shape` is the split; this reads ONE task's
    entry out of it and turns the comparison into the sentence fragment the
    advisory splices in.

    Defaults to the NEW-work phrasing on any missing or unreadable data —
    that is the behaviour this advisory has always had, not a new claim, so a
    task `context_shape` cannot place (or a manifest/row shape it cannot
    read) degrades to the prior wording rather than guessing the other one.
    """
    try:
        shape = (ul.context_shape(manifest, all_rows) or {}).get(tid) or {}
        reread = int(shape.get("reReadTokens") or 0)
        new = int(shape.get("newTokens") or 0)
    except Exception:
        reread, new = 0, 0
    if reread > new:
        return ("handing what is left to a fresh executor rather than "
                "continuing this one - most of its cost is re-reading "
                "context it already read, not new work")
    return "splitting it or re-scoping before the next attempt"


def _priced_ledger(ul, ledger, table):
    """The ledger read once and priced once at `table`, for both messages.

    -> {"rows": `priced_at_read`'s copies, "kept": one bool per row, True where
        the row kept the figure stored when it was written}

    Each copy is priced with its stored `costUSD` taken off, so a row
    `priced_at_read` could not price again comes back with no figure at all -
    that is how a row is known to be kept, by the one predicate that decides
    it rather than a second copy of it here - and gets its stored figure back.
    The flags let each message count the kept rows among the rows it sums."""
    stored = ul.read_ledger(ledger)
    bare = [{k: v for k, v in r.items() if k != "costUSD"} for r in stored]
    priced = ul.priced_at_read(bare, table)["rows"]
    kept = ["costUSD" not in p for p in priced]
    return {"rows": [dict(r) if k else p
                     for r, p, k in zip(stored, priced, kept)],
            "kept": kept}


def _advisory_scope(ul, manifest, tid, bands):
    """Task ids the outlier advisory's printed figure actually rests on: the
    warned task itself, plus - only on the RELATIVE basis - the completed
    tasks `cost_bands()` read to calibrate its percentiles. A ledger row for
    some other in-flight task has no bearing on either number and must not be
    counted into "kept rows" beside them; on the absolute basis there is no
    sample to extend the scope with at all, since a configured threshold
    reads no task's history."""
    scope = {tid}
    if bands.get("basis") == "relative":
        tasks = ul.task_index(manifest)
        scope.update(t for t, meta in tasks.items()
                     if (meta or {}).get("status") == "done")
    return scope


def advise(ul, ledger_priced, manifest, ucfg, cursor, rows):
    """The one thing this hook ever says out loud: that the task in flight has
    crossed the project's own outlier threshold, while there is still time to act.

    Advisory, never a gate. A `Stop` hook cannot gate anyway — in that contract
    `decision: "block"` means "do not stop, keep going", the exact inverse — so a
    spend gate would have to live on `PreToolUse` like require-plan.py. It is also
    the right call on the merits: a plan or test gate is recoverable, while
    stopping a task mid-edit on spend can strand a half-finished change.

    Fires ONCE per task per session, recorded in the cursor. A warning that
    repeats on every turn for the rest of a long task is a warning nobody reads.
    A later session warns again, which is intended: that is a fresh chance to act.

    `ledger_priced` is a zero-argument callable answering `_priced_ledger`'s
    shape, shared with `session_summary` so one run reads and prices the ledger
    once. The bands and the figure are summed off those copies, so they are
    what the resolved table charges for the task's tokens, the same figure
    every consulted surface prints for it. The bands read every row of the
    ledger, so the rows that kept their stored figure are counted over all of
    it and named in the message.

    Returns a message, or None — and None is the common case, so the ledger is
    called for only when a warning is actually possible: the guards below need
    no ledger at all.
    """
    if not rows:
        return None
    tid = next((r.get("taskId") for r in reversed(rows) if r.get("taskId")), None)
    if not tid:
        return None
    warned = cursor.get("warnedTasks")
    if not isinstance(warned, list):
        warned = []
    if tid in warned:
        return None

    ledger = ledger_priced()
    all_rows = ledger["rows"]
    bands = ul.cost_bands(manifest, all_rows, ucfg)
    if ul.band_of(bands, tid) != "outlier":
        return None

    spent = sum(float(r.get("costUSD") or 0.0)
                for r in all_rows if r.get("taskId") == tid)
    warned.append(tid)
    cursor["warnedTasks"] = warned

    # The threshold is stated, because "this is an outlier" is a claim and a claim
    # whose basis is invisible cannot be argued with. Under showCost=false that
    # basis has to be described WITHOUT a figure — naming the threshold in dollars
    # would leak exactly what the setting exists to hide, which is how the first
    # version of this message failed.
    absolute = bands.get("basis") == "absolute"
    if ucfg.get("showCost", True):
        why = ("the configured outlier threshold of $%.2f" % bands["outlier"]
               if absolute
               else "this project's p90 completed task ($%.2f)" % bands["outlier"])
        head = "%s has cost $%.2f, past %s." % (tid, spent, why)
    else:
        why = ("the configured outlier threshold" if absolute
               else "this project's p90 completed task")
        mult = spent / bands["outlier"] if bands.get("outlier") else 0
        head = "%s is running %.1fx past %s." % (tid, mult, why)
    # Said in both branches: the multiple is a ratio of costs too. Scoped to
    # the rows the printed figure above actually rests on - the task's own,
    # plus (on the relative basis) the completed tasks the bands were read
    # from - rather than every row the ledger happens to hold, most of which
    # this message never sums.
    scope = _advisory_scope(ul, manifest, tid, bands)
    kept = sum(1 for r, k in zip(all_rows, ledger["kept"])
               if k and r.get("taskId") in scope)
    if kept:
        head += (" %d ledger row(s) keep the cost stored when written, at no "
                 "recorded rate." % kept)
    action = _outlier_action(ul, manifest, all_rows, tid)
    return ("[audit] %s Consider %s. This is advice, not a gate — nothing is "
            "blocked." % (head, action))


def _start_model(data, ul):
    """`(model, dedupe_key, fallback)` for SessionStart's unpriced check.

    The NEW session's model comes off the payload when it carries one: the
    hooks reference (https://code.claude.com/docs/en/hooks.md, SessionStart
    input) lists an optional `model` beside `source` (startup, resume, clear,
    compact or fork). Keyed on this session, so a compact or resume of it
    does not say the same thing twice.

    Only when the payload names no model is the PREVIOUS session's last
    assistant turn read instead, and `fallback` says so - it is the model a
    session ended on, not the one this one starts on. Keyed on that previous
    session, so each session started after it does not repeat the line.
    `(None, None, False)` when neither is known."""
    model = (data or {}).get("model")
    if isinstance(model, str) and model:
        return model, str((data or {}).get("session_id") or ""), False
    prev = ul.previous_session_transcript(data)
    if not prev:
        return None, None, True
    _tokens, model, _reason = ul.current_context_size(prev)
    return model, os.path.splitext(os.path.basename(prev))[0], True


def session_start_check(data, ul=None, cfg=None, root=None):
    """At SessionStart: one line when the session's model has no price row in
    this project's table (`usage_ledger.rates_for`); silent otherwise. Which
    model is read, and when the previous session's stands in for it, is
    `_start_model`'s; the line names which it was, and is given once per
    (session, model) through `usage_ledger.start_notice_given`.

    SHIPS ONLY THIS ONE CHECK. A second check was built beside it - whether
    the previous session's CLI-reported cost-state
    (`usage_ledger.read_cost_state`) disagrees with the ledger's own figure
    for it, beyond `usage_ledger.CLI_COST_TOLERANCE_USD`
    (`usage_ledger.cli_cost_divergences`) - then measured OFFLINE, read-only,
    against every recorded session transcript for two real projects before
    being wired in: for each model that disagreed, whether the CLI/plugin
    ratio stayed roughly CONSTANT across every session it appeared in (what a
    single static mispriced rate would produce) or varied session to
    session (which a wrong rate alone cannot explain). Most measured models
    varied rather than held constant, and a sizeable share of the
    disagreements had no ledger row for that session at all - not a priced
    disagreement to begin with. A scattered ratio is not what a stale price
    produces; what does produce it is not known - compaction trimming the
    retained `.jsonl`, or subagent spend the scan did not see, are guesses
    that `usage_ledger.read_cost_state`'s docstring records as inferred, not
    measured. Firing a
    confident "your price is stale" message on data that is mostly this would
    be wrong more often than right, so the second check stays unwired rather
    than shipped unreliable; the measurement that found this is reported
    with the task's return (never here, where a number would rot).

    Fails open on anything unreadable, missing or malformed: returns None
    rather than raising, so a vanished transcript never blocks a session from
    starting. A payload naming no model with no previous transcript to fall
    back on (the first session ever opened in this project directory, on a
    host that omits the field) also answers None - nothing is known to
    check. No network call: the reads are the payload and files on disk."""
    try:
        home = _config.tree_for(data, _config.PROJECT_ONLY, cfg, project=root)
        root, cfg = home["project"], home["cfg"]
        if not _config.usage_enabled(cfg):
            return None
        ul = ul if ul is not None else _load_ledger_lib()
        model, key, fallback = _start_model(data, ul)
        if not (model and ul.is_model_id(model)):
            return None

        plan_root = _config.tree_for(data, None, cfg, project=root)["root"]
        manifest = _config._load_manifest_assembled(
            Path(plan_root)
            / (cfg.get("manifestPath") or _config.DEFAULTS["manifestPath"]))
        table = _pricing(ul, manifest, root)["table"]
        if ul.rates_for(model, table) is not None:
            return None

        ledger = str(_config.ledger_dir(root, cfg))
        if ul.start_notice_given(ledger, key, model):
            return None
        ul.mark_start_notice(ledger, key, model)
        whose = ("the previous session's model (%s; a fallback - this "
                 "SessionStart payload named no model, so the new session's "
                 "own is not known yet)" % model if fallback
                 else "this session's model (%s)" % model)
        # The resolver's own sentence, so the notice names the id exactly as
        # looked up (suffixes stripped) and says no family's rate was used.
        reason = ul.unpriced_reason(model, table,
                                    table_name="this project's pricing table")
        return ("[audit] %s has no price row in this project's table, so its "
                "cost is not being counted - add a rate for it under "
                "usage.pricing in .claude/audit.config.json, or ignore this "
                "if it is intentionally unpriced. (%s)" % (whose, reason))
    except Exception:
        return None


def session_summary(ul, ledger_priced, ucfg, session_id):
    """What this session cost, said once at the end.

    Immediate feedback where the work happened, rather than only in a dashboard
    you have to remember to open. The rows are written either way; this just says
    it out loud.

    Silent when the session recorded nothing, so a read-only session — asking a
    question, reading code — says nothing rather than reporting a row of zeros.

    The figure is summed off `ledger_priced()`'s copies, the same read and
    pricing `advise` takes. Beside the cost, and only where the cost is
    printed, it names how many of this session's rows kept the figure stored
    when written, since the sum then mixes that figure with the table's."""
    ledger = ledger_priced()
    mine = [(r, k) for r, k in zip(ledger["rows"], ledger["kept"])
            if (r.get("sessionId") or "") == session_id]
    rows = [r for r, _k in mine]
    if not rows:
        return None
    tot = ul.totals(rows)
    if not tot["tokens"]:
        return None
    tasks = sorted({r.get("taskId") for r in rows if r.get("taskId")})
    bits = ["%s tokens" % _compact(tot["tokens"])]
    if ucfg.get("showCost", True):
        bits.append("~$%.2f" % tot["costUSD"])
        kept = sum(1 for _r, k in mine if k)
        if kept:
            bits.append("%d row(s) at the cost stored when written" % kept)
    bits.append("%s messages" % "{:,}".format(tot["msgs"]))
    if tasks:
        bits.append("%d task(s): %s" % (len(tasks), ", ".join(tasks[:4])
                                        + (" +%d" % (len(tasks) - 4)
                                           if len(tasks) > 4 else "")))
    return "[audit] this session: " + " · ".join(bits)


# --- metering -----------------------------------------------------------------
def _scan_cap(ucfg):
    """The first-sight scan ceiling this run should use, in bytes.

    A named function rather than an inline expression because it answers one
    question with three possible answers, and only one of them is obvious: a
    configured number (INCLUDING zero), or the default when nothing is configured.
    `ucfg.get("maxScanBytes") or DEFAULT` collapsed the first two, which is why
    `0` - the strictest setting the validator accepts - behaved as the most
    permissive one.
    """
    configured = ucfg.get("maxScanBytes")
    if configured is None:
        return _config.DEFAULTS["usage"]["maxScanBytes"]
    return configured


def _compact(n):
    """Magnitudes are compact everywhere in this plugin — `3.2M`, never
    `3,230,000`. Mirrors _fmt_tokens in render-report.py and uTok in the panel."""
    n = int(n or 0)
    for limit, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if abs(n) >= limit:
            return "%.1f%s" % (n / float(limit), suffix)
    return str(n)


def meter(data, ul=None, cfg=None, root=None, notices=None):
    """Scan, attribute and append. Returns the number of rows written (0 when
    disabled, when there is nothing new, or on any handled failure).

    Split out from `main` so the selftest can drive it with a fake payload.

    TWO TREES, AND EACH ANSWERS ONE QUESTION. The ledger, its cursors and the
    author are the PROJECT's - this machine's record of the session. The
    manifest that attributes spend is the plan of the tree the session stands
    in (`_config.tree_for`): the claim naming this session is stamped where its
    phase runs, and in a linked worktree that is the worktree's copy."""
    home = _config.tree_for(data, _config.PROJECT_ONLY, cfg, project=root)
    root, cfg = home["project"], home["cfg"]
    if not _config.usage_enabled(cfg):
        return 0

    transcript = (data or {}).get("transcript_path")
    if not transcript or not os.path.isfile(transcript):
        return 0
    session_id = (data or {}).get("session_id") or os.path.splitext(
        os.path.basename(transcript))[0]

    ul = ul if ul is not None else _load_ledger_lib()
    ucfg = _config.usage_cfg(cfg)
    ledger = str(_config.ledger_dir(root, cfg))

    cursor = ul.load_cursor(ledger, session_id)
    if not cursor.get("author") and ucfg.get("authorMode") != "none":
        cursor["author"] = ul.resolve_author(root, ucfg.get("authorMode", "email"))

    # A missing or unreadable manifest is fine: attribution degrades to
    # `unattributed` rather than failing, so off-phase spend is still recorded.
    plan_root = _config.tree_for(data, None, cfg, project=root)["root"]
    manifest = _config._load_manifest_assembled(
        Path(plan_root)
        / (cfg.get("manifestPath") or _config.DEFAULTS["manifestPath"]))

    # Resolved once: it prices the rows written below and every figure the two
    # messages print.
    resolved_pricing = _pricing(ul, manifest, root)
    table = resolved_pricing["table"]
    rows, cursor = ul.scan_transcripts(
        transcript, session_id, cursor, manifest,
        {
            "repo": os.path.basename(str(root)) or "repo",
            "pricing": table,
            # The table's own date/source, stamped onto every row written
            # below alongside the rate itself (see `scan_transcripts`) - so a
            # later price change can never rewrite what an OLD row claims it
            # was priced at.
            "pricingAsOf": resolved_pricing.get("asOf"),
            "pricingRowAsOf": resolved_pricing.get("rowAsOf"),
            "pricingSource": resolved_pricing.get("source"),
            "pricingBasis": resolved_pricing.get("basis"),
            "backfillOnFirstRun": bool(ucfg.get("backfillOnFirstRun", True)),
            # `if is None`, NOT `or`, and the difference is a setting the user can
            # write and this hook could not read. `_config_rules` accepts a
            # NON-NEGATIVE integer here, so `0` is legal and means "scan nothing on
            # first sight" - the strictest value. Through `or` it became 32 MiB, the
            # most permissive one: the config said one thing and the hook did the
            # opposite. This is the dialect's named silent-corruption shape, and it
            # was found by scanning for it rather than by anyone hitting it.
            #
            # The default is READ from `_config.DEFAULTS` rather than re-spelled.
            # The literal had three homes - there, here, and `usage_ledger`'s own
            # fallback - and two of them are now one.
            "maxScanBytes": int(_scan_cap(ucfg)),
            # The other name this session answers to. `phase.claim.sessionId` is
            # written by the orchestrator from Bash, where the id available is
            # $CLAUDE_CODE_SESSION_ID; `session_id` above comes from this hook's
            # payload, and in a live session those are DIFFERENT values. Comparing
            # only the payload id could never match a claim, and the failure is
            # silent — orchestrator spend just stays `unattributed`. Used only to
            # match a claim; every ledger row still carries `session_id` itself.
            "sessionAliases": [os.environ.get("CLAUDE_CODE_SESSION_ID")],
            # The task or phase this session was started for, when something
            # started it for one. Only readable here, inside the session.
            "sessionSubject": _config.session_subject(),
        })

    written = ul.append_rows(ledger, rows)

    # Read and priced at most once per run, and only when a message asks: a
    # Stop that writes nothing and is not SessionEnd never opens the ledger.
    shared = {}

    def ledger_priced():
        if "ledger" not in shared:
            shared["ledger"] = _priced_ledger(ul, ledger, table)
        return shared["ledger"]

    # Both messages are strictly additive: either can raise and metering still
    # stands. `notices` is an out-parameter rather than a changed return type so
    # the existing contract (`meter` -> rows written) survives untouched.
    if notices is not None:
        if written:
            try:
                note = advise(ul, ledger_priced, manifest, ucfg, cursor, rows)
                if note:
                    notices.append(note)
            except Exception:
                pass
        # Only at the end, and only once — SessionEnd fires once per session,
        # while Stop fires every turn.
        if (data or {}).get("hook_event_name") == "SessionEnd":
            try:
                summary = session_summary(ul, ledger_priced, ucfg, session_id)
                if summary:
                    notices.append(summary)
            except Exception:
                pass

    # Persist the cursor even when nothing was written, so an oversized first-sight
    # transcript records its skip-to-EOF offset instead of re-deciding every turn.
    # This also persists `warnedTasks`, which is what stops the advisory repeating.
    ul.save_cursor(ledger, session_id, cursor)
    return written


# --- ended sessions' state ------------------------------------------------------
# This hook is the plugin's only SessionStart and SessionEnd handler, so the
# record of a session's end and the sweep that reads it live here; what counts as
# a session's state, and what may be removed, is `_config.sweep_session_state`'s.
# Neither touches the usage ledger's cursors, which live under `ledgerDir` and
# never under `stateDir`.
def _project_state(data, cfg=None, root=None):
    home = _config.tree_for(data, _config.PROJECT_ONLY, cfg, project=root)
    return _config.state_dir(Path(home["project"]), home["cfg"]), home["cfg"]


def record_session_end(data, cfg=None, root=None):
    """SessionEnd: mark this session ended. -> the marker's path, or None.
    Never raises."""
    try:
        state, _cfg = _project_state(data, cfg, root)
        return _config.mark_session_ended(state, (data or {}).get("session_id"))
    except Exception:
        return None


def sweep_ended_state(data, cfg=None, root=None):
    """SessionStart: remove what ended sessions left in the state directory,
    and every pre-image no call can read. -> the names removed. Never raises."""
    try:
        state, cfg = _project_state(data, cfg, root)
        return _config.sweep_session_state(
            state, (data or {}).get("session_id"),
            _config.journal_records_calls(cfg))
    except Exception:
        return []


# --- cli ----------------------------------------------------------------------
def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    # SessionStart answers a different question from every other event this
    # hook handles (is this session's model priced at all, not what THIS
    # turn cost), and the next Stop meters whatever a resumed or compacted
    # session has already written. Routed here, before
    # `meter()`, rather than folded into it. It rides `additionalContext`,
    # never `systemMessage`: that is what makes a quiet start cost zero
    # context tokens and a firing one cost exactly its own text, the figure
    # this hook's own measurement reports.
    if (data or {}).get("hook_event_name") == "SessionStart":
        try:
            note = session_start_check(data)
        except Exception:
            note = None
        sweep_ended_state(data)
        if note:
            try:
                sys.stdout.write(json.dumps({"hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": note}}))
            except Exception:
                pass
        sys.exit(0)

    if (data or {}).get("hook_event_name") == "SessionEnd":
        record_session_end(data)
    notices = []
    try:
        meter(data, notices=notices)
    except Exception:
        pass
    # The ONLY other output this hook ever produces, and it is a message to
    # the user — never a decision. Emitting it is itself wrapped, because a
    # serialisation failure must not turn a spend note into a broken hook.
    if notices:
        try:
            # Newline, not space: on SessionEnd both an outlier advisory and the
            # session summary can land at once, and run together they read as one
            # confused sentence.
            sys.stdout.write(json.dumps({"systemMessage": "\n".join(notices)}))
        except Exception:
            pass
    sys.exit(0)


if __name__ == "__main__":
    main()
