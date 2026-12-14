#!/usr/bin/env python3
"""
The cases for `_panel_usage.py` - the Usage tab's facts, the one manifest read
per request, and the single key list both of its branches return.

Moved out of `test__panel_state.py` at U3.1, with the code it covers. `M` is the
module under test; see `test__cli_fmt.py` for why that prefix and not a
`from ... import` list.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _manifest_io as _mio                        # noqa: E402  (as the module imports it)
import _panel_paths as _paths                     # noqa: E402  (the shared base)
import _panel_usage as M            # noqa: E402
import _loader                                     # noqa: E402


# --- cases --------------------------------------------------------------------
def _cases(check):
    import pathlib                                 # noqa: F401  (used by moved cases)
    import shutil
    import tempfile

    _src = _harness.module_source(M)

    def _atomic_write_json(path, obj):
        """The selftest's own fixture writer -- straight through `_manifest_io`,
        the implementation panel-server's `_atomic_write_json` delegates to."""
        _mio.atomic_write_json(path, obj, indent=2)

    tmp = tempfile.mkdtemp(prefix="panel-usage-selftest-")
    proj = os.path.join(tmp, "proj")
    os.makedirs(os.path.join(proj, ".claude"), exist_ok=True)
    _atomic_write_json(_paths._config_path(proj), {"trivialLineThreshold": 40})
    mpath = _paths._manifest_path(proj, _paths.read_config(proj))
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    _atomic_write_json(mpath, {
        "meta": {"version": 2, "reviewSkill": None},
        "phases": [{"id": "P1", "title": "P", "status": "pending",
                    "review": {"model": "sonnet"},
                    "tasks": [{"id": "P1.1", "title": "T", "status": "pending"},
                              {"id": "P1.2", "title": "T2", "status": "pending"}]}]})

    u = M.usage_state(proj)
    check("usage_state on a project with no ledger is empty, not an error",
          u["facts"] == [] and u["totalRows"] == 0 and "ledgerDir" in u)
    led = os.path.join(proj, ".claude", "usage")
    os.makedirs(led, exist_ok=True)
    with open(os.path.join(led, "2026-08.jsonl"), "w", encoding="utf-8") as fh:
        for i, (model, author) in enumerate(
                (("claude-opus-5", "a@x.io"), ("claude-haiku-4-5", "b@x.io"))):
            fh.write(json.dumps({
                "ts": "2026-08-0%dT1%d" % (i + 1, i), "sessionId": "s%d" % i,
                "phaseId": "P1", "taskId": "P1.%d" % (i + 1), "attr": "task",
                "model": model, "author": author, "agentType": "audit-executor",
                "msgs": 2, "in": 5, "out": 100, "cacheW5m": 0, "cacheW1h": 0,
                "cacheR": 50, "costUSD": 0.25}) + "\n")
        fh.write("{ torn line\n")
    u = M.usage_state(proj)
    check("usage_state reads the ledger into positional facts",
          len(u["facts"]) == 2 and u["fields"][0] == "ts"
          and len(u["facts"][0]) == len(u["fields"]))
    check("usage_state tolerates a torn ledger line", u["totalRows"] == 2)
    _ul = M._load("usage_ledger_for_plan_start", "usage_ledger.py")
    _started = {"phases": [{"id": "P1", "tasks": [
        {"id": "P1.1", "startedAt": "2026-08-03T10:00:00Z"},
        {"id": "P1.2", "startedAt": "2026-08-02T23:00:00Z"}]}]}
    check("usage_state ships the plan's first task start as a day (planStart), "
          "computed by the report's own rule, and None where no task records "
          "one - the client names a first-run backfill from it and never "
          "recomputes it",
          M._plan_start(_ul, _started) == "2026-08-02"
          and M._plan_start(_ul, _started)
          == _loader.load_script("_usage_load.py", modname="usage_load_x")
          .plan_start(_started, _ul)
          and u["planStart"] is None
          and M.usage_state(os.path.join(tmp, "no-such-proj"))["planStart"]
          is None, u["planStart"])
    _lp = _loader.load_script("_usage_load.py", modname="usage_load_x")
    # An offset startedAt: 23:00 at -05:00 is 04:00 UTC the NEXT day.
    _offset = {"phases": [{"id": "P1", "tasks": [
        {"id": "P1.1", "startedAt": "2026-08-02T23:00:00-05:00"}]}]}
    check("an offset startedAt is placed on the same UTC day by the panel "
          "and the report",
          M._plan_start(_ul, _offset) == "2026-08-03"
          and M._plan_start(_ul, _offset) == _lp.plan_start(_offset, _ul),
          M._plan_start(_ul, _offset))
    # A repeated id is one task whose LAST row counts; an id-less task is none.
    _dup = {"phases": [{"id": "P1", "tasks": [
        {"id": "P1.1", "startedAt": "2026-08-01T10:00:00Z"},
        {"startedAt": "2026-07-01T10:00:00Z"},
        {"id": "P1.1", "startedAt": "2026-08-05T10:00:00Z"}]}]}
    check("a duplicate task id is read the same way by the panel and the "
          "report (last wins, an id-less task is not counted)",
          M._plan_start(_ul, _dup) == "2026-08-05"
          and M._plan_start(_ul, _dup) == _lp.plan_start(_dup, _ul),
          M._plan_start(_ul, _dup))
    check("usage_state carries phase titles for labelling",
          isinstance(u["phaseTitles"], dict))
    check("usage_state does not roll up a small ledger", u["rolled"] is False)
    # The column set by NAME, so a column added later is a deliberate edit
    # here, and every fact has exactly those columns and nothing else.
    check("usage facts carry no prompt content — only dimensions and counts",
          list(u["fields"]) == ["ts", "phase", "task", "model", "author",
                                "agent", "attr", "tokens", "cost", "msgs",
                                "unpriced", "basis"]
          and all(len(f) == len(u["fields"]) for f in u["facts"]))
    # --- one manifest read per /api/usage ---------------------------------------
    # The payload answers five questions about ONE document (titles/taskMeta/
    # budgets, routingAdvice, monthlyPlan, phaseAreas, areaOwners) and each used to
    # re-read it — on a sharded plan that is 1 index + 1 file per phase, per
    # question. COUNTED rather than asserted-present: a source pin cannot tell one
    # call from five, which is exactly the regression this guards.
    _lms_calls = [0]
    _real_lms = _mio.load_manifest_safe

    def _counting_lms(path):
        _lms_calls[0] += 1
        return _real_lms(path)

    _mio.load_manifest_safe = _counting_lms
    try:
        _hoisted = M.usage_state(proj)
    finally:
        _mio.load_manifest_safe = _real_lms
    check("usage_state reads the manifest exactly ONCE for all five of its "
          "manifest-derived fields (each used to re-read it)",
          _lms_calls[0] == 1)
    check("counting the reads did not change the payload",
          _hoisted == u)

    # --- gateCatches: independent of the usage ledger above, from the EVIDENCE one
    check("usage_state carries gateCatches even before any evidence is written "
          "- absent evidence reads as an empty list, never a missing key",
          M.usage_state(os.path.join(tmp, "no-evidence-proj")).get("gateCatches")
          == {"catches": [], "readError": None})
    evdir = os.path.join(os.path.dirname(mpath), "evidence")
    os.makedirs(evdir, exist_ok=True)
    with open(os.path.join(evdir, "2026-08.jsonl"), "w", encoding="utf-8") as fh:
        for run_id, exit_code in (("g1", 0), ("g2", 1)):
            fh.write(json.dumps({
                "ts": "2026-08-01T00:00:00Z", "runId": run_id,
                "steps": [{"name": "lint", "exit": exit_code,
                           "durationMs": 1000}]}) + "\n")
    ug = M.usage_state(proj)
    _gc = dict((g["name"], g) for g in ug["gateCatches"]["catches"])
    check("usage_state's gateCatches folds the EVIDENCE ledger's own tally, "
          "not a second reading of it: %r" % (ug.get("gateCatches"),),
          ug["gateCatches"]["readError"] is None
          and _gc.get("lint", {}).get("ran") == 2
          and _gc.get("lint", {}).get("failed") == 1
          and _gc.get("lint", {}).get("costMs") == 2000)
    # An unreadable evidence ledger is NOT a project with no gate history.
    _real_rr = M._evidence_io.read_rows
    def _boom(*_a, **_k):
        raise OSError("ledger dir vanished")
    M._evidence_io.read_rows = _boom
    try:
        _raised = M.usage_state(proj)["gateCatches"]
    finally:
        M._evidence_io.read_rows = _real_rr
    check("a read that raises ships readError and no catches: %r" % (_raised,),
          _raised["catches"] == []
          and isinstance(_raised["readError"], dict)
          and "ledger dir vanished" in _raised["readError"]["error"]
          and _raised["readError"]["basis"]
          == M._manifest_vocab.LEDGER_READ_FAILED % "ledger dir vanished")
    _bad = os.path.join(tmp, "bad-ledger")
    os.makedirs(os.path.join(_bad, ".claude"), exist_ok=True)
    _atomic_write_json(_paths._config_path(_bad), {"trivialLineThreshold": 40})
    _atomic_write_json(os.path.join(_bad, "docs", "audit", "audit-plan.json"),
                       _mio.load_manifest_safe(mpath))
    _bev = os.path.join(_bad, "docs", "audit", "evidence")
    os.makedirs(_bev, exist_ok=True)
    with open(os.path.join(_bev, "2026-08.jsonl"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": "2026-08-01T00:00:00Z", "runId": "g1",
                             "steps": [{"name": "lint", "exit": 0,
                                        "durationMs": 1}]}) + "\n")
        fh.write("{this line is not json}\n")
        fh.write(json.dumps({"ts": "2026-08-02T00:00:00Z", "runId": "g2",
                             "steps": [{"name": "lint", "exit": 1,
                                        "durationMs": 1}]}) + "\n")
    _undec = M._gate_catches_payload(_bad, M.read_config(_bad))
    check("a ledger with an unparseable line ships readError and no catches: %r"
          % (_undec,),
          _undec["catches"] == [] and _undec["readError"] is not None)
    _empty = os.path.join(tmp, "empty-ledger")
    os.makedirs(os.path.join(_empty, ".claude"), exist_ok=True)
    _empty_gc = M._gate_catches_payload(_empty, M.read_config(_empty))
    check("an empty ledger ships no catches and no error: %r" % (_empty_gc,),
          _empty_gc == {"catches": [], "readError": None})
    # The other direction, and the one that looks vacuous: "read once" must mean
    # once PER REQUEST, not once per process. A manifest memoized across requests
    # would satisfy the count above and then serve a stale plan forever — the
    # `_VIEWER_CACHE` failure — so edit the plan on disk and require the next
    # response to carry it.
    _m_before = _mio.load_manifest_safe(mpath)
    try:
        _m_edited = json.loads(json.dumps(_m_before))
        _m_edited["phases"][0]["title"] = "Retitled between requests"
        _atomic_write_json(mpath, _m_edited)
        check("the single read is per REQUEST — a plan edited between two calls "
              "shows up in the second",
              M.usage_state(proj)["phaseTitles"].get("P1")
              == "Retitled between requests")
    finally:
        _atomic_write_json(mpath, _m_before)
    check("...and restoring the plan restores the payload",
          M.usage_state(proj)["phaseTitles"].get("P1") == "P")

    _saved = M._MAX_FACTS
    try:
        M._MAX_FACTS = 1
        ru = M.usage_state(proj)
        check("oversized ledger rolls hourly facts up to daily, and says so",
              ru["rolled"] is True and all(len(f[0]) == 10 for f in ru["facts"]))
    finally:
        M._MAX_FACTS = _saved
    _cfg_path = os.path.join(proj, ".claude", "audit.config.json")
    _prev_cfg = (open(_cfg_path, encoding="utf-8").read()
                 if os.path.isfile(_cfg_path) else None)
    try:
        with open(_cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"usage": {"enabled": False, "showCost": False}}, fh)
        du = M.usage_state(proj)
        check("usage_state reports metering off so the tab can explain itself",
              du["enabled"] is False and du["showCost"] is False)
        # No panel script read the declared-or-default flag this payload used
        # to serve beside the date: the tab words its basis from `rateBasis`
        # and offers the Settings link off `pricingBasis`. A key with no
        # reader is a claim nobody checks, so it is gone from both branches.
        check("pa0 the payload serves no declared-date flag beside the date - "
              "no panel script reads one: %r" % (sorted(du),),
              not [k for k in du if k.startswith("pricingAsOf")
                   and k != "pricingAsOf"])
        # The tab dates its costs from `pricingBasis.asOf`, the resolver's
        # answer for the table that priced them. A second date taken off the
        # MERGED config is the shipped default whenever the project set none,
        # beside a table it may not have priced - and no panel script read it.
        # Declared and padded, so a payload that still trims and serves the
        # config's copy is caught as well as one serving it as typed. A
        # populated payload is asked, and so is `_usage_shape()`, which every
        # branch is built from.
        with open(_cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"usage": {"pricingAsOf": " 2026-01-02 "}}, fh)
        _pa_full = M.usage_state(proj)
        check("pa4 the usage payload carries no `pricingAsOf` of the merged "
              "config's - the date beside a cost is `pricingBasis.asOf`: %r"
              % (sorted(k for k in _pa_full if "AsOf" in k),),
              "pricingAsOf" not in _pa_full
              and "pricingAsOf" not in M._usage_shape())
    finally:
        if _prev_cfg is None:
            os.remove(_cfg_path)
        else:
            with open(_cfg_path, "w", encoding="utf-8") as fh:
                fh.write(_prev_cfg)

    # --- monthlyPlan (C2): the Monthly card's server-shipped plan half ----------
    # The ledger half of that card is recomputed in the browser under the current
    # filters; the plan half cannot be (the client has no manifest), so it ships
    # here. Key parity first: the empty branch must carry every key the populated
    # branch returns — the pinned rule beside the empty dict — so a fresh install
    # reads {} and never undefined.
    _mp_empty = M.usage_state(os.path.join(tmp, "no-such-proj"))
    check("usage_state ships monthlyPlan in BOTH branches - {} on a repo with "
          "no ledger, never undefined",
          _mp_empty["facts"] == [] and "monthlyPlan" in _mp_empty
          and _mp_empty["monthlyPlan"] == {})
    with open(mpath, encoding="utf-8") as _fh:
        _orig_manifest = json.load(_fh)
    try:
        _atomic_write_json(mpath, {
            "meta": {"version": 2},
            "phases": [{"id": "P1", "title": "P", "status": "done",
                        "mergedAt": "2026-08-06T10:00:00Z",
                        "tasks": [{"id": "P1.1", "title": "T", "status": "done",
                                   "completedAt": "2026-08-03T10:00:00Z"}]}],
            "bugs": [{"id": "BUG-1", "status": "open",
                      "reportedAt": "2026-07-02T10:00:00Z", "taskId": "P1.1"}]})
        _mp = M.usage_state(proj)
        check("the populated branch derives monthlyPlan from the manifest "
              "through monthly_activity - completedAt/reportedAt/mergedAt "
              "buckets, bugsFixed via the linked done task",
              _mp["monthlyPlan"].get("2026-08", {}).get("tasksCompleted") == 1
              and _mp["monthlyPlan"].get("2026-08", {}).get("phasesMerged") == 1
              and _mp["monthlyPlan"].get("2026-07", {}).get("bugsReported") == 1
              and _mp["monthlyPlan"].get("2026-08", {}).get("bugsFixed") == 1)
    finally:
        _atomic_write_json(mpath, _orig_manifest)

    # --- phaseAreas (D4): the Usage tab's area filter join map ------------------
    # The client attributes spend to areas in a read-time join (row.phaseId ->
    # phase.area tags), so the map ships with the facts. Key parity again: BOTH
    # branches carry the key, and an untagged phase maps to [] rather than being
    # missing, so the client can tell "known phase, no tags" from "phase the
    # plan never heard of".
    check("usage_state ships phaseAreas in BOTH branches - {} on a repo with "
          "no ledger, never undefined",
          "phaseAreas" in _mp_empty and _mp_empty["phaseAreas"] == {})
    try:
        _atomic_write_json(mpath, {
            "meta": {"version": 2},
            "phases": [
                {"id": "P1", "title": "A", "status": "done",
                 "area": ["backend", "sec"], "tasks": []},
                {"id": "P2", "title": "B", "status": "pending", "tasks": []}]})
        check("the populated branch derives phaseAreas through _areas."
              "phase_tags - a multi-tag phase keeps every tag, an untagged "
              "phase maps to [], not missing",
              M.usage_state(proj).get("phaseAreas")
              == {"P1": ["backend", "sec"], "P2": []})
    finally:
        _atomic_write_json(mpath, _orig_manifest)

    # --- areaOwners (v0.34 D3): the advisory owner per registered area ----------
    # panel.js joins UF.author against these values for the person header's
    # "owns:" line and titles the area select options. Key parity again - the
    # sibling case beside phaseAreas', because a key in one branch only is an
    # `undefined` that ships on every fresh install.
    check("usage_state ships areaOwners in BOTH branches - {} on a repo with "
          "no ledger, never undefined",
          "areaOwners" in _mp_empty and _mp_empty["areaOwners"] == {})
    try:
        _atomic_write_json(mpath, {
            "meta": {"version": 2,
                     "areas": {"backend": {"root": "src",
                                           "owner": " jane@x.com "},
                               "sec": {"root": "sec", "owner": None},
                               "web": {"root": "web"}}},
            "phases": [{"id": "P1", "title": "A", "status": "done",
                        "area": ["backend", "sec"], "tasks": []}]})
        check("the populated branch maps tag -> trimmed owner through _areas."
              "registry - only tags that DECLARE a non-null owner enter the "
              "map, so null ('nobody') and undeclared read the same to the UI",
              M.usage_state(proj).get("areaOwners") == {"backend": "jane@x.com"})
    finally:
        _atomic_write_json(mpath, _orig_manifest)
    # --- up: the /api/usage payload has ONE key list ----------------------------
    # `usage_state` used to end in two dict literals - an `empty` one for the
    # no-data path and a populated one - spelling the same eighteen keys twice
    # with nothing comparing them, and `counts` spelling the same eight twice one
    # level down. A key present in one only is an `undefined` in the panel that
    # shows up on a repo with NO LEDGER: only on a fresh install, i.e. only for a
    # new user and never for anyone in a position to notice. It had already
    # happened three times - monthlyPlan, phaseAreas and areaOwners each carry a
    # case above pinning that ONE key by name. up1 is the general form of those
    # three: it fails on the next key, not on a key someone thought to name.
    _up_empty = M.usage_state(os.path.join(tmp, "no-such-proj-for-parity"))
    _up_full = M.usage_state(proj)
    check("up1 the no-ledger branch and the populated one ship the SAME key "
          "set - compared whole, not as a subset, and counted so a key cannot "
          "hide behind a duplicate: %r"
          % (sorted(set(_up_empty) ^ set(_up_full)),),
          set(_up_empty) == set(_up_full)
          and len(_up_empty) == len(_up_full) == len(M._usage_shape())
          and {"pricingBasis", "rateBasis"} <= set(_up_empty)
          and _up_full["facts"] and not _up_empty["facts"])
    # The two rate-basis keys, by VALUE on both branches: the populated one
    # carries the resolver's answer and the one phrase built from it, the
    # no-ledger one None for both - no cost on screen, so no basis to state.
    import usage_ledger as _ul
    _pb = _up_full.get("pricingBasis")
    check("up1a the populated payload carries the resolver's answer and the "
          "phrase rate_basis_phrase builds from it, not a retyped one: %r"
          % (_up_full.get("rateBasis"),),
          isinstance(_pb, dict) and set(_pb) == {"basis", "asOf", "source",
                                              "pricedWhenWritten", "stamped",
                                              "readPriced", "unpriced",
                                              "unpricedTokens",
                                              "unpricedModels"}
          and _pb["basis"] in _ul.PRICING_BASES
          and _up_full.get("rateBasis") == _ul.rate_basis_phrase(_pb))
    check("up1b ...and the no-ledger payload carries None for both - a basis "
          "with no cost beside it is noise",
          _up_empty["pricingBasis"] is None and _up_empty["rateBasis"] is None)
    check("up2 ...and one level down, where `counts` was the second literal "
          "nobody was comparing either: %r"
          % (sorted(set(_up_empty["counts"]) ^ set(_up_full["counts"])),),
          set(_up_empty["counts"]) == set(_up_full["counts"])
          and len(_up_full["counts"]) == 8)
    _up_default = M._usage_shape()
    _up_differs = sorted(k for k in _up_default
                         if _up_empty[k] != _up_default[k])
    check("up3 the no-ledger branch IS _usage_shape with only the "
          "CONFIG-derived keys overridden - it writes no data key of its own, "
          "so a key added to the shape reaches it without anyone remembering "
          "to add it twice: %r" % (_up_differs,),
          set(_up_differs) <= {"enabled", "ledgerDir", "showCost", "bands"})
    check("up3b ...and on that branch `factBasis` is None unless the journal "
          "could not be read, so an empty tab never reads as 'no usage' when "
          "it is 'journal not read': %r" % (_up_empty["factBasis"],),
          _up_empty["factBasis"] is None)
    _up_ok, _up_msg = _harness.attempt(M._usage_shape, phaseTitle={})
    check("up4 _usage_shape REFUSES a key the payload has no room for - a "
          "typo'd override is the exact defect it exists to prevent, and "
          "accepting it would put the key in one branch only",
          _up_ok is False and "phaseTitle" in _up_msg, _up_msg)
    # THE SECOND DIRECTION, and the SILENT one. A shape that refuses every
    # override is loud - nothing renders and the escape names itself. A shape
    # that quietly stops APPLYING them is not: every response ships the empty
    # defaults, the tab paints a blank Usage page, and no error is raised
    # anywhere. That is the mutation this case is here for.
    check("up5 ...and a key it DOES have is not merely allowed but APPLIED - "
          "reads vacuous beside up4, and is the case that fails if the shape "
          "ever hands back its defaults while accepting the overrides",
          M._usage_shape(rolled=True, totalRows=7)["rolled"] is True
          and M._usage_shape(rolled=True, totalRows=7)["totalRows"] == 7)
    _up_scribble = M._usage_shape()
    _up_scribble["phaseTitles"]["P9"] = "scribbled by a caller"
    _up_scribble["counts"]["phases"] = 99
    check("up6 the shape is rebuilt per call - a module-level template would "
          "hand every request the SAME empty dicts, and one response written "
          "to would arrive in the next one",
          M._usage_shape()["phaseTitles"] == {}
          and M._usage_shape()["counts"]["phases"] == 0)
    check("up7 `fields` is the one key whose VALUE legitimately differs "
          "between the branches: the column names beside the facts, and "
          "[] when there are no rows to read against them. Same key, so the "
          "client never reads undefined; different value, so it can still "
          "tell the two apart",
          _up_empty["fields"] == [] and _up_full["fields"] == list(M._FACT_FIELDS)
          and len(_up_full["facts"][0]) == len(M._FACT_FIELDS))
    check("up8 _ledger_counts answers with the same eight keys whether it is "
          "handed rows or nothing - which is what lets _usage_shape use the "
          "empty call as its default instead of a second literal - and 'no "
          "days at all' stays None rather than becoming a date",
          set(M._ledger_counts([])) == set(M._ledger_counts(
              [{"ts": "2026-08-01T10", "phaseId": "P1", "taskId": "P1.1",
                "model": "m", "author": "a", "sessionId": "s"}]))
          and M._ledger_counts([{"ts": "2026-08-01T10", "sessionId": "s"}])
          == {"phases": 0, "tasks": 0, "models": 0, "authors": 0,
              "sessions": 1, "days": 1, "from": "2026-08-01",
              "to": "2026-08-01"}
          and M._ledger_counts([])["from"] is None)
    _up_rows = [{"ts": "2026-08-01T10", "phaseId": "P1", "taskId": "P1.1",
                 "model": "m", "author": "a", "agentType": "g", "attr": "task",
                 "in": 5, "out": 10, "msgs": 2, "costUSD": 0.25},
                {"ts": "2026-08-01T11", "phaseId": "P1", "taskId": "P1.1",
                 "model": "m", "author": "a", "agentType": "g", "attr": "task",
                 "in": 1, "out": 1, "msgs": 1, "costUSD": 0.25}]
    _up_hourly, _up_seen = M._usage_facts(_up_rows, ("in", "out"), False)
    _up_daily, _ = M._usage_facts(_up_rows, ("in", "out"), True)
    check("up9 the fold keys hourly rows apart and rolls them together when "
          "asked: two hours of one task are TWO facts unrolled and ONE rolled, "
          "with tokens, cost and msgs summed rather than the later row winning",
          len(_up_hourly) == 2 and len(_up_daily) == 1 and _up_seen == 2
          and _up_daily[0][0] == "2026-08-01" and _up_daily[0][7] == 17
          and round(_up_daily[0][8], 6) == 0.5 and _up_daily[0][9] == 3,
          (_up_hourly, _up_daily))
    check("up10 _usage_manifest_slice resets all THREE dicts together on a "
          "shape surprise - here the first phase is readable and the second "
          "has an unhashable id, and a half-built slice would label one phase "
          "and silently drop the other with nothing saying which happened",
          M._usage_manifest_slice({"phases": [
              {"id": "P1", "title": "readable", "budgetUSD": 5},
              {"id": ["unhashable"], "title": "boom"}]}) == ({}, {}, {}))
    check("up11 _usage_derived is fail-soft per BLOCK and keyed by payload "
          "name: with the ledger module gone entirely, routing, monthly and "
          "context come back empty while the two area blocks still answer - "
          "one broken card costs the tab that card, never the tab",
          M._usage_derived(None, {
              "meta": {"areas": {"a": {"root": "s", "owner": " jo@x "}}},
              "phases": [{"id": "P1", "area": "a", "tasks": []}]}, [], {})
          == {"routingAdvice": [], "monthlyPlan": {},
              "phaseAreas": {"P1": ["a"]}, "areaOwners": {"a": "jo@x"},
              "contextShape": {}})

    _read_time_pricing_cases(check, tmp, _atomic_write_json)
    _cli_cost_cases(check, tmp, _atomic_write_json)
    _journal_basis_cases(check, tmp, _atomic_write_json)
    _journal_unreadable_cases(check, tmp, _atomic_write_json)

    shutil.rmtree(tmp, ignore_errors=True)


def _journal_basis_cases(check, tmp, write_json):
    """Who spent it where the ledger holds no row: the ledger's author A, a
    journal `session.ran` row by B for a session the ledger never saw, and a
    journal row for A's own session, which must not count twice."""
    import _journal_io
    proj = os.path.join(tmp, "journal-proj")
    led = os.path.join(proj, ".claude", "usage")
    os.makedirs(led)
    write_json(_paths._config_path(proj), {})
    mpath = _paths._manifest_path(proj, _paths.read_config(proj))
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    write_json(mpath, {"meta": {"version": 2}, "phases": []})
    with open(os.path.join(led, "2026-12.jsonl"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "ts": "2026-12-02T10", "sessionId": "sa", "phaseId": None,
            "taskId": None, "attr": "unattributed", "model": "claude-opus-5-5",
            "author": "a@x.io", "agentType": "orchestrator", "msgs": 3,
            "in": 100, "out": 200, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 0,
            "costUSD": 0.5}) + "\n")
    whole = {"in": 1000, "out": 2000, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 0}

    def ran(session, author, tokens):
        return _journal_io.append(proj, {
            "action": _journal_io.SESSION_RAN_ACTION, "target": None,
            "actor": {"author": author, "sessionId": session, "via": "event"},
            "details": {"session": session, "taskId": "P9.1",
                        "modelTokens": {"claude-opus-5-5": tokens}}})

    before = M.usage_state(proj)
    ok = [ran("sb", "b@x.io", whole), ran("sa", "a@x.io", whole)]
    got = M.usage_state(proj)
    cols = dict((name, at) for at, name in enumerate(got["fields"]))
    by = {}
    for fact in got["facts"]:
        by.setdefault(fact[cols["author"]], []).append(fact)
    check("jb0 the journal fixture was written (a red here is the fixture, not "
          "the code): %r" % (ok,), all(ok))
    check("jb1 a ledger author A and a journal session.ran row by B give facts "
          "for BOTH, B's carrying the journal basis and A's the ledger one, and "
          "a session in both appears once, from the ledger: %r"
          % (sorted((a, [f[cols["basis"]] for f in v], sum(f[cols["tokens"]] for f in v))
                    for a, v in by.items()),),
          before["counts"]["authors"] == 1 and sorted(by) == ["a@x.io", "b@x.io"]
          and [f[cols["basis"]] for f in by["b@x.io"]] == ["journal"]
          and by["b@x.io"][0][cols["tokens"]] == 3000
          and [f[cols["basis"]] for f in by["a@x.io"]] == ["ledger"]
          and by["a@x.io"][0][cols["tokens"]] == 300
          and got["counts"]["authors"] == 2)
    check("jb2 a journal fact says what it is - no agent split it never had - "
          "and the payload words each basis and counts the sessions of each: %r"
          % (got["factBasis"],),
          by["b@x.io"][0][cols["agent"]] == "session"
          and set(got["factBasis"]["words"]) == {"ledger", "journal"}
          and got["factBasis"]["readError"] is None
          and "1 session(s) from the ledger, 1 from the journal"
          in got["factBasis"]["sessions"])
    only = os.path.join(tmp, "journal-only")
    os.makedirs(os.path.join(only, ".claude"))
    write_json(_paths._config_path(only), {})
    omp = _paths._manifest_path(only, _paths.read_config(only))
    os.makedirs(os.path.dirname(omp), exist_ok=True)
    write_json(omp, {"meta": {"version": 2}, "phases": []})
    _journal_io.append(only, {
        "action": _journal_io.SESSION_RAN_ACTION, "target": None,
        "actor": {"author": "c@x.io", "sessionId": "sc", "via": "event"},
        "details": {"session": "sc", "modelTokens": {"claude-opus-5-5": whole}}})
    alone = M.usage_state(only)
    check("jb3 SECOND DIRECTION: with no ledger file at all, a journal session "
          "still gives its author facts: %r" % (alone["counts"],),
          alone["counts"]["authors"] == 1 and len(alone["facts"]) == 1
          and alone["facts"][0][alone["fields"].index("basis")] == "journal")


def _journal_unreadable_cases(check, tmp, write_json):
    """A journal that raises on read: the ledger's rows still ship, and the
    payload says why the journal was not read - on the populated exit and on
    the empty one, which has no rows to carry the fact."""
    proj = os.path.join(tmp, "journal-proj")      # holds a ledger row (jb cases)
    bare = os.path.join(tmp, "journal-unreadable-bare")
    os.makedirs(os.path.join(bare, ".claude"))
    write_json(_paths._config_path(bare), {})
    real = M._trail_audit.journal_rows

    def boom(manifest_path, project_dir=None):
        raise IOError("journal directory is not readable")

    M._trail_audit.journal_rows = boom
    try:
        full, empty = M.usage_state(proj), M.usage_state(bare)
    finally:
        M._trail_audit.journal_rows = real
    check("jr1 an unreadable journal ships the ledger's own facts and a "
          "readError naming why, with no sessions sentence: %r"
          % (full["factBasis"],),
          len(full["facts"]) == 1 and full["factBasis"]["sessions"] is None
          and "journal directory is not readable"
          in full["factBasis"]["readError"])
    check("jr2 ...and the empty exit carries it too, since an empty tab would "
          "otherwise read as 'no usage' when it is 'journal not read': %r"
          % (empty["factBasis"],),
          empty["facts"] == []
          and "not readable" in (empty["factBasis"] or {}).get("readError", ""))


def _cli_cost_cases(check, tmp, write_json):
    """The CLI's own per-session figure, read off each session's cursor the
    way `/audit:usage` reads it, beside the plugin's own reading of the same
    session. Session `sx` disagrees on opus and names a model no table
    prices; session `sy` agrees to the cent, so it must ship nothing."""
    proj = os.path.join(tmp, "cli-proj")
    led = os.path.join(proj, ".claude", "usage")
    os.makedirs(os.path.join(led, ".cursors"))
    write_json(_paths._config_path(proj), {})
    mpath = _paths._manifest_path(proj, _paths.read_config(proj))
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    write_json(mpath, {"meta": {"version": 2}, "phases": []})
    zero = {"in": 0, "out": 0, "cacheW5m": 0, "cacheW1h": 0, "cacheR": 0}

    def row(sid, ts, model, counts):
        out = dict(zero, ts=ts, sessionId=sid, phaseId="P1", taskId="P1.1",
                   attr="task", model=model, author="a@x.io", msgs=1,
                   costUSD=0.0)
        out.update(counts)
        return out

    with open(os.path.join(led, "2026-08.jsonl"), "w", encoding="utf-8") as fh:
        for r in (row("sx", "2026-08-01T10", "claude-opus-5", {"in": 1000000}),
                  row("sx", "2026-08-01T11", "claude-nonesuch-1",
                      {"out": 2500000}),
                  row("sy", "2026-08-02T10", "claude-opus-5", {"in": 1000000})):
            fh.write(json.dumps(r) + "\n")

    def cursor(sid, per_model):
        write_json(os.path.join(led, ".cursors", "%s.json" % sid),
                   {"files": {}, "cliCost": {
                       "totalCostUSD": sum(per_model.values()),
                       "perModel": per_model, "hasUnknownModelCost": False}})

    cursor("sx", {"claude-opus-5": 7.25, "claude-nonesuch-1": 0.4})
    cursor("sy", {"claude-opus-5": 5.0})
    u = M.usage_state(proj)
    got = sorted((c.get("session"), c.get("model"), c.get("cliCostUSD"),
                  c.get("pluginCostUSD"), c.get("pluginUnpriced"),
                  c.get("basis")) for c in (u.get("cliCost") or []))
    label = "the CLI's estimate, recorded at meter time"
    fields = list(u.get("fields") or [])
    unp = [f for f in (u.get("facts") or [])
           if "model" in fields and "unpriced" in fields
           and f[fields.index("model")] == "claude-nonesuch-1"]
    check("a session whose CLI cost figure differs from the plugin's reading "
          "is shown with both figures, labelled, and a model no rate covers "
          "reads unpriced in every panel cost column (the payload half: "
          "session sx ships CLI 7.25 beside plugin 5.00 for opus and CLI 0.40 "
          "beside an unpriced nonesuch, each labelled as the CLI's estimate; "
          "session sy agrees and ships nothing; the nonesuch fact carries all "
          "its tokens as unpriced, which is what every cost column reads - "
          "the browse dialog's rendering is driven in usage-edges.test.mjs): "
          "%r" % (got,),
          got == [("sx", "claude-nonesuch-1", 0.4, None, True, label),
                  ("sx", "claude-opus-5", 7.25, 5.0, False, label)]
          and len(unp) == 1 and unp[0][fields.index("unpriced")] == 2500000
          and unp[0][fields.index("tokens")] == 2500000
          and M._usage_shape().get("cliCost") == [])

    # A comparison that raised must not read as agreement. The twin of the
    # session-sy case above (agreement ships `[]` and no reason): a payload
    # that answered `[]` here, or that attached a reason to a good read, goes
    # red on one side or the other.
    ul = M._load("audit_usage_ledger", "usage_ledger.py")
    real = ul.cli_cost_entries

    def boom(ledger_dir, rows):
        raise ValueError("cursor unreadable")

    ul.cli_cost_entries = boom
    try:
        failed = M.usage_state(proj)
        direct = M._cli_cost_payload(ul, led, [])
    finally:
        ul.cli_cost_entries = real
    ok_state = M.usage_state(proj)
    check("Return `(None, '<ExcType>: <msg>')` from the panel, as "
          "`_usage_load._cli_cost` does (when `ul.cli_cost_entries` raises "
          "the payload carries cliCost None and cliCostReason "
          "'ValueError: cursor unreadable', not `[]`; a good read carries a "
          "list and no reason): %r" % ((failed.get("cliCost", "absent"),
                                        failed.get("cliCostReason")),),
          "cliCost" in failed and failed["cliCost"] is None
          and failed.get("cliCostReason") == "ValueError: cursor unreadable"
          and direct == (None, "ValueError: cursor unreadable")
          and isinstance(ok_state.get("cliCost"), list)
          and ok_state.get("cliCostReason") is None
          and M._usage_shape().get("cliCostReason", "absent") is None)


def _read_time_pricing_cases(check, tmp, write_json):
    """A ledger stored at another table: the tab ships the resolved table's
    figure, since the phrase beside it names that table, and a row with no
    token fields keeps its stored figure and is counted in the phrase."""
    proj = os.path.join(tmp, "rt-proj")
    os.makedirs(os.path.join(proj, ".claude", "usage"))
    write_json(_paths._config_path(proj), {})
    mpath = _paths._manifest_path(proj, _paths.read_config(proj))
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    write_json(mpath, {"meta": {"version": 2}, "phases": []})
    base = {"ts": "2026-08-01T10", "sessionId": "s", "phaseId": "P1",
            "taskId": "P1.1", "attr": "task", "model": "claude-opus-5",
            "author": "a@x.io", "msgs": 1}
    priced = dict(base, costUSD=15.0, **{"in": 1000000, "out": 0,
                                          "cacheW5m": 0, "cacheW1h": 0,
                                          "cacheR": 0})
    kept = dict(base, ts="2026-08-02T10", costUSD=2.5)
    with open(os.path.join(proj, ".claude", "usage", "2026-08.jsonl"), "w",
              encoding="utf-8") as fh:
        for row in (priced, kept):
            fh.write(json.dumps(row) + "\n")
    u = M.usage_state(proj)
    at = list(u.get("fields") or []).index("cost") if u.get("fields") else None
    costs = sorted(f[at] for f in u.get("facts") or []) if at is not None else []
    check("rt1 the tab's facts carry the resolved table's figure (5.00 for 1M "
          "opus-5 input) beside the kept row's stored 2.50, never the 15.00 "
          "stored at another table: %r" % (costs,),
          costs == [2.5, 5.0])
    check("rt2 ...and its rate phrase counts the row priced when written, with "
          "the count as data beside it: %r %r"
          % (u.get("rateBasis"), u.get("pricingBasis")),
          "1 row(s) keep the cost stored when written" in (u.get("rateBasis") or "")
          and (u.get("pricingBasis") or {}).get("pricedWhenWritten") == 1)

    # A row stamped with the rate it was written at, and a row on a model no
    # table prices, added to the same ledger: one of each kind of read.
    stamped = dict(priced, ts="2026-08-03T10", costUSD=9.0,
                   rate={"in": 3.0, "out": 0, "cacheW5m": 0, "cacheW1h": 0,
                         "cacheR": 0})
    unpriced = dict(priced, ts="2026-08-04T10", model="claude-nonesuch-1",
                    costUSD=1.0, **{"in": 0, "out": 2500000})
    with open(os.path.join(proj, ".claude", "usage", "2026-08.jsonl"), "w",
              encoding="utf-8") as fh:
        for row in (priced, kept, stamped, unpriced):
            fh.write(json.dumps(row) + "\n")
    u = M.usage_state(proj)
    fields = list(u.get("fields") or [])
    col = dict((name, fields.index(name)) for name in ("model", "cost", "unpriced")
               if name in fields)
    by_model = dict((f[col["model"]], (f[col["cost"]], f[col["unpriced"]]))
                    for f in (u.get("facts") or [])
                    if f[col["model"]] == "claude-nonesuch-1") \
        if len(col) == 3 else {}
    check("rt3 (2.5M tokens on a model no table prices) each fact carries its "
          "unpriced tokens beside its cost, so the tab can say 'unpriced' "
          "rather than sum a missing cost as free: %r %r" % (fields, by_model),
          by_model == {"claude-nonesuch-1": (0.0, 2500000)})
    rb = u.get("rateBasis") or ""
    check("rt4 ...and the served rate phrase states the mix behind the figure "
          "and the tokens it leaves out: %r" % (rb,),
          "; 1 row(s) at the rate stamped when written, 1 priced again at the "
          "rate in effect on their date" in rb
          and "2.5M tokens unpriced (claude-nonesuch-1)" in rb
          and "rows are priced at global routing" in rb)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__panel_usage.py --selftest\n")
    raise SystemExit(2)
