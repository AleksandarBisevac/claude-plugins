#!/usr/bin/env python3
"""
The cases for `audit-usage.py`, moved out of it - an entry point.

`audit-usage.py` is hyphenated, so it comes through `_loader.load_script` and the
test file substitutes underscores (`test_audit_usage.py`); see
`test_migrate_manifest.py`, the pilot that established both halves of that rule.

`M` is the module under test. `_areas`, `_cli_fmt` and `_ui_theme` are imported the
way `audit-usage.py` imports them, because several cases compare the CLI's output
against those modules' own vocabulary and a second module object would be comparing
two copies. `M.ul` and `M.mio` - the two modules `audit-usage` itself loads by path -
stay spelled off `M`, which is where they live.

A straight move otherwise: not one case here reads `__file__`, rebinds a global or
builds a path off the file it sits in, so nothing changed meaning by moving.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import platform
import re
import subprocess
import sys
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402
import _journal_io                                # noqa: E402
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import usage_ledger as _ul                         # noqa: E402  (the rate basis every surface prints)
import _areas                                      # noqa: E402  (as audit-usage imports it)
import _cli_fmt                                    # noqa: E402
import _locks                                      # noqa: E402  (the one library the backfill lock comes from)
import _ui_theme as _theme                         # noqa: E402

M = _loader.load_script("audit-usage.py", modname="audit_usage")


# --- cases --------------------------------------------------------------------
def _session_entry(seq, start, cost="absent", role="writer"):
    entry = {"role": role, "start": start, "seq": seq, "round": 0,
             "sessionId": "s%d" % (seq,), "record": "r%d.json" % (seq,)}
    if cost != "absent":
        entry["cost"] = cost
    return entry


def _session_cost_cases(check):
    """A task whose current start carries session records shows the cost those
    sessions recorded, with its basis, beside the ledger's tokens-priced table;
    one session without a cost shows the cost as unknown, never as a figure; a
    task with no session record of its current start shows nothing extra."""
    import shutil
    import tempfile
    import _filed_returns

    tmp = tempfile.mkdtemp(prefix="audit-usage-sessions-")
    try:
        ledger = os.path.join(tmp, "usage")
        rows = []
        for task in ("P1.1", "P1.2", "P1.3", "P1.4"):
            counts = {"in": 10, "out": 500, "cacheW5m": 0, "cacheW1h": 0,
                      "cacheR": 100}
            row = {"ts": "2026-08-01T09", "author": "a@x.io",
                   "sessionId": "s-" + task, "agentId": None,
                   "agentType": "audit-executor", "phaseId": "P1",
                   "taskId": task, "attr": "task", "model": "claude-opus-5",
                   "branch": "audit/x", "repo": "demo", "msgs": 1}
            row.update(counts)
            row["costUSD"] = round(M.ul.price(counts, "claude-opus-5"), 6)
            rows.append(row)
        M.ul.append_rows(ledger, rows)
        loaded = M.ul.read_ledger(ledger)

        started = "2026-08-01T09:00:00Z"
        key = _filed_returns.return_start_key(started)
        earlier = _filed_returns.return_start_key("2026-07-01T09:00:00Z")
        tasks = [
            {"id": "P1.1", "title": "one", "startedAt": started,
             "sessions": [_session_entry(1, key, 1.25),
                          _session_entry(2, key, 0.5, role="reviewer"),
                          _session_entry(3, earlier, 99.0)]},
            {"id": "P1.2", "title": "two", "startedAt": started,
             "sessions": [_session_entry(1, key, 1.25),
                          _session_entry(2, key)]},
            {"id": "P1.3", "title": "three", "startedAt": started,
             "sessions": [_session_entry(1, earlier, 7.5)]},
            {"id": "P1.4", "title": "four"}]
        manifest = {"meta": {"version": 2, "usage": {"ledgerDir": "usage"}},
                    "phases": [{"id": "P1", "title": "Alpha", "tasks": tasks}]}

        def view(man, *flags, cost=True):
            args = M.build_parser().parse_args(list(flags))
            args.ledger_dir = ledger
            return M.render(loaded, args, man, "all time", cost)

        def line(text, task):
            return [ln for ln in text.splitlines()
                    if ln.strip().startswith(task) and "session" in ln]

        by_task = view(manifest, "--by", "task")
        got1, got2 = line(by_task, "P1.1"), line(by_task, "P1.2")
        check("su1 --by task shows the cost the task's sessions of its current "
              "start recorded - writer and reviewer summed, an earlier start's "
              "entry left out - with the basis beside it: %r" % (got1,),
              len(got1) == 1 and "$1.75" in got1[0]
              and "sum of the cost recorded on 2 sessions" in got1[0]
              and "99" not in got1[0] and "session-record cost" in by_task)
        check("su2 a task with a session that recorded no cost shows UNKNOWN and "
              "why - no dollar figure, not the sum of the rest read as the "
              "task's cost: %r" % (got2,),
              len(got2) == 1 and "unknown" in got2[0]
              and "carry no cost" in got2[0] and "$" not in got2[0].replace(
                  "$1.25", ""))
        check("su3 a task whose sessions are all of an earlier start, and one "
              "with none, show no session-cost line - the ledger's table is "
              "all they have: %r" % ((line(by_task, "P1.3"),
                                      line(by_task, "P1.4")),),
              line(by_task, "P1.3") == [] and line(by_task, "P1.4") == [])
        bare = json.loads(json.dumps(manifest))
        for t in bare["phases"][0]["tasks"]:
            t.pop("sessions", None)
        check("su4 SECOND DIRECTION: a plan whose tasks carry no session record "
              "prints no session-cost block at all - the dashboard stays as it "
              "was",
              "session-record cost" not in view(bare, "--by", "task")
              and "session-record cost" not in view(bare))
        check("su5 the default dashboard carries it under TOP TASKS, the md "
              "format carries it, and --no-cost silences it",
              "session-record cost" in view(manifest)
              and "$1.75" in view(manifest, "--by", "task", "--format", "md")
              and "session-record cost" not in view(
                  manifest, "--by", "task", cost=False))
        windowed = view(manifest, "--by", "task", "--since", "2026-07-01")
        heads = [ln for ln in windowed.splitlines() if "session-record cost" in ln]
        check("su6 the session-cost heading says the figure is the WHOLE "
              "start's, not the window's - the block ignores --since and the "
              "window filters, and the heading is where a reader learns it, "
              "under a windowed view and an unwindowed one alike: %r"
              % (heads,),
              len(heads) == 1 and "whole start" in heads[0]
              and "not the window" in heads[0]
              and all("whole start" in ln and "not the window" in ln
                      for ln in by_task.splitlines()
                      if "session-record cost" in ln))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _cases(check):
    import shutil
    import tempfile

    _session_cost_cases(check)

    # "This task is an outlier" is a claim; a claim whose basis is invisible
    # cannot be checked. Both branches must name their basis or their shortfall.
    check("band note: an active band states basis AND thresholds",
          "median / p90" in M.band_note(
              {"sufficient": True, "basis": "relative", "high": 5.59,
               "outlier": 35.4})
          and "$5.59" in M.band_note(
              {"sufficient": True, "basis": "relative", "high": 5.59,
               "outlier": 35.4}))
    check("band note: an absolute basis does not claim a percentile",
          "configured thresholds" in M.band_note(
              {"sufficient": True, "basis": "absolute", "high": 15, "outlier": 50}))
    check("band note: below the gate it says what is missing and how to opt out",
          M.band_note({"sufficient": False, "gate": 5, "sample": 4})
          == "band: not calibrated yet - needs 5 completed tasks, there are 4 "
             "(or set usage.bands.highUSD / outlierUSD for a fixed budget)")

    check("advice: silence when the evidence does not support a move",
          M.routing_advice_lines([]) == [])
    _al = "\n".join(M.routing_advice_lines([{
        "risk": "low", "from": "claude-opus-5", "to": "claude-sonnet-5",
        "tasks": 7, "fromMeanAttempts": 1.0, "atFromRates": 157.75,
        "atToRates": 94.65, "saving": 63.10, "savingPct": 40.0,
        "evidenceTasks": 5, "evidenceAttempts": 1.0}]))
    check("advice: the CLI carries the same numbers and the same caveat",
          "$63.10 less (40%)" in _al and "already run 5 task(s)" in _al
          and "upper bound, not a forecast" in _al)

    check("fmt: tokens scale", (M.fmt_tokens(942) == "942"
                                and M.fmt_tokens(214_300) == "214.3K"
                                and M.fmt_tokens(14_700_000) == "14.7M"
                                and M.fmt_tokens(2_000_000_000) == "2.0B"))
    check("fmt: cost rounds to cents", M.fmt_cost(42.1789) == "$42.18")
    check("fmt: sub-cent cost does not render as $0.00",
          M.fmt_cost(0.004) == "<$0.01")
    check("fmt: cost suppressed when disabled", M.fmt_cost(9.0, show=False) == "")
    # The two `bar(fraction)` unit cases that used to sit here are gone with the
    # function. Their golden values were frozen INTO _fmt's suite before either
    # call site moved (`fmt_bar: golden bar(0.5, 18)`, the over-100% clamp, the
    # negative clamp), so the pins relocated rather than being dropped — and this
    # file now pins the thing it actually owns instead: the rendered share cell,
    # which unit-testing `bar` never exercised. See the (sb) block below.
    check("fmt: table pads to the widest cell",
          M.table([("a", "1"), ("bbbb", "22")], ["k", "v"])[1].startswith("  a   "))
    check("fmt: empty table renders nothing", M.table([], ["k"]) == [])

    now = 1_754_000_000.0        # fixed instant; no wall-clock dependence
    check("since: relative days", M.resolve_since("7d", now) == M.resolve_since("7d", now))
    check("since: 7d is 7 days before today",
          M.resolve_since("7d", now) < M.today(now))
    check("since: weeks and months resolve",
          M.resolve_since("2w", now) < M.resolve_since("7d", now)
          and M.resolve_since("3m", now) < M.resolve_since("2w", now))
    check("since: absolute date passes through",
          M.resolve_since("2026-07-01") == "2026-07-01")
    check("since: None passes through", M.resolve_since(None) is None)

    # Built for the running platform, and matched as a SUBSTRING. `abspath` on
    # Windows prepends the current drive, so the strict slug is `D:-Users-x-repo`
    # — and `x in [list]` is exact membership, not containment, so the original
    # assertion could only ever pass on POSIX. The function was right; the test
    # was the thing tied to one operating system.
    _slug_path = os.path.abspath(os.path.join(os.sep, "Users", "x", "repo"))
    _slugs = M.project_slug_candidates(_slug_path)
    check("slug: strict candidate replaces separators",
          "-Users-x-repo" in _slugs[0], repr(_slugs))
    check("slug: no path separator survives in any candidate",
          all(os.sep not in s and "/" not in s for s in _slugs), repr(_slugs))

    tmp = tempfile.mkdtemp(prefix="audit-usage-selftest-")
    try:
        ledger = os.path.join(tmp, "usage")
        rows = []
        for day, task, model, author, out_tok in (
                ("2026-08-01T09", "P1.1", "claude-opus-5", "a@x.io", 1000),
                ("2026-08-01T14", "P1.2", "claude-haiku-4-5", "b@x.io", 500),
                ("2026-08-02T14", "P2.1", "claude-opus-5", "a@x.io", 2000)):
            counts = {"in": 10, "out": out_tok, "cacheW5m": 0, "cacheW1h": 0,
                      "cacheR": 100}
            row = {"ts": day, "author": author, "sessionId": "s-" + task,
                   "agentId": None, "agentType": "audit-executor",
                   "phaseId": task.split(".")[0], "taskId": task, "attr": "task",
                   "model": model, "branch": "audit/x", "repo": "demo", "msgs": 1}
            row.update(counts)
            row["costUSD"] = round(M.ul.price(counts, model), 6)
            rows.append(row)
        M.ul.append_rows(ledger, rows)

        manifest = {"meta": {"version": 2, "usage": {"ledgerDir": "usage"}},
                    "phases": [
                        {"id": "P1", "title": "Alpha",
                         "tasks": [{"id": "P1.1", "title": "one"},
                                   {"id": "P1.2", "title": "two"}]},
                        {"id": "P2", "title": "Beta",
                         "tasks": [{"id": "P2.1", "title": "three"}]}]}

        args = M.build_parser().parse_args([])
        args.ledger_dir = ledger
        loaded = M.ul.read_ledger(ledger)
        check("render: ledger round-trips through the CLI reader",
              len(loaded) == 3)

        text = M.render(loaded, args, manifest, "all time", True)
        check("render: header names the repo", "repo demo" in text)
        check("render: phase titles come from the manifest", "Alpha" in text
              and "Beta" in text)
        check("render: task titles surface in TOP TASKS", "three" in text)
        check("render: author section appears when authors differ",
              "BY AUTHOR" in text and "a@x.io" in text)
        check("render: both models listed",
              "claude-opus-5" in text and "claude-haiku-4-5" in text)
        # uc: a row with no phase and no task is ordinary — ad-hoc
        # edits, `#no-plan`, work outside the plan — and it used to print as
        # the ledger's storage key ("--   unattributed", "--      (no task)"),
        # three spellings of one fact across three surfaces. The word now comes
        # from the shared label map, so the CLI, the report and the panel say
        # the same thing.
        _uc_rows = list(loaded) + [dict(loaded[0], phaseId=None, taskId=None,
                                        attr="unattributed",
                                        sessionId="s-adhoc")]
        _uc_text = M.render(_uc_rows, args, manifest, "all time", True)
        check("uc: spend with no phase/task is named from the shared label map, "
              "and the storage key never reaches the terminal",
              _theme.UNCATEGORIZED in _uc_text
              and "unattributed" not in _uc_text
              and "(no task)" not in _uc_text)
        _args_attr = M.build_parser().parse_args(["--by", "attr"])
        _args_attr.ledger_dir = ledger
        _uc_attr = M.render(_uc_rows, _args_attr, manifest, "all time", True)
        check("uc: ...including the attribution table itself, where the bucket "
              "IS the row - the CLI's own `--attr unattributed` selector is "
              "untouched, because a flag is typed, not read",
              _theme.UNCATEGORIZED in _uc_attr
              and "unattributed" not in _uc_attr
              and "task" in _uc_attr.lower())

        check("render: trend section present", "TREND" in text
              and "peak hour" in text)
        check("render: pure ASCII output", all(ord(c) < 128 for c in text))
        check("render: no ANSI escapes", "\033" not in text)
        check("render: no box-drawing or emoji",
              not any(0x2500 <= ord(c) <= 0x27BF or ord(c) > 0x1F000
                      for c in text))
        check("render: cost shown by default", "equiv" in text)

        # The rate basis beside the costs: `rate_basis_phrase` over the
        # resolver's answer, the same words the report and the status line
        # print. Driven through manifests that DECLARE a table (so the basis is
        # the plan's own and its date is the plan's) and through one that does
        # not (so the shipped table priced the rows and its own date and page
        # are named).
        _rates = {"_default": {"in": 1.0, "out": 2.0, "cacheW5m": 1.0,
                               "cacheW1h": 1.0, "cacheR": 0.1}}

        def _with_table(as_of):
            _m = json.loads(json.dumps(manifest))
            _mu = _m.setdefault("meta", {}).setdefault("usage", {})
            _mu["pricing"] = _rates
            if as_of is not None:
                _mu["pricingAsOf"] = as_of
            else:
                _mu.pop("pricingAsOf", None)
            return M.render(loaded, args, _m, "all time", True)
        _dated = _with_table("2026-08-06")
        check("render: a plan's own dated table is printed beside the costs, "
              "named as the plan's own",
              "rates as of 2026-08-06" in _dated
              and "meta.usage.pricing" in _dated)
        _undated = _with_table(None)
        check("render: a plan's own table with no date says so and names the "
              "key that dates it, rather than printing dollars that look "
              "pinned to a table nobody named",
              "rates undated" in _undated
              and "meta.usage.pricingAsOf" in _undated)
        check("render: ...and never borrows the shipped table's date for a "
              "table that is not the shipped one",
              "rates as of" not in _undated
              and _ul.PRICING_AS_OF not in _undated)
        check("render: when NO table is declared the shipped one priced the "
              "rows, so its own date and source are named rather than "
              "'undated'",
              ("rates as of %s" % _ul.PRICING_AS_OF) in text
              and _ul.PRICING_SOURCE_URL in text and "undated" not in text)
        _given = {"table": _rates, "basis": "config", "asOf": "2026-07-01",
                  "source": None}
        check("render: the line is the phrase of the resolver answer it was "
              "HANDED - one resolution, never a second one inside the render",
              ("costs priced at %s" % _ul.rate_basis_phrase(_given)) in M.render(
                  loaded, args, manifest, "all time", True, pricing=_given))

        # --- the rate basis, trimmed at the door -----------------------------
        # The plan schema asks only `minLength: 1`, so a string of spaces
        # VALIDATES. `rate_basis` is the --json payload's door; the printed
        # line goes through the resolver, which trims the same way.
        def _basis(raw):
            return M.rate_basis({"pricingAsOf": raw})

        check("render: a whitespace-only rate date is NOT a declaration - it "
              "collapses to None and the line says the rates are undated, "
              "rather than trailing off after 'rates as of': %r"
              % (_basis("   "),),
              _basis("   ") is None
              and "rates undated" in _with_table("   ")
              and "rates as of" not in _with_table("   "))
        check("render: ...and a PADDED date is trimmed rather than refused - "
              "the fixture that separates trimming from merely rejecting a "
              "blank, since a version carrying the raw value through would "
              "print the padding: %r" % (_basis(" 2026-08-06 "),),
              _basis(" 2026-08-06 ") == "2026-08-06"
              and "rates as of 2026-08-06," in _with_table(" 2026-08-06 "))
        check("render: ...and a hand-edited number is None rather than a "
              "raise - a render that raises is a report that does not print: "
              "%r" % (_basis(20260806),),
              _basis(20260806) is None
              and "rates undated" in _with_table(20260806))
        # THE OTHER-DIRECTION CASE, which looks vacuous and is the only one
        # that fails if the trim becomes an unconditional None.
        check("render: ...and a declared date is untouched, so the repair "
              "cannot have been 'never report a basis'",
              _basis("2026-08-06") == "2026-08-06")
        check("render: the payload door answers None for no block at all",
              M.rate_basis({}) is None and M.rate_basis(None) is None)

        no_cost = M.render(loaded, args, manifest, "all time", False)
        check("render: --no-cost drops every dollar figure", "$" not in no_cost)
        check("render: --no-cost drops the rate basis too - with no dollars on "
              "screen it dates a table nothing visible came from",
              "rates" not in no_cost and "undated" not in no_cost)

        empty = M.render([], args, manifest, "all time", True)
        check("render: empty ledger explains itself, not a traceback",
              "No usage recorded" in empty and "backfill" in empty)
        check("render: and says nothing about rates when there is no spend to "
              "price - a basis announced for a claim never made is noise",
              "rates" not in empty and "undated" not in empty)

        args_by = M.build_parser().parse_args(["--by", "model"])
        args_by.ledger_dir = ledger
        one = M.render(loaded, args_by, manifest, "all time", True)
        check("render: --by renders one focused table",
              "MODEL" in one and "BY PHASE" not in one)

        # --- up: a ledger holding an unpriced model ---------------------------
        # `claude-future-9` carries no row in ANY table - `price()`/`rates_for`
        # answer None for it, never a fallback figure, so its row's tokens must
        # be visible while its dollar figure is not.
        _up_counts = {"in": 10, "out": 400, "cacheW5m": 0, "cacheW1h": 0,
                     "cacheR": 100}
        _up_row = {"ts": "2026-08-03T10", "author": "a@x.io",
                  "sessionId": "s-up", "agentId": None,
                  "agentType": "audit-executor", "phaseId": "P1",
                  "taskId": "P1.1", "attr": "task", "model": "claude-future-9",
                  "branch": "audit/x", "repo": "demo", "msgs": 1}
        _up_row.update(_up_counts)
        _up_rows = M.ul.priced_at_read(loaded + [_up_row], M.ul.DEFAULT_PRICING)["rows"]
        _up_tokens = sum(_up_counts.values())
        _up_text = M.render(_up_rows, args_by, manifest, "all time", True)
        check("up1 the BY MODEL table prints the unpriced model's tokens "
              "and the word 'unpriced' instead of a dollar figure",
              "claude-future-9" in _up_text and "unpriced" in _up_text,
              _up_text)
        _up_full = M.render(_up_rows, args, manifest, "all time", True)
        check("up2 the total line says how many tokens the dollar figure "
              "above it leaves out, by the real count - %r" % (_up_tokens,),
              ("%s tokens unpriced" % M.fmt_tokens(_up_tokens)) in _up_full,
              _up_full)

        # --- cli cost (cc): the CLI's own cost-state reading beside the ---
        # --- plugin's own, per session -------------------------------------
        _cc_by_session = {}
        for r in loaded:
            _cc_by_session.setdefault(r["sessionId"], []).append(r)
        _cc_opus = _cc_by_session["s-P1.1"][0]["costUSD"]
        _cc_haiku = _cc_by_session["s-P1.2"][0]["costUSD"]
        _cc_state = {
            # Agrees exactly - the plugin's own figure, handed straight back.
            "s-P1.1": {"totalCostUSD": None,
                      "perModel": {"claude-opus-5": _cc_opus},
                      "hasUnknownModelCost": False},
            # Disagrees - the CLI reports a figure well past the tolerance.
            "s-P1.2": {"totalCostUSD": None,
                      "perModel": {"claude-haiku-4-5": round(_cc_haiku + 5.0, 6)},
                      "hasUnknownModelCost": False},
        }
        _cc_text = M.render(loaded, args, manifest, "all time", True,
                            cli_cost=_cc_state)
        check("cc-cli1 a model where the CLI and the plugin agree prints "
              "exactly one figure, not two",
              ("claude-opus-5: %s" % M.fmt_cost(_cc_opus)) in _cc_text
              and "claude-opus-5: CLI" not in _cc_text,
              _cc_text)
        check("cc-cli2 a model where they differ prints BOTH figures, each "
              "with its own basis",
              ("claude-haiku-4-5: CLI %s (the CLI's estimate) vs plugin %s ("
               % (M.fmt_cost(_cc_state["s-P1.2"]["perModel"]["claude-haiku-4-5"]),
                  M.fmt_cost(_cc_haiku))) in _cc_text,
              _cc_text)
        check("cc-cli3 neither reading is ever called the bill",
              "bill" not in _cc_text.lower())
        check("cc-cli4 the section is silent without a cli_cost reading at "
              "all - nothing invented from nothing",
              "CLI vs plugin cost" not in text)
        check("cc-cli5 ...and silent for a session with no cost-state entry "
              "recorded (None), rather than a comparison against nothing",
              "CLI vs plugin cost" not in M.render(
                  loaded, args, manifest, "all time", True,
                  cli_cost={"s-P1.1": None}))

        # cc-cli6..9: the figure the dashboard compares comes off the cursor
        # the meter wrote, and the transcript is read only for a session
        # whose cursor recorded none - each reading saying which it was.
        _cm_ledger = os.path.join(tmp, "cm-ledger")
        _cm_tdir = os.path.join(tmp, "cm-transcripts")
        os.makedirs(_cm_tdir)
        _ul.save_cursor(_cm_ledger, "s-meter", {"cliCost": {
            "totalCostUSD": 3.0, "perModel": {"claude-opus-5": 3.0},
            "hasUnknownModelCost": False}})
        # The transcript for the metered session disagrees with its cursor on
        # purpose: a reader that went to the transcript is told apart.
        for _sid, _usd in (("s-meter", 41.0), ("s-trans", 5.0)):
            with open(os.path.join(_cm_tdir, _sid + ".jsonl"), "w",
                      encoding="utf-8") as fh:
                fh.write(json.dumps({"type": "cost-state", "totalCostUSD": _usd,
                                     "modelUsage": {"claude-opus-5": {
                                         "costUSD": _usd}}}) + "\n")
        _cm_paths = sorted(os.path.join(_cm_tdir, n)
                           for n in os.listdir(_cm_tdir))
        _collect = getattr(M, "collect_cli_cost", None)
        _cm_got = (_collect({"s-meter", "s-trans", "s-none"}, _cm_ledger,
                            _cm_paths) if _collect else {})
        check("cc-cli6 a session whose cursor recorded the CLI's figure at "
              "meter time answers THAT figure, labelled source=meter, without "
              "the transcript's: %r" % (_cm_got.get("s-meter"),),
              (_cm_got.get("s-meter") or {}).get("perModel")
              == {"claude-opus-5": 3.0}
              and (_cm_got.get("s-meter") or {}).get("source") == "meter",
              _cm_got)
        check("cc-cli7 a session whose cursor recorded none falls back to its "
              "transcript, labelled source=transcript: %r"
              % (_cm_got.get("s-trans"),),
              (_cm_got.get("s-trans") or {}).get("perModel")
              == {"claude-opus-5": 5.0}
              and (_cm_got.get("s-trans") or {}).get("source") == "transcript",
              _cm_got)
        check("cc-cli8 a session with neither answers None (never a reading "
              "made up from nothing)",
              "s-none" in _cm_got and _cm_got["s-none"] is None, _cm_got)
        _cm_sess = {"s-P1.2": dict(_cc_state["s-P1.2"], source="meter")}
        _cm_text = M.render(loaded, args, manifest, "all time", True,
                            cli_cost=_cm_sess)
        _cm_text_t = M.render(loaded, args, manifest, "all time", True,
                              cli_cost={"s-P1.2": dict(_cc_state["s-P1.2"],
                                                       source="transcript")})
        check("cc-cli9 the CLI side names where its figure came from - "
              "recorded at meter time, or read from the transcript now",
              "(the CLI's estimate, recorded at meter time)" in _cm_text
              and "(the CLI's estimate, read from the transcript)"
              in _cm_text_t,
              (_cm_text, _cm_text_t))

        # --- attribution coverage (ac): how much of the plan's done work a ---
        # --- per-task figure actually rests on -------------------------------
        # Four done tasks, three of which carry a priced row (P2.2 is done but
        # the ledger never attributed it any tokens) - a 3-of-4 fixture, not a
        # trivial 100%, so the count in the line is the thing under test and
        # not an accident of every done task having a row.
        _man_cov = json.loads(json.dumps(manifest))
        _man_cov["phases"][0]["tasks"][0]["status"] = "done"
        _man_cov["phases"][0]["tasks"][1]["status"] = "done"
        _man_cov["phases"][1]["tasks"][0]["status"] = "done"
        _man_cov["phases"][1]["tasks"].append(
            {"id": "P2.2", "title": "four", "status": "done"})
        # The shared sentence (`_usage_economics._coverage_sentence`, the same
        # one the report's HTML tile and Markdown twin already print): one
        # home for the wording, so the CLI cannot drift from the other two
        # surfaces that make the same "cost per task" claim.
        _cov_sentence = ("Of the plan's 4 done task(s), 3 are priced; "
                         "main-loop spend is not attributed to a task.")
        _cov_text = M.render(loaded, args, _man_cov, "all time", True)
        check("ac1 the dashboard prints the shared attribution-coverage "
              "sentence beside the band note under TOP TASKS, with the "
              "real 3-of-4 fraction",
              _cov_sentence in _cov_text)
        check("ac2 a plan with no done task at all stays silent - a 0-of-0 "
              "would read as complete coverage of nothing",
              "main-loop spend is not attributed" not in text)
        check("ac3 --no-cost drops the coverage line too",
              "main-loop spend is not attributed" not in M.render(
                  loaded, args, _man_cov, "all time", False))
        args_by_task = M.build_parser().parse_args(["--by", "task"])
        args_by_task.ledger_dir = ledger
        _cov_by_task = M.render(loaded, args_by_task, _man_cov,
                                "all time", True)
        check("ac4 --by task prints the same shared coverage sentence "
              "under its own table",
              "TASK" in _cov_by_task and _cov_sentence in _cov_by_task)
        check("ac5 --by task says nothing when there is no done task",
              "main-loop spend is not attributed" not in M.render(
                  loaded, args_by_task, manifest, "all time", True))
        check("ac6 --by task under --no-cost stays silent too",
              "main-loop spend is not attributed" not in M.render(
                  loaded, args_by_task, _man_cov, "all time", False))

        # md7b/md7c: the twin this low finding asked for - no case anywhere
        # rendered the coverage sentence through the md format before this.
        args_by_task_md = M.build_parser().parse_args(["--by", "task",
                                                       "--format", "md"])
        args_by_task_md.ledger_dir = ledger
        check("ac9 the md format carries the same sentence (--by task)",
              _cov_sentence in M.render(loaded, args_by_task_md, _man_cov,
                                        "all time", True))
        args_md_cov = M.build_parser().parse_args(["--format", "md"])
        args_md_cov.ledger_dir = ledger
        check("ac10 ...and in the full md dashboard under TOP TASKS",
              _cov_sentence in M.render(loaded, args_md_cov, _man_cov,
                                        "all time", True))
        check("ac11 ...its twin: --no-cost silences it in md too, rather "
              "than only in ascii",
              "main-loop spend is not attributed" not in M.render(
                  loaded, args_md_cov, _man_cov, "all time", False))

        _map_cov = os.path.join(tmp, "cov-plan.json")
        with open(_map_cov, "w", encoding="utf-8") as fh:
            json.dump(_man_cov, fh)
        import io as _io_cov
        _buf_cov, _real_cov = _io_cov.StringIO(), sys.stdout
        sys.stdout = _buf_cov
        try:
            _code_cov = M.main([_map_cov, "--ledger-dir", ledger,
                               "--project-dir", tmp, "--json"])
        finally:
            sys.stdout = _real_cov
        _payload_cov = json.loads(_buf_cov.getvalue())
        check("ac7 the json payload carries the denominator beside the "
              "bands, not just the per-task figure",
              _code_cov == 0
              and _payload_cov["bands"]["doneTaskCoverage"]
              == {"done": 4, "priced": 3})

        args_f = M.build_parser().parse_args(["--phase", "P1"])
        check("filter: --phase narrows rows",
              len(M.apply_filters(loaded, args_f)) == 2)
        args_f = M.build_parser().parse_args(["--author", "b@x.io"])
        check("filter: --author narrows rows",
              len(M.apply_filters(loaded, args_f)) == 1)
        args_f = M.build_parser().parse_args(["--model", "haiku"])
        check("filter: --model matches on substring",
              len(M.apply_filters(loaded, args_f)) == 1)
        args_f = M.build_parser().parse_args(["--attr", "unattributed"])
        check("filter: --attr with no matches yields nothing",
              M.apply_filters(loaded, args_f) == [])

        check("ledger: --since bounds the window",
              len(M.ul.read_ledger(ledger, since="2026-08-02")) == 1)

        # --- manifest resolution ------------------------------------------------
        # This used to resolve docs/audit/audit-plan.json and nothing else, so a
        # project keeping its manifest elsewhere loaded none and then read every
        # project value off {} - showCost included. The shipped example is exactly
        # that project.
        _mr = os.path.join(tmp, "mres")
        os.makedirs(os.path.join(_mr, ".claude"), exist_ok=True)
        os.makedirs(os.path.join(_mr, "docs", "audit"), exist_ok=True)
        _elsewhere = os.path.join(_mr, "audit-plan.json")
        for _p in (_elsewhere, os.path.join(_mr, "docs", "audit", "audit-plan.json")):
            with open(_p, "w", encoding="utf-8") as fh:
                json.dump({"meta": {}, "phases": [], "bugs": []}, fh)
        _cfgp = os.path.join(_mr, ".claude", "audit.config.json")
        _noargs = M.build_parser().parse_args([])

        def _rpath(args, project):
            return M.resolve_manifest(args, project)["path"]

        with open(_cfgp, "w", encoding="utf-8") as fh:
            json.dump({"manifestPath": "audit-plan.json"}, fh)
        check("manifest: a configured manifestPath is honoured, not just the "
              "default location",
              _rpath(_noargs, _mr) == os.path.normpath(_elsewhere))
        check("manifest: an explicit argument still outranks the config",
              _rpath(M.build_parser().parse_args(["some/other.json"]), _mr)
              == "some/other.json")
        check("manifest: the rule is the shared one, not a copy - the resolver "
              "here IS _manifest_io's answer, field for field",
              M.resolve_manifest(_noargs, _mr)
              == M.mio.resolve_manifest(_mr, None))

        # A malformed config, or one naming a file that is gone, resolves to NO
        # plan rather than to the default: the default is some other plan than
        # the one the project points at, and its meta.usage is not this one's.
        with open(_cfgp, "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        check("manifest: a malformed config resolves to no plan, with the config "
              "named as the problem, rather than raising or reading the default",
              _rpath(_noargs, _mr) is None
              and _cfgp in (M.resolve_manifest(_noargs, _mr)["problem"] or ""))
        os.remove(_cfgp)
        _default = os.path.normpath(
            os.path.join(_mr, *M.mio.DEFAULT_MANIFEST_REL.split("/")))
        check("manifest: no config at all still finds the default location",
              _rpath(_noargs, _mr) == _default)

        with open(_cfgp, "w", encoding="utf-8") as fh:
            json.dump({"manifestPath": "nowhere/absent.json"}, fh)
        check("manifest: a configured path that does not exist resolves to no "
              "plan rather than the default one beside it",
              _rpath(_noargs, _mr) is None)
        check("manifest: nothing anywhere -> None, and the caller renders without "
              "project values rather than crashing",
              _rpath(_noargs, os.path.join(tmp, "empty-proj")) is None)
        os.remove(_cfgp)

        def _usage_stderr(project):
            import contextlib
            import io
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = M.main(["--ledger-dir", ledger, "--project-dir", project,
                             "--json"])
            return rc, err.getvalue()

        _empty = os.path.join(tmp, "empty-proj")
        os.makedirs(_empty, exist_ok=True)
        _rc_n, _err_n = _usage_stderr(_empty)
        check("mn1 with no plan to find, the render still exits 0 and SAYS it is "
              "rendering without the plan, naming where it looked",
              _rc_n == 0 and "rendering without the plan" in _err_n
              and os.path.join(_empty, *M.mio.DEFAULT_MANIFEST_REL.split("/"))
              in _err_n, repr(_err_n))
        _rc_f, _err_f = _usage_stderr(_mr)
        check("mn2 SECOND DIRECTION: a plan that resolves carries no note - the "
              "case that fails if the note is written unconditionally",
              _rc_f == 0 and _err_f == "", repr(_err_f))

        # A plan at the default location turns dollars off; a config the user
        # wrote is malformed. Rendering with no plan would read showCost off {}
        # and print the dollars that plan exists to keep off the screen, so the
        # command refuses the way /audit:status and /audit:report do.
        #
        # The ledger here is large enough to calibrate the cost bands and to
        # clear every gate of the routing advice: six completed tasks in one
        # risk band, three on each of two priced models, the expensive one far
        # enough above the cheap one to clear the saving floors. A smaller one
        # never reaches the band thresholds or the re-priced advice, which are
        # exactly the two places a dollar figure could leak past showCost.
        _cal_ledger = os.path.join(tmp, "usage-calibrated")
        _cal_tasks, _cal_rows = [], []
        for _i, _model, _out_tok in (
                (1, "claude-opus-5", 400000), (2, "claude-opus-5", 420000),
                (3, "claude-opus-5", 440000), (4, "claude-haiku-4-5", 60000),
                (5, "claude-haiku-4-5", 70000), (6, "claude-haiku-4-5", 80000)):
            _tid = "P9.%d" % _i
            _cal_tasks.append({"id": _tid, "title": "cal %d" % _i,
                               "status": "done", "risk": "low", "attempts": 1})
            _counts = {"in": 10, "out": _out_tok, "cacheW5m": 0, "cacheW1h": 0,
                       "cacheR": 100}
            _row = {"ts": "2026-08-03T1%d" % _i, "author": "a@x.io",
                    "sessionId": "s-" + _tid, "agentId": None,
                    "agentType": "audit-executor", "phaseId": "P9",
                    "taskId": _tid, "attr": "task", "model": _model,
                    "branch": "audit/x", "repo": "demo", "msgs": 1}
            _row.update(_counts)
            _row["costUSD"] = round(M.ul.price(_counts, _model), 6)
            _cal_rows.append(_row)
        M.ul.append_rows(_cal_ledger, _cal_rows)

        def _cal_plan(project, show_cost):
            os.makedirs(os.path.join(project, ".claude"), exist_ok=True)
            os.makedirs(os.path.join(project, "docs", "audit"), exist_ok=True)
            with open(os.path.join(project, "docs", "audit", "audit-plan.json"),
                      "w", encoding="utf-8") as fh:
                json.dump({"meta": {"usage": {"showCost": show_cost}},
                           "phases": [{"id": "P9", "title": "Calibrated",
                                       "tasks": _cal_tasks}],
                           "bugs": []}, fh)

        _off = os.path.join(tmp, "cost-off")
        _cal_plan(_off, False)
        _off_cfg = os.path.join(_off, ".claude", "audit.config.json")

        def _usage_text(project, extra=None):
            import contextlib
            import io
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = M.main(["--ledger-dir", _cal_ledger, "--project-dir", project,
                             "--color", "never"] + list(extra or []))
            return rc, out.getvalue(), err.getvalue()

        def _dollar_lines(text):
            return [ln for ln in text.splitlines() if "$" in ln]

        _rc_ok, _out_ok, _err_ok = _usage_text(_off)
        check("mn3 ALLOW: the showCost-false plan, with no config, renders "
              "(exit 0) on a calibrated ledger - the band note and the routing "
              "advice both reached - and prints no dollar figure anywhere",
              _rc_ok == 0 and "band: this project's completed tasks" in _out_ok
              and "WHAT THE EVIDENCE SUPPORTS" in _out_ok
              and _dollar_lines(_out_ok) == [],
              repr((_rc_ok, _err_ok, _dollar_lines(_out_ok))))
        # The twin that fails if the gate is applied unconditionally: the same
        # plan with showCost on still prints the band thresholds and the
        # re-priced advice in dollars.
        _on = os.path.join(tmp, "cost-on")
        _cal_plan(_on, True)
        _rc_on, _out_on, _err_on = _usage_text(_on)
        _band_on = [ln for ln in _out_on.splitlines() if "band: " in ln]
        check("mn3b SECOND DIRECTION: the showCost-true twin prints the band "
              "thresholds and the routing advice's re-priced figures in dollars",
              _rc_on == 0 and len(_band_on) == 1 and "$" in _band_on[0]
              and "less (" in _out_on
              and any("those same tokens cost $" in ln
                      for ln in _out_on.splitlines()),
              repr((_rc_on, _err_on, _band_on)))
        _rc_off_j, _out_off_j, _err_off_j = _usage_text(_off, ["--json"])
        _payload_off = json.loads(_out_off_j)
        check("mn3c the --json payload on the showCost-false plan still keeps "
              "its cost fields, and carries showCost false at top level so a "
              "consumer can honour the setting itself",
              _rc_off_j == 0 and _payload_off.get("showCost") is False
              and "costUSD" in _payload_off["totals"],
              repr((_rc_off_j, _err_off_j, _payload_off.get("showCost"))))
        _rc_on_j, _out_on_j, _err_on_j = _usage_text(_on, ["--json"])
        _payload_on = json.loads(_out_on_j)
        check("mn3d SECOND DIRECTION: the showCost-true twin's --json payload "
              "carries showCost true",
              _rc_on_j == 0 and _payload_on.get("showCost") is True,
              repr((_rc_on_j, _err_on_j, _payload_on.get("showCost"))))
        with open(_off_cfg, "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        _rc_bad, _out_bad, _err_bad = _usage_text(_off)
        check("mn4 RED: the same plan plus a malformed config exits 2, prints "
              "no dollar figure, and names the config as the problem",
              _rc_bad == 2 and "$" not in _out_bad and "$" not in _err_bad
              and _off_cfg in _err_bad
              and "rendering without the plan" not in _err_bad,
              repr((_rc_bad, _out_bad[:200], _err_bad)))
        check("mn5 the refusal is the shared wording, not a third one",
              _err_bad == M.mio.describe_unresolved(
                  M.mio.resolve_manifest(_off, None)) + "\n", repr(_err_bad))
        with open(_off_cfg, "w", encoding="utf-8") as fh:
            json.dump({"manifestPath": "moved/audit-plan.json"}, fh)
        _gone = os.path.normpath(os.path.join(_off, "moved", "audit-plan.json"))
        _rc_gone, _out_gone, _err_gone = _usage_text(_off)
        check("mn6 RED: a config naming a missing manifest is refused (exit 2), "
              "naming where it looked, and the default plan is not read instead",
              _rc_gone == 2 and _gone in _err_gone and _out_gone == "",
              repr((_rc_gone, _err_gone)))
        os.remove(_off_cfg)

        # A plan that RESOLVES but cannot be used: the configured file does not
        # parse, or a sharded index names a shard that is gone, or an explicit
        # argument names nothing. Each used to fall through to an empty plan,
        # whose showCost defaults to on. The refusal is the wording
        # /audit:status and /audit:report already print for the same load.
        _cfg_broken = os.path.join(_off, "broken-plan.json")
        with open(_cfg_broken, "w", encoding="utf-8") as fh:
            fh.write('{"meta": {"usage": {"showCost": false}}, "phases": [')
        with open(_off_cfg, "w", encoding="utf-8") as fh:
            json.dump({"manifestPath": "broken-plan.json"}, fh)
        _rc_up, _out_up, _err_up = _usage_text(_off)
        check("mn7 RED: a configured plan that does not parse exits 2 with "
              "'cannot read/parse <path>' and no dollar figure",
              _rc_up == 2 and _out_up == "" and "$" not in _err_up
              and ("cannot read/parse %s" % os.path.normpath(_cfg_broken))
              in _err_up,
              repr((_rc_up, _out_up[:200], _err_up)))
        _idx = os.path.join(_off, "sharded-plan.json")
        with open(_idx, "w", encoding="utf-8") as fh:
            json.dump({"meta": {"version": 2, "usage": {"showCost": False}},
                       "phases": [{"id": "P9", "shard": "phases/P9.json"}],
                       "bugs": []}, fh)
        with open(_off_cfg, "w", encoding="utf-8") as fh:
            json.dump({"manifestPath": "sharded-plan.json"}, fh)
        _rc_sh, _out_sh, _err_sh = _usage_text(_off)
        check("mn8 RED: a sharded plan whose shard is missing exits 2 with "
              "'cannot read/parse <index>' and no dollar figure",
              _rc_sh == 2 and _out_sh == "" and "$" not in _err_sh
              and ("cannot read/parse %s" % os.path.normpath(_idx)) in _err_sh,
              repr((_rc_sh, _out_sh[:200], _err_sh)))
        os.remove(_off_cfg)
        _absent_arg = os.path.join(_off, "no-such-plan.json")
        _rc_ma, _out_ma, _err_ma = _usage_text(_off, [_absent_arg])
        check("mn9 RED: an explicit argument naming a missing file exits 2 with "
              "'cannot read/parse <path>' and no dollar figure",
              _rc_ma == 2 and _out_ma == "" and "$" not in _err_ma
              and ("cannot read/parse %s" % _absent_arg) in _err_ma,
              repr((_rc_ma, _out_ma[:200], _err_ma)))
        _rc_ea, _out_ea, _err_ea = _usage_text(
            _on, [os.path.join(_on, "docs", "audit", "audit-plan.json")])
        check("mn10 ALLOW: an explicit argument naming a plan that loads renders "
              "(exit 0) with no refusal - the case that fails if the load "
              "refuses every explicit argument",
              _rc_ea == 0 and _err_ea == "" and "BY PHASE" in _out_ea,
              repr((_rc_ea, _err_ea)))

        # --json path
        argv = ["--ledger-dir", ledger, "--project-dir", tmp, "--json"]
        import io
        buf, real = io.StringIO(), sys.stdout
        sys.stdout = buf
        try:
            code = M.main(argv)
        finally:
            sys.stdout = real
        payload = json.loads(buf.getvalue())
        check("json: exits 0", code == 0)
        check("json: totals match the ledger",
              payload["totals"]["out"] == 3500)
        check("json: showCost true by default (no plan, no config) rides beside "
              "the cost data --json never withholds",
              payload.get("showCost") is True and "costUSD" in payload["totals"])
        check("json: every grouping present",
              all(k in payload for k in ("byPhase", "byTask", "byModel",
                                         "byAuthor", "byAgent", "byDay",
                                         "byAttribution", "heatmap")))
        check("json: heatmap is 7x24",
              len(payload["heatmap"]) == 7 and len(payload["heatmap"][0]) == 24)
        check("json: the resolver's answer travels as data AND as the one "
              "phrase the terminal prints for it: %r"
              % (payload.get("pricingBasis"), ),
              set(payload.get("pricingBasis") or {})
              == {"basis", "asOf", "source", "pricedWhenWritten", "stamped",
                  "readPriced", "unpriced", "unpricedTokens", "unpricedModels"}
              and payload.get("rateBasis")
              == _ul.rate_basis_phrase(payload.get("pricingBasis")))
        check("ac8 with no done task, the bands' doneTaskCoverage is None "
              "rather than a 0-of-0 that would read as complete coverage",
              payload.get("bands", {}).get("doneTaskCoverage") is None)

        # --- month bucket (mo) ----------------------------------------------
        check("mo1 --by month is a legal choice, derived from GROUP_KEYS",
              "month" in M.ul.GROUP_KEYS
              and M.build_parser().parse_args(["--by", "month"]).by == "month")
        args_mo = M.build_parser().parse_args(["--by", "month"])
        args_mo.ledger_dir = ledger
        mo_text = M.render(loaded, args_mo, manifest, "all time", True)
        check("mo2 --by month renders one focused monthly table",
              "MONTH" in mo_text and "2026-08" in mo_text
              and "BY PHASE" not in mo_text)
        check("mo3 the json payload carries byMonth",
              payload.get("byMonth", {}).get("2026-08", {}).get("out") == 3500)

        # --- monthly overview (ma) ------------------------------------------
        check("ma1 a single-month ledger shows no MONTHLY table - one row "
              "would restate the totals line",
              "MONTHLY" not in text)
        check("ma2 the json payload carries the monthly overview even then",
              payload.get("monthly", {}).get("months") == ["2026-08"])
        _l2 = os.path.join(tmp, "usage2")
        _extra = dict(rows[0])
        _extra["ts"] = "2026-07-20T10"
        _extra["sessionId"] = "s-jul"
        M.ul.append_rows(_l2, rows + [_extra])
        _loaded2 = M.ul.read_ledger(_l2)
        _man2 = json.loads(json.dumps(manifest))
        _man2["phases"][0]["tasks"][0]["status"] = "done"
        _man2["phases"][0]["tasks"][0]["completedAt"] = "2026-08-01T10:00:00Z"
        _man2["bugs"] = [{"id": "BUG-1", "status": "open",
                          "reportedAt": "2026-07-02T10:00:00Z"}]
        _mtext = M.render(_loaded2, args, _man2, "all time", True)
        check("ma3 a two-month ledger renders the MONTHLY table with both months",
              "MONTHLY" in _mtext and "2026-07" in _mtext and "2026-08" in _mtext)
        check("ma4 plan columns ride beside the ledger columns",
              "tasks done" in _mtext and "merged" in _mtext)
        check("ma5 the plan columns say they are project-wide and do not follow "
              "the filters",
              "do not follow the filters" in _mtext)
        check("ma6 the monthly table is plain ASCII",
              all(ord(c) < 128 for c in _mtext))
        check("ma7 --no-cost drops the monthly cost column too",
              "cost" not in "\n".join(
                  ln for ln in M.render(_loaded2, args, _man2, "all time",
                                      False).splitlines()
                  if "MONTHLY" in ln))

        # --- areas (da): read-time join, --area filter, BY AREA table -------
        # Area is a property of the PLAN: the same ledger re-reads differently
        # when a phase is re-tagged, and a project that never wrote an area
        # keeps today's dashboard byte for byte.
        check("da1 a plan with no area tags renders no BY AREA table",
              "BY AREA" not in text)
        _man_a = json.loads(json.dumps(manifest))
        _man_a["phases"][0]["area"] = "backend"
        _man_a["phases"][1]["area"] = ["backend", "web"]
        _atext = M.render(loaded, args, _man_a, "all time", True)
        check("da2 tagged phases render BY AREA with one row per tag",
              "BY AREA" in _atext and "backend" in _atext and "web" in _atext)
        check("da3 the multi-tag caveat prints exactly when a phase carries "
              "more than one tag - single-tag projects stay quiet",
              "sum past the total" in _atext)
        _man_b = json.loads(json.dumps(manifest))
        _man_b["phases"][0]["area"] = "backend"
        _btext = M.render(loaded, args, _man_b, "all time", True)
        check("da4 ...and stays silent when no phase is multi-tagged",
              "BY AREA" in _btext and "sum past the total" not in _btext)
        check("da5 spend of an untagged phase lands in an 'untagged' row that "
              "sorts last - a residue, not an area",
              "untagged" in _btext
              and _btext.index("untagged") > _btext.index("backend"))
        check("da6 the BY AREA table is plain ASCII",
              all(ord(c) < 128 for c in _atext))
        _tags_a = _areas.phase_tags(_man_a)
        args_da = M.build_parser().parse_args(["--area", "backend"])
        check("da7 --area keeps exactly the rows whose phase carries the tag",
              len(M.apply_filters(loaded, args_da, _tags_a)) == 3
              and len(M.apply_filters(
                  loaded, M.build_parser().parse_args(["--area", "web"]),
                  _tags_a)) == 1
              and M.apply_filters(
                  loaded, M.build_parser().parse_args(["--area", "nope"]),
                  _tags_a) == [])
        check("da8 --area untagged selects the spend no area owns",
              len(M.apply_filters(
                  loaded, M.build_parser().parse_args(["--area", "untagged"]),
                  _areas.phase_tags(_man_b))) == 1)
        check("da9 a no-tag plan's json byArea buckets everything untagged - "
              "an honest shape, not a missing key",
              payload.get("byArea", {}).get("untagged", {}).get("out") == 3500)
        _map = os.path.join(tmp, "area-plan.json")
        with open(_map, "w", encoding="utf-8") as fh:
            json.dump(_man_a, fh)
        buf2, real2 = io.StringIO(), sys.stdout
        sys.stdout = buf2
        try:
            code2 = M.main([_map, "--ledger-dir", ledger, "--project-dir", tmp,
                          "--json"])
        finally:
            sys.stdout = real2
        payload2 = json.loads(buf2.getvalue())
        check("da10 json byArea joins through the named manifest's tags",
              code2 == 0
              and payload2.get("byArea", {}).get("backend", {}).get("out") == 3500
              and payload2.get("byArea", {}).get("web", {}).get("out") == 2000)
        buf3, real3 = io.StringIO(), sys.stdout
        sys.stdout = buf3
        try:
            code3 = M.main([_map, "--ledger-dir", ledger, "--project-dir", tmp,
                          "--json", "--area", "web"])
        finally:
            sys.stdout = real3
        check("da11 --area narrows the whole json payload, totals included",
              code3 == 0
              and json.loads(buf3.getvalue())["totals"]["out"] == 2000)

        # --- markdown format (md): --format md for markdown surfaces --------
        # The /audit:usage command echoes stdout verbatim into a markdown
        # renderer, where the ASCII layout dies twice: runs of spaces fold,
        # and consecutive lines merge into one paragraph. md mode emits pipe
        # tables and bullets instead. ascii stays the default - terminals,
        # pipes and CI keep today's bytes.
        check("md1 the default format is ascii and carries no pipe tables",
              M.build_parser().parse_args([]).format == "ascii"
              and "|" not in text)
        args_md = M.build_parser().parse_args(["--format", "md"])
        args_md.ledger_dir = ledger
        md_text = M.render(loaded, args_md, manifest, "all time", True)
        check("md2 --format md renders pipe tables with an alignment row",
              "\n| BY PHASE |" in md_text and "---:" in md_text)
        check("md3 the header block is bulleted so markdown cannot merge its "
              "lines into one paragraph",
              md_text.startswith("**USAGE**") and "\n- **Total** " in md_text)
        check("md4 md output is still pure ASCII with no ANSI escapes",
              all(ord(c) < 128 for c in md_text) and "\033" not in md_text)
        args_by_md = M.build_parser().parse_args(["--by", "model",
                                                "--format", "md"])
        args_by_md.ledger_dir = ledger
        _one_md = M.render(loaded, args_by_md, manifest, "all time", True)
        check("md5 --by renders one focused md table",
              "\n| MODEL |" in _one_md and "BY PHASE" not in _one_md)
        check("md6 the trend renders as a table under a bold heading",
              "**TREND**" in md_text and "\n| day |" in md_text)
        check("md7 --no-cost drops the cost column in md too",
              "| cost |" in md_text
              and "| cost |" not in M.render(loaded, args_md, manifest,
                                           "all time", False))
        _man_p = json.loads(json.dumps(manifest))
        _man_p["phases"][0]["title"] = "Alpha | Beta"
        check("md8 a pipe inside a cell is escaped, not a column break",
              "Alpha \\| Beta" in M.render(loaded, args_md, _man_p,
                                         "all time", True))
        check("md9 the multi-tag area caveat survives in md",
              "sum past the total" in M.render(loaded, args_md, _man_a,
                                             "all time", True))
        check("md10 an empty ledger explains itself in md as well",
              "No usage recorded" in M.render([], args_md, manifest,
                                            "all time", True))
        _amd = "\n".join(M.routing_advice_lines([{
            "risk": "low", "from": "claude-opus-5", "to": "claude-sonnet-5",
            "tasks": 7, "fromMeanAttempts": 1.0, "atFromRates": 157.75,
            "atToRates": 94.65, "saving": 63.10, "savingPct": 40.0,
            "evidenceTasks": 5, "evidenceAttempts": 1.0}], fmt="md"))
        check("md11 advice lines are bullets in md so they stay separate lines",
              "**WHAT THE EVIDENCE SUPPORTS**" in _amd and "\n- " in _amd)
        buf4, real4 = io.StringIO(), sys.stdout
        sys.stdout = buf4
        try:
            code4 = M.main([_map, "--ledger-dir", ledger, "--project-dir", tmp,
                          "--json", "--format", "md"])
        finally:
            sys.stdout = real4
        check("md12 --json is format-agnostic - the payload stays json",
              code4 == 0
              and json.loads(buf4.getvalue())["totals"]["out"] == 3500)

        # --- color (co): --color through _cli_fmt ---------------------------
        # Plain mode must stay byte-identical to the pre-color dashboard: a
        # disabled painter is the identity, and every pre-color caller (this
        # selftest included) passes no painter at all. md never colors.
        check("co1 --color defaults to auto and accepts the three modes",
              M.build_parser().parse_args([]).color == "auto"
              and M.build_parser().parse_args(["--color", "always"]).color
              == "always"
              and M.build_parser().parse_args(["--color", "never"]).color
              == "never")
        check("co2 a never/off painter renders byte-identically to the "
              "pre-color dashboard",
              M.render(loaded, args, manifest, "all time", True,
                     pt=_cli_fmt.painter("never")) == text)
        _painted = M.render(loaded, args, manifest, "all time", True,
                          pt=_cli_fmt.painter("always"))
        check("co3 a painted dashboard carries ANSI and strips back to the "
              "plain bytes exactly - painting never changes content",
              "\033[" in _painted and _cli_fmt.strip(_painted) == text)
        check("co4 painted output is still pure ASCII (ANSI escapes are "
              "ASCII, so the cp1252 leg keeps passing)",
              all(ord(c) < 128 for c in _painted))
        check("co5 --format md never colors, even with an always painter - "
              "byte-identical to the unpainted md render",
              M.render(loaded, args_md, manifest, "all time", True,
                     pt=_cli_fmt.painter("always")) == md_text)
        check("co6 the paint lands on the section headers and notes (bold "
              "BY PHASE header row, dim band note)",
              "\033[1m  BY PHASE" in _painted and "\033[2m" in _painted)

        # --- shares and bars (sb): the two table call sites, through _fmt ----
        # Both tables used to divide by `grand = tot["tokens"] or 1`. That is
        # not a guard: it does not prevent a bad answer, it manufactures one.
        # Run verbatim it renders a row of 5 out of a total of 0 as "500%", and
        # every row of a zero-total ledger as "0%" - indistinguishable from a
        # measured zero. _fmt.share_pct owns the divide now and returns None,
        # which fmt_share renders as "?".
        #
        # Every case below reads the share CELLS, not the whole document: the
        # dashboard prints "(cache hit 0%)" in its header, so `"0%" in text` is
        # true on any ledger and asserts nothing. And each collects EVERY cell
        # rather than finding one - a sentinel that leaked into half the rows
        # would pass a presence assertion.
        _shares_re = re.compile(r"\[[#.]+\]\s+(\S+)")
        _zero_counts = {"in": 0, "out": 0, "cacheW5m": 0, "cacheW1h": 0,
                        "cacheR": 0, "costUSD": 0.0}
        _zero_rows = [dict(loaded[0], sessionId="s-z1", **_zero_counts),
                      dict(loaded[2], sessionId="s-z2", **_zero_counts)]
        # `_man_a` (the da block's tagged plan), not `manifest`: BY AREA is the
        # SECOND call site and it divides by its own `grand`. Rendered against an
        # untagged plan that table never appears, and its copy of the bug would
        # sit here uncaught while this case reported green.
        _ztext = M.render(_zero_rows, args, _man_a, "all time", True)
        _zshares = _shares_re.findall(_ztext)
        check("sb1 a ledger totalling zero tokens reports EVERY share as "
              "unmeasurable, not as a measured 0% - the `or 1` guard's answer",
              "BY AREA" in _ztext and len(_zshares) >= 6
              and set(_zshares) == {"?"}, repr(_zshares))
        _real_shares = _shares_re.findall(_atext)
        check("sb2 ...and a real ledger never shows the sentinel (the "
              "second-direction case: this one goes red if the guard becomes "
              "unconditional, and passes on the pre-fix code by construction)",
              "BY AREA" in _atext and len(_real_shares) >= 6
              and "?" not in _real_shares, repr(_real_shares))
        _mixed = list(loaded) + [dict(loaded[0], sessionId="s-zerorow",
                                      phaseId="P3", taskId="P3.9",
                                      **_zero_counts)]
        _mshares = _shares_re.findall(M.render(_mixed, args, _man_a,
                                             "all time", True))
        check("sb3 a genuinely empty row inside a real total still prints 0% - "
              "absent is not unmeasurable, and the sentinel must not spread",
              "0%" in _mshares and "?" not in _mshares, repr(_mshares))
        check("sb4 the share box is the same width at every fill, so the "
              "column stays a column",
              set(len(b) for b in re.findall(r"\[[#.]+\]", text)) == {20})
        # The trend, whose `peak = max(...) or 1` was the third `or 1`. With the
        # divisor forced to 1, `n == peak` could never hold on an all-zero
        # ledger; with the real peak it holds for every day, so the marker needs
        # its own guard. Labelling every empty day "peak 0" invents a high-water
        # mark, which is the same defect as the manufactured share.
        check("sb5 a trend with nothing in it names no peak day",
              "TREND" in _ztext and "peak 0" not in _ztext
              and "peak hour" in _ztext)
        check("sb6 ...while a real ledger still names its peak day",
              "peak " in text.split("TREND")[-1])
        _tiny = [dict(loaded[0], ts="2026-08-05T09", sessionId="s-big",
                      **dict(_zero_counts, out=1_000_000)),
                 dict(loaded[0], ts="2026-08-06T09", sessionId="s-tiny",
                      **dict(_zero_counts, out=1))]
        _ttext = M.render(_tiny, args, manifest, "all time", True)
        check("sb7 a real-but-tiny day still draws a cell (bar_cells' "
              "min_fill) - a day with spend must not render as a blank row",
              "\n  08-06  #" in _ttext, _ttext.split("TREND")[-1])
        check("sb8 ...and in md too, which builds the same sparkline a second "
              "time - one adopted call site does not vouch for the other",
              "| 08-06 | 1 | # |" in M.render(_tiny, args_md, manifest,
                                            "all time", True))

        # backfill on a project with no transcripts must fail cleanly, not crash
        args_b = M.build_parser().parse_args(["--backfill"])
        args_b.transcript_dir = os.path.join(tmp, "no-such-dir")
        code, msg = M.backfill(args_b, tmp, ledger, manifest, None)
        check("backfill: missing transcripts -> exit 2 with guidance",
              code == 2 and "--transcript-dir" in msg)

        # The backfill lock. It used to keep the next run out for a full hour
        # after a crash, and the file named nobody — so "delete it if that is
        # stale" was advice the human had no way to act on.
        #
        # AND IT USED TO BE A LOCK OF ITS OWN SHAPE IN THE SHARED LIBRARY'S OWN
        # DIRECTORY: it asked whether the name was there, judged the holder, and
        # then opened the path for writing. Two backfills can pass that
        # judgement between the read and the write, and the repair that closed
        # exactly that window for every other lock this product takes never
        # reached the one taker that was not calling the library. So the fixture
        # below is a REAL repository: the claim has to land where `audit-lock.py
        # status` and `/audit:doctor` can see it, or it is coordinating with
        # nothing.
        import platform as _pf
        import subprocess as _sp
        _lk = os.path.join(tmp, "lock-repo")
        os.makedirs(_lk)
        _harness.git(None, "init", "-q", _lk, prefix=("git",))
        _shared = _locks.lock_dir(_lk)
        lpath = os.path.join(_shared, "%s.lock" % (M.LOCK_NAME,))
        got, err = M.acquire_lock(_lk)
        check("lock: the claim is the SHARED library's, under the name it "
              "issues - a lock nothing else can be refused by is not a lock: "
              "%r" % (lpath,),
              err is None and got.get("held") is True and got.get("release")
              and os.path.isfile(lpath) and _locks.valid_name(M.LOCK_NAME))
        # READ THROUGH THE LIBRARY'S OWN READER, which answers `{}` for a claim
        # that is not there rather than raising. A bare `open` here fails by
        # exception the moment the backfill stops taking the claim - which is
        # exactly when this case is supposed to fail by NAME, and a case that
        # reports by raising takes every case after it with it.
        check("lock: acquiring records this process's pid: %r"
              % (_locks.read_lock(lpath),),
              _locks.read_lock(lpath).get("pid") == os.getpid())
        check("lock: releasing gives the claim back", M.release_lock(_lk, got)
              is None and not os.path.exists(lpath))
        # A LIVE HOLDER THAT IS NOT THIS PROCESS. The claim names a pid the OS
        # can vouch for and a session this run is not, which is the only shape
        # that can be told from re-entry - and the sentence the caller gets is
        # the library's own, so the refusal reads the same wherever it is met.
        _locks._write_lock(lpath, {"hostname": _pf.node(), "pid": os.getppid(),
                                   "sessionId": "another-backfill",
                                   "startedAt": time.strftime(
                                       "%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                   "note": "usage backfill"})
        got2, err2 = M.acquire_lock(_lk)
        check("lock: a live backfill blocks the next one, in the library's own "
              "words rather than a second sentence about the same refusal: %r"
              % (err2,),
              got2 is None and "held by a live run" in (err2 or ""))
        check("lock: and points at the door for who holds it - the terminal "
              "lines naming a host stay in the terminal",
              "audit-lock.py status" in (err2 or ""))
        # THE IDENTITY IS A PROCESS AND NOT A RUN, which is the half a shared
        # library made possible to get wrong. `acquire` hands a caller back a
        # lock it judges to be its own, and a backfill that claimed the RUN's
        # session id would be handed one a second backfill in the same session
        # is holding - both rewriting the same month files, each sure it had
        # the lock. This claim carries exactly that session id.
        _sid_prev = os.environ.get("CLAUDE_CODE_SESSION_ID")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "one-claude-session"
        try:
            _locks._write_lock(lpath, {"hostname": _pf.node(),
                                       "pid": os.getppid(),
                                       "sessionId": "one-claude-session",
                                       "startedAt": time.strftime(
                                           "%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                       "note": "usage backfill"})
            got_sid, err_sid = M.acquire_lock(_lk)
            check("lock: a second backfill in the SAME Claude session is still "
                  "refused - the run's id is not what holds this claim, and "
                  "lending it would make the one collision this lock exists for "
                  "read as re-entry: %r" % (err_sid,),
                  got_sid is None and "held by a live run" in (err_sid or ""))
        finally:
            if _sid_prev is None:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            else:
                os.environ["CLAUDE_CODE_SESSION_ID"] = _sid_prev
        dead = _sp.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        _locks._write_lock(lpath, {"hostname": _pf.node(), "pid": dead.pid,
                                   "startedAt": time.strftime(
                                       "%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                   "note": "usage backfill"})
        got3, err3 = M.acquire_lock(_lk)
        check("lock: a crashed backfill does not block for the rest of the "
              "hour - the retake is the library's takeover, which removes the "
              "judged claim only while it is still that claim: %r" % (err3,),
              got3 is not None and err3 is None and got3.get("release"))
        M.release_lock(_lk, got3)
        _between = _usage_lock_race(M, _lk, lpath, "between")
        _inside = _usage_lock_race(M, _lk, lpath, "inside")
        check("ur1 a run that takes the usage lock between the judgement of a "
              "dead holder and the retake is never displaced: planted after an "
              "acquire answered E_STALE, or after the judgement inside the one "
              "acquire that retakes, the winner's claim is still on disk and "
              "this backfill is refused; with no winner planted the dead "
              "holder is retaken: %r" % ((_between, _inside),),
              all((r["planted"] and r["held"] is False
                   and r["owner"] == "the-winner")
                  or (not r["planted"] and r["held"] is True)
                  for r in (_between, _inside))
              and _inside["planted"])
        # THE THIRD ANSWER, said rather than papered over. A project with no
        # repository has no lock scheme and never had one, so there is nothing
        # to coordinate through - and a backfill that invented a second
        # mechanism there would be the very shape this consolidation removes.
        _nogit = os.path.join(tmp, "no-git-here")
        os.makedirs(_nogit)
        got4, err4 = M.acquire_lock(_nogit)
        check("lock: a project with no lock scheme is told so and proceeds, "
              "rather than being refused or quietly guarded by something the "
              "command line cannot see: %r" % (got4,),
              err4 is None and got4.get("held") is False
              and got4.get("release") is False
              and "no lock scheme" in (got4.get("why") or ""))
        check("lock: ...and releasing that handle takes nothing, because "
              "nothing was taken", M.release_lock(_nogit, got4) is None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _harness.stage(check, "bw0 the backfill-window block", _backfill_window_cases)
    _measured_tally_cases(check)


def _mt_payload(malformed):
    """`audit-usage --json`'s payload over a project whose task P1.1 ran green
    on its own gate, then red - the red held only as P1.1's record, broken
    when `malformed` (its `steps` a number), so the read withholds the green
    from the task."""
    import io
    import _evidence_io as E
    root = _harness.fixture_root("usage-measured-tally-")
    try:
        os.makedirs(os.path.join(root, ".claude"))
        with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        os.makedirs(os.path.join(root, "docs", "audit", "phases"))
        mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
        with open(mpath, "w") as fh:
            json.dump({"meta": {"version": 3}, "phases": [
                {"id": "P1", "title": "one", "shard": "phases/P1.json"}]}, fh)

        def row(run_id, ts, status):
            return {"runId": run_id, "ts": ts, "scope": "task",
                    "taskId": "P1.1", "phaseId": "P1", "status": status,
                    "gateSource": "task", "durationMs": 100,
                    "steps": [{"name": "sweep", "exit": 0}],
                    "testedState": {}}
        E.append_row(root, row("MT-GREEN", "2026-11-18T06:00:00Z", "passed"))
        red = E.run_record(row("MT-RED", "2026-11-18T08:00:00Z", "failed"))
        if malformed:
            red["steps"] = 5
        with open(os.path.join(root, "docs", "audit", "phases", "P1.json"),
                  "w") as fh:
            json.dump({"id": "P1", "title": "one", "status": "in_progress",
                       "testGate": ["sweep"], "tasks": [
                           {"id": "P1.1", "title": "t", "status": "in_progress",
                            "tests": {"mode": "gate-only", "gate": ["sweep"]},
                            E.RECORD_KEY: red}]}, fh)
        buf, real = io.StringIO(), sys.stdout
        sys.stdout = buf
        try:
            code = M.main([mpath, "--project-dir", root, "--json"])
        finally:
            sys.stdout = real
        lost = E.read_rows(root, manifest_path=mpath).get("unreadableRecords")
        return code, json.loads(buf.getvalue()), len(lost or [])
    finally:
        _harness.remove_tree(root)


def _measured_tally_cases(check):
    """(mt) The plan-cost tally counts what RAN: a run withheld from its task
    because the task's newest record would not read is still that task's
    run in the count, and the row standing for the record is no run."""
    oracle = _mt_payload(False)
    broken = _mt_payload(True)

    def recorded(got):
        return ((got[1].get("planCost") or {}).get("gateScope") or {}).get(
            "tasksRecorded")
    check("mt1 RED-FIRST: `planCost.gateScope.tasksRecorded` holds its count "
          "over a task whose newest record will not read - the run withheld "
          "from the task still ran - exactly as over the same plan with the "
          "record well-formed: oracle %r (exit %r, lost %r), broken %r (exit "
          "%r, lost %r)" % (recorded(oracle), oracle[0], oracle[2],
                            recorded(broken), broken[0], broken[2]),
          oracle[0] == 0 and broken[0] == 0 and oracle[2] == 0
          and broken[2] == 1 and recorded(oracle) == 1
          and recorded(broken) == 1)


def _usage_lock_race(M, project, lpath, where):
    """`{"planted", "held", "owner"}` of one `acquire_lock` over a claim whose
    holder is dead, with a live run's claim written into the name at `where`:
    `between` - once an `acquire` has answered E_STALE, the window a second
    call to retake would judge again in - or `inside` - once `judge` has read
    the holder dead, inside the call that would take it over. `owner` is the
    session the claim on disk names afterwards. The lock library's own
    functions are wrapped for the one call and put back."""
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _locks._write_lock(lpath, {"hostname": platform.node(), "pid": dead.pid,
                               "startedAt": stamp, "note": "usage backfill"})
    winner = {"hostname": platform.node(), "pid": os.getppid(),
              "sessionId": "the-winner", "startedAt": stamp,
              "note": "usage backfill"}
    planted = []
    real = (_locks.acquire, _locks.judge, _locks.WAIT_SECONDS)

    def _plant():
        if not planted:
            _locks._write_lock(lpath, winner)
            planted.append(where)

    def _acquire(*args, **kwargs):
        code = real[0](*args, **kwargs)
        if where == "between" and code == _locks.E_STALE:
            _plant()
        return code

    def _judge(info, path, host=None):
        got = real[1](info, path, host)
        if where == "inside" and not got[0]:
            _plant()
        return got

    _locks.acquire, _locks.judge, _locks.WAIT_SECONDS = _acquire, _judge, 0
    try:
        got, _err = M.acquire_lock(project)
    finally:
        _locks.acquire, _locks.judge, _locks.WAIT_SECONDS = real
    owner = _locks.read_lock(lpath).get("sessionId")
    if got and got.get("release"):
        M.release_lock(project, got)
    if os.path.exists(lpath):
        os.unlink(lpath)
    return {"planted": bool(planted), "held": bool(got and got.get("held")),
            "owner": owner}


# --- backfill against concurrent appenders -------------------------------------
# The metering hook appends to a month file with no lock while a backfill reads
# that file and then replaces it. Every case below puts a write INSIDE that
# window - deterministically through a seam, or by real concurrent processes -
# because a backfill run on a quiet ledger is green whether or not the window
# loses rows.
_BW_MONTH = "2026-10"
_BW_SID = "S-BF"
_BW_ENTRIES = 40


def _bw_entry(sid, mid, hour):
    return {"type": "assistant", "sessionId": sid,
            "timestamp": "%s-05T%02d:00:00Z" % (_BW_MONTH, hour),
            "gitBranch": "main",
            "message": {"id": mid, "model": "claude-sonnet-5",
                        "usage": {"input_tokens": 1, "output_tokens": 1,
                                  "cache_read_input_tokens": 0,
                                  "cache_creation_input_tokens": 0}}}


def _bw_probe(sid, probe):
    return {"ts": "%s-05T12" % _BW_MONTH, "sessionId": sid,
            "attr": "unattributed", "model": "claude-sonnet-5", "msgs": 1,
            "in": 0, "out": 1, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 0,
            "probeId": probe}


def _bw_fixture(root, old_rows):
    """A project with no repository (so no lock scheme to set up), one backfill
    transcript of `_BW_ENTRIES` one-token messages, and `old_rows` ledger rows
    of sessions the backfill does not re-read."""
    import types
    project = os.path.join(root, "proj")
    tdir = os.path.join(root, "transcripts")
    ledger = os.path.join(project, ".claude", "usage")
    os.makedirs(tdir)
    os.makedirs(project)
    with open(os.path.join(tdir, _BW_SID + ".jsonl"), "w", encoding="utf-8") as fh:
        for i in range(_BW_ENTRIES):
            fh.write(json.dumps(_bw_entry(_BW_SID, "%s-m%04d" % (_BW_SID, i),
                                          10 + i % 8)) + "\n")
    M.ul.append_rows(ledger, [dict(_bw_probe("S-OLD-%d" % (i % 7), "old-%d" % i))
                              for i in range(old_rows)])
    args = types.SimpleNamespace(transcript_dir=tdir, author_mode="none")
    return project, ledger, args


def _bw_probes(ledger):
    return [r.get("probeId") for r in M.ul.read_ledger(ledger) if r.get("probeId")]


def _bw_out(ledger, sid):
    return sum(int(r.get("out") or 0) for r in M.ul.read_ledger(ledger)
               if r.get("sessionId") == sid)


def _bw_with_seam(owner, name, wrapper, fn):
    """Run `fn()` with `owner.name` replaced by `wrapper(original)`, restored in
    `finally` so a case that raises cannot leave the seam installed.

    An attribute the module does not have is installed and then removed again,
    so a case run against code without it fails on its assertion rather than
    raising here and taking every later case with it."""
    missing = not hasattr(owner, name)
    original = getattr(owner, name, None)
    setattr(owner, name, wrapper(original))
    try:
        return fn()
    finally:
        if missing:
            delattr(owner, name)
        else:
            setattr(owner, name, original)


def _bw_append_before_rewrite(ledger, sid, probe):
    """A `rewrite_month` seam: another session appends a row once the backfill
    has read the month and before its rewrite runs."""
    fired = []

    def wrapper(original):
        def rewrite(ledger_dir, month, rows, *a, **kw):
            if month == _BW_MONTH and not fired:
                fired.append(M.ul.append_rows(ledger, [_bw_probe(sid, probe)]))
            return original(ledger_dir, month, rows, *a, **kw)
        return rewrite
    return wrapper, fired


def _bw_append_across_replace(ledger, sid, probe):
    """An `os.replace` seam: a writer OPENS the month file before the replace
    and writes its row after it - the shape of a metering hook descheduled
    between its open and its write. Its row lands in the file the replace just
    retired, which a re-read of the path can never see."""
    fired = []
    target = os.path.join(ledger, "%s.jsonl" % _BW_MONTH)

    def wrapper(original):
        def replace(src, dst, *a, **kw):
            if os.path.abspath(dst) != os.path.abspath(target) or fired:
                return original(src, dst, *a, **kw)
            fh = open(dst, "a", encoding="utf-8")
            try:
                return original(src, dst, *a, **kw)
            finally:
                fh.write(json.dumps(_bw_probe(sid, probe),
                                    separators=(",", ":"), sort_keys=True) + "\n")
                fh.close()
                fired.append(1)
        return replace
    return wrapper, fired


def _bw_append_at_refused_replace(ledger, sid, probe):
    """Seams that refuse a replace of the month the way Windows does, on every
    platform: while any descriptor the rewrite opened through `open_month` is
    still open (a refusal against itself, counted in `state["own"]`), and once
    more at the first call as if another process held the file. At the replace
    that goes through, another thread appends a row through `append_rows` - the
    metering hook landing after the rewrite's last read of the old file and
    before the swap; an append not held off until the swap writes into the file
    the swap erases. -> (open_wrapper, replace_wrapper, state);
    `state["thread"]` is joined by the caller."""
    import errno
    import threading
    state = {"calls": 0, "own": 0, "tails": [], "thread": None}
    target = os.path.join(ledger, "%s.jsonl" % _BW_MONTH)

    def append():
        M.ul.append_rows(ledger, [_bw_probe(sid, probe)])

    def open_wrapper(original):
        def open_month(*a, **kw):
            rows, tail = original(*a, **kw)
            if os.path.abspath(tail["path"]) == os.path.abspath(target):
                state["tails"].append(tail)
            return rows, tail
        return open_month

    def replace_wrapper(original):
        def replace(src, dst, *a, **kw):
            if os.path.abspath(dst) != os.path.abspath(target):
                return original(src, dst, *a, **kw)
            state["calls"] += 1
            if any(t.get("fh") is not None for t in state["tails"]):
                state["own"] += 1
                raise PermissionError(errno.EACCES, "Access is denied: the "
                                      "rewrite's own handle (emulated)", dst)
            if state["calls"] == 1:
                raise PermissionError(errno.EACCES, "Access is denied: another "
                                      "holder (emulated)", dst)
            if state["thread"] is None:
                state["thread"] = threading.Thread(target=append)
                state["thread"].start()
                # Long enough for an append that is not held off to land.
                state["thread"].join(0.5)
            return original(src, dst, *a, **kw)
        return replace
    return open_wrapper, replace_wrapper, state


def _bw_refused_backfill(root, name, passes_open):
    """Backfill under `_bw_append_at_refused_replace`, with the rewrite told the
    platform does (`passes_open`) or does not replace an open file. ->
    (code, state, ledger)."""
    rd = os.path.join(root, name)
    os.makedirs(rd)
    project, ledger, args = _bw_fixture(rd, 20)
    open_wrapper, replace_wrapper, state = _bw_append_at_refused_replace(
        ledger, "S-OTHER", "retry-row")
    code, _msg = _bw_with_seam(
        M.ul, "REPLACE_PASSES_OPEN_FILE", lambda _orig: passes_open,
        lambda: _bw_with_seam(
            M.ul, "open_month", open_wrapper,
            lambda: _bw_with_seam(
                os, "replace", replace_wrapper,
                lambda: M.backfill(args, project, ledger, None, None))))
    if state["thread"] is not None:
        state["thread"].join(30)
    return code, state, ledger


_BW_APPENDER = r"""
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import usage_ledger as ul
ledger, k, stop, ready, out = sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5], sys.argv[6]
ids, i = [], 0
while not os.path.exists(stop):
    pid = "f%d-%06d" % (k, i)
    row = {"ts": "2026-10-05T12", "sessionId": "S-FOREIGN-%d" % k,
           "attr": "unattributed", "model": "claude-sonnet-5", "msgs": 1,
           "in": 0, "out": 1, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 0,
           "probeId": pid}
    if ul.append_rows(ledger, [row]) == 1:
        ids.append(pid)
        if len(ids) == 1:
            open(ready, "w").close()
    i += 1
    time.sleep(0.001)
with open(out, "w") as fh:
    json.dump(ids, fh)
"""


def _bw_foreign_trial(root, appenders, old_rows):
    """One trial of appender PROCESSES writing rows for sessions the backfill
    does not re-read, for the whole of a backfill. -> (appended, lost, code)."""
    import subprocess as _sp
    project, ledger, args = _bw_fixture(root, old_rows)
    usage_dir = os.path.dirname(os.path.abspath(M.ul.__file__))
    stop = os.path.join(root, "stop")
    procs, outs, readies = [], [], []
    for k in range(appenders):
        out = os.path.join(root, "app%d.json" % k)
        ready = os.path.join(root, "ready%d" % k)
        outs.append(out)
        readies.append(ready)
        procs.append(_sp.Popen([sys.executable, "-c", _BW_APPENDER, usage_dir,
                                ledger, str(k), stop, ready, out]))
    try:
        deadline = time.time() + 30
        while (not all(os.path.exists(r) for r in readies)
               and time.time() < deadline and all(p.poll() is None for p in procs)):
            time.sleep(0.01)
        code, _msg = M.backfill(args, project, ledger, None, None)
        time.sleep(0.2)
    finally:
        open(stop, "w").close()
        for p in procs:
            try:
                p.wait(30)
            except _sp.TimeoutExpired:
                p.kill()
    appended = []
    for out in outs:
        try:
            with open(out, "r", encoding="utf-8") as fh:
                appended += json.load(fh)
        except (OSError, ValueError):
            pass
    present = set(_bw_probes(ledger))
    return len(appended), len([x for x in appended if x not in present]), code


def _backfill_window_cases(check):
    root = _harness.fixture_root("audit-usage-bw-")

    # A row another session appends after the read and before the rewrite.
    r1 = os.path.join(root, "bw1")
    os.makedirs(r1)
    project, ledger, args = _bw_fixture(r1, 20)
    wrapper, fired = _bw_append_before_rewrite(ledger, "S-OTHER", "window-row")
    code, _msg = _bw_with_seam(M.ul, "rewrite_month", wrapper,
                               lambda: M.backfill(args, project, ledger, None, None))
    check("bw1 a row another session appends between backfill's read and its "
          "rewrite is in the ledger afterwards: fired=%r probes=%r"
          % (fired, sorted(p for p in _bw_probes(ledger) if p == "window-row")),
          code == 0 and fired == [1]
          and _bw_probes(ledger).count("window-row") == 1)

    # The same row, written through a descriptor opened before the replace by
    # a writer that does not take the lock - carried only where the rewrite can
    # hold its own descriptor across the replace.
    if not M.ul.REPLACE_PASSES_OPEN_FILE:
        _harness.skip(check, "bw2 a lock-free writer's row across the replace",
                      "this platform refuses to replace an open file, so the "
                      "rewrite lets go of the file before the replace and "
                      "nothing is carried after it", True)
    else:
        r2 = os.path.join(root, "bw2")
        os.makedirs(r2)
        project, ledger, args = _bw_fixture(r2, 20)
        wrapper, fired = _bw_append_across_replace(ledger, "S-OTHER", "late-row")
        code, _msg = _bw_with_seam(
            os, "replace", wrapper,
            lambda: M.backfill(args, project, ledger, None, None))
        check("bw2 a row written to the month file through a descriptor opened "
              "before the replace survives the replace: fired=%r count=%d"
              % (fired, _bw_probes(ledger).count("late-row")),
              code == 0 and fired == [1]
              and _bw_probes(ledger).count("late-row") == 1)

    # Concurrent appender processes for foreign sessions, over repeated trials.
    totals = {"appended": 0, "lost": 0, "codes": []}
    for t in range(3):
        rt = os.path.join(root, "bw3-%d" % t)
        os.makedirs(rt)
        # The settle is raised for this case alone, so a loaded machine
        # descheduling an appender past the production settle cannot read as
        # a lost row: this case measures the carry, bw2 is the exact proof.
        appended, lost, code = _bw_with_seam(
            M.ul, "TAIL_SETTLE_S", lambda _orig: 0.3,
            lambda: _bw_foreign_trial(rt, 3, 4000))
        totals["appended"] += appended
        totals["lost"] += lost
        totals["codes"].append(code)
    check("bw3 appenders for sessions outside the backfill set, running during "
          "a backfill, lose no row across repeated trials: %r" % (totals,),
          totals["appended"] > 0 and totals["lost"] == 0
          and totals["codes"] == [0, 0, 0])

    # ALLOW TWINS. The carry must take only what the backfill did not re-read,
    # and only what arrived after its read: the mutations these catch are a
    # carry that keeps the backfill's own sessions (double count) and a carry
    # that re-reads the old file from its start (every old row twice).
    r4 = os.path.join(root, "bw4")
    os.makedirs(r4)
    project, ledger, args = _bw_fixture(r4, 20)
    wrapper, fired = _bw_append_before_rewrite(ledger, _BW_SID, "inset-row")
    code, _msg = _bw_with_seam(M.ul, "rewrite_month", wrapper,
                               lambda: M.backfill(args, project, ledger, None, None))
    check("bw4 a row of a session the backfill re-read, appended in the window, "
          "is not counted twice: out=%d of %d, carried=%d"
          % (_bw_out(ledger, _BW_SID), _BW_ENTRIES,
             _bw_probes(ledger).count("inset-row")),
          code == 0 and fired == [1] and _bw_out(ledger, _BW_SID) == _BW_ENTRIES
          and "inset-row" not in _bw_probes(ledger))
    old = [p for p in _bw_probes(ledger) if p.startswith("old-")]
    check("bw5 rows the backfill read before its rewrite are kept exactly once: "
          "%d of 20, %d distinct" % (len(old), len(set(old))),
          len(old) == 20 and len(set(old)) == 20)

    def _snapshot(path):
        return sorted(json.dumps(r, sort_keys=True) for r in M.ul.read_ledger(path))
    before = _snapshot(ledger)
    code2, _msg = M.backfill(args, project, ledger, None, None)
    check("bw6 a second backfill is still a no-op: %d rows before, %d after"
          % (len(before), len(_snapshot(ledger))),
          code2 == 0 and _snapshot(ledger) == before)

    # Where the platform refuses to replace an open file, the rewrite lets go
    # of its own descriptor first, so the one refusal its replace meets is
    # another holder's, waited out by the shared helper - two attempts, not a
    # spin against itself. An append between the last read and the swap must
    # wait for the swap rather than land in the file it erases.
    code, state, ledger = _bw_refused_backfill(root, "bw14", False)
    check("bw14 holds on both platforms - a row appended while the replace is "
          "refused survives it, and the replace is attempted a bounded small "
          "number of times (no spin against the rewrite's own handle): "
          "calls=%d own=%d watched=%d count=%d code=%r"
          % (state["calls"], state["own"], len(state["tails"]),
             _bw_probes(ledger).count("retry-row"), code),
          code == 0 and state["calls"] == 2 and state["own"] == 0
          and len(state["tails"]) == 1 and state["thread"] is not None
          and not state["thread"].is_alive()
          and _bw_probes(ledger).count("retry-row") == 1)
    # The lock a rewrite takes is given back: one left held would stall every
    # later append for the whole of its wait.
    target = os.path.join(ledger, "%s.jsonl" % _BW_MONTH)
    held = M.ul.lock_month(target, wait_s=0)
    M.ul.unlock_month(held)
    check("bw15 after the backfill the month's lock is free again: %r"
          % (held is not None,), held is not None)

    # TWIN: where the platform does replace an open file the rewrite still
    # holds its descriptor across the replace - the carry bw2 relies on - and
    # the seam bw14 reads sees it held and refuses it. Red under a rewrite
    # that closes unconditionally, and under a seam whose `own` cannot fire,
    # which would leave bw14 green over a replace that met the rewrite itself.
    # The shared wait is shortened: the spin is the expected outcome here.
    code, state, ledger = _bw_with_seam(
        _output, "SHARING_WAIT_SECONDS", lambda _orig: 0.2,
        lambda: _bw_refused_backfill(root, "bw16", True))
    check("bw16 with the descriptor held across the replace, the same seam "
          "sees the rewrite's own handle and refuses it: calls=%d own=%d "
          "code=%r" % (state["calls"], state["own"], code),
          code != 0 and state["own"] >= 1 and state["own"] == state["calls"])

    _bw_settle_cases(check, root)
    _bw_failed_rewrite_cases(check, root)


def _bw_replaces_open_file(root):
    """Whether this platform moves a file over one that is still open - the
    mechanism the held descriptor needs, probed rather than named."""
    a, b = os.path.join(root, "probe-a"), os.path.join(root, "probe-b")
    for path in (a, b):
        with open(path, "w") as fh:
            fh.write("x")
    held = open(b, "a")
    try:
        os.replace(a, b)
        return True
    except PermissionError:
        return False
    finally:
        held.close()


def _bw_settle_run(root, name, chunks):
    """Backfill with a writer that opened the month file before the replace and
    writes `chunks[i]` into it during the settle's i-th wait. -> (code, probes)."""
    import types
    rd = os.path.join(root, name)
    os.makedirs(rd)
    project, ledger, args = _bw_fixture(rd, 20)
    target = os.path.join(ledger, "%s.jsonl" % _BW_MONTH)
    writer = []
    waits = []

    def replace_wrapper(original):
        def replace(src, dst, *a, **kw):
            if os.path.abspath(dst) == os.path.abspath(target) and not writer:
                writer.append(open(dst, "ab"))
            return original(src, dst, *a, **kw)
        return replace

    def sleep(_seconds):
        if writer and len(waits) < len(chunks):
            writer[0].write(chunks[len(waits)])
            writer[0].flush()
        waits.append(1)

    fake_time = types.SimpleNamespace(sleep=sleep, monotonic=time.monotonic)
    try:
        code, _msg = _bw_with_seam(
            M.ul, "time", lambda _orig: fake_time,
            lambda: _bw_with_seam(os, "replace", replace_wrapper,
                                  lambda: M.backfill(args, project, ledger,
                                                     None, None)))
    finally:
        for fh in writer:
            fh.close()
    return code, _bw_probes(ledger)


def _bw_line(sid, probe):
    return (json.dumps(_bw_probe(sid, probe), separators=(",", ":"),
                       sort_keys=True) + "\n").encode("utf-8")


def _bw_settle_cases(check, root):
    if not _bw_replaces_open_file(root):
        _harness.skip(check, "bw8 the settle's quiet test", "this platform "
                      "refuses to replace an open file, so no descriptor is held "
                      "across the replace and there is no settle", True)
        _harness.skip(check, "bw9 the settle's partial line", "as bw8", True)
        return
    # A row of a session the backfill re-read lands in the retired file first:
    # it is dropped, but it is progress, so the settle must keep watching for
    # the foreign row that follows it.
    code, probes = _bw_settle_run(root, "bw8", [_bw_line(_BW_SID, "dropped"),
                                                _bw_line("S-OTHER", "after")])
    check("bw8 a dropped session's row during the settle does not end it - the "
          "foreign row after it is carried: %r" % (sorted(probes)[-3:],),
          code == 0 and probes.count("after") == 1 and "dropped" not in probes)
    line = _bw_line("S-OTHER", "halved")
    # The empty middle chunk is a wait in which nothing is written: no byte
    # arrives, but a line is still waiting for its newline, so it is not quiet.
    code, probes = _bw_settle_run(root, "bw9", [line[:20], b"", line[20:]])
    check("bw9 a half-written line during the settle does not end it, even "
          "across a wait with no byte - the row is carried whole once its "
          "newline lands: %d" % probes.count("halved"),
          code == 0 and probes.count("halved") == 1)


def _bw_failed_rewrite_cases(check, root):
    rd = os.path.join(root, "bw10")
    os.makedirs(rd)
    project, ledger, args = _bw_fixture(rd, 20)
    target = os.path.join(ledger, "%s.jsonl" % _BW_MONTH)

    def refuse(original):
        def replace(src, dst, *a, **kw):
            if os.path.abspath(dst) == os.path.abspath(target):
                raise OSError("simulated: the replace was refused")
            return original(src, dst, *a, **kw)
        return replace
    code, msg = _bw_with_seam(os, "replace", refuse,
                              lambda: M.backfill(args, project, ledger, None, None))
    cursor = M.ul.cursor_path(ledger, _BW_SID)
    strays = sorted(n for n in os.listdir(ledger) if n.endswith(".tmp"))
    check("bw10 a month whose rewrite failed is named, exits non-zero, leaves "
          "its sessions' cursors unsaved and no temp file: code=%r cursor=%r "
          "strays=%r msg=%r" % (code, os.path.exists(cursor), strays, msg),
          code != 0 and _BW_MONTH in (msg or "") and "[OK]" not in (msg or "")
          and not os.path.exists(cursor) and not strays
          and _bw_out(ledger, _BW_SID) == 0)
    # ALLOW TWIN: the same fixture with nothing refused succeeds, saves the
    # cursor and says OK - the mutation it catches is a backfill that holds
    # every cursor back, or reports failure, whatever happened.
    code, msg = M.backfill(args, project, ledger, None, None)
    check("bw11 the same backfill with nothing refused exits 0, says OK and "
          "saves the cursor: code=%r" % (code,),
          code == 0 and (msg or "").startswith("[OK]")
          and os.path.exists(cursor) and _bw_out(ledger, _BW_SID) == _BW_ENTRIES)
    _bw_spanning_cases(check, root)


_BW_PRIOR = "2026-09"


def _bw_meter_pass(ledger, transcript, sid):
    """What the metering hook does on its next turn: resume from the saved
    cursor (a missing one means a first sight, read from the start), append
    the rows it found, save the cursor it reached."""
    cursor = M.ul.load_cursor(ledger, sid)
    rows, cursor = M.ul.scan_transcripts(
        transcript, sid, cursor, None,
        {"backfillOnFirstRun": True, "maxScanBytes": float("inf")})
    M.ul.append_rows(ledger, rows)
    M.ul.save_cursor(ledger, sid, cursor)


def _bw_month_out(ledger, sid, month):
    return sum(int(r.get("out") or 0) for r in M.ul.read_ledger(ledger)
               if r.get("sessionId") == sid
               and M.ul.bucket_month(r.get("ts")) == month)


def _bw_spanning_cases(check, root):
    """A session with rows in two months, where one month's rewrite fails and
    the other's lands. The rewritten month already holds every row of the
    session, so its cursor is saved: holding it back sends the next metering
    pass over the whole transcript again, and the rewritten month counts the
    session twice. The failed month misses the session's rows until the next
    --backfill, which the failure message asks for."""
    rd = os.path.join(root, "bw12")
    os.makedirs(rd)
    project, ledger, args = _bw_fixture(rd, 20)
    transcript = os.path.join(args.transcript_dir, _BW_SID + ".jsonl")
    prior = 6
    with open(transcript, "a", encoding="utf-8") as fh:
        for i in range(prior):
            entry = _bw_entry(_BW_SID, "%s-p%04d" % (_BW_SID, i), 10 + i)
            entry["timestamp"] = "%s-20T%02d:00:00Z" % (_BW_PRIOR, 10 + i)
            fh.write(json.dumps(entry) + "\n")
    target = os.path.join(ledger, "%s.jsonl" % _BW_PRIOR)

    def refuse(original):
        def replace(src, dst, *a, **kw):
            if os.path.abspath(dst) == os.path.abspath(target):
                raise OSError("simulated: the replace was refused")
            return original(src, dst, *a, **kw)
        return replace
    code, msg = _bw_with_seam(os, "replace", refuse,
                              lambda: M.backfill(args, project, ledger, None, None))
    _bw_meter_pass(ledger, transcript, _BW_SID)
    rewritten = _bw_month_out(ledger, _BW_SID, _BW_MONTH)
    check("bw12 a session spanning a month that failed to rewrite and one that "
          "was rewritten is not counted twice in the rewritten month by the "
          "next metering pass: code=%r out=%d of %d msg=%r"
          % (code, rewritten, _BW_ENTRIES, msg),
          code != 0 and _BW_PRIOR in (msg or "") and _BW_MONTH not in (msg or "")
          and rewritten == _BW_ENTRIES)
    # The failed month's half of the trade: it waits for the next backfill,
    # and that backfill makes both months whole without doubling either.
    waiting = _bw_month_out(ledger, _BW_SID, _BW_PRIOR)
    code2, _msg2 = M.backfill(args, project, ledger, None, None)
    check("bw13 ...the failed month lacks the session's rows until the next "
          "--backfill, which restores them and leaves the rewritten month "
          "single-counted: before=%d after=%d/%d code=%r"
          % (waiting, _bw_month_out(ledger, _BW_SID, _BW_PRIOR),
             _bw_month_out(ledger, _BW_SID, _BW_MONTH), code2),
          waiting == 0 and code2 == 0
          and _bw_month_out(ledger, _BW_SID, _BW_PRIOR) == prior
          and _bw_month_out(ledger, _BW_SID, _BW_MONTH) == _BW_ENTRIES)

    _backfill_row_date_cases(check)
    _config_only_pricing_cases(check)
    _cli_cost_like_with_like_cases(check)
    _read_time_pricing_cases(check)
    _session_place_cases(check)
    _place_sessions_cases(check)


# --- a backfilled row is dated by its own price row (bd) ------------------------
def _backfill_row_date_cases(check):
    """`--backfill` through `main`, over one transcript holding a model whose
    shipped price row is dated apart from the table (newer) and one dated with
    the table. The dates are typed, not read off the table, so a drift in the
    table cannot move the expectation along with the stamp."""
    import contextlib
    import io
    import shutil
    import tempfile
    root = tempfile.mkdtemp(prefix="bd-")
    try:
        project = os.path.join(root, "proj")
        tdir = os.path.join(root, "transcripts")
        ledger = os.path.join(project, ".claude", "usage")
        os.makedirs(tdir)
        os.makedirs(project)
        with open(os.path.join(tdir, "S-BD.jsonl"), "w", encoding="utf-8") as fh:
            for i, model in enumerate(["claude-opus-5-6", "claude-opus-5-5"]):
                entry = _bw_entry("S-BD", "S-BD-m%d" % i, 10 + i)
                entry["message"]["model"] = model
                fh.write(json.dumps(entry) + "\n")
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            code = M.main(["--backfill", "--project-dir", project,
                           "--transcript-dir", tdir, "--ledger-dir", ledger,
                           "--author-mode", "none"])
        stamps = dict((r.get("model"), r.get("rateAsOf"))
                      for r in M.ul.read_ledger(ledger))
        check("bd1 --backfill stamps a model whose price row is dated apart from "
              "the table with the ROW's date: code=%r stamps=%r out=%r"
              % (code, stamps, sink.getvalue()[-200:]),
              code == 0 and stamps.get("claude-opus-5-6") == "2026-12-23")
        check("bd2 ...and its twin, a model dated with the table, keeps the "
              "table's date: stamps=%r" % (stamps,),
              stamps.get("claude-opus-5-5") == "2026-10-10")
    finally:
        shutil.rmtree(root, ignore_errors=True)


# --- every printed cost is priced at read time (ua) -----------------------------
def _read_time_pricing_cases(check):
    """/audit:usage over a ledger whose stored costUSD came from another table:
    the totals and cost per task are what the resolved table says those tokens
    cost, since the phrase beside them names that table, and a row that cannot
    be priced again keeps its stored figure and is counted in the phrase."""
    import shutil
    import tempfile
    zero = dict((k, 0) for k in _ul.TOKEN_KEYS)

    def _row(task, model, stored, key=None):
        row = {"ts": "2026-09-01T10", "sessionId": "s1", "model": model,
               "taskId": task, "phaseId": "P1", "attr": "task", "msgs": 1,
               "costUSD": stored}
        if key:
            row.update(zero)
            row[key] = 1000000
        return row

    # Stored at $15 and $75 per million; the shipped table says $5 and $10.
    rows = [_row("T1", "claude-opus-5", 15.0, "in"),
            _row("T2", "claude-sonnet-5", 75.0, "out"),
            _row("T1", "claude-opus-5", 2.5)]
    root = tempfile.mkdtemp(prefix="audit-usage-read-pricing-")
    try:
        proj = os.path.join(root, "proj")
        for d in (".git", os.path.join(".claude", "usage"),
                  os.path.join("docs", "audit")):
            os.makedirs(os.path.join(proj, d))
        manifest = {"meta": {"version": 2, "repo": "x"},
                    "phases": [{"id": "P1", "title": "P", "status": "pending",
                                "tasks": [{"id": t, "title": t, "status": "done"}
                                          for t in ("T1", "T2")]}]}
        with open(os.path.join(proj, "docs", "audit", "audit-plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(manifest, fh)
        with open(os.path.join(proj, ".claude", "usage", "2026-09.jsonl"), "w",
                  encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")

        code, out, err = _cp_run_main(["--json", "--project-dir", proj])
        try:
            payload = json.loads(out)
        except ValueError:
            payload = {}
        total = (payload.get("totals") or {}).get("costUSD")
        by_task = dict((k, v.get("costUSD"))
                       for k, v in (payload.get("byTask") or {}).items())
        check("ua1 /audit:usage --json totals over a ledger priced at write by "
              "another table are the resolved table's figure (17.5), not the "
              "stored 92.5: code=%r total=%r err=%r" % (code, total, err[-300:]),
              code == 0 and isinstance(total, float)
              and abs(total - 17.5) < 1e-9)
        check("ua2 ...and so is its cost per task: %r" % (by_task,),
              set(by_task) == {"T1", "T2"}
              and abs(by_task["T1"] - 7.5) < 1e-9
              and abs(by_task["T2"] - 10.0) < 1e-9)
        phrase = payload.get("rateBasis") or ""
        check("ua3 ...and its rate phrase counts the row priced when written, "
              "with the count as data beside it: %r %r"
              % (phrase, payload.get("pricingBasis")),
              "1 row(s) keep the cost stored when written" in phrase
              and (payload.get("pricingBasis") or {}).get("pricedWhenWritten")
              == 1)

        code_t, text, err_t = _cp_run_main(["--project-dir", proj,
                                            "--color", "never"])
        line = [ln for ln in text.splitlines() if "costs priced at" in ln]
        check("ua4 the text dashboard prints the same total and the same "
              "count: code=%r head=%r basis=%r err=%r"
              % (code_t, text.splitlines()[2:3], line, err_t[-300:]),
              code_t == 0 and ("~%s equiv" % M.fmt_cost(17.5)) in text
              and ("~%s equiv" % M.fmt_cost(92.5)) not in text
              and len(line) == 1
              and "1 row(s) keep the cost stored when written" in line[0])
        check("ua5 (two rows priced again, none stamped) the --json phrase "
              "and the dashboard line state that mix, with the counts as "
              "data: %r %r" % (phrase, payload.get("pricingBasis")),
              "; 0 row(s) at the rate stamped when written, 2 priced again "
              "at the rate in effect on their date" in phrase
              and (payload.get("pricingBasis") or {}).get("readPriced") == 2
              and (payload.get("pricingBasis") or {}).get("stamped") == 0
              and len(line) == 1 and "2 priced again" in line[0])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _session_place_cases(check):
    """/audit:usage places a row the meter left unattributed on the task whose
    `sessions[]` names its session, and places it before the filters run."""
    import shutil
    import tempfile
    root = tempfile.mkdtemp(prefix="audit-usage-session-place-")
    try:
        for d in (".git", os.path.join(".claude", "usage"),
                  os.path.join("docs", "audit")):
            os.makedirs(os.path.join(root, d))
        manifest = {"meta": {"version": 2, "repo": "x"}, "phases": [
            {"id": "P1", "title": "P", "status": "pending", "tasks": [
                {"id": "P1.1", "title": "T", "status": "done",
                 "sessions": [{"sessionId": "s-ran"}]}]}]}
        with open(os.path.join(root, "docs", "audit", "audit-plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(manifest, fh)
        with open(os.path.join(root, ".claude", "usage", "2026-09.jsonl"), "w",
                  encoding="utf-8") as fh:
            for sid in ("s-ran", "s-other"):
                fh.write(json.dumps(
                    {"ts": "2026-09-01T10", "sessionId": sid, "msgs": 1,
                     "model": "claude-opus-5", "attr": "unattributed",
                     "in": 10}) + "\n")
        code, out, err = _cp_run_main(["--json", "--project-dir", root,
                                       "--task", "P1.1"])
        try:
            payload = json.loads(out)
        except ValueError:
            payload = {}
        check("sp1 --task selects the unattributed row of a session the plan "
              "records for that task, and not another session's: code=%r "
              "byTask=%r err=%r" % (code, payload.get("byTask"), err[-300:]),
              code == 0 and sorted(payload.get("byTask") or {}) == ["P1.1"]
              and payload["totals"]["in"] == 10)
    finally:
        shutil.rmtree(root, ignore_errors=True)


# --- placing sessions run by plugin 3.6-3.9 (ps) ---------------------------------
def _ps_stream(sessions, name, events):
    with open(os.path.join(sessions, name), "w", encoding="utf-8") as fh:
        for event in events:
            fh.write(json.dumps(event) + "\n")


def _ps_ledger_rows(path):
    with open(path, "r", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _place_sessions_cases(check):
    """`--place-sessions` places the unattributed rows of a session a 3.9-format
    stream names on that stream's task, once, and names every stream it could
    not place with the reason; a session the journal already claims is left to
    the journal."""
    import shutil
    import tempfile
    root = tempfile.mkdtemp(prefix="audit-usage-place-sessions-")
    try:
        sessions = os.path.join(root, ".claude", "state", "sessions")
        for d in (".git", os.path.join(".claude", "usage"),
                  os.path.join("docs", "audit"), sessions):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        with open(os.path.join(root, "docs", "audit", "audit-plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"meta": {"version": 2, "repo": "x"}, "phases": [
                {"id": "P1", "title": "P", "status": "done", "tasks": [
                    {"id": "P1.2", "title": "T", "status": "done",
                     "sessions": [{"sessionId": "S-twice"}]},
                    {"id": "P1.3", "title": "T", "status": "done",
                     "sessions": [{"sessionId": "S-twice"}]}]}]}, fh)
        # The 3.9 stream name: <task>.<role>.<stamp>.<pid>.jsonl.
        _ps_stream(sessions, "P1.2.writer.20261001T100000Z.4242.jsonl",
                   [{"type": "system", "subtype": "init", "session_id": "S"},
                    {"type": "result", "session_id": "S"}])
        _ps_stream(sessions, "P9.9.writer.20261001T110000Z.4243.jsonl",
                   [{"type": "result", "session_id": "S-orphan"}])
        _ps_stream(sessions, "P1.3.reviewer.20261001T120000Z.4244.jsonl",
                   [{"type": "system", "subtype": "init"}])
        _ps_stream(sessions, "P1.2.writer.20261001T130000Z.4245.jsonl",
                   [{"type": "result", "session_id": "S-journal"}])
        _ps_stream(sessions, "P1.2.writer.20261001T140000Z.4246.jsonl",
                   [{"type": "result", "session_id": "S-twice"}])
        _ps_stream(sessions, "P1.3.writer.20261001T150000Z.4247.jsonl",
                   [{"type": "result", "session_id": "S-nots"}])
        wrote = _journal_io.append_event(
            root, _journal_io.SESSION_RAN_ACTION, {"taskId": "P1.3"},
            {"session": "S-journal"})[0]
        # A row with no stamp has no month; it sits in a file of its own, which
        # no placement rewrites, so its bytes are the witness it was left alone.
        loose = os.path.join(root, ".claude", "usage", "2026-09.jsonl")
        with open(loose, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(
                {"sessionId": "S-nots", "msgs": 1, "model": "claude-opus-5",
                 "attr": "unattributed", "in": 0, "out": 5, "cacheW5m": 0,
                 "cacheW1h": 0, "cacheR": 0}) + "\n")
        month = os.path.join(root, ".claude", "usage", "2026-10.jsonl")
        with open(month, "w", encoding="utf-8") as fh:
            for sid, out_tok in (("S", 1000), ("S", 500), ("S-orphan", 70),
                                 ("S-other", 30), ("S-journal", 9),
                                 ("S-twice", 11)):
                fh.write(json.dumps(
                    {"ts": "2026-10-01T10", "sessionId": sid, "msgs": 1,
                     "model": "claude-opus-5", "attr": "unattributed", "in": 0,
                     "out": out_tok, "cacheW5m": 0, "cacheW1h": 0,
                     "cacheR": 0}) + "\n")
        argv = ["--project-dir", root, "--place-sessions"]
        code, out, err = _cp_run_main(argv)
        rows = _ps_ledger_rows(month)
        by_sid = {}
        for row in rows:
            by_sid.setdefault(row.get("sessionId"), []).append(row)
        mine = by_sid.get("S") or []
        p12 = [ln for ln in out.splitlines() if ln.strip().startswith("P1.2 ")]
        check("ps1 a 3.9-format stream for P1.2 places its session's "
              "unattributed rows on P1.2 (attr session) and prints one line "
              "naming P1.2 with its sessions, rows and tokens: code=%r rows=%r "
              "out=%r err=%r" % (code, mine, out, err[-300:]),
              code == 0 and wrote and len(mine) == 2
              and all(r.get("taskId") == "P1.2" and r.get("phaseId") == "P1"
                      and r.get("attr") == "session" for r in mine)
              and len(p12) == 1
              and "1 session(s), 2 row(s), %s tokens" % (M.fmt_tokens(1500),)
              in p12[0])
        with open(month, "rb") as fh:
            before = fh.read()
        code2, out2, err2 = _cp_run_main(argv)
        with open(month, "rb") as fh:
            after = fh.read()
        check("ps2 a second run places nothing, says so, and leaves the "
              "ledger's bytes as they were: code=%r out=%r err=%r"
              % (code2, out2, err2[-300:]),
              code2 == 0 and "placed nothing" in out2 and before == after
              and not [ln for ln in out2.splitlines()
                       if ln.strip().startswith("P1.2 ")])
        orphan = [ln for ln in out.splitlines() if "P9.9.writer." in ln]
        no_id = [ln for ln in out.splitlines() if "P1.3.reviewer." in ln]
        check("ps3 a stream naming a task the plan does not hold and one with "
              "no session_id are each named with their reason, and their rows "
              "stay unattributed: orphan=%r no_id=%r rows=%r"
              % (orphan, no_id, by_sid),
              len(orphan) == 1 and M.NOT_IN_PLAN in orphan[0]
              and len(no_id) == 1 and M.NO_SESSION_ID in no_id[0]
              and all(r.get("attr") == "unattributed" and "taskId" not in r
                      for sid in ("S-orphan", "S-other")
                      for r in by_sid.get(sid) or [None]))
        journal_rows = by_sid.get("S-journal") or []
        check("ps4 a session the journal already claims is skipped: its row is "
              "not rewritten and the skip is said: rows=%r out=%r"
              % (journal_rows, out),
              len(journal_rows) == 1
              and journal_rows[0].get("attr") == "unattributed"
              and "taskId" not in journal_rows[0]
              and "skipped 1 stream(s)" in out)
        twice = by_sid.get("S-twice") or []
        twice_lines = [ln for ln in out.splitlines() if ".4246.jsonl" in ln]
        check("ps5 a session two tasks claim in the plan and one stream names "
              "is left unplaced and reported as claimed twice, naming both "
              "places: rows=%r lines=%r" % (twice, twice_lines),
              len(twice) == 1 and twice[0].get("attr") == "unattributed"
              and "taskId" not in twice[0] and len(twice_lines) == 1
              and "%s (P1.2, P1.3)" % (M.CLAIMED_TWICE,) in twice_lines[0])
        nots_lines = [ln for ln in out.splitlines() if ".4247.jsonl" in ln]
        check("ps6 a stream whose session's rows carry no timestamp is named "
              "with that reason rather than reported as nothing left to "
              "place: lines=%r out=%r" % (nots_lines, out),
              len(nots_lines) == 1 and M.NO_TIMESTAMP in nots_lines[0]
              and "(1 row(s))" in nots_lines[0]
              and "left to place" not in out)
    finally:
        shutil.rmtree(root, ignore_errors=True)


# --- one price table per project, whichever surface asks (cp) ------------------
def _cp_run_main(argv):
    """`main(argv)` -> (exit code, stdout text, stderr text). An exception is
    returned as the code so a case reads it as a failure rather than aborting."""
    import contextlib
    import io as _io
    out, err = _io.StringIO(), _io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = M.main(argv)
    except Exception as exc:  # noqa: BLE001 - surfaced as the case's detail
        code = "raised %r" % (exc,)
    return code, out.getvalue(), err.getvalue()


def _config_only_pricing_cases(check):
    """/audit:usage prices a project whose only table is in its config file the
    way the report prices it: the config's rows laid over the shipped table.

    Sonnet is the cheaper model in the shipped table and the costlier one in this
    fixture's config, so the direction of the routing advice says which table
    priced it - a CLI still reading the shipped table recommends the opposite
    move, and a backfill still reading it writes a different costUSD."""
    import shutil
    import tempfile
    rl = _loader.load_script("_usage_load.py", modname="cp_usage_load")
    expensive_sonnet = {"in": 300.0, "out": 1500.0, "cacheW5m": 375.0,
                        "cacheW1h": 600.0, "cacheR": 30.0}
    root = tempfile.mkdtemp(prefix="audit-usage-config-pricing-")
    try:
        proj = os.path.join(root, "proj")
        for d in (".git", os.path.join(".claude", "usage"),
                  os.path.join("docs", "audit")):
            os.makedirs(os.path.join(proj, d))
        tasks, rows = [], []
        for i in range(3):
            for model, tid in (("claude-opus-5", "O%d" % i),
                               ("claude-sonnet-5", "S%d" % i)):
                tasks.append({"id": tid, "title": tid, "status": "done",
                              "risk": "high", "attempts": 1})
                rows.append({"ts": "2026-07-01T03", "sessionId": "s1",
                             "model": model, "taskId": tid, "phaseId": "P9",
                             "attr": "task", "msgs": 1, "in": 10000,
                             "out": 200000, "cacheW5m": 0, "cacheW1h": 0,
                             "cacheR": 0, "costUSD": 1.0})
        manifest = {"meta": {"version": 2, "repo": "x",
                             "usage": {"pricingAsOf": "2026-07-01"}},
                    "phases": [{"id": "P9", "title": "P", "status": "pending",
                                "tasks": tasks}]}
        mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh)
        with open(os.path.join(proj, ".claude", "usage", "2026-07.jsonl"),
                  "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
        with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"usage": {"pricing":
                                 {"claude-sonnet-5": expensive_sonnet}}}, fh)

        report = rl.load_usage(manifest, mpath, proj) or {}
        code, out, err = _cp_run_main(["--json", "--project-dir", proj])
        try:
            payload = json.loads(out)
        except ValueError:
            payload = {}
        cli_routing = payload.get("routing") or {}
        advice = cli_routing.get("advice") or [{}]
        check("cp1 /audit:usage --json routing on a project whose only table is "
              "its config's prices sonnet at the CONFIG's rate - the advice "
              "moves off sonnet, which the shipped table (sonnet cheaper) "
              "cannot produce: code=%r advice=%r err=%r"
              % (code, advice[:1], err[-300:]),
              code == 0 and advice[0].get("from") == "claude-sonnet-5"
              and advice[0].get("to") == "claude-opus-5")
        check("cp2 ...and it is the report's routing, figure for figure, for "
              "the same project: cli=%r report=%r"
              % (cli_routing.get("advice"),
                 (report.get("routing") or {}).get("advice")),
              bool(cli_routing) and cli_routing == report.get("routing"))
        # The allow twin: a project with no config table still gets the shipped
        # table's advice, so cp1 is not passing on a CLI that always inverts.
        os.remove(os.path.join(proj, ".claude", "audit.config.json"))
        code_s, out_s, _err_s = _cp_run_main(["--json", "--project-dir", proj])
        try:
            shipped = (json.loads(out_s).get("routing") or {}).get("advice")
        except ValueError:
            shipped = None
        check("cp3 ...while the same project with no config table is priced "
              "at the shipped table and is advised the other way: %r"
              % (shipped,),
              code_s == 0 and bool(shipped)
              and shipped[0].get("from") == "claude-opus-5")
        with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"usage": {"pricing":
                                 {"claude-sonnet-5": expensive_sonnet}}}, fh)

        code_t, text, err_t = _cp_run_main(["--project-dir", proj,
                                            "--color", "never"])
        check("cp4 the text dashboard's advice is priced the same way: %r"
              % ((text.split("WHAT THE EVIDENCE SUPPORTS") + [""])[1][:160],),
              code_t == 0
              and "high work is running on claude-sonnet-5" in text
              and "high work is running on claude-opus-5" not in text)

        # --backfill writes costUSD at write time, and that stored figure is
        # what a row the read-time pricing cannot price again falls back on.
        tdir = os.path.join(root, "transcripts")
        os.makedirs(tdir)
        with open(os.path.join(tdir, "sess-bf.jsonl"), "w",
                  encoding="utf-8") as fh:
            fh.write(json.dumps({
                "type": "assistant", "timestamp": "2026-08-06T07:20:10Z",
                "message": {"id": "msg-bf", "model": "claude-sonnet-5",
                            "usage": {"input_tokens": 1000,
                                      "output_tokens": 2000,
                                      "cache_creation_input_tokens": 0,
                                      "cache_read_input_tokens": 0}}}) + "\n")
        code_b, _out_b, err_b = _cp_run_main([
            "--backfill", "--project-dir", proj, "--transcript-dir", tdir,
            "--author-mode", "none"])
        bf = [r for r in M.ul.read_ledger(os.path.join(proj, ".claude", "usage"))
              if r.get("sessionId") == "sess-bf"]
        want = round((1000 * 300.0 + 2000 * 1500.0) / 1000000.0, 6)
        got = [r.get("costUSD") for r in bf]
        check("cp5 --backfill prices a config-only project's rows at the "
              "config's rate (%r), not the shipped one: code=%r got=%r err=%r"
              % (want, code_b, got, err_b[-300:]),
              code_b == 0 and got == [want])
    finally:
        shutil.rmtree(root, ignore_errors=True)


# --- the CLI figure is compared with whole sessions only (cl) -------------------
def _cli_cost_like_with_like_cases(check):
    """The CLI's cost-state is a session's CUMULATIVE figure; a ledger window is a
    slice of it. The dashboard may print them side by side only when the ledger
    side is the whole session, and says what the CLI side counts that a
    transcript never records.

    The fixture is one session spread over two days, so `--since` between them
    keeps one of its two rows: the slice (3.0) and the whole (8.0) differ, and
    the CLI's cumulative figure (50.0) differs from both."""
    import shutil
    import tempfile
    root = tempfile.mkdtemp(prefix="audit-usage-cli-like-")
    try:
        proj = os.path.join(root, "proj")
        ledger = os.path.join(proj, ".claude", "usage")
        for d in (".git", os.path.join(".claude", "usage"),
                  os.path.join("docs", "audit")):
            os.makedirs(os.path.join(proj, d))
        manifest = {"meta": {"version": 2, "repo": "x"},
                    "phases": [{"id": "P1", "title": "P", "status": "pending",
                                "tasks": [{"id": "T1", "title": "t",
                                           "status": "done"}]}]}
        with open(os.path.join(proj, "docs", "audit", "audit-plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(manifest, fh)
        with open(os.path.join(ledger, "2026-09.jsonl"), "w",
                  encoding="utf-8") as fh:
            for day, out_tok in (("2026-09-01T10", 1000000),
                                 ("2026-09-03T10", 600000)):
                fh.write(json.dumps({
                    "ts": day, "sessionId": "s-long", "model": "claude-opus-5",
                    "taskId": "T1", "phaseId": "P1", "attr": "task", "msgs": 1,
                    "in": 0, "out": out_tok, "cacheW5m": 0, "cacheW1h": 0,
                    "cacheR": 0}) + "\n")
        _ul.save_cursor(ledger, "s-long", {"cliCost": {
            "totalCostUSD": 50.0, "perModel": {"claude-opus-5": 50.0},
            "hasUnknownModelCost": False}})

        def _run(extra):
            return _cp_run_main(["--project-dir", proj, "--color", "never"]
                                + extra)

        _code_j, out_j, _err_j = _cp_run_main(["--json", "--project-dir", proj])
        _code_s, out_s, _err_s = _cp_run_main(
            ["--json", "--project-dir", proj, "--since", "2026-09-02"])
        try:
            whole = json.loads(out_j)["totals"]["costUSD"]
            sliced = json.loads(out_s)["totals"]["costUSD"]
        except (ValueError, KeyError):
            whole = sliced = None
        code_u, text_u, err_u = _run([])
        code_f, text_f, err_f = _run(["--since", "2026-09-02"])
        code_a, text_a, err_a = _run(["--by", "attr", "--since", "2026-09-02"])
        note = _ul.CLI_COST_UNRECORDED if hasattr(
            _ul, "CLI_COST_UNRECORDED") else "<no constant>"
        withheld = [ln for ln in text_f.splitlines() if "withheld" in ln]
        check("under --since the CLI-vs-plugin line is withheld with its reason "
              "printed, and without a filter it compares whole-session ledger "
              "rows against the CLI figure, labelling the CLI side as including "
              "requests no transcript entry records",
              (whole is not None and sliced is not None and whole != sliced
               and code_u == 0 and code_f == 0 and code_a == 0)
              # unfiltered: the whole session's plugin figure beside the CLI's
              and "CLI vs plugin cost" in text_u
              and ("CLI %s" % M.fmt_cost(50.0)) in text_u
              and ("plugin %s" % M.fmt_cost(whole)) in text_u
              and note in text_u
              # filtered: no figure from either side of the comparison, and the
              # reason names the flag that narrowed the view
              and len(withheld) == 1 and "--since" in withheld[0]
              and ("CLI %s" % M.fmt_cost(50.0)) not in text_f
              and ("plugin %s" % M.fmt_cost(sliced)) not in text_f
              and "session s-long" not in text_f
              # the repro's own shape: a grouped table under --since
              and "withheld" in text_a
              and ("CLI %s" % M.fmt_cost(50.0)) not in text_a,
              "whole=%r sliced=%r\nunfiltered:\n%s\n--since:\n%s\n--by attr:"
              "\n%s\nerr=%r" % (whole, sliced, text_u[:900], text_f[:900],
                                 text_a[:900], (err_u + err_f + err_a)[-300:]))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # --- the session-record column on --by phase -------------------------------
    root = tempfile.mkdtemp(prefix="audit-usage-sc-")
    try:
        proj = os.path.join(root, "proj")
        ledger = os.path.join(proj, ".claude", "usage")
        for d in (".git", os.path.join(".claude", "usage"),
                  os.path.join("docs", "audit")):
            os.makedirs(os.path.join(proj, d))
        with open(os.path.join(proj, "docs", "audit", "audit-plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"meta": {"version": 2, "repo": "x"},
                       "phases": [{"id": pid, "title": "t", "status": "pending",
                                   "tasks": [{"id": pid + ".1", "title": "t",
                                              "status": "done"}]}
                                  for pid in ("P1", "P2", "P3")]}, fh)
        with open(os.path.join(ledger, "2026-09.jsonl"), "w",
                  encoding="utf-8") as fh:
            for pid, out_tok in (("P1", 3000), ("P2", 2000), ("P3", 1000)):
                fh.write(json.dumps({
                    "ts": "2026-09-01T10", "sessionId": "ledger-" + pid,
                    "model": "claude-opus-5", "taskId": pid + ".1",
                    "phaseId": pid, "attr": "task", "msgs": 1, "in": 0,
                    "out": out_tok, "cacheW5m": 0, "cacheW1h": 0,
                    "cacheR": 0}) + "\n")
        wrote = []
        for ids, session, cost in (({"taskId": "P1.1"}, "w", 1.33),
                                   ({"taskId": "P1.1"}, "w", 2.10),
                                   ({"phaseId": "P1"}, "review", 0.50),
                                   ({"taskId": "P2.1"}, "killed", None)):
            details = {"session": session}
            if cost is not None:
                details["costUsd"] = cost
            wrote.append(_journal_io.append_event(
                proj, _journal_io.SESSION_RAN_ACTION, ids, details)[0])
        argv = ["--project-dir", proj, "--color", "never", "--by"]
        code, text, err = _cp_run_main(argv + ["phase"])
        lines = text.splitlines()
        head = [ln for ln in lines if ln.lstrip().startswith("PHASE")]
        cells = dict((ln.split()[0], ln.split()[-1]) for ln in lines
                     if ln.split()[:1] and ln.split()[0] in ("P1", "P2", "P3"))
        check("sr1 --by phase carries a session-record column: a resumed "
              "session once by its last row plus the phase's own session, "
              "unknown where a last row holds no cost, a dash where no session "
              "is recorded",
              all(wrote) and code == 0 and len(head) == 1
              and head[0].rstrip().endswith("session record")
              and cells == {"P1": M.fmt_cost(2.60), "P2": "unknown", "P3": "-"}
              and M.fmt_cost(3.93) not in text,
              "wrote=%r cells=%r\n%s\n%s" % (wrote, cells, text, err[-300:]))
        said = [ln for ln in lines if "no recorded cost" in ln]
        check("sr2 ...and only the unknown phase is explained under the table",
              len(said) == 1 and "P2" in said[0], text)
        code_n, hidden, _e = _cp_run_main(argv + ["phase", "--no-cost"])
        code_m, models, _e = _cp_run_main(argv + ["model"])
        check("sr3 --no-cost and another grouping carry no such column",
              code_n == 0 and code_m == 0
              and "session record" not in hidden + models, hidden + models)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_audit_usage.py --selftest\n")
    raise SystemExit(2)
