#!/usr/bin/env python3
"""
The cases for `_status_facts.py` — the manifest's machine-readable answer, and its boundary.

`audit-status.py`'s cases live in `test_audit_status.py` and run over these
same functions through that command's aliases; they are not repeated here. What
this file asserts is what that suite structurally cannot: that there is ONE
implementation of each fact, that `audit-status.py` re-exports rather than
copies, and — the property the whole split was for — that nothing in here reads
the world. A "fact" that opens a file cannot be shared by a panel, a doctor and a
report generator without dragging their failure modes together.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile

import _harness                                   # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (PLUGIN_ROOT, for the schema read)
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _status_facts as M                          # noqa: E402
import _manifest_vocab as _vocab_sf                # noqa: E402  (the whole bug vocabulary)
# The comparator itself, and the OTHER surface that reads it. Both are here so
# the `porder` cases can measure the stamped rank against something derived a
# different way: `_priority.sort_key` is the rule, `_report_html.phase_ranks` is
# the report's own call, and a rank compared with itself could not fail.
import _priority as _prio                          # noqa: E402
import _report_html as _rhtml                      # noqa: E402
# The boundary blocks the `eb` cases classify against are built by the module
# that BUILDS them in production, never hand-written here. A fixture typed out
# beside the reader encodes the reader's idea of the shape, so a `sources` key
# that moved would leave every case green while the gate read `None` off a dict
# that no longer carried it.
import _evidence_io as _ebio                       # noqa: E402
# The `ur` block's locks are TAKEN, not typed. `_locks.acquire` is the writer the
# product uses, so the block those cases grade has the shape a real run leaves on
# disk rather than this file's memory of it - the same argument the `eb` cases
# make about the evidence boundary one import above.
import _locks as _lockmod                          # noqa: E402
# The exemption's end is graded against a bug the PRODUCT's derivation still
# calls open, not one this file decides is open.
import _manifest_io as _mio_sf                     # noqa: E402
# The `tt` block's records are built by the module the drive writes them with,
# and its per-task entries are compared against that module's own summary.
import _task_timing as _timing_tf                  # noqa: E402

_CMD = _loader.load_script("audit-status.py", modname="audit_status_boundary")


def _fixture():
    return {
        "meta": {"version": 2, "areas": {"web": {"root": "src/web",
                                                 "owner": "a@b.example"}}},
        "phases": [
            {"id": "P1", "title": "One", "status": "done", "area": "web",
             "tasks": [
                 {"id": "P1.1", "title": "t", "status": "done"},
                 {"id": "P1.2", "title": "t", "status": "cancelled"},
             ]},
            {"id": "P2", "title": "Two", "status": "pending",
             "tasks": [
                 {"id": "P2.1", "title": "t", "status": "pending",
                  "dependsOn": ["P1.1"]},
                 {"id": "P2.2", "title": "t", "status": "pending",
                  "blockedBy": ["P2.1"]},
                 {"id": "P2.3", "title": "t", "status": "blocked"},
             ]},
        ],
        "bugs": [
            {"id": "BUG-1", "title": "b", "severity": "sev1", "status": "open"},
            {"id": "BUG-2", "title": "b", "severity": "low", "status": "fixed"},
        ],
    }


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- the boundary ---------------------------------------------------------
    _shared = ("CONDITIONS", "DEFAULT_GATE", "BUDGET_WARN_PCT", "CLOSED_BUG",
               "READY_LIST_MAX", "HIGH_SEVERITIES", "_is_high_severity",
               "parse_gitmodules", "_strip_git_root", "submodule_conflicts",
               "_status_index", "ready_tasks", "_by_status", "_by_status_values",
               "PARKED_PROPOSAL_STATUS", "is_parked_proposal",
               "areas_of", "effective_bug_status", "TERMINAL", "rollup",
               "unmet_refs", "evaluate_gate", "budget_breaches",
               "NO_SIGN_OFF_EVIDENCE", "KNOWN_EVIDENCE",
               # `evidence_status` is not here: the command prints every tests
               # word through `evidence_row`, so it does not alias the
               # pointer-only reader (`ru8` holds that).
               "evidence_rows", "test_evidence_summary", "evidence_subjects",
               # The boundary's half. `evidence_gap` and `GAP_CLASSES` are NOT
               # here: the command does not alias them, deliberately, and a
               # shared-name case that named them would be asserting an alias
               # nothing calls rather than that there is one implementation.
               "unevidenced", "GAP_BEFORE", "GAP_SINCE", "GAP_UNDATED",
               # The reader for a run that stopped mid-phase. The command
               # aliases it because its gate-line renderer spells it
               # unqualified, so it belongs on this list for the same reason
               # every name above does.
               "unfinished_runs")
    _forked = sorted(n for n in _shared
                     if getattr(_CMD, n, None) is not getattr(M, n))
    check("b1 audit-status.py re-exports all %d shared names as THIS module's "
          "own objects - not one is a second implementation: %r"
          % (len(_shared), _forked), _forked == [])
    _missing = sorted(n for n in _shared if not hasattr(_CMD, n))
    check("b2 ...and every one is actually present on audit-status.py, so b1 "
          "cannot pass over a list that quietly got shorter: %r" % (_missing,),
          _missing == [])

    # --- what "closed" is, and where each half of it comes from ---------------
    # `fixed` is this module's own word - it is what the derivation PRODUCES -
    # and the rest are the verdicts a person wrote, which `_manifest_io` owns
    # beside the derivation they beat. Spelling the human half here as literals
    # is how a bug closed with a word this tuple had not learned went on reading
    # as open: a permanent open row in the plan, and `--fail-on open-bugs`
    # holding a merge on a report somebody had already settled.
    import _manifest_io as _mio_sf                  # noqa: E402
    check("cb1 CLOSED_BUG is DERIVED - `fixed` plus `_manifest_io`'s human "
          "verdicts - rather than a second list of the same words: %r"
          % (M.CLOSED_BUG,),
          set(M.CLOSED_BUG) == {"fixed"} | set(_mio_sf.HUMAN_BUG_VERDICT)
          and len(M.CLOSED_BUG) == 1 + len(_mio_sf.HUMAN_BUG_VERDICT))
    check("cb2 ...so every human verdict closes a bug here, driven over the "
          "tuple: a word added there and not here is a bug that reads open for "
          "ever",
          all(w in M.CLOSED_BUG for w in _mio_sf.HUMAN_BUG_VERDICT))
    check("cb3 SECOND-DIRECTION CASE: the open words are still open. A "
          "CLOSED_BUG widened to the whole vocabulary would pass both cases "
          "above and make `open-bugs` a condition that never fires: %r"
          % (sorted(set(_vocab_sf.BUG_STATUS) - set(M.CLOSED_BUG)),),
          bool(set(_vocab_sf.BUG_STATUS) - set(M.CLOSED_BUG))
          and "open" not in M.CLOSED_BUG)

    # THE PROPERTY THE SPLIT WAS FOR, read out of the AST rather than asserted in
    # prose. Three modules share these facts precisely because computing one
    # cannot fail the way a read can. `usage_summary` and `discovery_block` DID
    # read the world, and they are the two that stayed with the command.
    with open(M.__file__, "r", encoding="utf-8") as fh:
        _tree = ast.parse(fh.read(), filename=M.__file__)
    _io_names = {"open", "input"}
    _io_attrs = {"run", "Popen", "check_output", "system", "listdir", "walk",
                 "getmtime", "makedirs", "unlink", "remove", "rename"}
    _io_hits = []
    for _n in ast.walk(_tree):
        if not isinstance(_n, ast.Call):
            continue
        if isinstance(_n.func, ast.Name) and _n.func.id in _io_names:
            _io_hits.append(_n.func.id)
        elif isinstance(_n.func, ast.Attribute) and _n.func.attr in _io_attrs:
            _io_hits.append(_n.func.attr)
    check("b3 nothing here opens a file or runs a process - the facts are a pure "
          "transform, which is what lets a panel, a doctor and a report share "
          "them without sharing a failure mode: %r" % (sorted(set(_io_hits)),),
          _io_hits == [])
    # The other direction: b3 would also pass if the AST walk were pointed at an
    # empty tree or the wrong file. This says the walk really read the module and
    # really can see a call.
    _calls = sum(1 for _n in ast.walk(_tree) if isinstance(_n, ast.Call))
    check("b4 ...and the scan that says so actually read this module and can see "
          "calls at all (%d found), so b3 is not vacuously green over nothing"
          % (_calls,), _calls > 50)
    check("b5 `main` and the human rendering stayed with the command",
          callable(getattr(_CMD, "main", None)) and not hasattr(M, "main")
          and hasattr(_CMD, "render_status") and not hasattr(M, "render_status"))
    check("b6 ...and so did the two functions that DO read the world, which is "
          "the seam stated as a case rather than as a comment",
          hasattr(_CMD, "usage_summary") and not hasattr(M, "usage_summary")
          and hasattr(_CMD, "discovery_block")
          and not hasattr(M, "discovery_block"))
    check("b7 ...and so did every BLOCK BUILDER, the unfinished-run one "
          "included. Each of the "
          "four shells out or walks a directory, which is why the reader that "
          "grades one lives here and the read that produces it does not - and "
          "b3 above is what would go red if `locks_block` came down",
          all(hasattr(_CMD, n) and not hasattr(M, n)
              for n in ("invariants_block", "portability_block", "locks_block")))

    # --- the facts ------------------------------------------------------------
    m = _fixture()
    s = M.rollup(m, [], [])
    check("r1 rollup counts tasks by status over the whole plan, and the "
          "plan-wide total EXCLUDES the one cancelled task - byStatus still "
          "carries it (nothing about what happened is hidden), the "
          "denominator just stops calling it outstanding",
          s["tasks"]["total"] == 4
          and s["tasks"]["byStatus"].get("done") == 1
          and s["tasks"]["byStatus"].get("cancelled") == 1
          and s["tasks"]["byStatus"].get("blocked") == 1, s["tasks"])
    check("r2 a cancelled task is counted apart from done AND out of the "
          "denominator - a bar reading 2/2 for one landed task and one "
          "dropped one is a lie in the direction that matters, and so is a "
          "bar reading 1/2: the phase has exactly one task still able to be "
          "open, and it is done",
          s["phases"][0]["done"] == 1 and s["phases"][0]["cancelled"] == 1
          and s["phases"][0]["total"] == 1)

    # --- rg: a settled plan reads as settled -----------------------------------
    # P1 above already makes the point once (one done, one cancelled, nothing
    # else): `done == total` there is exactly "reads as complete" restated as an
    # equality. These two build the plan-wide claim on purpose, plus the ALLOW
    # CASE the brief names by name — an open task must still show in the gap.
    def _settled_plan(open_task):
        tasks = [{"id": "T1", "title": "t", "status": "done"},
                 {"id": "T2", "title": "t", "status": "cancelled"}]
        if open_task:
            tasks.append({"id": "T3", "title": "t", "status": "pending"})
        return {"meta": {"version": 2},
                "phases": [{"id": "P1", "title": "settled", "status": "in_progress",
                            "tasks": tasks}]}

    _rg_done = M.rollup(_settled_plan(False), [], [])
    check("rg1 a plan whose only unfinished tasks are cancelled reads as "
          "complete - done equals the denominator, plan-wide and per-phase, "
          "with the cancelled count still carried rather than dropped: %r"
          % (_rg_done["tasks"],),
          _rg_done["tasks"]["total"] == _rg_done["tasks"]["byStatus"]["done"]
          and _rg_done["phases"][0]["total"] == _rg_done["phases"][0]["done"]
          and _rg_done["tasks"]["byStatus"]["cancelled"] == 1)
    _rg_open = M.rollup(_settled_plan(True), [], [])
    check("rg2 THE ALLOW CASE: one genuinely open task alongside the same "
          "cancelled one still shows in the gap - rg1 must not pass because "
          "this rollup stopped counting ANY unfinished work: %r"
          % (_rg_open["tasks"],),
          _rg_open["tasks"]["total"] > _rg_open["tasks"]["byStatus"]["done"]
          and _rg_open["phases"][0]["total"] > _rg_open["phases"][0]["done"]
          and _rg_open["tasks"]["byStatus"]["cancelled"] == 1)
    check("r3 `sev1` counts as high-severity-or-worse: severity is free text, "
          "and a merge gate that only knew the literal word 'high' would wave "
          "through critical, blocker and p0",
          s["bugs"]["openHighSeverity"] == 1 and s["bugs"]["open"] == 1)
    check("r4 findings/warnings are taken from the caller, not recomputed - "
          "which is what keeps this a pure transform",
          M.rollup(m, ["x"], ["y"])["valid"] is False
          and M.rollup(m, ["x"], ["y"])["findings"] == 1)
    check("r5 a non-dict manifest is an empty rollup, never an AttributeError - "
          "the read-only surfaces must RENDER a broken manifest, not refuse it",
          M.rollup("nope", [], [])["tasks"]["total"] == 0)
    check("r6 the area registry's owner is carried through when declared",
          s["areas"]["web"]["owner"] == "a@b.example"
          and s["areasRegistered"] is True)

    check("t1 readiness: pending, own refs satisfied, phase not blocked",
          M.ready_tasks(m) == ["P2.1"], M.ready_tasks(m))
    check("t2 unmet_refs says WHY, not just that something is not ready",
          M.unmet_refs(m).get("P2.2") == ["P2.1"], M.unmet_refs(m))

    # --- the gate -------------------------------------------------------------
    check("g1 the default gate trips on a blocked task and an open high bug",
          sorted(M.evaluate_gate(s, M.DEFAULT_GATE))
          == ["blocked-tasks", "open-high-bugs"], M.evaluate_gate(s, M.DEFAULT_GATE))
    check("g2 an empty condition list fails nothing - and it is a real answer, "
          "not an 'all clear': a gate configured to check nothing must not read "
          "as a gate that passed",
          M.evaluate_gate(s, ()) == [])
    check("g3 neither budget condition is in the default gate: spend is a signal, "
          "not a defect, and a gate that failed merges over it would be switched "
          "off wholesale",
          "over-budget" not in M.DEFAULT_GATE and "budget-80" not in M.DEFAULT_GATE
          and "over-budget" in M.CONDITIONS and "budget-80" in M.CONDITIONS)
    check("g4 with no usage block there are no budget breaches at any threshold",
          M.budget_breaches(s, 0.0) == [])

    # --- the post-hoc condition ------------------------------------------------
    # THREE STATES, and the middle one is the reason this is not a boolean. The
    # block is INJECTED by `audit-status.py` (the git and ledger reads live at a
    # layer this module may not reach), so "there were no breaches" and "nobody
    # looked" arrive here as different shapes - and only one of them is a pass.
    check("g5 a summary with NO invariants block trips the condition: a gate that "
          "reported a clean bill of health over checks that never ran would be "
          "the exact failure the post-hoc checker was written to end",
          M.evaluate_gate({}, ("invariant-breach",)) == ["invariant-breach"]
          and M.invariant_breaches({}) is not None)
    _clean = {"invariants": {"breaches": [], "gaps": ["a reflog is gone"]}}
    check("g6 ...and a block that WAS computed and found nothing passes - which "
          "is the direction that fails if g5 is implemented as 'always trip'",
          M.evaluate_gate(_clean, ("invariant-breach",)) == []
          and M.invariant_breaches(_clean) is None)
    _bad = {"invariants": {"breaches": ["P1 commit-scope: staged src/x.py"],
                           "gaps": []}}
    check("g7 ...and a block with a breach trips, handing the caller the lines "
          "themselves rather than a count it would have to go and re-derive",
          M.evaluate_gate(_bad, ("invariant-breach",)) == ["invariant-breach"]
          and M.invariant_breaches(_bad)
          == ["P1 commit-scope: staged src/x.py"])
    check("g8 a block whose `breaches` is not a LIST is read as 'nothing was "
          "verified' too - `{\"error\": ...}` is what audit-status returns when "
          "the checks raise, and an empty answer there would be a clean bill of "
          "health produced by a crash",
          M.invariant_breaches({"invariants": {"error": "boom"}}) is not None
          and M.evaluate_gate({"invariants": {"error": "boom"}},
                              ("invariant-breach",)) == ["invariant-breach"])
    check("g9 it is NOT in the default gate: it costs several git calls per "
          "started phase, and a default that slow is a default somebody replaces",
          "invariant-breach" in M.CONDITIONS
          and "invariant-breach" not in M.DEFAULT_GATE)

    # --- stranded-skills: the same three states, and why an empty one is not a
    # pass. The block is INJECTED by audit-status.py (this module is layer two and
    # the scan is layer three), so "nobody asked" and "asked, nothing found" have
    # to be told apart HERE or a failed enrichment reads as a clean plan.
    def _port(block):
        return M.evaluate_gate({"portability": block} if block is not None else {},
                               ["stranded-skills"])
    check("g10 a summary with NO portability block FAILS - the scan not having "
          "run is not evidence that the plan travels",
          _port(None) == ["stranded-skills"]
          and "not a pass" in " ".join(M.stranded_skills({}) or []))
    # THE SECOND DIRECTION, and the only case that fails if the condition becomes
    # unconditional. It looks vacuous; it is the reason the trip is `is not None`.
    check("g11 ...and a block that graded names and found none stranded PASSES",
          _port({"graded": ["a", "b"], "stranded": []}) == []
          and M.stranded_skills({"portability": {"graded": ["a"],
                                                 "stranded": []}}) is None)
    check("g12 a block naming a stranded skill fails, handing the caller the "
          "lines rather than a count",
          _port({"graded": ["a"], "stranded": ["'a' (P1 skill) - home dir"]})
          == ["stranded-skills"]
          and M.stranded_skills(
              {"portability": {"graded": ["a"],
                               "stranded": ["'a' (P1 skill) - home dir"]}})
          == ["'a' (P1 skill) - home dir"])
    # NARROWED TO NOTHING IS NOT CLEAN, and it is worded apart from g10 because
    # it is a different repair: there the scan failed, here it ran and had
    # nothing to grade.
    _empty = M.stranded_skills({"portability": {"graded": [], "stranded": []}})
    check("g13 a block that graded NOTHING fails too, and says so in its own "
          "words rather than borrowing the did-not-run sentence: %r" % (_empty,),
          _port({"graded": [], "stranded": []}) == ["stranded-skills"]
          and "nothing was checked" in " ".join(_empty or [])
          and "did not run" not in " ".join(_empty or []))
    check("g14 it is NOT in the default gate: a plan naming a skill only its "
          "author has is a correct observation about a repository nobody may "
          "ever clone, and the doctor already says so at exit zero",
          "stranded-skills" in M.CONDITIONS
          and "stranded-skills" not in M.DEFAULT_GATE)

    # --- (fr) the third place: provisional / stale-full-run ---------------------
    # `summary["fullRun"]` is INJECTED by `audit-status.py` (this module is a
    # layer-mate of `_evidence_io` and may open no ledger and ask no git), so the
    # same three states `invariant_breaches` and `stranded_skills` have apply
    # here too: absent means nobody asked, and a gate reading that as clean would
    # pass every repository where the injection silently failed.
    check("fr1 a summary with NO fullRun block FAILS both conditions - the "
          "ledger not having been read is not evidence that a merged phase is "
          "whole",
          M.evaluate_gate({}, ("provisional", "stale-full-run"))
          == ["provisional", "stale-full-run"]
          and M.provisional_phases({}) is not None
          and M.stale_full_runs({}) is not None)
    _fr_whole = {"fullRun": {"P1": {"answer": "whole", "basis": "b", "runId": "r"}},
                "phases": [{"id": "P1", "mergedAt": "2026-01-01T00:00:00Z"}]}
    check("fr2 THE ALLOW CASE: a WHOLE phase trips neither condition",
          M.evaluate_gate(_fr_whole, ("provisional", "stale-full-run")) == []
          and M.provisional_phases(_fr_whole) is None
          and M.stale_full_runs(_fr_whole) is None)
    _fr_prov = {"fullRun": {"P1": {"answer": "provisional",
                                  "basis": "does not contain X", "runId": "r"}},
               "phases": [{"id": "P1", "mergedAt": "2026-01-01T00:00:00Z"}]}
    check("fr3 a PROVISIONAL phase trips `provisional`, naming the phase and the "
          "basis rather than a bare count",
          M.evaluate_gate(_fr_prov, ("provisional",)) == ["provisional"]
          and "P1" in " ".join(M.provisional_phases(_fr_prov))
          and "does not contain X" in " ".join(M.provisional_phases(_fr_prov)))
    check("fr4 UNKNOWN never counts as provisional - it is 'ancestry could not "
          "be asked at all', a different and narrower gap than this condition "
          "claims",
          M.evaluate_gate(
              {"fullRun": {"P1": {"answer": "unknown", "basis": "b",
                                  "runId": None}},
               "phases": [{"id": "P1"}]},
              ("provisional",)) == [])
    check("fr5 stale-full-run needs `wholeRunTs` on the row - a PROVISIONAL phase "
          "with no run named at all (never measured, ever) is not YET stale, "
          "only unwritten",
          M.evaluate_gate(_fr_prov, ("stale-full-run",)) == []
          and M.stale_full_runs(_fr_prov) is None)
    _fr_stale = {
        "fullRun": {"P1": {"answer": "provisional", "basis": "does not contain X",
                           "runId": "r-answer", "wholeRunId": "r2",
                           "wholeRunTs": "2026-04-01T00:00:00Z"}},
        "phases": [{"id": "P1", "mergedAt": "2026-03-01T00:00:00Z"}],
    }
    check("fr6 THE SHARPER CLAIM: a full run recorded AFTER this phase merged "
          "and still not containing it IS stale, naming the run and both moments",
          M.evaluate_gate(_fr_stale, ("stale-full-run",)) == ["stale-full-run"]
          and "r2" in " ".join(M.stale_full_runs(_fr_stale))
          and "r-answer" not in " ".join(M.stale_full_runs(_fr_stale))
          and "2026-03-01T00:00:00Z" in " ".join(M.stale_full_runs(_fr_stale))
          and "2026-04-01T00:00:00Z" in " ".join(M.stale_full_runs(_fr_stale)))
    _fr_before = {
        "fullRun": {"P1": {"answer": "provisional", "basis": "does not contain X",
                           "runId": "r0", "wholeRunId": "r0",
                           "wholeRunTs": "2026-01-01T00:00:00Z"}},
        "phases": [{"id": "P1", "mergedAt": "2026-03-01T00:00:00Z"}],
    }
    check("fr7 SECOND DIRECTION: a full run recorded BEFORE the merge is not "
          "stale - the plan has simply not been re-measured since, which is "
          "`provisional`'s claim already and not a sharper one",
          M.evaluate_gate(_fr_before, ("stale-full-run",)) == []
          and M.stale_full_runs(_fr_before) is None)
    # A HEAD RECORDED AFTER THE FACT is the parent's head at `mergedHeadAt`, not the
    # merge's own commit, so a whole-bearing run recorded between the merge and
    # that moment contains the merge but not the head - and "ran after and still
    # does not contain it" would be false about it. Measured from `mergedHeadAt`.
    _fr_between = {
        "fullRun": {"P1": {"answer": "provisional", "basis": "does not contain X",
                           "runId": "r1", "wholeRunId": "r1",
                           "wholeRunTs": "2026-04-01T00:00:00Z"}},
        "phases": [{"id": "P1", "mergedAt": "2026-03-01T00:00:00Z",
                    "mergedHeadAt": "2026-05-01T00:00:00Z"}],
    }
    check("fr7b a whole-bearing run recorded BETWEEN the merge and a head recorded "
          "after the fact is never stale - it ran before the head it is measured "
          "against existed: %r" % (M.stale_full_runs(_fr_between),),
          M.evaluate_gate(_fr_between, ("stale-full-run",)) == []
          and M.stale_full_runs(_fr_between) is None)
    _fr_after_head = {
        "fullRun": {"P1": {"answer": "provisional", "basis": "does not contain X",
                           "runId": "r3", "wholeRunId": "r3",
                           "wholeRunTs": "2026-06-01T00:00:00Z"}},
        "phases": [{"id": "P1", "mergedAt": "2026-03-01T00:00:00Z",
                    "mergedHeadAt": "2026-05-01T00:00:00Z"}],
    }
    stale_after = " ".join(M.stale_full_runs(_fr_after_head) or [])
    check("fr7c SECOND DIRECTION: a run recorded AFTER that head was recorded and "
          "still not containing it IS stale, and the sentence names the moment it "
          "was measured against - the head's, not the merge's: %r" % (stale_after,),
          M.evaluate_gate(_fr_after_head, ("stale-full-run",)) == ["stale-full-run"]
          and "r3" in stale_after and "2026-05-01T00:00:00Z" in stale_after
          and "mergedHeadAt" in stale_after)
    _fr_rows = M.rollup({"phases": [
        {"id": "P1", "title": "t", "status": "done", "tasks": [],
         "mergedAt": "2026-03-01T00:00:00Z",
         "mergedHeadAt": "2026-05-01T00:00:00Z"},
        {"id": "P2", "title": "t", "status": "done", "tasks": [],
         "mergedAt": "2026-03-01T00:00:00Z"}]}, [], [])["phases"]
    check("fr7d the rollup's phase rows CARRY mergedHeadAt verbatim - absent as "
          "None - so the comparison above is reachable from a real plan and not "
          "only from a hand-built summary: %r"
          % ([(r.get("id"), r.get("mergedHeadAt")) for r in _fr_rows],),
          [(r.get("id"), r.get("mergedHeadAt")) for r in _fr_rows]
          == [("P1", "2026-05-01T00:00:00Z"), ("P2", None)])
    check("fr8 DEFAULT_GATE PINNED WHOLE, so widening it to include either "
          "condition is a deliberate edit that goes red first rather than a "
          "merge that quietly starts failing other people's builds",
          M.DEFAULT_GATE == ("invalid", "open-high-bugs", "blocked-tasks"))
    check("fr9 ...and both ARE accepted by --fail-on, which is the direction "
          "that fails if fr8 is satisfied by dropping them everywhere",
          "provisional" in M.CONDITIONS and "stale-full-run" in M.CONDITIONS
          and "provisional" not in M.DEFAULT_GATE
          and "stale-full-run" not in M.DEFAULT_GATE)

    # --- (fu) a merged phase whose full-run answer is UNKNOWN --------------------
    # `provisional` refuses UNKNOWN on purpose (fr4), which left a plan whose third
    # place cannot be answered at all green under every condition the gate knew.
    # Each of the three causes `full_run_block` can hand back is a row here, with
    # the basis the producer writes, so a condition that recognised only one of
    # them - the ledger read is the cause most easily forgotten, being produced
    # outside `full_status` - goes red by the cause it forgot.
    _fu_reader = getattr(M, "unknown_full_runs", None)
    _fu_bases = {
        "P1": "phase P1 records no mergedHead, so ancestry cannot be asked at all",
        "P2": "whether abc is contained in run r1's head could not be "
              "established: git exited 128",
        "P3": _vocab_sf.LEDGER_READ_FAILED % ("disk said no",),
        "P4": _vocab_sf.LEDGER_LOCATION_FAILED % ("no project root",),
    }
    _fu_mixed = {"fullRun": dict(
        [(pid, {"answer": _vocab_sf.FULL_STATUS_UNKNOWN, "basis": b, "runId": None})
         for pid, b in _fu_bases.items()]
        + [("P5", {"answer": _vocab_sf.FULL_STATUS_WHOLE, "basis": "contained",
                   "runId": "r1"}),
           ("P6", {"answer": _vocab_sf.FULL_STATUS_NOT_DECLARED, "basis": "none",
                   "runId": None}),
           ("P7", {"answer": _vocab_sf.FULL_STATUS_PROVISIONAL, "basis": "not yet",
                   "runId": None})])}
    _fu_lines = (_fu_reader(_fu_mixed) or []) if _fu_reader else []
    check("fu1 a merged phase reading UNKNOWN fails --fail-on unknown-full-run, "
          "one line per phase, each naming its phase and full_status's basis - "
          "for every cause: no mergedHead, git could not answer, the ledger "
          "could not be read or located: %r" % (_fu_lines,),
          M.evaluate_gate(_fu_mixed, ("unknown-full-run",)) == ["unknown-full-run"]
          and len(_fu_lines) == len(_fu_bases)
          and all(any(ln.startswith("phase %s:" % pid) and b in ln
                      for ln in _fu_lines)
                  for pid, b in _fu_bases.items()))
    check("fu2 THE ALLOW CASE: WHOLE and NOT_DECLARED pass, and so does "
          "PROVISIONAL - that is `provisional`'s claim, not this one's",
          _fu_reader is not None
          and not any(("phase %s:" % pid) in " ".join(_fu_lines)
                      for pid in ("P5", "P6", "P7"))
          and M.evaluate_gate(
              {"fullRun": {"P5": _fu_mixed["fullRun"]["P5"],
                           "P6": _fu_mixed["fullRun"]["P6"],
                           "P7": _fu_mixed["fullRun"]["P7"]}},
              ("unknown-full-run",)) == [])
    check("fu3 a plan naming no meta.fullGate is never tripped - its block is "
          "`{}`, the silence `full_run_block` returns before reading a ledger",
          _fu_reader is not None and _fu_reader({"fullRun": {}}) is None
          and M.evaluate_gate({"fullRun": {}}, ("unknown-full-run",)) == [])
    check("fu4 a summary with NO fullRun block FAILS it - nobody asked is not "
          "an answer, the same three states `provisional` keeps",
          _fu_reader is not None and _fu_reader({}) is not None
          and M.evaluate_gate({}, ("unknown-full-run",)) == ["unknown-full-run"])
    check("fu5 OPT-IN: accepted by --fail-on and outside DEFAULT_GATE, and "
          "`provisional` still does not count the UNKNOWN rows fu1 trips on",
          "unknown-full-run" in M.CONDITIONS
          and "unknown-full-run" not in M.DEFAULT_GATE
          and M.evaluate_gate(
              {"fullRun": dict((pid, _fu_mixed["fullRun"][pid])
                               for pid in _fu_bases)},
              ("provisional",)) == [])

    # FULL_RUN_CONDITIONS is what `audit-status.py` fetches the block for, so a
    # reader missing from it is handed no block and reads "never asked" forever.
    # The readers are DERIVED from `evaluate_gate`'s own arms - every condition
    # whose arm reaches the literal "fullRun", directly or through a function of
    # this module it calls - rather than listed a second time here.
    with open(M.__file__, encoding="utf-8") as _fq_fh:
        _fq_tree = ast.parse(_fq_fh.read())
    _fq_defs = dict((n.name, n) for n in _fq_tree.body
                    if isinstance(n, ast.FunctionDef))

    def _fq_reads_block(node, seen):
        for sub in ast.walk(node):
            if isinstance(sub, ast.Constant) and sub.value == "fullRun":
                return True
            if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name)
                    and sub.func.id in _fq_defs and sub.func.id not in seen):
                seen.add(sub.func.id)
                if _fq_reads_block(_fq_defs[sub.func.id], seen):
                    return True
        return False

    def _fq_arm_names(test):
        first = test.values[0] if isinstance(test, ast.BoolOp) else test
        if not (isinstance(first, ast.Compare)
                and isinstance(first.left, ast.Name) and first.left.id == "c"):
            return []
        right = first.comparators[0]
        items = right.elts if isinstance(right, (ast.Tuple, ast.List)) else [right]
        return [e.value for e in items
                if isinstance(e, ast.Constant) and isinstance(e.value, str)]

    _fq_readers = set()
    for _fq_if in ast.walk(_fq_defs["evaluate_gate"]):
        if isinstance(_fq_if, ast.If):
            for _fq_name in _fq_arm_names(_fq_if.test):
                if _fq_reads_block(_fq_if.test, set()):
                    _fq_readers.add(_fq_name)
    _fq_decl = set(getattr(M, "FULL_RUN_CONDITIONS", ()))
    check("fu6 FULL_RUN_CONDITIONS holds every condition whose reader grades "
          "summary['fullRun'], derived from evaluate_gate's arms, and nothing "
          "outside CONDITIONS or beyond those readers: readers %r, declared %r"
          % (sorted(_fq_readers), sorted(_fq_decl)),
          "unknown-full-run" in _fq_readers
          and _fq_readers <= _fq_decl
          and _fq_decl <= set(M.CONDITIONS)
          and _fq_decl <= _fq_readers)

    # --- (ur) a run that stopped mid-phase ---------------------------------------
    # `/audit:phase P5` means "run every ready task, then sign off". A phase
    # planned as waves of parallel subagents committed wave one, named wave two
    # and ENDED THE TURN. Nothing had blocked it and no gate had been asked
    # anything - the state sat on disk, knowable, for a day.
    #
    # THE THIRD ROW IS THE WHOLE RISK, and it is the one these cases spend the
    # most fixtures on: a plan with ready work and NO lock is every planned phase
    # there has ever been. A reading that tripped there would fire on every plan
    # in the world and be muted the same day, so ur2 and ur6 exist to fail if
    # this ever becomes "there is ready work".
    #
    # THE LOCKS ARE REAL, in a scratch repository, taken through `_locks.acquire`
    # and given back through `_locks.release`. A hand-written lock file would
    # encode this file's idea of the shape, and the reader would then be graded
    # against the writer it was written from rather than against the writer that
    # runs.
    _ur_absent = M.unfinished_runs({})
    check("ur1 a summary with NO locks block FAILS the condition: a lock nobody "
          "read is not evidence that a run finished, and this module is layer "
          "two so the block can only ever arrive injected: %r" % (_ur_absent,),
          M.evaluate_gate({}, ["unfinished-run"]) == ["unfinished-run"]
          and "not a pass" in " ".join(_ur_absent or []))
    check("ur9 a `held` entry that is not a lock is REFUSED rather than skipped "
          "- dropping it would shrink a gate whose reader believes it covers "
          "every lock held",
          M.evaluate_gate({"locks": {"held": ["phase-P5"]}, "ready": ["P5.4"]},
                          ["unfinished-run"]) == ["unfinished-run"]
          and "could not be graded" in " ".join(
              M.unfinished_runs({"locks": {"held": ["phase-P5"]},
                                 "ready": ["P5.4"]}) or []))
    check("ur10 ...and so is a block that came back as an error, for g8's "
          "reason: a clean bill of health produced by a crash is the one answer "
          "this must never give",
          M.evaluate_gate({"locks": {"error": "boom"}, "ready": ["P5.4"]},
                          ["unfinished-run"]) == ["unfinished-run"])
    check("ur11 it is NOT in the default gate: a lock lives in the shared git "
          "dir rather than in the tree, so it is never cloned and a fresh CI "
          "checkout holds none - a default carrying this would grade a question "
          "that checkout cannot answer",
          "unfinished-run" in M.CONDITIONS
          and "unfinished-run" not in M.DEFAULT_GATE)

    def _ur_block(check):
        if not shutil.which("git"):
            for _lbl in ("ur2", "ur3", "ur4", "ur5", "ur6", "ur7", "ur8"):
                _harness.skip(check, _lbl, "git is not on PATH, and a lock "
                              "lives in the git dir - there is nowhere to take "
                              "one", True)
            return
        _ur_root = _harness.fixture_root("status-facts-unfinished-")
        _ur_repo = os.path.join(_ur_root, "proj")
        os.makedirs(_ur_repo)
        _harness.git(None, "init", "-q", _ur_repo, prefix=("git",))
        _ur_quiet = lambda *_a, **_k: None          # noqa: E731  (acquire's `out`)
        # THE IDENTITY IS PASSED, NEVER INHERITED. `_locks._identity` falls back
        # to `CLAUDE_PID` and `CLAUDE_CODE_SESSION_ID`, which are set inside a
        # live Claude session and unset in CI - so a lock taken without saying
        # who is taking it records a different pid on the two, and ur3 would be
        # asserting against whichever machine happened to run it. `acquire` and
        # `release` both take both, which is what makes this hermetic.
        _ur_sid = "f301-fixture-session"

        def _ur_plan(done):
            """One phase, two tasks - pending (ready work left) or done (none)."""
            st = "done" if done else "pending"
            return {"meta": {"version": 2},
                    "phases": [{"id": "P5", "title": "waves",
                                "status": "done" if done else "in_progress",
                                "tasks": [
                                    {"id": "P5.4", "title": "t", "status": st},
                                    {"id": "P5.10", "title": "t", "status": st},
                                ]}]}

        def _ur_sum(done=False):
            """The rollup PLUS the injected block, read off the real lock dir."""
            plan = _ur_plan(done)
            out = M.rollup(plan, [], [])
            out["locks"] = _CMD.locks_block(plan, _ur_repo)
            return out

        # ROW 3, AND THE ONLY ROW THAT MATTERS MORE THAN THE OTHERS TWO. Real
        # repository, real lock directory, nothing held, two ready tasks: the
        # ordinary state of every planned phase.
        _ur_s3 = _ur_sum()
        check("ur2 NO LOCK with ready work left is NOT RUNNING - the ordinary "
              "state of every planned phase, and the state this condition must "
              "be silent in. Get it wrong and the signal fires on every plan in "
              "the world and is muted the same day: ready=%r held=%r"
              % (_ur_s3["ready"], _ur_s3["locks"]),
              _ur_s3["ready"] == ["P5.4", "P5.10"]
              and _ur_s3["locks"]["scheme"] is True
              and _ur_s3["locks"]["held"] == []
              and M.unfinished_runs(_ur_s3) is None
              and M.evaluate_gate(_ur_s3, ["unfinished-run"]) == [])
        # ROW 2: nothing held, nothing ready. Worded apart from ur2 because it is
        # a different state reaching the same verdict, and a reading that folded
        # them would answer one of the two by accident.
        _ur_s2 = _ur_sum(done=True)
        check("ur5 no lock and NO ready work is a finished plan, which is also "
              "silent - the same verdict as ur2 from the opposite half of the "
              "table, so neither row can be the one carrying it: ready=%r"
              % (_ur_s2["ready"],),
              _ur_s2["ready"] == []
              and M.unfinished_runs(_ur_s2) is None)

        # ROW 1, and the lock is TAKEN by this process, so it is live by
        # construction rather than by assertion.
        _ur_took = _lockmod.held(_lockmod.acquire(
            _ur_repo, "phase-P5", note="/audit:phase P5", session=_ur_sid,
            pid=os.getpid(), out=_ur_quiet))
        _ur_s1 = _ur_sum()
        _ur_rows = M.unfinished_runs(_ur_s1)
        check("ur3 A LOCK HELD WITH READY WORK LEFT IS AN UNFINISHED RUN, and "
              "the sentence carries the phase, how much was left, the "
              "liveness basis that makes the claim checkable and the command "
              "that picks it up: %r" % (_ur_rows,),
              _ur_took and _ur_rows is not None and len(_ur_rows) == 1
              and "phase P5" in _ur_rows[0]
              and "2 task(s) still ready" in _ur_rows[0]
              and str(os.getpid()) in _ur_rows[0]
              and "/audit:phase P5" in _ur_rows[0]
              and M.evaluate_gate(_ur_s1, ["unfinished-run"])
              == ["unfinished-run"])
        # THE OTHER HALF OF ROW 1's PAIR: the lock is still held, and the run had
        # nowhere left to go. That is a sign-off in flight or a lock to give
        # back, and `/audit:doctor` is the surface for it.
        _ur_s4 = _ur_sum(done=True)
        check("ur4 ...but a lock held with NO ready work left is silent: the run "
              "had nowhere to go, so a held lock is a sign-off in flight rather "
              "than a stopped run. This is the case that fails if the reading "
              "becomes 'a lock is held': held=%r"
              % ([r["name"] for r in _ur_s4["locks"]["held"]],),
              [r["name"] for r in _ur_s4["locks"]["held"]] == ["phase-P5"]
              and M.unfinished_runs(_ur_s4) is None)
        # THE INDEX LOCK IS NOT A RUN. Taken and given back inside one mutating
        # command, so a reading that counted it would fire on `/audit:task add`.
        # COUNTED rather than found: with both locks on disk exactly one run is
        # reported, which is what fails if the prefix stops being read.
        _lockmod.acquire(_ur_repo, "index", note="a structural write",
                         session=_ur_sid, pid=os.getpid(), out=_ur_quiet)
        _ur_s5 = _ur_sum()
        check("ur8 an `index` lock is not a phase run - it is taken and given "
              "back inside one mutating command. With both on disk exactly ONE "
              "run is reported, and it is the phase one: held=%r rows=%r"
              % ([r["name"] for r in _ur_s5["locks"]["held"]],
                 M.unfinished_runs(_ur_s5)),
              sorted(r["name"] for r in _ur_s5["locks"]["held"])
              == ["index", "phase-P5"]
              and len(M.unfinished_runs(_ur_s5) or []) == 1
              and "phase P5" in (M.unfinished_runs(_ur_s5) or [""])[0])
        _lockmod.release(_ur_repo, "index", session=_ur_sid, out=_ur_quiet)

        # THE TRANSITION. Same fixture, same ready list, and the lock given back
        # through the writer's own `release`: UNFINISHED has to become NOT
        # RUNNING. A reading anchored on the ready list would answer identically
        # on both sides of this line, which is exactly what it must not do.
        _ur_before = M.unfinished_runs(_ur_sum())
        _lockmod.release(_ur_repo, "phase-P5", session=_ur_sid, out=_ur_quiet)
        _ur_after_sum = _ur_sum()
        check("ur6 THE TRANSITION: releasing the lock with the SAME tasks still "
              "ready takes the verdict from UNFINISHED to NOT RUNNING. Nothing "
              "about the plan changed between the two reads, so a condition that "
              "graded the ready list rather than the lock cannot tell these "
              "apart: before=%r after=%r ready=%r"
              % (_ur_before, M.unfinished_runs(_ur_after_sum),
                 _ur_after_sum["ready"]),
              _ur_before is not None
              and _ur_after_sum["ready"] == ["P5.4", "P5.10"]
              and M.unfinished_runs(_ur_after_sum) is None
              and M.evaluate_gate(_ur_after_sum, ["unfinished-run"]) == [])

        # A STALE LOCK COUNTS, and the pid used is one that has certainly gone:
        # a child this suite started and waited for. Written back through
        # `_locks._write_lock`, so only the pid differs from what `acquire` left.
        _ur_took2 = _lockmod.held(_lockmod.acquire(
            _ur_repo, "phase-P5", note="/audit:phase P5", session=_ur_sid,
            pid=os.getpid(), out=_ur_quiet))
        _ur_path = os.path.join(_lockmod.lock_dir(_ur_repo), "phase-P5.lock")
        _ur_info = _lockmod.read_lock(_ur_path)
        _ur_dead = subprocess.Popen([sys.executable, "-c", "pass"])
        _ur_dead.wait()
        _ur_info["pid"] = _ur_dead.pid
        _lockmod._write_lock(_ur_path, _ur_info)
        _ur_s6 = _ur_sum()
        _ur_stale = M.unfinished_runs(_ur_s6)
        check("ur7 A STALE LOCK COUNTS TOO, and its sentence is the other one. "
              "The liveness verdict resolves every uncertainty to LIVE, so "
              "`gone` is the positive finding that the holder was probed and is "
              "not there - and this was noticed a day later, when the session "
              "that stopped had long exited and its lock was stale. A rule that "
              "graded only live locks would have had nothing to say about the "
              "instance it was written for: %r" % (_ur_stale,),
              _ur_took2 and _ur_s6["locks"]["held"][0]["live"] is False
              and _ur_stale is not None and len(_ur_stale) == 1
              and "is gone" in _ur_stale[0]
              and "/audit:resume" in _ur_stale[0]
              and "release phase-P5" in _ur_stale[0]
              # ...and the two repairs really are different text. Both sentences
              # tripping the same condition is the point; both READING the same
              # would send half the readers to the wrong command.
              and "/audit:resume" not in (_ur_rows or [""])[0]
              and M.evaluate_gate(_ur_s6, ["unfinished-run"])
              == ["unfinished-run"])
        _lockmod.release(_ur_repo, "phase-P5", session=_ur_sid, out=_ur_quiet)

    _harness.stage(check, "ur", _ur_block)

    # --- test evidence: two conditions, and what absence is allowed to mean ----
    # EVERY CASE HERE IS ANCHORED ON A SUBJECT NAME, never on "the list is not
    # empty" and never on "the gate returned []". A condition that matched nothing
    # returns an empty list, which reads exactly like a clean plan, so each fixture
    # carries a subject that MUST be named beside one that must not be.
    def _ev_plan(tasks, phase_ev=None):
        """A one-phase plan whose subjects carry the verdicts given.

        `tasks` is `(id, task status, recorded verdict or None)`; a None verdict
        writes NO block at all, which is the state this whole feature turns on -
        "no run was recorded", which is not a failure.
        """
        rows = []
        for tid, tstatus, verdict in tasks:
            t = {"id": tid, "title": "t", "status": tstatus}
            if verdict is not None:
                t["testEvidence"] = {"runId": "R-" + tid, "status": verdict,
                                     "at": "2026-01-01T00:00:00Z"}
            rows.append(t)
        ph = {"id": "PE", "title": "e", "status": "done", "tasks": rows}
        if phase_ev is not None:
            ph["testEvidence"] = {"runId": "R-PE", "status": phase_ev,
                                  "at": "2026-01-01T00:00:00Z"}
        return {"meta": {"version": 2}, "phases": [ph]}

    # One call site, driven over the vocabulary itself - which is why te2 below
    # has to exist: a loop derived from the set cannot notice the set shrinking.
    for _word in sorted(M.NO_SIGN_OFF_EVIDENCE):
        _ev_s = M.rollup(_ev_plan([("PE.1", "done", "passed"),
                                   ("PE.2", "done", _word)]), [], [])
        check("te1 `%s` cannot sign work off, so failing-tests trips and names "
              "PE.2 - while PE.1, which passed under the same walk, is not in "
              "the list" % (_word,),
              M.evaluate_gate(_ev_s, ("failing-tests",)) == ["failing-tests"]
              and [r["id"] for r in _ev_s["testEvidence"]["failing"]] == ["PE.2"],
              repr(_ev_s["testEvidence"]["failing"]))
    check("te2 the membership is PINNED here, so changing it is a deliberate "
          "edit rather than a side effect - and a loop derived from the set, "
          "like te1's, cannot notice a member being dropped",
          sorted(M.NO_SIGN_OFF_EVIDENCE)
          == ["cancelled", "could-not-run", "failed", "gate-mutated",
              "no-checks", "timed-out"]
          and M.PASSED_EVIDENCE not in M.NO_SIGN_OFF_EVIDENCE
          and M.NO_GATE_EVIDENCE not in M.NO_SIGN_OFF_EVIDENCE,
          repr(sorted(M.NO_SIGN_OFF_EVIDENCE)))
    # NAMED RATHER THAN DERIVED. te1 drives every word in the set, so it
    # would have covered this one the moment it was added - and te2's own
    # argument is that a loop over a set cannot notice the set changing. This is
    # the word whose ABSENCE was the fault, so it gets a case that names it and
    # names the run: a gate that passed its commands and rewrote the files it was
    # grading recorded `passed`, `--fail-on failing-tests` read that word off the
    # pointer, and the work was signed off over a run whose own verdict line said
    # GATE MUTATED THE TREE.
    _gm = M.rollup(_ev_plan([("PE.1", "done", "passed"),
                             ("PE.2", "done", "gate-mutated")]), [], [])
    check("te2b `--fail-on failing-tests` REFUSES a run whose record says the "
          "tree was mutated, and names PE.2 - while PE.1, which really did "
          "pass, is not in the list. Exit 0 is not a verdict when the bytes "
          "under it are the gate's own: %r" % (_gm["testEvidence"]["byStatus"],),
          M.evaluate_gate(_gm, ("failing-tests",)) == ["failing-tests"]
          and [r["id"] for r in _gm["testEvidence"]["failing"]] == ["PE.2"]
          # ...and it is a KNOWN word, so it is judged rather than carried
          # through as an unrecognised one. Folding it into the honest-unknown
          # bucket would pass the gate for the opposite reason.
          and _gm["testEvidence"]["unrecognised"] == []
          and _gm["testEvidence"]["byStatus"] == {"passed": 1,
                                                  "gate-mutated": 1},
          repr(_gm["testEvidence"]))
    with open(os.path.join(_output.PLUGIN_ROOT, "schema",
                           "audit-plan.schema.json"), "r",
              encoding="utf-8") as fh:
        _te_enum = (((json.load(fh).get("$defs") or {}).get("testEvidence") or {})
                    .get("properties") or {}).get("status", {}).get("enum")
    check("te3 ...and the vocabulary IS the schema's, read out of "
          "audit-plan.schema.json rather than re-typed: the enum gaining a "
          "member goes red here and somebody has to decide which side it falls "
          "on, which is the whole reason the classification is a positive set "
          "and not `everything except passed`",
          isinstance(_te_enum, list)
          and sorted(M.KNOWN_EVIDENCE) == sorted(_te_enum),
          repr((sorted(M.KNOWN_EVIDENCE), _te_enum)))
    _te_ok = M.rollup(_ev_plan([("PE.1", "done", "passed"),
                                ("PE.2", "done", "empty-gate")]), [], [])
    check("te4 SECOND DIRECTION: `passed` and `empty-gate` do NOT trip it - one "
          "is the verdict that signs off, the other says no gate was configured "
          "at all - and the walk demonstrably SAW both, which is what stops this "
          "reading as 'the condition matched nothing'",
          M.evaluate_gate(_te_ok, ("failing-tests",)) == []
          and _te_ok["testEvidence"]["byStatus"] == {"passed": 1, "empty-gate": 1}
          and _te_ok["testEvidence"]["recorded"] == 2,
          repr(_te_ok["testEvidence"]))
    _te_gap = M.rollup(_ev_plan([("PE.1", "done", None),
                                 ("PE.2", "pending", None)]), [], [])
    check("te5 ABSENT EVIDENCE IS NOT FAILURE: neither subject records a run and "
          "failing-tests trips on nothing - the reading every manifest written "
          "before the field existed depends on",
          M.evaluate_gate(_te_gap, ("failing-tests",)) == []
          and _te_gap["testEvidence"]["failing"] == []
          and _te_gap["testEvidence"]["recorded"] == 0,
          repr(_te_gap["testEvidence"]))
    check("te6 ...and the SAME fixture DOES trip no-test-evidence, naming every "
          "DONE subject - the phase and the done task, each with its scope - and "
          "not the pending one, which is what tells 'the condition is inert' "
          "apart from 'this plan is clean'",
          M.evaluate_gate(_te_gap, ("no-test-evidence",)) == ["no-test-evidence"]
          and [(r["scope"], r["id"])
               for r in _te_gap["testEvidence"]["missingOnDone"]]
          == [("phase", "PE"), ("task", "PE.1")],
          repr(_te_gap["testEvidence"]["missingOnDone"]))
    _te_covered = M.rollup(_ev_plan([("PE.1", "done", "passed"),
                                     ("PE.2", "pending", None)],
                                    phase_ev="passed"), [], [])
    check("te7 SECOND DIRECTION for no-test-evidence: a done task that DOES "
          "carry a pointer clears it, and the pending task with none never "
          "counted - a version reading 'any task with no evidence' passes te6 "
          "and fails here",
          M.evaluate_gate(_te_covered, ("no-test-evidence",)) == []
          and _te_covered["testEvidence"]["missingOnDone"] == []
          and _te_covered["testEvidence"]["recorded"] == 2,
          repr(_te_covered["testEvidence"]))
    _te_new = M.rollup(_ev_plan([("PE.1", "done", "failed"),
                                 ("PE.2", "done", "quarantined")]), [], [])
    check("te8 a status this build does not recognise is reported as itself and "
          "judged by nothing - NOT folded into `failed`, which is the reading "
          "the schema forbids by name. The known red one beside it is what "
          "proves the condition was live while the new word went unjudged",
          [r["id"] for r in _te_new["testEvidence"]["failing"]] == ["PE.1"]
          and [(r["id"], r["status"])
               for r in _te_new["testEvidence"]["unrecognised"]]
          == [("PE.2", "quarantined")],
          repr(_te_new["testEvidence"]))
    _te_phase = M.rollup(_ev_plan([("PE.1", "done", "passed")],
                                  phase_ev="timed-out"), [], [])
    check("te9 a PHASE's pointer is read too, and the row carries its SCOPE so "
          "a reader is never left guessing which kind of subject went red",
          M.evaluate_gate(_te_phase, ("failing-tests",)) == ["failing-tests"]
          and [(r["scope"], r["id"])
               for r in _te_phase["testEvidence"]["failing"]] == [("phase", "PE")],
          repr(_te_phase["testEvidence"]["failing"]))
    _te_junk = _ev_plan([("PE.1", "done", "failed")], phase_ev="passed")
    _te_junk["phases"][0]["tasks"][0]["testEvidence"] = {"runId": "R", "at": "x"}
    _te_junk["phases"][0]["tasks"].append(
        {"id": "PE.2", "title": "t", "status": "done",
         "testEvidence": "not an object"})
    _te_junk_s = M.rollup(_te_junk, [], [])
    check("te10 a half-written or non-object block reads as SILENCE and not as a "
          "verdict: both subjects land in missingOnDone and neither in failing. "
          "A block with no `status` caches nothing, and picking one for it would "
          "be this module answering a question the manifest did not",
          _te_junk_s["testEvidence"]["failing"] == []
          and [r["id"] for r in _te_junk_s["testEvidence"]["missingOnDone"]]
          == ["PE.1", "PE.2"], repr(_te_junk_s["testEvidence"]))
    _te_cancelled = M.rollup(_ev_plan([("PE.1", "cancelled", None),
                                       ("PE.2", "done", None)],
                                      phase_ev="passed"), [], [])
    check("te11 a CANCELLED task with no evidence is not a gap - nobody is going "
          "to run work that was dropped - so only the done one is named. The "
          "condition is about a claim of completion, not about every task alive",
          [r["id"] for r in _te_cancelled["testEvidence"]["missingOnDone"]]
          == ["PE.2"], repr(_te_cancelled["testEvidence"]["missingOnDone"]))
    check("te12 the DEFAULT gate is spelled out WHOLE here, so moving either "
          "condition into it is a deliberate edit that goes red first rather "
          "than a merge that quietly starts failing other people's builds",
          M.DEFAULT_GATE == ("invalid", "open-high-bugs", "blocked-tasks"),
          repr(M.DEFAULT_GATE))
    check("te13 ...and both ARE accepted by --fail-on, which is the direction "
          "that fails if te12 is satisfied by dropping them everywhere",
          "failing-tests" in M.CONDITIONS and "no-test-evidence" in M.CONDITIONS
          and "failing-tests" not in M.DEFAULT_GATE
          and "no-test-evidence" not in M.DEFAULT_GATE)
    # A cancelled subject's pointer is history: out of every subject list the
    # gate reads, and named in `leftOutCancelled`. The twins keep the rule on
    # the WORKFLOW status - an in_progress task with a failed pointer, or with
    # a pointer whose own word is `cancelled`, still trips the condition.
    _lc_plan = _ev_plan([("PE.1", "done", "passed"),
                         ("PE.2", "cancelled", "failed")], phase_ev="passed")
    _lc_s = M.rollup(_lc_plan, [], [])
    _lc_lists = [k for k in M.EVIDENCE_SUBJECT_KEYS if k != "leftOutCancelled"
                 and any(r["id"] == "PE.2" for r in _lc_s["testEvidence"][k])]
    check("lc1 a CANCELLED task whose pointer says failed is in no subject list "
          "the gate reads, is named once in leftOutCancelled, and "
          "--fail-on failing-tests passes",
          _lc_lists == []
          and [(r["id"], r["status"])
               for r in _lc_s["testEvidence"]["leftOutCancelled"]]
          == [("PE.2", "failed")]
          and M.evaluate_gate(_lc_s, ("failing-tests",)) == []
          and M.evaluate_gate(_lc_s, ("no-test-evidence",)) == [],
          repr((_lc_lists, _lc_s["testEvidence"])))
    _am_plan = _ev_plan([("PE.1", "cancelled", "failed"),
                         ("PE.2", "pending", None)], phase_ev="passed")
    _am_plan["phases"][0]["status"] = "in_progress"
    _am_before = json.loads(json.dumps(
        _am_plan["phases"][0]["tasks"][0]["testEvidence"]))
    _am_s = M.rollup(_am_plan, [], [])
    check("lc2 an AMENDED task - predecessor cancelled with a failed pointer, "
          "successor pending - leaves failing-tests green, and the "
          "predecessor's pointer stays on the record unchanged",
          M.evaluate_gate(_am_s, ("failing-tests",)) == []
          and _am_s["testEvidence"]["failing"] == []
          and _am_plan["phases"][0]["tasks"][0]["testEvidence"] == _am_before
          and _am_before["status"] == "failed"
          and [r["id"] for r in _am_s["testEvidence"]["leftOutCancelled"]]
          == ["PE.1"],
          repr(_am_s["testEvidence"]))
    for _lc_word in ("failed", "cancelled"):
        _lc_ip = M.rollup(_ev_plan([("PE.1", "in_progress", _lc_word)]), [], [])
        check("lc3 an IN_PROGRESS task whose pointer says `%s` still trips "
              "failing-tests and is not left out - the rule reads the "
              "workflow status, never the pointer's word" % (_lc_word,),
              M.evaluate_gate(_lc_ip, ("failing-tests",)) == ["failing-tests"]
              and [r["id"] for r in _lc_ip["testEvidence"]["failing"]]
              == ["PE.1"]
              and _lc_ip["testEvidence"]["leftOutCancelled"] == [],
              repr(_lc_ip["testEvidence"]))
    _te_empty = M.rollup({"meta": {"version": 2}, "phases": []}, [], [])
    check("te14 the block is ALWAYS in the rollup and always whole, even over a "
          "plan with no phases - an empty `failing` list and a block nobody "
          "computed must not look alike to a consumer. The boundary classes are "
          "in the list SPELLED OUT, so adding or dropping one is a deliberate "
          "edit here rather than a shape that changes under a consumer",
          sorted(_te_empty["testEvidence"])
          == ["beforeBoundary", "byStatus", "failing", "leftOutCancelled",
              "missingOnDone", "noVerdict", "recorded", "sinceBoundary",
              "undated", "unrecognised"]
          and _te_empty["testEvidence"]["recorded"] == 0,
          repr(_te_empty.get("testEvidence")))

    # --- one level out: an infrastructure failure is not a failing test ---------
    # The runner recorded `failed` for a run the OS killed, so `failing-tests`
    # counted it as a red suite. The word on the record is `could-not-run` now
    # (see `run-test-gate.ended_by_signal`) and this is the other half: the
    # gate's OWN vocabulary went on folding "the run never answered" into the
    # same list as "the suite came back red", so no surface could say which it
    # had. The condition still trips on the union - narrowing it would turn a
    # refusal somebody's pipeline gets today into a pass on upgrade - and the
    # split is what makes the distinction reportable.
    _nv = M.rollup(_ev_plan([("PE.1", "done", "failed"),
                             ("PE.2", "done", "could-not-run"),
                             ("PE.3", "done", "timed-out"),
                             ("PE.4", "done", "passed")]), [], [])
    check("te23 THE SPLIT: a run the OS ended and a run that came back RED are "
          "both in `failing` - the exit code is unchanged, deliberately - while "
          "`noVerdict` names the two that never answered and NOT the red one. "
          "Counted rather than merely found, because a version putting every "
          "no-sign-off row in both lists passes an `in` assertion: %r"
          % ([(r["id"], r["status"]) for r in
              _nv["testEvidence"]["noVerdict"]],),
          M.evaluate_gate(_nv, ("failing-tests",)) == ["failing-tests"]
          and [r["id"] for r in _nv["testEvidence"]["failing"]] == ["PE.1",
                                                                    "PE.2",
                                                                    "PE.3"]
          and [r["id"] for r in _nv["testEvidence"]["noVerdict"]] == ["PE.2",
                                                                      "PE.3"],
          repr(_nv["testEvidence"]["byStatus"]))
    _nv_red = M.rollup(_ev_plan([("PE.1", "done", "failed"),
                                 ("PE.2", "done", "passed")]), [], [])
    check("te24 SECOND DIRECTION, and it is the case that looks vacuous: a plan "
          "whose only bad pointer is a REAL red suite reports an EMPTY "
          "`noVerdict` while `failing` names it. It passes on the build that has "
          "no split at all, and it is the only case that fails when `noVerdict` "
          "becomes a copy of `failing` - which is how the fold this exists to "
          "end would come back: %r"
          % (_nv_red["testEvidence"]["noVerdict"],),
          _nv_red["testEvidence"]["noVerdict"] == []
          and [r["id"] for r in _nv_red["testEvidence"]["failing"]] == ["PE.1"]
          and M.evaluate_gate(_nv_red, ("failing-tests",)) == ["failing-tests"])
    check("te25 the halves PARTITION the union, and the direction that has to "
          "be checked is CONTAINMENT. `ANSWERED_NO_SIGN_OFF` is the union MINUS "
          "the no-verdict words, so disjointness and the union come free by "
          "subtraction - what subtraction cannot catch is a word in "
          "`NO_VERDICT_EVIDENCE` that is NOT in the union, which would put rows "
          "in `noVerdict` that the gate never trips on. The union is the "
          "literal because `_areas.py` reads its members out of this file's "
          "SOURCE to grade orchestrator.md, and a computed union leaves that "
          "anchor matching nothing: %r + %r"
          % (sorted(M.NO_VERDICT_EVIDENCE), sorted(M.ANSWERED_NO_SIGN_OFF)),
          M.NO_VERDICT_EVIDENCE <= M.NO_SIGN_OFF_EVIDENCE
          and M.NO_SIGN_OFF_EVIDENCE == (M.NO_VERDICT_EVIDENCE
                                         | M.ANSWERED_NO_SIGN_OFF)
          and not (M.NO_VERDICT_EVIDENCE & M.ANSWERED_NO_SIGN_OFF)
          and sorted(M.NO_VERDICT_EVIDENCE) == ["cancelled", "could-not-run",
                                                "timed-out"]
          and sorted(M.ANSWERED_NO_SIGN_OFF) == ["failed", "gate-mutated",
                                                 "no-checks"]
          and M.PASSED_EVIDENCE not in M.NO_VERDICT_EVIDENCE
          and M.NO_GATE_EVIDENCE not in M.NO_VERDICT_EVIDENCE)
    # THROUGH `attempt` FROM HERE DOWN: both cases are about a call NOT raising, and
    # a raise inside a `check()` argument escapes the whole body - so the very
    # failure they exist to catch would arrive as an unattributed traceback with
    # these two cases never printed at all.
    _te_ok_e, _te_e = _harness.attempt(M.evidence_subjects, {}, "failing")
    _te_ok_n, _te_n = _harness.attempt(M.evidence_subjects, None, "missingOnDone")
    check("te15 `evidence_subjects` over a summary carrying no block is [] and "
          "not a raise - and here that empty really IS 'nothing to report', "
          "because rollup computes the block unconditionally. Contrast g5, where "
          "an absent INJECTED block means 'nobody looked' and must trip: %r"
          % ((_te_e, _te_n),),
          _te_ok_e and _te_e == [] and _te_ok_n and _te_n == []
          and M.evidence_subjects(_te_new, "failing")
          == _te_new["testEvidence"]["failing"])
    _te_ok_r, _te_r = _harness.attempt(M.evidence_rows, "nope")
    _te_ok_ru, _te_ru = _harness.attempt(M.rollup, "nope", [], [])
    check("te16 a non-dict manifest is an empty block rather than an "
          "AttributeError - the same call r5 makes for the rest of the rollup, "
          "because a read-only surface must RENDER a broken plan: %r"
          % ((_te_r, _te_ru if not _te_ok_ru else "<rollup ok>"),),
          _te_ok_r and _te_r == [] and _te_ok_ru
          and isinstance(_te_ru, dict)
          and (_te_ru.get("testEvidence") or {}).get("recorded") == 0)

    # `evidence_subjects` promises a subject LIST, and `block.get(key) or []`
    # kept that promise only for the keys that happen to hold one. `recorded` is an
    # int and `byStatus` a dict, so a non-zero count came back AS THE INT out of a
    # function whose every caller feeds it to `len()`, to a list comprehension and
    # to a truth test that a gate verdict hangs off.
    _te_int_ok, _te_int = _harness.attempt(M.evidence_subjects, _te_new,
                                           "recorded")
    _te_map_ok, _te_map = _harness.attempt(M.evidence_subjects, _te_new,
                                           "byStatus")
    check("te17 a key naming no subject list is REFUSED BY NAME rather than "
          "answered. The block really does carry a non-zero `recorded` here, "
          "which is the value the old read handed back: `or []` only substitutes "
          "for a FALSY one, so the empty plan every reviewer tries looks fine and "
          "the populated one leaks an int: %r" % ((_te_int, _te_map),),
          _te_new["testEvidence"]["recorded"] == 2
          and not _te_int_ok and "recorded" in _te_int
          and not _te_map_ok and "byStatus" in _te_map)
    check("te18 SECOND DIRECTION: every key that DOES name a subject list comes "
          "back as that very list, and the legal set is DERIVED from the block's "
          "own shape rather than typed a second time - so a subject list added "
          "later is accepted without an edit here, and `recorded` cannot be "
          "written into it by hand",
          sorted(M.EVIDENCE_SUBJECT_KEYS)
          == ["beforeBoundary", "failing", "leftOutCancelled", "missingOnDone",
              "noVerdict", "sinceBoundary", "undated", "unrecognised"]
          and all(M.evidence_subjects(_te_new, k) is _te_new["testEvidence"][k]
                  for k in M.EVIDENCE_SUBJECT_KEYS)
          and [(r["id"], r["status"])
               for r in M.evidence_subjects(_te_new, "unrecognised")]
          == [("PE.2", "quarantined")],
          repr(sorted(M.EVIDENCE_SUBJECT_KEYS)))

    # The two conditions read the SAME scopes. `failing-tests` always read
    # both, and a `no-test-evidence` that read only tasks was blind to exactly the
    # sign-off it exists to ask about - `run-test-gate.py --record` points
    # `phase.testEvidence` at the phase gate, and no task pointer stands in for it.
    _te_ph_gap = M.rollup(_ev_plan([("PE.1", "done", "passed")]), [], [])
    _te_ph_ok = M.rollup(_ev_plan([("PE.1", "done", "passed")],
                                  phase_ev="passed"), [], [])
    check("te19 a DONE PHASE with no pointer is a gap too, named with its scope. "
          "Every task under it recorded a run, so a task-only reading exits "
          "clean over a phase nothing signed off - the one shape this condition "
          "was asked for",
          M.evaluate_gate(_te_ph_gap, ("no-test-evidence",))
          == ["no-test-evidence"]
          and [(r["scope"], r["id"])
               for r in _te_ph_gap["testEvidence"]["missingOnDone"]]
          == [("phase", "PE")],
          repr(_te_ph_gap["testEvidence"]["missingOnDone"]))
    check("te20 SECOND DIRECTION: the same plan with the phase's own pointer in "
          "place clears the condition, and the walk demonstrably saw BOTH "
          "subjects - which is what stops te19 reading as 'this condition now "
          "matches every phase'",
          M.evaluate_gate(_te_ph_ok, ("no-test-evidence",)) == []
          and _te_ph_ok["testEvidence"]["missingOnDone"] == []
          and _te_ph_ok["testEvidence"]["recorded"] == 2,
          repr(_te_ph_ok["testEvidence"]))
    _te_hand = {"testEvidence": {"failing": "not a list",
                                "missingOnDone": [{"scope": "task",
                                                   "id": "PE.9"}]}}
    check("te22 ...and a LEGAL key whose value is not a list is [] as well - a "
          "hand-built summary is data, not a caller, so the reasoning for an "
          "absent block applies to it unchanged. The sibling key in the same "
          "block DOES carry a list and comes back whole, which is what stops "
          "this reading as 'the function answers [] to everything'",
          M.evidence_subjects(_te_hand, "failing") == []
          and [r["id"] for r in M.evidence_subjects(_te_hand, "missingOnDone")]
          == ["PE.9"], repr(_te_hand))
    _te_ph_run = _ev_plan([("PE.1", "done", "passed")])
    _te_ph_run["phases"][0]["status"] = "in_progress"
    _te_ph_run_s = M.rollup(_te_ph_run, [], [])
    check("te21 ...and a phase still IN PROGRESS with no pointer is not a gap "
          "either: the condition asks about a claim of completion, which is the "
          "same rule te11 pins for a cancelled task. The recorded count proves "
          "the walk reached this plan at all",
          _te_ph_run_s["testEvidence"]["missingOnDone"] == []
          and M.evaluate_gate(_te_ph_run_s, ("no-test-evidence",)) == []
          and _te_ph_run_s["testEvidence"]["recorded"] == 1,
          repr(_te_ph_run_s["testEvidence"]))

    # --- (eb) the evidence boundary: which gaps COULD have been recorded ------
    # `no-test-evidence` asked whether finished work is backed by a recorded run
    # and never whether it COULD have been, so a plan adopted mid-flight failed
    # on every subject finished before the recorder existed. The boundary is the
    # earliest moment anything says recording existed at all, and it arrives
    # here FROM A CALLER: `_evidence_io` is this module's layer-mate, a
    # layer-mate may not be imported, and `rollup` therefore takes the block the
    # way it already takes `usage`.
    _EB_AT = "2026-06-02T15:38:00Z"
    _eb_asked = _ebio.boundary_of({"at": _EB_AT}, None)
    _eb_silent = _ebio.boundary_of(None, None)

    def _eb_plan(tasks, merged=None):
        """A one-phase plan of DONE subjects that record NOTHING.

        `tasks` is `(id, completedAt or None)`. No subject carries a pointer, so
        every one of them is a gap and the only question left is which side of
        the boundary it sits on.
        """
        rows = [{"id": tid, "title": "t", "status": "done",
                 "completedAt": done} for tid, done in tasks]
        return {"meta": {"version": 2},
                "phases": [{"id": "PE", "title": "e", "status": "done",
                            "mergedAt": merged, "tasks": rows}]}

    def _eb_ids(summary, key):
        return [r.get("id") for r in M.evidence_subjects(summary, key)]

    _eb_pre = _eb_plan([("PE.1", "2026-05-01T00:00:00Z")],
                       merged="2026-05-01T00:00:00Z")
    _eb_post = _eb_plan([("PE.1", "2026-07-01T00:00:00Z")],
                        merged="2026-07-01T00:00:00Z")
    _eb_unasked_s = M.rollup(_eb_post, [], [])
    check("eb1 NOBODY ASKED and NOTHING WAS RECORDED are different answers. "
          "With no boundary handed in, the done subjects still trip the "
          "condition and land in `%s`, nothing is excused, and the rollup "
          "carries no `evidenceBoundary` key at all - the seam `usage` already "
          "sits on, so a consumer reads 'no key' as 'nobody computed one' "
          "without a second probe" % (M.GAP_SINCE,),
          M.evaluate_gate(_eb_unasked_s, ("no-test-evidence",))
          == ["no-test-evidence"]
          and _eb_ids(_eb_unasked_s, M.GAP_SINCE) == ["PE", "PE.1"]
          and _eb_ids(_eb_unasked_s, M.GAP_BEFORE) == []
          and _eb_ids(_eb_unasked_s, M.GAP_UNDATED) == []
          and "evidenceBoundary" not in _eb_unasked_s,
          repr(_eb_unasked_s.get("testEvidence")))
    _eb_silent_s = M.rollup(_eb_post, [], [], boundary=_eb_silent)
    # BOUND, NOT INDEXED INSIDE THE CHECK. A rollup that stopped carrying the key
    # raises out of a `check()` argument and takes every case after it with it -
    # te15's hazard - so the block is read once here and judged by isinstance,
    # which fails THIS case by name and lets the rest run.
    _eb_silent_b = _eb_silent_s.get("evidenceBoundary")
    check("eb2 ...and a boundary that WAS asked and answers nothing excuses "
          "everything: no key states a moment and no run is readable, so no "
          "work in this plan could have carried evidence. The gate passes and "
          "the basis travels in the payload to say why - a null with no "
          "sentence beside it would leave the reader to infer the reason",
          M.evaluate_gate(_eb_silent_s, ("no-test-evidence",)) == []
          and _eb_ids(_eb_silent_s, M.GAP_BEFORE) == ["PE", "PE.1"]
          and _eb_ids(_eb_silent_s, M.GAP_SINCE) == []
          and isinstance(_eb_silent_b, dict)
          and _eb_silent_b.get("at") is None
          and "no run is readable" in str(_eb_silent_b.get("basis")),
          repr(_eb_silent_b))
    _eb_mix = _eb_plan([("PE.1", "2026-05-01T00:00:00Z"),
                        ("PE.2", "2026-07-01T00:00:00Z")],
                       merged="2026-05-01T00:00:00Z")
    _eb_mix_s = M.rollup(_eb_mix, [], [], boundary=_eb_asked)
    check("eb3 pre-boundary work is EXCUSED and post-boundary work in the SAME "
          "plan is not - one fixture, both directions, which is what stops "
          "this reading as 'the boundary excuses everything' or as 'it excuses "
          "nothing'",
          _eb_ids(_eb_mix_s, M.GAP_BEFORE) == ["PE", "PE.1"]
          and _eb_ids(_eb_mix_s, M.GAP_SINCE) == ["PE.2"]
          and M.evaluate_gate(_eb_mix_s, ("no-test-evidence",))
          == ["no-test-evidence"],
          repr(_eb_mix_s["testEvidence"]))
    _eb_on_s = M.rollup(_eb_plan([("PE.1", _EB_AT)], merged=_EB_AT), [], [],
                        boundary=_eb_asked)
    check("eb4 the boundary MOMENT is inside recording, not before it: a "
          "subject finished at the very instant of the earliest evidence is "
          "NOT excused. `<` and `<=` disagree on this fixture and nowhere "
          "else, which is why it is written as its own case",
          _eb_ids(_eb_on_s, M.GAP_BEFORE) == []
          and _eb_ids(_eb_on_s, M.GAP_SINCE) == ["PE", "PE.1"],
          repr(_eb_on_s["testEvidence"]))
    _eb_undated_s = M.rollup(_eb_plan([("PE.1", None)],
                                      merged="2026-05-01T00:00:00Z"),
                             [], [], boundary=_eb_asked)
    check("eb5 a done subject the plan cannot date FAILS, and is named APART "
          "from one the recorder existed for. The repairs differ - run the "
          "gate, versus set the stamp - so a reader must be able to tell which "
          "they have without opening the manifest. The phase beside it IS "
          "dated and IS excused, which is what proves the walk saw both",
          _eb_ids(_eb_undated_s, M.GAP_UNDATED) == ["PE.1"]
          and _eb_ids(_eb_undated_s, M.GAP_SINCE) == []
          and _eb_ids(_eb_undated_s, M.GAP_BEFORE) == ["PE"]
          and M.evaluate_gate(_eb_undated_s, ("no-test-evidence",))
          == ["no-test-evidence"],
          repr(_eb_undated_s["testEvidence"]))
    # LEXICALLY LATER, CHRONOLOGICALLY EARLIER. `_evidence_io.earliest_recorded`
    # compares ledger stamps as TEXT and says why it may: every row is written
    # by one formatter in one UTC spelling. `completedAt` is a PLAN field a
    # human writes, so the same shortcut here excuses the wrong subjects - these
    # two sit a minute either side of the boundary and sort the other way round
    # as text.
    _eb_tz_s = M.rollup(_eb_plan([("PE.1", "2026-06-02T17:37:00+02:00"),
                                  ("PE.2", "2026-06-02T13:39:00-02:00")],
                                 merged="2026-05-01T00:00:00Z"),
                        [], [], boundary=_eb_asked)
    check("eb6 an offset stamp is compared AS A MOMENT and not as text: PE.1 "
          "reads 17:37+02:00, later than the boundary as a string and a minute "
          "earlier as a time, so it is excused; PE.2 reads 13:39-02:00, "
          "earlier as a string and a minute later as a time, so it is not. A "
          "text comparison gets both of them backwards",
          _eb_ids(_eb_tz_s, M.GAP_BEFORE) == ["PE", "PE.1"]
          and _eb_ids(_eb_tz_s, M.GAP_SINCE) == ["PE.2"],
          repr(_eb_tz_s["testEvidence"]))
    _eb_junk_s = M.rollup(_eb_plan([("PE.1", "last Tuesday")],
                                   merged="2026-05-01T00:00:00Z"),
                          [], [], boundary=_eb_asked)
    check("eb7 a stamp nothing can read DATES NOTHING, so it is `%s` and never "
          "excused - a parser answering the epoch for an unreadable string "
          "would put every one of them before the boundary, which is the "
          "direction that widens an excuse in silence" % (M.GAP_UNDATED,),
          _eb_ids(_eb_junk_s, M.GAP_UNDATED) == ["PE.1"]
          and _eb_ids(_eb_junk_s, M.GAP_BEFORE) == ["PE"],
          repr(_eb_junk_s["testEvidence"]))
    _eb_bad_b = _ebio.boundary_of({"at": "whenever"}, None)
    _eb_bad_s = M.rollup(_eb_pre, [], [], boundary=_eb_bad_b)
    check("eb8 ...and a BOUNDARY stating a moment nothing can read excuses "
          "nothing either. This is eb3's excused fixture exactly, so the case "
          "is the comparison failing rather than the plan being post-boundary",
          _eb_bad_b["at"] == "whenever"
          and _eb_ids(_eb_bad_s, M.GAP_BEFORE) == []
          and _eb_ids(_eb_bad_s, M.GAP_SINCE) == ["PE", "PE.1"]
          and M.evaluate_gate(_eb_bad_s, ("no-test-evidence",))
          == ["no-test-evidence"],
          repr(_eb_bad_s["testEvidence"]))
    _eb_torn = _ebio.boundary_of(
        {"at": _EB_AT}, None,
        unknown=["a ledger row could not be parsed, and it may carry an "
                 "earlier run than any that could"])
    _eb_torn_s = M.rollup(_eb_pre, [], [], boundary=_eb_torn)
    check("eb9 A SOURCE THAT COULD NOT BE ASKED WIDENS THE EXCUSE, and the "
          "gate says so by FAILING. The unaskable source may have held an "
          "EARLIER moment, so the boundary may be later than the truth and the "
          "work excused on it may not deserve to be. Nothing here is `%s` and "
          "nothing is `%s`, so without this arm the build goes green on an "
          "excuse nobody could check" % (M.GAP_SINCE, M.GAP_UNDATED),
          M.evaluate_gate(_eb_torn_s, ("no-test-evidence",))
          == ["no-test-evidence"]
          and _eb_ids(_eb_torn_s, M.GAP_SINCE) == []
          and _eb_ids(_eb_torn_s, M.GAP_UNDATED) == []
          and _eb_ids(_eb_torn_s, M.GAP_BEFORE) == ["PE", "PE.1"]
          and M.unevidenced(_eb_torn_s)["unsound"] == _eb_torn["unknown"],
          repr(M.unevidenced(_eb_torn_s)))
    _eb_torn_ok = M.rollup(_ev_plan([("PE.1", "done", "passed")],
                                    phase_ev="passed"), [], [],
                           boundary=_eb_torn)
    check("eb10 SECOND DIRECTION for eb9: the SAME unaskable source over a "
          "plan the boundary excused nothing in adds no failure of its own - "
          "nothing rested on it. Without this half eb9 is satisfied by a "
          "condition that fails whenever `unknown` is non-empty, which would "
          "red every build carrying one torn ledger line",
          M.unevidenced(_eb_torn_ok)["unsound"] == []
          and _eb_ids(_eb_torn_ok, M.GAP_BEFORE) == []
          and _eb_torn_ok["testEvidence"]["recorded"] == 2
          and M.evaluate_gate(_eb_torn_ok, ("no-test-evidence",)) == [],
          repr(M.unevidenced(_eb_torn_ok)))

    # A LEDGER WHOSE ONLY RUN CARRIES NO ts, read from disk by the real door:
    # a run IS recorded, so "nothing was recorded" is false, and where it falls
    # is unknown - the excuse over the pre-boundary subjects cannot be trusted.
    _eb_disk = _harness.fixture_root("status-facts-no-ts-")
    try:
        os.makedirs(os.path.join(_eb_disk, ".claude"))
        os.makedirs(os.path.join(_eb_disk, "docs", "audit"))
        with open(os.path.join(_eb_disk, ".claude", "audit.config.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        _eb_plan_path = os.path.join(_eb_disk, "docs", "audit",
                                     "audit-plan.json")
        with open(_eb_plan_path, "w", encoding="utf-8") as fh:
            json.dump(_eb_pre, fh)
        _eb_evdir = _ebio.evidence_dir(_eb_disk)
        os.makedirs(_eb_evdir)
        with open(os.path.join(_eb_evdir, "2026-06.w.jsonl"), "w",
                  encoding="utf-8") as fh:
            fh.write(json.dumps({"runId": "R-no-ts", "scope": "task",
                                 "status": "passed"}) + "\n")
        _eb_nots = _ebio.evidence_boundary(_eb_disk, _eb_plan_path)
    finally:
        _harness.remove_tree(_eb_disk)
    _eb_nots_s = M.rollup(_eb_pre, [], [], boundary=_eb_nots)
    check("eb18 RED-FIRST: a ledger whose run carries NO ts does not excuse "
          "in silence - the run is named in `unknown`, so the gate FAILS the "
          "excuse, and the basis does not claim no run is readable: %r"
          % (_eb_nots,),
          M.evaluate_gate(_eb_nots_s, ("no-test-evidence",))
          == ["no-test-evidence"]
          and any("R-no-ts" in u for u in _eb_nots["unknown"])
          and "no run is readable" not in _eb_nots["basis"],
          repr(M.unevidenced(_eb_nots_s)))
    # A DATE-ONLY evidenceSince, as a person writes it: the start of that day
    # in UTC. The consumer reads what the producer hands it, so a subject
    # finished before the day is excused and one finished after it is not.
    _eb_day = _ebio.boundary_of({"at": "2026-09-01"}, None)
    _eb_day_pre = M.rollup(_eb_plan([("PE.1", "2026-08-15T00:00:00Z")],
                                    merged="2026-08-15T00:00:00Z"),
                           [], [], boundary=_eb_day)
    check("eb19 RED-FIRST: a date-only evidenceSince EXCUSES a subject "
          "finished before that day - the gate passes: %r / at=%r"
          % (M.unevidenced(_eb_day_pre), _eb_day["at"]),
          _eb_ids(_eb_day_pre, M.GAP_BEFORE) == ["PE", "PE.1"]
          and M.evaluate_gate(_eb_day_pre, ("no-test-evidence",)) == [],
          repr(_eb_day_pre["testEvidence"]))
    _eb_day_led = _ebio.boundary_of({"at": "2026-09-01"},
                                    "2026-10-01T00:00:00Z")
    _eb_day_post = M.rollup(_eb_plan([("PE.1", "2026-09-15T00:00:00Z")],
                                     merged="2026-09-15T00:00:00Z"),
                            [], [], boundary=_eb_day_led)
    check("eb20 SECOND DIRECTION: the same date-only start beside a later "
          "ledger run does NOT excuse a subject finished after that day - the "
          "gate fails: %r" % (M.unevidenced(_eb_day_post),),
          _eb_ids(_eb_day_post, M.GAP_SINCE) == ["PE", "PE.1"]
          and M.evaluate_gate(_eb_day_post, ("no-test-evidence",))
          == ["no-test-evidence"],
          repr(_eb_day_post["testEvidence"]))
    _eb_part_s = M.rollup(_eb_plan([("PE.1", "2026-05-01T00:00:00Z"),
                                    ("PE.2", "2026-07-01T00:00:00Z"),
                                    ("PE.3", None)],
                                   merged="2026-07-01T00:00:00Z"),
                          [], [], boundary=_eb_asked)
    _eb_all = [r for k in M.GAP_CLASSES
               for r in M.evidence_subjects(_eb_part_s, k)]
    check("eb11 the classes PARTITION `missingOnDone`: every gap lands in "
          "exactly one of them and none lands in two, so a count over the "
          "classes and a count over the gaps can never disagree. Every class "
          "is non-empty on this fixture, which is what stops the case passing "
          "over a plan that exercises one arm",
          sorted(r["id"] for r in _eb_all)
          == sorted(r["id"]
                    for r in _eb_part_s["testEvidence"]["missingOnDone"])
          and len(_eb_all)
          == len(_eb_part_s["testEvidence"]["missingOnDone"])
          and all(M.evidence_subjects(_eb_part_s, k) for k in M.GAP_CLASSES),
          repr(_eb_part_s["testEvidence"]))
    _eb_ph = _eb_plan([("PE.1", "2026-05-01T00:00:00Z")],
                      merged="2026-07-01T00:00:00Z")
    _eb_ph["phases"][0]["completedAt"] = "2026-05-01T00:00:00Z"
    _eb_ph_s = M.rollup(_eb_ph, [], [], boundary=_eb_asked)
    check("eb12 a PHASE is dated by `mergedAt` and a TASK by `completedAt`. "
          "This phase carries BOTH - a pre-boundary `completedAt` that would "
          "excuse it and a post-boundary `mergedAt` that does not - so a "
          "reader of the wrong field excuses a phase nobody may excuse. The "
          "task beside it is excused off its own stamp, so the rule this pins "
          "is not 'a phase is never excused'",
          _eb_ids(_eb_ph_s, M.GAP_SINCE) == ["PE"]
          and _eb_ids(_eb_ph_s, M.GAP_BEFORE) == ["PE.1"],
          repr(_eb_ph_s["testEvidence"]))
    _eb_door = _eb_plan([("PE.1", "2026-05-01T00:00:00Z"),
                         ("PE.2", "2026-07-01T00:00:00Z"),
                         ("PE.3", None)],
                        merged="2026-07-01T00:00:00Z")["phases"][0]
    check("eb13 `evidence_gap` is the door the report and the panel call, and "
          "it is the SAME rule the summary bucketed by rather than a second "
          "opinion about it: asked subject by subject it reproduces the class "
          "each one landed in above",
          M.evidence_gap(_eb_door, "phase", _eb_asked) == M.GAP_SINCE
          and [M.evidence_gap(t, "task", _eb_asked) for t in _eb_door["tasks"]]
          == [M.GAP_BEFORE, M.GAP_SINCE, M.GAP_UNDATED])
    _eb_covered = _ev_plan([("PE.1", "done", "passed")], phase_ev="passed")
    _eb_running = _eb_plan([("PE.1", "2026-05-01T00:00:00Z")])
    _eb_running["phases"][0]["tasks"][0]["status"] = "in_progress"
    check("eb14 SECOND DIRECTION: a subject with nothing to explain answers "
          "None and not a class - one that CARRIES a pointer, and one nobody "
          "has finished. A door answering `%s` for either would paint 'before "
          "recording' over a task somebody is running right now"
          % (M.GAP_BEFORE,),
          M.evidence_gap(_eb_covered["phases"][0], "phase", _eb_asked) is None
          and M.evidence_gap(_eb_covered["phases"][0]["tasks"][0], "task",
                             _eb_asked) is None
          and M.evidence_gap(_eb_running["phases"][0]["tasks"][0], "task",
                             _eb_asked) is None)
    _eb_ok_sc, _eb_sc = _harness.attempt(M.evidence_gap, _eb_door, "tasks",
                                         _eb_asked)
    check("eb15 a scope this module does not know is REFUSED BY NAME rather "
          "than answered. An unknown scope reads no stamp, so a quiet None "
          "would date nothing and call every subject undated - a mistyped word "
          "silently changing a verdict, which is te17's rule one argument "
          "over. The legal set is in the message: %r" % (_eb_sc,),
          not _eb_ok_sc and "tasks" in str(_eb_sc) and "phase" in str(_eb_sc))
    _eb_hand = {"testEvidence": {"missingOnDone": [{"scope": "task",
                                                    "id": "PE.9"}]}}
    check("eb16 a hand-built summary that names gaps and classifies NONE of "
          "them is not a pass. `rollup` always classifies, so this shape can "
          "only come from a caller that never built one - and the empty class "
          "lists it presents read exactly like a clean plan, which is the "
          "silent pass g5 refuses for the injected invariant block",
          M.evaluate_gate(_eb_hand, ("no-test-evidence",))
          == ["no-test-evidence"]
          and M.unevidenced(_eb_hand)["unsound"] != [],
          repr(M.unevidenced(_eb_hand)))
    check("eb17 `evidenceBoundary` is carried VERBATIM - basis, sources and "
          "unknown whole. The surfaces render the sentence and the gate reads "
          "`unknown`, and neither is served by a block this function "
          "summarised on its way past",
          _eb_torn_s.get("evidenceBoundary") == _eb_torn,
          repr(_eb_torn_s.get("evidenceBoundary")))

    # --- the submodule preflight ---------------------------------------------
    check("s1 .gitmodules paths are read out of `path =` lines, whatever the "
          "spacing",
          M.parse_gitmodules('[submodule "a"]\n\tpath = vendor/a\n'
                             '[submodule "b"]\npath=libs/b\n')
          == ["vendor/a", "libs/b"])
    _sm = {"phases": [{"id": "P1", "tasks": [
        {"id": "P1.1", "files": ["vendor/a/x.ts", "vendor/ab/y.ts", "src/z.ts"]}]}]}
    check("s2 a submodule match is path-BOUNDARY safe: vendor/a matches "
          "vendor/a/x but not vendor/ab/y, which is the off-by-one that would "
          "block a task for no reason",
          M.submodule_conflicts(_sm, ["vendor/a"])
          == [("P1.1", "vendor/a/x.ts", "vendor/a")],
          M.submodule_conflicts(_sm, ["vendor/a"]))
    check("s3 an empty submodule list finds nothing and says nothing",
          M.submodule_conflicts(_sm, []) == [])

    # --- priority: the sort re-orders the ready list and cannot change it -----
    # THE FIXTURE VALUES ARE CHOSEN SO THE TWO IMPLEMENTATIONS DISAGREE. The
    # pinned phase is written LAST, so a version that ignored priority would
    # answer P1.1 first and the pinned one third - which is the only reason
    # these assertions can fail.
    def _plan(pin=None, blocked=None):
        phases = [
            {"id": "P1", "title": "a", "status": "pending",
             "tasks": [{"id": "P1.1", "title": "t", "status": "pending"},
                       {"id": "P1.2", "title": "t", "status": "pending"}]},
            {"id": "P2", "title": "b", "status": "pending",
             "tasks": [{"id": "P2.1", "title": "t", "status": "pending"}]},
            {"id": "P5", "title": "e", "status": "pending",
             "tasks": [{"id": "P5.1", "title": "t", "status": "pending"}]},
        ]
        if pin is not None:
            phases[2]["priority"] = pin
        if blocked is not None:
            phases[2]["blockedBy"] = blocked
        return {"meta": {"version": 2}, "phases": phases}

    _plain, _pinned = _plan(), _plan(pin=1)
    check("pr1 SECOND-DIRECTION CASE: with no priority anywhere the ready list "
          "is document order, byte for byte what the pre-priority loop emitted. "
          "It reads vacuous and is the PROPERTY every case below is measured "
          "against - what goes red the day the ready list starts being ranked by "
          "something else entirely (pr2 is what catches the pin being ignored)",
          M.ready_tasks(_plain) == ["P1.1", "P1.2", "P2.1", "P5.1"],
          repr(M.ready_tasks(_plain)))
    check("pr2 pinning the LAST phase moves its task to the front - the fixture "
          "puts the pin last precisely so a version that ignored priority would "
          "answer differently",
          M.ready_tasks(_pinned) == ["P5.1", "P1.1", "P1.2", "P2.1"],
          repr(M.ready_tasks(_pinned)))
    check("pr3 THE SET IS UNCHANGED: not one id appears or disappears. Priority "
          "re-sorts work that is ALREADY ready; it can reorder the answer and "
          "must never be able to alter it",
          sorted(M.ready_tasks(_pinned)) == sorted(M.ready_tasks(_plain)),
          repr(M.ready_tasks(_pinned)))
    check("pr4 ...and the unpinned phases keep their order relative to each "
          "other, so adding one pin does not re-sort the rest of the plan",
          [t for t in M.ready_tasks(_pinned) if not t.startswith("P5")]
          == M.ready_tasks(_plain)[:3])
    _blocked = _plan(pin=1, blocked=["P2"])
    check("pr5 a PINNED phase whose blockedBy is unsatisfied is skipped: its "
          "task is not ready, and priority never makes an unready task ready",
          M.ready_tasks(_blocked) == ["P1.1", "P1.2", "P2.1"],
          repr(M.ready_tasks(_blocked)))
    check("pr6 ...and the skip is SAID, naming what it waits on and what runs "
          "instead - one key, so the CLI, both reports and the panel print one "
          "sentence rather than four",
          M.priority_note(_blocked)
          == "P5 holds priority 1 but is waiting on P2 (not done) - running "
             "P1.1 instead",
          repr(M.priority_note(_blocked)))
    check("pr7 SECOND-DIRECTION CASE: an honoured pin produces NO note. This is "
          "what goes red if the note becomes unconditional and every run starts "
          "carrying a sentence about a pin that was fine",
          M.priority_note(_pinned) is None and M.priority_note(_plain) is None,
          repr(M.priority_note(_pinned)))
    _roll = M.rollup(_blocked, [], [])
    check("pr8 rollup carries the note under `priorityNote`, ALWAYS present so "
          "no consumer has to probe for the key",
          "priorityNote" in _roll and _roll["priorityNote"]
          == M.priority_note(_blocked), repr(_roll.get("priorityNote")))
    check("pr9 ...and it is None rather than absent when there is nothing to "
          "say, so 'no pin was skipped' and 'nobody looked' stay different",
          M.rollup(_plain, [], [])["priorityNote"] is None)
    check("pr10 each phase row carries the tier the run actually honours - "
          "resolved through `_priority.tier_of`, so a badge can never advertise "
          "a pin the sort ignores",
          [p["priority"] for p in _roll["phases"]] == [None, None, 1],
          repr([p.get("priority") for p in _roll["phases"]]))
    _junk = _plan()
    _junk["phases"][2]["priority"] = "1"
    check("pr11 ...and a `priority` that is not a positive integer reads as no "
          "pin in BOTH the badge and the order - one answer, from one function",
          M.rollup(_junk, [], [])["phases"][2]["priority"] is None
          and M.ready_tasks(_junk) == M.ready_tasks(_plain),
          repr(M.ready_tasks(_junk)))

    # --- porder: the rank the client sorts by, so the client holds no rule -----
    # ONE COMPARATOR, TWO READERS. `_priority.sort_key` is the tree's only
    # expression of phase order; both surfaces are handed a NUMBER instead of the
    # rule - the report stamps it as `data-porder`, the panel ships it on this
    # row. Every case below measures the stamped number against the comparator
    # itself, or against the OTHER surface's function, rather than against a
    # re-typed permutation: an expectation typed out here could only agree with
    # whichever version was in front of the person typing it.
    _rp = M.rollup(_pinned, [], [])["phases"]
    _pinned_ph = _pinned["phases"]
    check("pd1 every phase row carries `porder`, and it orders two phases "
          "exactly as `sort_key` compares them - asserted as a PROPERTY against "
          "the comparator, which is the half a hand-typed list cannot do",
          all("porder" in r for r in _rp)
          and all((_rp[i]["porder"] < _rp[j]["porder"])
                  == (_prio.sort_key(_pinned_ph[i], i)
                      < _prio.sort_key(_pinned_ph[j], j))
                  for i in range(len(_rp)) for j in range(len(_rp)) if i != j),
          repr([r.get("porder") for r in _rp]))
    check("pd2 ...and the FIXTURE separates the two implementations: the pin is "
          "written last, so a rollup that stamped document order would answer "
          "0, 1, 2 and this is the only reason the case can fail",
          [r["porder"] for r in _rp] == [1, 2, 0],
          repr([r.get("porder") for r in _rp]))
    check("pd3 the tier and the rank are DIFFERENT numbers and not "
          "interchangeable - the tier-1 phase here ranks 0 - which is what makes "
          "a surface that sorted on `priority`, or showed `porder` as a badge, "
          "observably wrong rather than merely unidiomatic",
          [(r["priority"], r["porder"]) for r in _rp]
          == [(None, 1), (None, 2), (1, 0)],
          repr([(r.get("priority"), r.get("porder")) for r in _rp]))
    _plain_order = [r["porder"] for r in M.rollup(_plain, [], [])["phases"]]
    check("pd4 SECOND-DIRECTION CASE: with no priority anywhere the ranks are "
          "the identity, so a client sorting by them changes nothing and the "
          "panel's priority option degrades to plan order rather than to a "
          "second opinion about it. Reads vacuous, and is what goes red the day "
          "an absent tier becomes tier 0 and every plan grows a pin",
          _plain_order == list(range(len(_plain_order))) and _plain_order,
          repr(_plain_order))
    # A NON-DICT in `phases[]` is the fixture value that tells a rank computed
    # over the whole array from one computed over the rows: the two lists have
    # different lengths, so any off-by-one shows up as a shifted number rather
    # than as nothing at all.
    _gappy = _plan(pin=1)
    _gappy["phases"].insert(1, "not a phase")
    _gr = M.rollup(_gappy, [], [])["phases"]
    check("pd5 the ranks are computed over the SAME filtered list the rows are, "
          "so a non-dict entry in `phases[]` cannot shift them - a rank taken "
          "over a different sequence is a different number wearing the same name",
          len(_gr) == 3 and [r["porder"] for r in _gr] == [1, 2, 0],
          repr([(r.get("id"), r.get("porder")) for r in _gr]))
    check("pd6 THE TWO SURFACES ARE HANDED THE SAME NUMBER: this row's `porder` "
          "IS the report's `data-porder`. Both are layer 2 and cannot import "
          "each other, so two callers of `_priority.ranks` is structural - and "
          "this is what fails if either grows its own idea of the order",
          [r["porder"] for r in _rp] == _rhtml.phase_ranks(_pinned),
          repr((([r["porder"] for r in _rp]), _rhtml.phase_ranks(_pinned))))
    # --- what `parked` means, and that it is decided once ---------------------
    # Two surfaces print the word: `rollup`'s count, which the header line reads,
    # and `audit-status._proposal_lines`. Each used to decide it, so a proposed
    # entry with no payload made one render say two different numbers.
    check("pp1 the decision is the RAW status alone - a proposed entry with no "
          "payload is parked, because a status surface reports what is there "
          "and materializability is a different question",
          M.is_parked_proposal("proposed") is True
          and M.is_parked_proposal("dropped") is False
          and M.is_parked_proposal("materialized") is False)
    check("pp2 ...and a MISSING status is not parked. `proposal_rows` normalises "
          "an absent status to `proposed` for a badge to paint; a surface that "
          "counted through that reading would be inventing one",
          M.is_parked_proposal(None) is False
          and M.is_parked_proposal("open") is False)
    _pp = {"phases": [], "proposals": [
        {"id": "A", "status": "proposed",
         "payload": {"phase": {"id": "P9", "title": "x", "tasks": []}}},
        {"id": "B", "status": "proposed"},
        {"id": "C", "status": "dropped"},
        {"id": "D"}]}
    _ppsum = M.rollup(_pp, [], [])["proposals"]
    check("pp3 the rollup counts through that one predicate: the payload-bearing "
          "and the payload-less proposed entries both count, the dropped and "
          "the status-less ones do not",
          _ppsum["parked"] == 2 and _ppsum["total"] == 4, repr(_ppsum))
    check("pp4 SECOND-DIRECTION CASE: `parked` is not the total and not the "
          "count of anything that merely appears in `proposals[]`. A count that "
          "stopped reading the status passes pp3 only if this one is here",
          _ppsum["parked"] != _ppsum["total"])
    # Read out of the AST, because the property is about WHERE the decision is
    # taken and every case above passes just as well against a second copy of it
    # that happens to agree today. `_proposal_lines` is the renderer's half.
    with open(_CMD.__file__, "r", encoding="utf-8") as fh:
        _cmd_tree = ast.parse(fh.read(), filename=_CMD.__file__)
    _pl = [n for n in ast.walk(_cmd_tree)
           if isinstance(n, ast.FunctionDef) and n.name == "_proposal_lines"]
    _pl_calls = [c.func.attr for n in _pl for c in ast.walk(n)
                 if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)]
    _pl_literal = [c for n in _pl for c in ast.walk(n)
                   if isinstance(c, ast.Compare)
                   and any(isinstance(v, ast.Constant)
                           and v.value == M.PARKED_PROPOSAL_STATUS
                           for v in c.comparators)]
    check("pp5 the renderer ASKS this function and does not spell the word "
          "again - one decision is the whole of the fix, and a comparison "
          "against the literal is how the second one came back: %r"
          % (sorted(set(_pl_calls)),),
          len(_pl) == 1 and "is_parked_proposal" in _pl_calls
          and _pl_literal == [])
    check("pd7 ...and its second direction: with nothing pinned the report emits "
          "NO ranks, because it hides the sort control in the same breath, while "
          "the panel offers the control always and stamps the identity. Same "
          "ORDER, different decision about emitting the number - said as a case "
          "so it is never read as the two surfaces disagreeing",
          _rhtml.phase_ranks(_plain) == []
          and _plain_order == list(range(len(_plain_order))),
          repr(_rhtml.phase_ranks(_plain)))


def _derived_status_cases(check):
    """The status surfaces read the DERIVED phase status: a signed-off phase with no
    branch is done everywhere - including as a blocker - and one only awaiting
    sign-off is flagged as such, not reported as finished."""
    def plan(review):
        p1 = {"id": "P1", "title": "a", "status": "in_progress",
              "tasks": [{"id": "P1.1", "title": "t", "status": "done"}]}
        if review:
            p1["review"] = {"status": review}
        return {"meta": {"version": 2}, "phases": [
            p1,
            {"id": "P2", "title": "b", "status": "pending", "blockedBy": ["P1"],
             "tasks": [{"id": "P2.1", "title": "u", "status": "pending"}]}],
            "bugs": [], "fileIndex": {}}

    signed = M.rollup(plan("passed"), [], [])
    unsigned = M.rollup(plan(None), [], [])
    ph = lambda r, pid: [p for p in r["phases"] if p["id"] == pid][0]  # noqa: E731
    check("dv1 a phase whose tasks are done and whose sign-off is recorded reads done "
          "in the rollup every surface renders, though its stored status never moved",
          ph(signed, "P1")["status"] == "done" and not ph(signed, "P1")["signoffDue"],
          ph(signed, "P1"))
    check("dv2 ...one only awaiting sign-off keeps its status and is FLAGGED sign-off "
          "due, so no surface can present unreviewed work as finished",
          ph(unsigned, "P1")["status"] == "in_progress"
          and ph(unsigned, "P1")["signoffDue"] is True, ph(unsigned, "P1"))
    check("dv3 a phase blocked by a phase that is derived done is READY - the "
          "dependency clears on the same answer the rollup shows",
          M.ready_tasks(plan("passed")) == ["P2.1"], M.ready_tasks(plan("passed")))
    check("dv4 SECOND DIRECTION: blocked by a phase only awaiting sign-off, it is NOT "
          "ready - unsigned work does not release what waits on it",
          M.ready_tasks(plan(None)) == [], M.ready_tasks(plan(None)))
    pinned = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "a", "status": "in_progress", "priority": 1,
         "review": {"status": "passed"},
         "tasks": [{"id": "P1.1", "title": "t", "status": "done"}]},
        {"id": "P3", "title": "c", "status": "pending",
         "tasks": [{"id": "P3.1", "title": "w", "status": "pending"}]},
        {"id": "P2", "title": "b", "status": "pending", "priority": 2,
         "blockedBy": ["P3"],
         "tasks": [{"id": "P2.1", "title": "u", "status": "pending"}]}],
        "bugs": [], "fileIndex": {}}
    note = M.priority_note(pinned)
    check("dv6 the priority note passes over a SIGNED-OFF tier-1 pin and names the "
          "blocked tier-2 one - a phase done by derivation holds no schedule",
          bool(note) and "P2" in note, repr(note))
    ph_run = lambda r: [p["id"] for p in r["phases"] if p.get("running")]  # noqa: E731
    check("dv7 the rollup says which phase is RUNNING, off the plan gate's own rule: "
          "a phase awaiting sign-off is in_progress on the page and not running",
          ph_run(unsigned) == [] and ph_run(M.rollup(pinned, [], [])) == [],
          (ph_run(unsigned), ph_run(M.rollup(pinned, [], []))))
    open_plan = plan(None)
    open_plan["phases"][0]["tasks"].append({"id": "P1.2", "title": "o",
                                            "status": "pending"})
    check("dv8 SECOND DIRECTION: the same phase with an open task IS running",
          ph_run(M.rollup(open_plan, [], [])) == ["P1"],
          ph_run(M.rollup(open_plan, [], [])))
    check("dv5 the CI in-progress condition still fails on a phase awaiting sign-off - "
          "a release freeze does not let unreviewed work through",
          "in-progress" in M.evaluate_gate(unsigned, ["in-progress"])
          and "in-progress" not in M.evaluate_gate(signed, ["in-progress"]))


def _graded_by_cases(check):
    """A member of a group sign-off carries the carrier's pointer with the carrier
    named on it: evidence for `no-test-evidence`, and a row that says whose run it
    was so no surface presents it as the member's own."""
    carrier = {"id": "P1", "status": "done", "mergedAt": "2026-01-01T00:00:00Z",
               "testEvidence": {"runId": "r1", "status": "passed", "at": "t"}}
    member = {"id": "P2", "status": "done", "mergedAt": "2026-01-01T00:00:00Z",
              "testEvidence": {"runId": "r1", "status": "passed", "at": "t",
                               "gradedBy": "P1"}}
    plan = {"meta": {"version": 2}, "phases": [dict(carrier, tasks=[]),
                                               dict(member, tasks=[])]}
    summary = M.test_evidence_summary(plan)
    check("gb1 a member graded by the group's carrier is NOT a done subject with no "
          "run recorded: %r" % (summary["missingOnDone"],),
          [r["id"] for r in summary["missingOnDone"]] == [])
    check("gb2 ...and its evidence row names the carrier, while the carrier's own "
          "row names nobody - the pointer is not presented as the member's run: "
          "%r / %r" % (M.evidence_row(member, "phase").get("gradedBy"),
                       M.evidence_row(carrier, "phase").get("gradedBy")),
          M.evidence_row(member, "phase").get("gradedBy") == "P1"
          and M.evidence_row(carrier, "phase").get("gradedBy") is None)


def _own_ready_cases(check):
    """Each held phase lock is graded on the ready work of ITS OWN phase, as the
    injecting command counted it and named the copy it counted from - never on
    the length of the plan-wide ready list, which is the same figure for every
    phase and so said nothing about any one of them."""
    def lock(phase, count, basis="counted from this checkout's copy",
             live=True):
        row = {"name": "phase-%s" % (phase,), "live": True,
               "basis": "held by a fixture holder on this host"}
        if count is not None:
            row["readyCount"] = count
            row["readyBasis"] = basis
        if live is not None:
            row["readyLive"] = live
        return row

    # The plan-wide list is LONGER than either phase's own share, and its length
    # is a figure neither line may carry - that is what tells the two readings
    # apart.
    plan_ready = ["P5.1", "P5.2", "P5.3", "P6.1", "P9.1"]
    plan_wide = "%d task(s)" % (len(plan_ready),)
    two = M.unfinished_runs({"locks": {"held": [lock("P5", 3), lock("P6", 1)]},
                             "ready": plan_ready}) or []
    check("ul1 two locked phases with different counts of their OWN ready work "
          "print different counts, and neither prints the plan-wide total: %r"
          % (two,),
          len(two) == 2
          and "phase P5 holds a lock with 3 task(s) still ready" in two[0]
          and "phase P6 holds a lock with 1 task(s) still ready" in two[1]
          and all(plan_wide not in r for r in two))
    same = M.unfinished_runs({"locks": {"held": [lock("P5", 2), lock("P6", 2)]},
                              "ready": plan_ready}) or []
    check("ul2 ...and its twin: two phases whose own counts are EQUAL print the "
          "same count, so ul1's difference comes from the rows and not from the "
          "line's position: %r" % (same,),
          len(same) == 2 and all("with 2 task(s) still ready" in r for r in same))

    # A phase whose own tasks are all done, while OTHER phases still have ready
    # work: the plan-wide list is non-empty, and that must not speak for it.
    idle = {"locks": {"held": [lock("P8", 0)]}, "ready": plan_ready}
    check("ul3 a locked phase with NO ready task of its own prints no ready-work "
          "line, however much the rest of the plan has ready - and the gate "
          "passes, because the run it names had nowhere left to go: %r"
          % (M.unfinished_runs(idle),),
          M.unfinished_runs(idle) is None
          and M.evaluate_gate(idle, ["unfinished-run"]) == [])
    busy = {"locks": {"held": [lock("P8", 1)]}, "ready": []}
    check("ul4 ...and its twin: one ready task of its own is a line and a failed "
          "gate even when the summary's plan-wide list is EMPTY, so ul3's silence "
          "is the row's count and not a reading of that list: %r"
          % (M.unfinished_runs(busy),),
          len(M.unfinished_runs(busy) or []) == 1
          and M.evaluate_gate(busy, ["unfinished-run"]) == ["unfinished-run"])

    branch_basis = ("counted from branch `audit/p5-waves`'s copy of "
                    "docs/audit/phases/P5.json")
    fallback_basis = ("counted from this checkout's copy on `main`, because "
                      "branch `audit/p5-waves`'s copy could not be read")
    named = M.unfinished_runs({"locks": {"held": [lock("P5", 1, branch_basis)]},
                               "ready": plan_ready}) or [""]
    fell = M.unfinished_runs({"locks": {"held": [lock("P5", 3, fallback_basis)]},
                              "ready": plan_ready}) or [""]
    check("ul5 the line names the copy its count came from, verbatim as the "
          "injecting command recorded it: %r" % (named,),
          branch_basis in named[0] and "1 task(s) still ready" in named[0])
    check("ul6 ...and its twin: a count that fell back says so in the same "
          "place, and does not borrow the branch copy's wording: %r" % (fell,),
          fallback_basis in fell[0] and branch_basis not in fell[0])

    uncounted = {"locks": {"held": [lock("P5", None)]}, "ready": plan_ready}
    check("ul7 a held phase lock whose own count was never handed over is "
          "REFUSED rather than read as zero - zero is the silent row, so an "
          "injection that forgot the count would otherwise pass every gate: %r"
          % (M.unfinished_runs(uncounted),),
          "not a pass" in " ".join(M.unfinished_runs(uncounted) or [])
          and M.evaluate_gate(uncounted, ["unfinished-run"])
          == ["unfinished-run"])
    flag = {"locks": {"held": [lock("P5", True)]}, "ready": plan_ready}
    check("ul8 ...a boolean is not a count either, though Python would add it as "
          "one: %r" % (M.unfinished_runs(flag),),
          "not a pass" in " ".join(M.unfinished_runs(flag) or []))

    by_phase = getattr(M, "ready_by_phase", None)
    plan = {"meta": {"version": 2}, "phases": [
        {"id": "P5", "title": "a", "status": "in_progress", "tasks": [
            {"id": "P5.1", "title": "t", "status": "pending"},
            {"id": "P5.2", "title": "t", "status": "pending"},
            {"id": "P5.3", "title": "t", "status": "done"}]},
        {"id": "P6", "title": "b", "status": "pending", "tasks": [
            {"id": "P6.1", "title": "t", "status": "pending"}]},
        {"id": "P8", "title": "c", "status": "in_progress", "tasks": [
            {"id": "P8.1", "title": "t", "status": "done"}]}]}
    grouped = by_phase(plan) if callable(by_phase) else None
    check("ul9 `ready_by_phase` groups the ONE ready list by owning phase, in "
          "its order, and a phase with nothing ready has no key: %r"
          % (grouped,),
          grouped == {"P5": ["P5.1", "P5.2"], "P6": ["P6.1"]}
          and sum(len(v) for v in grouped.values())
          == len(M.ready_tasks(plan)))

    # A zero is the silent row only when it was counted from the copy that
    # holds the phase live. ul3 is this pair's other half: the same zero,
    # marked live, says nothing and passes.
    stale_basis = ("counted from this checkout's copy on `main` - branch "
                   "`audit/p8-done` exists but its copy could not be read, so "
                   "this count is not current")
    stale = {"locks": {"held": [lock("P8", 0, stale_basis, live=False)]},
             "ready": plan_ready}
    said = M.unfinished_runs(stale) or []
    check("ul10 a zero counted from a copy that is NOT the live one is a line, "
          "not a silence - the line carries the zero and the sentence saying "
          "the count is not current, and the gate fails: %r" % (said,),
          len(said) == 1
          and "phase P8 holds a lock with 0 task(s) still ready" in said[0]
          and stale_basis in said[0]
          and M.evaluate_gate(stale, ["unfinished-run"]) == ["unfinished-run"])
    unsaid = {"locks": {"held": [lock("P8", 0, live=None)]},
              "ready": plan_ready}
    check("ul11 ...and a zero whose row never said which copy it came from is "
          "not silent either - an absent mark is not a claim that the copy was "
          "live: %r" % (M.unfinished_runs(unsaid),),
          len(M.unfinished_runs(unsaid) or []) == 1
          and M.evaluate_gate(unsaid, ["unfinished-run"])
          == ["unfinished-run"])

    # A zero read off a copy that is not the live one says nothing about the
    # run having waves left - it says the count is not the run's. Its repair
    # sends the reader to the copy, never to the waves, and that holds whether
    # the lock's holder is there or gone.
    gone = dict(lock("P8", 0, stale_basis, live=False), live=False)
    zeros = [(M.unfinished_runs({"locks": {"held": [row]},
                                 "ready": plan_ready}) or [""])[0]
             for row in (lock("P8", 0, stale_basis, live=False), gone)]
    check("ul12 a non-live zero's repair says to re-read the count from the "
          "copy named or to check the branch, and never to resume the waves - "
          "with its holder there or gone: %r" % (zeros,),
          all("re-read" in z and "check the branch" in z for z in zeros)
          and not any("waves" in z or "/audit:resume" in z for z in zeros))
    counted = (M.unfinished_runs({"locks": {"held": [
        lock("P8", 2, stale_basis, live=False)]}, "ready": plan_ready})
        or [""])[0]
    check("ul13 ...and its twin: a non-live count that is NOT zero still names "
          "the waves to pick up, so ul12's sentence is the zero's and not "
          "every non-live row's: %r" % (counted,),
          "picks the remaining waves up" in counted and "re-read" not in counted)

    project = getattr(M, "readiness_projection", None)
    base = {"id": "P8", "title": "a", "status": "in_progress",
            "blockedBy": [], "tasks": [
                {"id": "P8.1", "title": "t", "description": "d",
                 "status": "done"},
                {"id": "P8.2", "title": "t", "status": "pending",
                 "dependsOn": ["P8.1"]}]}

    def edited(**task_two):
        return dict(base, tasks=[base["tasks"][0],
                                 dict(base["tasks"][1], **task_two)])
    worded = dict(edited(title="retitled", description="new words"),
                  title="renamed phase", description="a phase description")
    check("ul14 the readiness projection of a phase is unchanged by an edit to "
          "titles and descriptions alone: %r"
          % ((project(base), project(worded)) if callable(project) else
             "no readiness_projection",),
          callable(project) and project(base) == project(worded))
    moves = ([edited(status="done"), edited(dependsOn=[]),
              edited(blockedBy=["P9.1"]), dict(base, status="done"),
              dict(base, blockedBy=["P9"]),
              dict(base, tasks=base["tasks"] + [
                  {"id": "P8.3", "title": "t", "status": "pending"}])]
             if callable(project) else [])
    check("ul15 ...and its twin: a status, a dependency, a block, the phase's "
          "own status or block, or a task added each change it, so ul14's "
          "equality is the words and not a projection that sees nothing: %r"
          % ([project(m) == project(base) for m in moves],),
          len(moves) == 6
          and all(project(m) != project(base) for m in moves))


def _live_body_cases(check):
    """A phase in flight elsewhere is read through one pure seam: its live body
    laid over this checkout's plan, and the copy it came from carried on its
    row. The reading of the copy is `audit-status.py`'s; what the plan and the
    rollup do with a body handed over is this module's, and opens nothing.
    """
    plan = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "elsewhere", "status": "pending", "tasks": [
            {"id": "P1.1", "title": "t", "status": "pending"},
            {"id": "P1.2", "title": "t", "status": "pending"}]},
        {"id": "P2", "title": "here", "status": "pending", "tasks": [
            {"id": "P2.1", "title": "t", "status": "pending"}]}]}
    live = {"id": "P1", "title": "elsewhere", "status": "in_progress",
            "tasks": [{"id": "P1.1", "title": "t", "status": "done"},
                      {"id": "P1.2", "title": "t", "status": "done"}]}
    lay = getattr(M, "with_live_bodies", None)
    before = json.dumps(plan, sort_keys=True)
    laid = lay(plan, {"P1": {"body": live}, "P2": {"body": None}}) \
        if callable(lay) else None
    check("lv1 a phase handed a live body is that body in the plan the rollup "
          "reads - neither of its tasks ready, both counted done - while the "
          "plan handed in is left as it was: %r" % (laid,),
          isinstance(laid, dict)
          and M.ready_tasks(laid) == ["P2.1"]
          and M.rollup(laid, [], [])["phases"][0]["done"] == 2
          and json.dumps(plan, sort_keys=True) == before)
    check("lv2 ...and its twin: a phase whose read carries no body - this "
          "checkout's own copy is the live one - stays this checkout's, so "
          "lv1's change is the body and not every phase named: %r" % (laid,),
          isinstance(laid, dict)
          and laid["phases"][1] == plan["phases"][1]
          and M.ready_tasks(lay(plan, {"P2": {"body": None}}))
          == M.ready_tasks(plan))
    copies = {"P1": {"live": True, "basis": "read from the worktree file x"}}
    # Through `attempt`, so a rollup that takes no copies reports as these
    # cases failing rather than as the block raising.
    _ok, named = _harness.attempt(M.rollup, plan, [], [], copies=copies)
    rows = named["phases"] if isinstance(named, dict) else []
    check("lv3 the rollup carries each named phase's copy on its own row: %r"
          % (named if not isinstance(named, dict) else rows,),
          len(rows) == 2 and rows[0].get("copy") == copies["P1"]
          and "copy" not in rows[1])
    _ok, empty = _harness.attempt(M.rollup, plan, [], [], copies={})
    check("lv4 ...and its twin: with no copies handed over no row carries the "
          "key, so the payload of a plan with nothing in flight is the one it "
          "always was: %r" % (empty if not isinstance(empty, dict) else "",),
          all("copy" not in r for r in M.rollup(plan, [], [])["phases"])
          and M.rollup(plan, [], []) == empty)
    plan["bugs"] = [{"id": "BUG-1", "title": "b", "severity": "high",
                     "status": "open", "taskId": "P1.1"},
                    {"id": "BUG-2", "title": "b", "severity": "low",
                     "status": "open", "taskId": "P2.1"}]
    laid = lay(plan, {"P1": {"body": live}}) if callable(lay) else plan
    _ok, own = _harness.attempt(M.rollup, laid, [], [], copies=copies,
                                own=plan)
    bugs = own.get("bugs") if isinstance(own, dict) else {}
    check("lv5 with this checkout's own plan handed over, the bug counts are "
          "this checkout's - a fix only a live copy shows done leaves its bug "
          "open - and that bug names the copy showing the fix: %r" % (bugs,),
          isinstance(bugs, dict) and bugs.get("open") == 2
          and bugs.get("openHighSeverity") == 1
          and bugs.get("elsewhere") == [{
              "id": "BUG-1", "taskId": "P1.1", "status": "fixed",
              "copy": copies["P1"]["basis"]}]
          and isinstance(own, dict) and own["phases"][0]["done"] == 2)
    check("lv6 ...and its twin: without it the rollup counts the plan it was "
          "handed, as it always did, and carries no `elsewhere` key: %r"
          % (M.rollup(laid, [], [])["bugs"],),
          M.rollup(laid, [], [])["bugs"].get("open") == 1
          and "elsewhere" not in M.rollup(laid, [], [])["bugs"])


def _copy_headline_cases(check):
    """`copy_headline`'s two sentences are different news, not one fact worded
    twice: a phase READ from another copy puts that copy's work into the
    counts (`read` truthy on its `copy`), while a phase that fell back to this
    checkout's own copy (`read` absent or false) leaves work out that may
    exist. The fallback-only sentence is the one a reader never sees unless
    every named copy is a fallback.
    """
    read = {"copy": {"live": True, "read": True,
                      "basis": "read from the worktree file x"}}
    fallback = {"copy": {"live": False,
                         "basis": "shows this checkout's copy - may not be current"}}
    check("ch1 only fallback copies named: the fallback-only sentence, not "
          "the read sentence: %r" % (M.copy_headline({"phases": [fallback]}),),
          M.copy_headline({"phases": [fallback]})
          == "These counts and Next take a phase in flight elsewhere from "
             "this checkout's copy, which may not be current; each such "
             "phase says why.")
    check("ch2 ...and its twin: ANY named copy actually read flips the whole "
          "sentence, even beside a fallback one - a reader must not be told "
          "every copy is stale when one of them is live: %r"
          % (M.copy_headline({"phases": [fallback, read]}),),
          M.copy_headline({"phases": [fallback, read]})
          == "These counts and Next include work read from another copy "
             "than this checkout's: a phase in flight elsewhere is shown as "
             "that copy holds it, and each such phase names its copy.")
    check("ch3 ...and the other twin: no phase names a copy at all - nothing "
          "to say, not the fallback sentence by default: %r"
          % (M.copy_headline({"phases": [{"id": "P1"}]}),),
          M.copy_headline({"phases": [{"id": "P1"}]}) is None
          and M.copy_headline({"phases": []}) is None
          and M.copy_headline({}) is None)


def _intent_unanswered_cases(check):
    """`deferred` is the word a close writes for a task whose answers the phase
    review still owes, so it is no answer: the task is listed beside one whose
    `intentCheck` is absent, and a real answer - `not-asked` with its basis
    included - is not."""
    def task(tid, status="done", answer=None):
        t = {"id": tid, "status": status}
        if answer is not None:
            t["intentCheck"] = {"answer": answer}
        return t
    phase = {"id": "P1", "tasks": [
        task("P1.1", answer="deferred"), task("P1.2"),
        task("P1.3", answer="matches"), task("P1.4", answer="not-asked"),
        task("P1.5", status="cancelled", answer="deferred"),
        task("P1.6", status="in_progress", answer="deferred")]}
    listed = M.intent_unanswered(phase)
    check("iu1 a done task whose intent reads `deferred` is still owed its phase "
          "review, and is listed beside the one with no intentCheck: %r" % (listed,),
          listed == ["P1.1", "P1.2"])
    check("iu2 THE ALLOW TWIN: an answer - `matches`, or `not-asked` - is not "
          "listed, and neither is a task that is not done: %r" % (listed,),
          "P1.3" not in listed and "P1.4" not in listed
          and "P1.5" not in listed and "P1.6" not in listed)


def _left_open_cases(check):
    """Findings a sign-off left open on purpose stay visible, with the reason or
    the destination; fixed and unsettled ones are not this list's subject."""
    phase = {"id": "P1", "review": {"findings": [
        {"id": "P1-R1", "status": "fixed", "commit": "abc"},
        {"id": "P1-R2", "status": "accepted-open", "acceptedReason": "owner said ship"},
        {"id": "P1-R3", "status": "carried", "carriedTo": "BUG-4"},
        {"id": "P1-R4"}, "legacy text finding",
        {"id": "P1-R5", "status": "accepted-open"}]}}
    listed = M.findings_left_open(phase)
    check("lf1 accepted-open findings are listed with their reason and carried "
          "ones with where they went: %r" % (listed,),
          listed[:2] == ["P1-R2 accepted-open: owner said ship",
                         "P1-R3 carried to BUG-4"])
    check("lf2 THE ALLOW TWIN: a fixed finding, an unsettled one and a legacy "
          "string are not listed, and a disposition missing its reason says so: "
          "%r" % (listed,),
          len(listed) == 3 and not any("R1" in l or "R4" in l for l in listed)
          and listed[2] == "P1-R5 accepted-open: no reason recorded"
          and M.findings_left_open({"id": "P2"}) == [])


def _ci_word_cases(check):
    """The one word a phase's recorded CI run gets on a status line: absent for no
    record, the conclusion with its run id for a readable one, and a stated reason
    for one that cannot be read - never a conclusion the record did not hold."""
    ok = {"runId": "42", "sha": "abcdef1", "at": "t", "conclusion": "success"}
    check("cw1 a readable record reads `ci <conclusion> (run <id>)`: %r"
          % (M.ci_word({"id": "P1", "ci": ok}),),
          M.ci_word({"id": "P1", "ci": ok}) == "ci success (run 42)")
    check("cw2 no `ci` key, or a phase that is not an object, is None - the word "
          "is printed or absent, never an empty string a caller must test",
          M.ci_word({"id": "P1"}) is None and M.ci_word(None) is None)
    odd = [M.ci_word({"ci": v}) for v in (
        None, [], "x", {"sha": "abcdef1", "at": "t", "basis": "gh unreachable"},
        {"runId": "42", "conclusion": "  "}, {"runId": "42", "conclusion": 3})]
    check("cw3 a record that is not an object or holds no usable conclusion says "
          "`ci unreadable - <why>`, its own basis when it has one: %r" % (odd,),
          all(w.startswith("ci unreadable - ") for w in odd)
          and odd[3] == "ci unreadable - gh unreachable"
          and odd[4] == odd[5] == "ci unreadable - no conclusion recorded")
    check("cw4 a conclusion with no run id says so rather than printing a blank "
          "run: %r" % (M.ci_word({"ci": {"conclusion": "failure"}}),),
          M.ci_word({"ci": {"conclusion": "failure"}})
          == "ci failure (no run id recorded)")
    check("cw5 a run id of spaces is no run id: %r"
          % (M.ci_word({"ci": {"conclusion": "success", "runId": "   "}}),),
          M.ci_word({"ci": {"conclusion": "success", "runId": "   "}})
          == "ci success (no run id recorded)")
    check("cw6 a run id is printed stripped, so padding never reaches the line: %r"
          % (M.ci_word({"ci": {"conclusion": "success", "runId": " 42 "}}),),
          M.ci_word({"ci": {"conclusion": "success", "runId": " 42 "}})
          == "ci success (run 42)")
    check("cw7 a whitespace-only basis with no conclusion falls back to `no "
          "conclusion recorded`: %r"
          % (M.ci_word({"ci": {"basis": "  "}}),),
          M.ci_word({"ci": {"basis": "  "}})
          == "ci unreadable - no conclusion recorded")


def _exempt_plan(sibling_status="pending"):
    """One running phase whose task P1.1 fixes BUG-1 (linked from the bug's side)
    while its sibling P1.2 fixes BUG-3 (linked only from the task's side, so a
    finished P1.2 does NOT derive BUG-3 fixed - the bug stays open, which is the
    state the exemption's end has to be graded in). BUG-5 is a low bug P1.1 also
    fixes, which no high-bug exemption may list."""
    return {
        "meta": {"version": 2},
        "phases": [
            {"id": "P1", "title": "fixes", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "fix one", "status": "in_progress",
                 "bugId": "BUG-1"},
                {"id": "P1.2", "title": "fix three", "status": sibling_status,
                 "bugId": "BUG-3"},
                {"id": "P1.3", "title": "other", "status": "done"},
            ]},
            {"id": "P2", "title": "later", "status": "pending", "tasks": [
                {"id": "P2.1", "title": "fix nine", "status": "pending"},
            ]},
        ],
        "bugs": [
            {"id": "BUG-1", "title": "b", "severity": "high", "status": "open",
             "taskId": "P1.1"},
            {"id": "BUG-3", "title": "b", "severity": "critical",
             "status": "open"},
            {"id": "BUG-5", "title": "b", "severity": "low", "status": "open",
             "taskId": "P1.1"},
        ],
        "fileIndex": {},
    }


# The variable an earlier draft read the task from. Spelled here only so the
# cases can export it and show that no gate reads it any more.
_AMBIENT_TASK_VAR = "AUDIT_GATE_TASK"


def _gate_cli(plan, task=None, env_task=None, extra=()):
    """`(exit, stdout)` of `audit-status.py --gate --fail-on open-high-bugs` over
    `plan`, written to a scratch directory removed afterwards. `task` is passed
    as `--task`; `env_task`, when given, is exported in the environment the
    command inherits, as a shell or a CI job might; `extra` is appended to
    the command line as given."""
    scratch = tempfile.mkdtemp(prefix="gx-")
    try:
        path = os.path.join(scratch, "audit-plan.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        argv = [sys.executable,
                os.path.join(_output.SCRIPTS_DIR, "status", "audit-status.py"),
                path, "--gate", "--fail-on", "open-high-bugs"]
        if task is not None:
            argv += ["--task", task]
        argv += list(extra)
        env = dict((k, v) for k, v in os.environ.items()
                   if k != _AMBIENT_TASK_VAR)
        if env_task is not None:
            env[_AMBIENT_TASK_VAR] = env_task
        proc = subprocess.run(argv, cwd=scratch, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=120)
        return proc.returncode, proc.stdout.decode("utf-8", "replace")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _gate_exemption_cases(check):
    """A task gate does not count the high bugs its own phase is open to fix;
    sign-off and every gate given no task still count each one."""
    plan = _exempt_plan()
    summary = M.rollup(plan, [], [])
    exempt = M.gate_exemptions(plan, "P1.1")
    check("gx1 the task gate of the task fixing a high bug PASSES on open-high-bugs, "
          "with that bug and the open sibling's bug exempted; sign-off's gate (no "
          "task) FAILS on the same plan: exempt=%r" % (sorted(exempt),),
          sorted(exempt) == ["BUG-1", "BUG-3"]
          and M.evaluate_gate(summary, ("open-high-bugs",), exempt) == []
          and M.evaluate_gate(summary, ("open-high-bugs",)) == ["open-high-bugs"]
          and M.gate_exemptions(plan, None) == {})
    check("gx2 each exemption says WHY - the task it is linked to, and for a "
          "sibling's bug the phase it is open in: %r" % (exempt,),
          "P1.1" in exempt.get("BUG-1", "") and "P1.2" in exempt.get("BUG-3", "")
          and "P1 " in exempt.get("BUG-3", "") + " ")
    task_exit, task_out = _gate_cli(plan, task="P1.1")
    sign_exit, sign_out = _gate_cli(plan)
    check("gx3 the command's task gate exits 0 and its output NAMES the exempted "
          "bugs; the same plan with no task exits 1 and exempts nothing: "
          "task=%r/%r signoff=%r/%r" % (task_exit, task_out, sign_exit, sign_out),
          task_exit == 0 and "BUG-1" in task_out and "BUG-3" in task_out
          and "exempt" in task_out.lower()
          and sign_exit == 1 and "exempt" not in sign_out.lower())
    env_exit, env_out = _gate_cli(plan, env_task="P1.1")
    both_exit, both_out = _gate_cli(plan, task="P1.1", env_task="P9.9")
    check("gx4 the task comes from `--task` ALONE: with a task id exported in the "
          "environment and no flag, the gate counts every open high bug and "
          "exempts nothing, as sign-off must; with the flag, the flag decides "
          "whatever is exported: env-only=%r/%r flag=%r/%r"
          % (env_exit, env_out, both_exit, both_out),
          env_exit == 1 and "exempt" not in env_out.lower()
          and both_exit == 0 and "BUG-1" in both_out and "P9.9" not in both_out)
    ghost_exit, ghost_out = _gate_cli(plan, task="P9.9")
    check("gx10 a --task the plan does not hold is SAID to be missing from the "
          "plan, not reported as a task with no linked bug; the gate counts "
          "every open high bug: %r/%r" % (ghost_exit, ghost_out),
          ghost_exit == 1 and "P9.9" in ghost_out
          and "no task p9.9" in ghost_out.lower()
          and "none is linked" not in ghost_out)

    stray = _exempt_plan()
    stray["bugs"] += [
        {"id": "BUG-8", "title": "b", "severity": "high", "status": "open"},
        {"id": "BUG-9", "title": "b", "severity": "high", "status": "open",
         "taskId": "P2.1"}]
    stray_exempt = M.gate_exemptions(stray, "P1.1")
    check("gx5 a high bug linked to no task of the phase - one linked to nothing, "
          "one to a task of ANOTHER phase - still FAILS the task gate: %r"
          % (sorted(stray_exempt),),
          "BUG-8" not in stray_exempt and "BUG-9" not in stray_exempt
          and M.evaluate_gate(M.rollup(stray, [], []), ("open-high-bugs",),
                              stray_exempt) == ["open-high-bugs"])
    stray_exit, stray_out = _gate_cli(stray, task="P1.1")
    check("gx6 ...and the command says so: exit 1 on the task gate over that plan, "
          "the exempted bugs still named: %r/%r" % (stray_exit, stray_out),
          stray_exit == 1 and "BUG-1" in stray_out)

    done = _exempt_plan(sibling_status="done")
    by_id = dict((t["id"], t) for p in done["phases"] for t in p["tasks"])
    still_open = [b["id"] for b in done["bugs"]
                  if _mio_sf.effective_bug_status(b, by_id) == "open"]
    done_exempt = M.gate_exemptions(done, "P1.1")
    check("gx7 once the sibling fixing BUG-3 is done while BUG-3 is still open, its "
          "exemption ENDS and the task gate fails: open=%r exempt=%r"
          % (still_open, sorted(done_exempt)),
          "BUG-3" in still_open and sorted(done_exempt) == ["BUG-1"]
          and M.evaluate_gate(M.rollup(done, [], []), ("open-high-bugs",),
                              done_exempt) == ["open-high-bugs"])
    check("gx8 SECOND DIRECTION: the exemption is open-high-bugs' alone - "
          "`open-bugs` still counts the exempted bugs, and a low bug the task "
          "fixes is never listed as exempted: %r" % (sorted(exempt),),
          M.evaluate_gate(summary, ("open-bugs",), exempt) == ["open-bugs"]
          and "BUG-5" not in exempt)
    # A high bug whose `taskId` names the missing task, so a version that
    # still exempted the bugs linked to an id it could not find would list it.
    ghost = _exempt_plan()
    ghost["bugs"].append({"id": "BUG-7", "title": "b", "severity": "high",
                          "status": "open", "taskId": "P9.9"})
    unknown = M.gate_exemptions(ghost, "P9.9")
    check("gx9 a task id the plan does not hold exempts nothing, not even a bug "
          "naming that id - a typo in the gate step must not read as a gate "
          "with its bugs fixed: %r" % (unknown,),
          unknown == {}
          and M.evaluate_gate(M.rollup(ghost, [], []), ("open-high-bugs",),
                              unknown) == ["open-high-bugs"])


# The reporter a bug for a red CI run is filed under - an earlier release's
# `full-gate.py --ci-run` did, `bug-add --ci-run` still can - read off the
# module so a case runs (and fails) on a copy that has none.
_CI_REPORTER = getattr(M, "CI_BUG_REPORTER", "full-gate.py --ci-run")


def _ci_filed_plan(person_bug=True):
    """One running phase and four bugs the cadence filed - an open high one, an
    open low one, a fixed one, and one whose reporter only CONTAINS the
    cadence's name - plus, when `person_bug`, an open high bug a person filed."""
    bugs = [
        {"id": "BUG-1", "title": "CI red on ci/p1 at 0123456 (run 7)",
         "severity": "high", "status": "open", "reportedBy": _CI_REPORTER},
        {"id": "BUG-4", "title": "CI red on ci/p1 at 89abcde (run 6)",
         "severity": "high", "status": "fixed", "reportedBy": _CI_REPORTER},
        {"id": "BUG-6", "title": "b", "severity": "low", "status": "open",
         "reportedBy": _CI_REPORTER},
        {"id": "BUG-7", "title": "b", "severity": "high", "status": "open",
         "reportedBy": "not " + _CI_REPORTER},
    ]
    if person_bug:
        bugs.append({"id": "BUG-2", "title": "b", "severity": "high",
                     "status": "open"})
    return {"meta": {"version": 2},
            "phases": [{"id": "P1", "title": "one", "status": "in_progress",
                        "tasks": [{"id": "P1.1", "title": "t",
                                   "status": "pending"}]}],
            "bugs": bugs, "fileIndex": {}}


def _ci_job_gate(summary, conditions, exempt=None):
    """`evaluate_gate` as the CI job's own status step asks it (`ci_job`), or
    the exception's words on a copy that takes no such argument - a case
    then reads a word where it wants a list, and is red."""
    try:
        return M.evaluate_gate(summary, conditions, exempt, ci_job=True)
    except TypeError as exc:
        return "TypeError: %s" % (exc,)


def _ci_filed_cases(check):
    """A bug the CI cadence filed is CI's own verdict on an earlier run. The
    CI job's own status step (`--ci-job`) sets it aside, since a CI run that
    counted it would be red on that bug alone and its read would file
    another; every other gate - a task's, sign-off's, a local one - counts it,
    so a red CI run holds the phase. Every other open bug counts everywhere,
    and the summary still shows the cadence's bug open."""
    both = ("open-high-bugs", "open-bugs")
    mixed = M.rollup(_ci_filed_plan(), [], [])
    alone = _ci_filed_plan(person_bug=False)
    alone["bugs"] = [b for b in alone["bugs"] if b["id"] != "BUG-7"]
    only_ci = M.rollup(alone, [], [])
    check("cf1 RED-FIRST: the rollup names the open bugs the CI cadence filed "
          "(any severity, never a closed one, never a reporter that only "
          "contains its name) and still counts them open; over a plan whose "
          "only open bugs are those, the CI job's own gate passes "
          "open-high-bugs and open-bugs, and every other gate - the one a "
          "task, sign-off or a person runs - FAILS both, so the red run "
          "holds the phase: %r" % ((mixed["bugs"], only_ci["bugs"],
                                    _ci_job_gate(only_ci, both),
                                    M.evaluate_gate(only_ci, both)),),
          mixed["bugs"].get("ciFiledIds") == ["BUG-1", "BUG-6"]
          and mixed["bugs"]["openHighSeverity"] == 3
          and only_ci["bugs"]["open"] == 2
          and only_ci["bugs"]["openHighSeverity"] == 1
          and _ci_job_gate(only_ci, both) == []
          and M.evaluate_gate(only_ci, both) == list(both))
    check("cf2 SECOND DIRECTION: in the CI job's own gate, a person's open "
          "high bug and a reporter merely naming the cadence beside them "
          "still fail both conditions, and a summary that names no cadence "
          "bugs counts every open bug: %r" % (_ci_job_gate(mixed, both),),
          _ci_job_gate(mixed, both) == list(both)
          and _ci_job_gate({"bugs": {"open": 1, "openHighSeverity": 1,
                                     "openHighIds": ["BUG-1"]}}, both)
          == list(both))
    one_high = _ci_filed_plan()
    one_high["bugs"] = [b for b in one_high["bugs"]
                        if b["id"] in ("BUG-1", "BUG-2")]
    twice = M.rollup(one_high, [], [])
    check("cf3 a cadence bug the CI job's gate sets aside and an exemption "
          "also names is set aside once, not twice: with one other open high "
          "bug the gate still fails: %r"
          % (_ci_job_gate(twice, ("open-high-bugs",),
                          {"BUG-1": "linked to the task"}),),
          _ci_job_gate(twice, ("open-high-bugs",),
                       {"BUG-1": "linked to the task"})
          == ["open-high-bugs"])
    pass_exit, pass_out = _gate_cli(alone, extra=("--ci-job",))
    held_exit, held_out = _gate_cli(alone)
    fail_exit, fail_out = _gate_cli(_ci_filed_plan(), extra=("--ci-job",))
    check("cf4 RED-FIRST: `--gate --ci-job` passes over a plan whose only open "
          "high bug the cadence filed and NAMES it as set aside, and beside a "
          "person's bug fails counting that bug alone; the same plan under a "
          "plain `--gate` fails on the cadence's bug and sets nothing aside: "
          "%r / %r / %r" % ((pass_exit, pass_out), (held_exit, held_out),
                            (fail_exit, fail_out)),
          pass_exit == 0 and "BUG-1" in pass_out and "set aside" in pass_out
          and held_exit == 1 and "set aside" not in held_out
          and "GATE FAILED: open-high-bugs (1 open" in held_out
          and fail_exit == 1 and "BUG-1" in fail_out
          and "GATE FAILED: open-high-bugs (2 open" in fail_out)
    task_exit, task_out = _gate_cli(alone, task="P1.1", extra=("--ci-job",))
    check("cf5 RED-FIRST: `--ci-job` beside `--task` is refused exit 2 in the "
          "verb's own words - a task's gate is never the CI job's own status "
          "step - and grades nothing: %r" % ((task_exit, task_out),),
          task_exit == 2 and "--ci-job" in task_out
          and "never the CI job" in task_out
          and "GATE" not in task_out)


def _held_plan(word):
    """One phase not started, three tasks all carrying `word` as their status (with
    the reason a hold or a block records), and a fourth task that depends on the
    first - so the same fixture reads under `held` and under `blocked`."""
    return {
        "meta": {"version": 2},
        "phases": [
            {"id": "PH", "title": "waiting", "status": "pending", "tasks": [
                {"id": "PH.1", "title": "one", "status": word,
                 "blockedReason": "waiting on the vendor"},
                {"id": "PH.2", "title": "two", "status": word,
                 "blockedReason": "waiting on the vendor"},
                {"id": "PH.3", "title": "three", "status": word,
                 "blockedReason": "waiting on the vendor"},
                {"id": "PH.4", "title": "after one", "status": "pending",
                 "dependsOn": ["PH.1"]},
            ]},
        ],
        "bugs": [],
        "fileIndex": {},
    }


def _status_cli(plan, argv_extra):
    """`(exit, stdout)` of `audit-status.py <plan> <argv_extra>` over `plan`,
    written to a scratch directory removed afterwards."""
    scratch = tempfile.mkdtemp(prefix="ho-")
    try:
        path = os.path.join(scratch, "audit-plan.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        argv = [sys.executable,
                os.path.join(_output.SCRIPTS_DIR, "status", "audit-status.py"),
                path] + list(argv_extra)
        env = dict((k, v) for k, v in os.environ.items()
                   if k != _AMBIENT_TASK_VAR)
        proc = subprocess.run(argv, cwd=scratch, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=120)
        return proc.returncode, proc.stdout.decode("utf-8", "replace")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _held_cases(check):
    """A held task is outside the ready set and outside the gate's blocked count,
    and it is not finished work either."""
    held = _held_plan("held")
    blocked = _held_plan("blocked")
    code_h, out_h = _status_cli(held, ["--gate", "--fail-on", "blocked-tasks"])
    code_b, out_b = _status_cli(blocked, ["--gate", "--fail-on", "blocked-tasks"])
    check("ho1 a plan of three held tasks in a phase not started passes "
          "`--gate --fail-on blocked-tasks`: exit %r, %r" % (code_h, out_h[-160:]),
          code_h == 0 and "GATE PASSED" in out_h and "GATE FAILED" not in out_h)
    check("ho2 SECOND DIRECTION OF ho1: the same plan with the three BLOCKED "
          "fails that gate on the count of three, so ho1 is not a gate that "
          "cannot go red: exit %r, %r" % (code_b, out_b[-160:]),
          code_b != 0 and "blocked-tasks" in out_b and "3 blocked" in out_b)
    summ = M.rollup(held, [], [])
    by_status = summ["tasks"]["byStatus"]
    check("ho3 the rollup counts the three under `held` and not at all under "
          "`blocked`: %r" % (by_status,),
          by_status.get("held") == 3 and "blocked" not in by_status)
    ready_h = M.ready_tasks(held)
    ready_p = M.ready_tasks(_held_plan("pending"))
    check("ho4 none of the three held tasks is ready, and the task depending on "
          "a held one is not either - held is not finished - while the same "
          "plan with the three PENDING readies PH.1-PH.3 and still holds PH.4 "
          "back: held %r, pending %r" % (ready_h, ready_p),
          ready_h == [] and sorted(ready_p) == ["PH.1", "PH.2", "PH.3"])
    code_v, out_v = _status_cli(held, ["--gate", "--fail-on", "invalid"])
    bare = _held_plan("held")
    del bare["phases"][0]["tasks"][1]["blockedReason"]
    code_n, out_n = _status_cli(bare, ["--gate", "--fail-on", "invalid"])
    check("ho6 the plan of three held tasks VALIDATES - `held` is a status the "
          "vocabulary and the schema accept: exit %r, %r" % (code_v, out_v[-200:]),
          code_v == 0 and "GATE PASSED" in out_v)
    check("ho7 SECOND DIRECTION OF ho6: a held task carrying no reason is a "
          "finding - the one finding, the reason is mandatory - so ho6 is not a "
          "validator that waves any plan through: exit %r, %r"
          % (code_n, out_n[-200:]),
          code_n != 0 and "(1 validator finding(s))" in out_n)
    code_r, out_r = _status_cli(held, ["--short"])
    check("ho5 the plain status reads `READY NOW  nothing` for the held plan and "
          "lists no held id under it: exit %r, %r" % (code_r, out_r[-300:]),
          code_r == 0 and "READY NOW  nothing" in out_r
          and "run: /audit:run PH." not in out_r)


def _timed_task(tid, first, completed, stages, status="done"):
    """A task carrying a timing record built by the module that builds one in
    production, so the stages here have the shape the drive writes."""
    timing = _timing_tf.first_start({}, first)
    task = {"id": tid, "title": "t", "status": status, "timing": timing}
    for kind, at, ms, basis in stages:
        task["timing"] = _timing_tf.append_stage(
            task, _timing_tf.make_stage(kind, at, ms, basis))
    if completed is not None:
        task["completedAt"] = completed
    return task


def _timing_plan():
    """One phase holding the two routes' shapes side by side and the two ways a
    task has no window.

    TT.1 is the session route: every kind, summing short of its window, so the
    unattributed share is real (75 s). TT.2 is the Agent route: a writer stage
    alone, from hand-out to the filed return, longer than the task's own window,
    so the overrun is real too (30 s) - with BOTH non-zero, an aggregate that
    dropped either term could not add up to the windows. TT.3 carries a record
    and no `completedAt`; TT.4 carries no record at all."""
    session = [("writer", "2026-03-01T00:00:05Z", 300000, "durationMs in session record w.json"),
               ("selection", "2026-03-01T00:05:05Z", 30000, "selectionMs in evidence row R-1"),
               ("gate", "2026-03-01T00:05:35Z", 120000, "durationMs in evidence row R-1"),
               ("reviewer", "2026-03-01T00:07:35Z", 60000, "durationMs in session record r.json"),
               ("commit", "2026-03-01T00:08:35Z", 10000, "commit-task-work.py timed around by the drive"),
               ("wait", "2026-03-01T00:00:00Z", 5000, "hand-out stamped by the drive -> startedAt")]
    agent = [("writer", "2026-03-01T01:00:00Z", 150000,
              "hand-out to the filed return (journal row); the agent's own start "
              "is not recorded, so any wait before it is inside this length")]
    tasks = [
        _timed_task("TT.1", "2026-03-01T00:00:00Z", "2026-03-01T00:10:00Z", session),
        _timed_task("TT.2", "2026-03-01T01:00:00Z", "2026-03-01T01:02:00Z", agent),
        _timed_task("TT.3", "2026-03-01T02:00:00Z", None,
                    [("writer", "2026-03-01T02:00:00Z", 1000, "durationMs in x")],
                    status="in_progress"),
        {"id": "TT.4", "title": "t", "status": "done",
         "completedAt": "2026-03-01T03:00:00Z"},
    ]
    return {"meta": {"version": 2},
            "phases": [{"id": "TT", "title": "Timed", "status": "in_progress",
                        "tasks": tasks},
                       {"id": "TU", "title": "Untimed", "status": "pending",
                        "tasks": [{"id": "TU.1", "title": "t",
                                   "status": "pending"}]}]}


def _timing_cases(check):
    """The per-task summary and the per-phase aggregate the JSON rollup carries.

    The aggregate's promise is arithmetic: its stage figures, less the overrun,
    plus the unattributed share, ARE the sum of its tasks' windows. The fixture
    makes both correction terms non-zero, so a sum that forgot either is red.
    """
    plan = _timing_plan()
    roll = M.timing_rollup(plan)
    tasks = (roll or {}).get("tasks") or {}
    agg = ((roll or {}).get("phases") or {}).get("TT") or {}
    check("tt1 a task with no record has NO timing entry - not a summary of "
          "zeros, which would be a measurement nobody made: %r"
          % (sorted(tasks),),
          sorted(tasks) == ["TT.1", "TT.2", "TT.3"]
          and M.task_timing(plan["phases"][0]["tasks"][3]) is None)
    # The figures each entry must hold, written here rather than asked of the
    # function that computes them: TT.1's six stages sum to 525 s of a 600 s
    # window, TT.2's single stage overruns its 120 s window by 30 s, and TT.3
    # has no completion.
    want = {"TT.1": (600000, 525000, 75000, 0, []),
            "TT.2": (120000, 150000, 0, 30000, []),
            "TT.3": (None, None, None, None, ["completedAt"])}
    got = dict((tid, tuple((tasks.get(tid) or {}).get(k) for k in
                           ("windowMs", "attributedMs", "unattributedMs",
                            "overrunMs", "missing")))
               for tid in want)
    check("tt2 each task's entry carries the window, the attributed and "
          "unattributed shares, the overrun and what it lacked, as written in "
          "the case: %r" % (got,), got == want)
    kinds_ms = sum(row["ms"] for row in (agg.get("byKind") or {}).values())
    check("tt3 the phase's stage figures add up to its tasks' windows: "
          "%r - %r + %r == %r, over the finished tasks only"
          % (kinds_ms, agg.get("overrunMs"), agg.get("unattributedMs"),
             agg.get("windowMs")),
          agg.get("windowMs") == 720000
          and agg.get("unattributedMs") == 75000
          and agg.get("overrunMs") == 30000
          and kinds_ms - agg["overrunMs"] + agg["unattributedMs"]
          == agg["windowMs"])
    check("tt4 the median task window, over the tasks that HAVE one (two of "
          "them here): %r" % (agg.get("medianWindowMs"),),
          agg.get("medianWindowMs") == 360000 and agg.get("tasks") == 2)
    check("tt5 the Agent route's basis is carried AS GIVEN beside the session "
          "route's, so a writer figure says which record each part came from: "
          "%r" % ((agg.get("byKind") or {}).get("writer"),),
          ((agg.get("byKind") or {}).get("writer") or {}).get("basis")
          == sorted([plan["phases"][0]["tasks"][0]["timing"]["stages"][0]["basis"],
                     plan["phases"][0]["tasks"][1]["timing"]["stages"][0]["basis"]])
          and ((agg.get("byKind") or {}).get("writer") or {}).get("ms") == 450000)
    check("tt6 a recorded task with no window is NAMED with what it lacked, "
          "never folded into the figures as zero: %r"
          % (agg.get("withoutWindow"),),
          agg.get("withoutWindow") == {"TT.3": ["completedAt"]})
    check("tt7 the aggregate states its basis: the window's own and the "
          "sentence saying what was summed",
          agg.get("windowBasis") == "timing.firstStartedAt -> completedAt"
          and agg.get("basis")
          == "the sum of _task_timing.summarize over this phase's done tasks "
             "that have a window; every other task carrying a record is named "
             "under leftOut with the reason it is left out, and summed nowhere")
    check("tt8 a phase none of whose tasks carries a record has no aggregate "
          "entry: %r" % (sorted((roll or {}).get("phases") or {}),),
          sorted((roll or {}).get("phases") or {}) == ["TT"])
    full = M.rollup(plan, [], [])
    check("tt9 the rollup carries the same block under `timing`",
          full.get("timing") == roll and roll is not None)
    bare = _fixture()
    bare_roll = M.rollup(bare, [], [])
    # Byte for byte is test_audit_status.py's tc1 (the golden table) and tc2
    # (the JSON's whole key list); this case carries the absence alone.
    check("tt10 SECOND DIRECTION: a plan with no record anywhere has no "
          "`timing` key at all and no timing text in its JSON",
          M.timing_rollup(bare) is None and "timing" not in bare_roll
          and '"timing"' not in json.dumps(bare_roll))
    check("tt11 a task with a record that is not done is LEFT OUT of the "
          "phase's figures and named with the reason: %r"
          % (agg.get("leftOut"),),
          agg.get("leftOut") == {"TT.3": "not finished"})
    _cancelled_cases(check)
    _resolution_basis_cases(check)


def _resolution_basis_cases(check):
    """A task whose window was read at its stamps' resolution says so in its own
    basis; the phase's sum of windows must say so too."""
    plain = _timed_task("TB.1", "2026-06-01T00:00:00Z", "2026-06-01T00:10:00Z",
                        [("writer", "2026-06-01T00:00:00Z", 400000, "w1")])
    # Stages 500 ms past a whole-second window: rounding, read as the sum.
    rounded = _timed_task("TB.2", "2026-06-01T01:00:00Z", "2026-06-01T01:00:03Z",
                          [("writer", "2026-06-01T01:00:00Z", 3500, "w2")])
    only = M.timing_rollup({"meta": {"version": 2}, "phases": [{
        "id": "TB", "title": "t", "status": "in_progress", "tasks": [rounded]}]})
    agg = ((only or {}).get("phases") or {}).get("TB") or {}
    basis = agg.get("windowBasis") or ""
    check("tb1 a phase whose one windowed task was read at its stamps' "
          "resolution names that in the aggregate windowBasis, and keeps the "
          "plain basis as its start: %r" % (basis,),
          basis.startswith(_timing_tf.WINDOW_BASIS) and basis != _timing_tf.WINDOW_BASIS
          and "1 of 1" in basis and "resolution" in basis)
    mixed = M.timing_rollup({"meta": {"version": 2}, "phases": [{
        "id": "TB", "title": "t", "status": "in_progress",
        "tasks": [plain, rounded]}]})
    mixed_basis = (((mixed or {}).get("phases") or {}).get("TB") or {}).get(
        "windowBasis") or ""
    check("tb2 with two windowed tasks, one of them read at resolution, the "
          "count says 1 of 2: %r" % (mixed_basis,), "1 of 2" in mixed_basis)
    clean = M.timing_rollup({"meta": {"version": 2}, "phases": [{
        "id": "TB", "title": "t", "status": "in_progress", "tasks": [plain]}]})
    check("tb3 SECOND DIRECTION: when every windowed task keeps the plain "
          "basis, so does the aggregate",
          (((clean or {}).get("phases") or {}).get("TB") or {}).get("windowBasis")
          == _timing_tf.WINDOW_BASIS)


def _cancelled_plan():
    """One phase: TC.1 done, TC.2 cancelled after it was started - cancelling
    stamps `completedAt`, so it HAS a window, and a longer one than TC.1's -
    and TC.3 done with a record that has no first start. Only TC.1 is a
    finished task with a window."""
    done = _timed_task("TC.1", "2026-04-01T00:00:00Z", "2026-04-01T00:10:00Z",
                       [("writer", "2026-04-01T00:00:00Z", 400000, "w1")])
    cancelled = _timed_task("TC.2", "2026-04-01T01:00:00Z",
                            "2026-04-01T01:20:00Z",
                            [("writer", "2026-04-01T01:00:00Z", 900000, "w2")],
                            status="cancelled")
    no_first = {"id": "TC.3", "title": "t", "status": "done",
                "completedAt": "2026-04-01T02:00:00Z",
                "timing": {"stages": [_timing_tf.make_stage(
                    "writer", "2026-04-01T01:59:00Z", 1000, "w3")]}}
    return {"meta": {"version": 2},
            "phases": [{"id": "TC", "title": "Cancelled", "status": "in_progress",
                        "tasks": [done, cancelled, no_first]}]}


def _cancelled_cases(check):
    """The phase's line is taken over DONE tasks: a cancelled task carries a
    window (cancel stamps `completedAt`) that no work finished."""
    roll = M.timing_rollup(_cancelled_plan()) or {}
    agg = (roll.get("phases") or {}).get("TC") or {}
    writer = (agg.get("byKind") or {}).get("writer") or {}
    figures = (agg.get("tasks"), agg.get("windowMs"), agg.get("medianWindowMs"),
               writer.get("ms"), writer.get("stages"), agg.get("unattributedMs"))
    check("tt12 a phase of one done and one cancelled timed task counts ONE "
          "finished task: the median, the window total, the stage split and "
          "the unattributed share are the done task's alone (600 s, writer "
          "400 s, 200 s unattributed), where counting the cancelled one gives "
          "two tasks, a 1800 s total and a 900 s median: %r" % (figures,),
          figures == (1, 600000, 600000, 400000, 1, 200000))
    check("tt13 ...and every task left out is named with the reason - the "
          "cancelled one as cancelled, the done one with no first start as "
          "having no window: %r" % (agg.get("leftOut"),),
          agg.get("leftOut") == {"TC.2": "cancelled", "TC.3": "no window"})
    check("tt14 SECOND DIRECTION: the cancelled task keeps its own per-task "
          "entry with its window - it is left out of the PHASE's line, not "
          "unrecorded: %r" % (((roll.get("tasks") or {}).get("TC.2") or {})
                              .get("windowMs"),),
          ((roll.get("tasks") or {}).get("TC.2") or {}).get("windowMs")
          == 1200000)
    _unreadable_cases(check)


def _unreadable_plan():
    """One phase: TR.1 done with a window, so the phase line is not empty; TR.2
    done with a record whose stage list is not a list; TR.3 done with a stage
    that is not a stage; TR.4 done with a readable record and no first start."""
    good = _timed_task("TR.1", "2026-05-01T00:00:00Z", "2026-05-01T00:10:00Z",
                       [("writer", "2026-05-01T00:00:00Z", 400000, "w1")])
    no_list = {"id": "TR.2", "title": "t", "status": "done",
               "completedAt": "2026-05-01T01:00:00Z",
               "timing": {"firstStartedAt": "2026-05-01T00:50:00Z",
                          "stages": "not a list"}}
    bad_stage = {"id": "TR.3", "title": "t", "status": "done",
                 "completedAt": "2026-05-01T02:00:00Z",
                 "timing": {"firstStartedAt": "2026-05-01T01:50:00Z",
                            "stages": ["not a stage"]}}
    no_first = {"id": "TR.4", "title": "t", "status": "done",
                "completedAt": "2026-05-01T03:00:00Z",
                "timing": {"stages": [_timing_tf.make_stage(
                    "writer", "2026-05-01T02:59:00Z", 1000, "w4")]}}
    return {"meta": {"version": 2},
            "phases": [{"id": "TR", "title": "Unreadable", "status": "in_progress",
                        "tasks": [good, no_list, bad_stage, no_first]}]}


def _unreadable_cases(check):
    """A done task whose record cannot be read is named in the JSON with the
    words its `time` cell prints. The cell's words are asked of
    `audit-status.py` itself, so the two readings are compared, not one
    reading with a copy of its own constant."""
    roll = M.timing_rollup(_unreadable_plan()) or {}
    left = ((roll.get("phases") or {}).get("TR") or {}).get("leftOut") or {}
    tasks = roll.get("tasks") or {}
    cells = dict((tid, _CMD._time_cell(tasks.get(tid)))
                 for tid in ("TR.2", "TR.3", "TR.4"))
    check("tt15 a done task whose stage list is not a list, and one holding a "
          "stage that is not a stage, are named under leftOut as 'not readable' - "
          "the words their time cells print: %r" % ((left, cells),),
          left.get("TR.2") == "not readable" == cells["TR.2"]
          and left.get("TR.3") == "not readable" == cells["TR.3"])
    # The other direction: a fix that named every done task without a window
    # 'not readable' would hold tt15 and lose the readable record with none.
    check("tt16 SECOND DIRECTION: a done task with a readable record and no first "
          "start stays 'no window' in both, and the task with a window is left "
          "out of nothing: %r" % ((left, cells),),
          left.get("TR.4") == "no window" == cells["TR.4"]
          and sorted(left) == ["TR.2", "TR.3", "TR.4"])


def _trail_repo(tmp):
    """A real repository holding the commits the trail cases read: one per
    trailer shape, each message given whole. Returns `(root, {name: sha})`."""
    root = os.path.join(tmp, "repo")
    os.makedirs(root)

    def git(*args):
        return subprocess.run(["git", "-C", root] + list(args),
                              stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL).stdout.decode().strip()
    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "Test User")
    messages = {
        "passed": "feat(P1.1): audit - x\n\nAudit-Task: P1.1\n"
                  "Audit-Gate: passed sha256:aa\nAudit-Run: R1\nAudit-Row: 0011\n",
        "nogate": "feat(P1.2): audit - x\n\nAudit-Task: P1.2\n",
        "odd": "feat(P1.3): audit - x\n\nAudit-Task: P1.3\n"
               "Audit-Gate: shimmering sha256:bb\nAudit-Run: R3\n",
    }
    shas = {}
    for name in sorted(messages):
        with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
            fh.write(name)
        msg = os.path.join(tmp, "msg-" + name)
        with open(msg, "w", encoding="utf-8") as fh:
            fh.write(messages[name])
        git("add", "--", name)
        git("commit", "-q", "--cleanup=verbatim", "-F", msg)
        shas[name] = git("rev-parse", "HEAD")
    return root, shas


def _trail_plan(shas, pointers):
    """Three done tasks at those commits and one running; `pointers` keeps the
    testEvidence of the two whose commits record a verdict. The one whose commit
    names no gate has no pointer either way, so the two readings of the plan
    differ only in where a recorded word comes from."""
    def task(tid, sha, run, status):
        t = {"id": tid, "title": tid, "status": "done", "commit": sha,
             "tests": {"mode": "tdd", "gate": ["pytest"]}}
        if pointers and run is not None:
            t["testEvidence"] = {"runId": run, "status": status,
                                 "at": "2026-08-01T09:00:00Z"}
        return t
    return {"meta": {"version": 2}, "phases": [{
        "id": "P1", "title": "One", "status": "in_progress", "tasks": [
            task("P1.1", shas["passed"], "R1", "passed"),
            task("P1.2", shas["nogate"], None, None),
            task("P1.3", shas["odd"], "R3", "shimmering"),
            {"id": "P1.4", "title": "running", "status": "in_progress",
             "commit": shas["passed"]}]}]}


def _trail_cases(check):
    import _commit_trail
    tmp = _harness.fixture_root("status-trail-")
    try:
        root, shas = _trail_repo(tmp)
        with_rows = _trail_plan(shas, pointers=True)
        bare = _trail_plan(shas, pointers=False)
        trail, why = _commit_trail.plan_verdicts(bare, root)
        trail = trail or {}
        by_row = M.rollup(with_rows, [], [])["testEvidence"]
        by_trail = M.rollup(bare, [], [], trail=trail)["testEvidence"]
        row_p11 = M.evidence_row(with_rows["phases"][0]["tasks"][0], "task")
        trail_p11 = M.evidence_row(bare["phases"][0]["tasks"][0], "task",
                                   trail=trail.get("P1.1"))
        check("stt1 ONE FIXTURE READ BOTH WAYS: a done task's verdict read from "
              "its commit's trailers, with no testEvidence pointer at all, is the "
              "verdict the pointer gives - and each row names the source it read: "
              "%r / %r" % (row_p11, trail_p11),
              why == "" and row_p11.get("status") == trail_p11.get("status")
              == "passed" and row_p11.get("source") == "testEvidence"
              and trail_p11.get("source") == "trailers")
        check("stt2 ...and the rollup's evidence block counts it the same way: "
              "passed once, not missing on a done task: %r / %r"
              % (by_row.get("byStatus"), by_trail.get("byStatus")),
              by_trail.get("byStatus") == by_row.get("byStatus")
              and by_row.get("byStatus", {}).get("passed") == 1
              and "P1.1" not in [r["id"] for r in by_trail["missingOnDone"]])
        nogate = M.evidence_row(bare["phases"][0]["tasks"][1], "task",
                                trail=trail.get("P1.2"))
        check("stt3 a commit naming the task with NO Audit-Gate is no verdict "
              "recorded - never passed: with no pointer either, the task is "
              "missing evidence on a done task: %r" % (nogate,),
              nogate.get("status") is None
              and "P1.2" in [r["id"] for r in by_trail["missingOnDone"]])
        check("stt4 a status word this build does not know, read from a "
              "trailer, is UNRECOGNISED - in neither failing nor passed: %r"
              % (by_trail.get("unrecognised"),),
              [r["id"] for r in by_trail["unrecognised"]] == ["P1.3"]
              and "P1.3" not in [r["id"] for r in by_trail["failing"]])
        running = M.evidence_row(bare["phases"][0]["tasks"][3], "task",
                                 trail=trail.get("P1.1"))
        check("stt5 a verdict is read at a DONE task's commit only: a task "
              "still running is handed nothing from the trail: %r" % (running,),
              running.get("status") is None and running.get("source") is None)
        check("stt6 the gap reading agrees: a done task with no pointer whose "
              "commit carries its verdict has no evidence gap, and without the "
              "trail it has one: %r"
              % (M.evidence_gap(bare["phases"][0]["tasks"][0], "task", None,
                                trail=trail.get("P1.1")),),
              M.evidence_gap(bare["phases"][0]["tasks"][0], "task", None,
                             trail=trail.get("P1.1")) is None
              and M.evidence_gap(bare["phases"][0]["tasks"][0], "task",
                                 None) is not None)
    finally:
        _harness.remove_tree(tmp)


# --- every caller of the rollup hands it the run-record read's answer ----------
def _rollup_calls(tree):
    """`[(line, passes)]` for every call of the status rollup in the parsed
    `tree`, `passes` being whether the call names `unreadable=`; the calls
    themselves are `_rollup_nodes`'.

    THE ROLLUP IS REACHED UNDER MANY NAMES - the module imported as itself or
    under an alias, `from _status_facts import rollup as r`, `rollup =
    <module>.rollup`, and an object that merely holds the module (`lib`,
    `as_`) - and no walk resolves the last of those, so a call counts when its
    callee is an attribute named `rollup` on anything, or a bare name bound to
    one by an import or an assignment in the same file. This repository has
    one `rollup`; a second one would surface here as a conviction by file and
    line, to be named or renamed, never as a silent pass. `**options` does not
    count as passing: what it carries cannot be read from the call.
    """
    return sorted((n.lineno, any(k.arg == "unreadable" for k in n.keywords))
                  for n in _rollup_nodes(tree))


def _rollup_nodes(tree):
    """The `ast.Call` nodes `_rollup_calls` reads, in the order the walk meets
    them - the nodes themselves, so a case can cut a keyword off one and read
    the file again (a line number alone names whichever call starts there)."""
    bound = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            bound.update(a.asname or a.name for a in node.names
                         if a.name == "rollup")
        elif (isinstance(node, ast.Assign)
              and isinstance(node.value, ast.Attribute)
              and node.value.attr == "rollup"):
            bound.update(t.id for t in node.targets
                         if isinstance(t, ast.Name))
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call)
            and ((isinstance(n.func, ast.Attribute) and n.func.attr == "rollup")
                 or (isinstance(n.func, ast.Name) and n.func.id in bound))]


def _rollup_door_cases(check):
    """(rd) Every caller of `_status_facts.rollup` under `plugins/audit/scripts/`
    and `tools/` passes the run-record read's answer, derived from the tree: a
    caller written tomorrow, under any import alias, is convicted by file and
    line unless it names `unreadable=`."""
    planted = {
        "attr": "import _status_facts as sf\nsf.rollup(m, [], [])\n",
        "held": "def f(lib):\n    return lib.rollup(m, [], [])\n",
        "from-import": "from _status_facts import rollup as r\nr(m, [], [])\n",
        "assigned": "import _status_facts\nroll = _status_facts.rollup\n"
                    "roll(m, [], [])\n",
        "options": "import _status_facts as sf\nsf.rollup(m, [], [], **o)\n",
    }
    quiet = dict((k, v.replace("[])", "[], unreadable=u)", 1)
                  .replace("[], **o)", "[], unreadable=u, **o)", 1))
                 for k, v in planted.items())
    bad_planted = dict((k, _rollup_calls(ast.parse(v)))
                       for k, v in planted.items())
    ok_planted = dict((k, _rollup_calls(ast.parse(v)))
                      for k, v in quiet.items())
    check("rd1 RED-FIRST, A PLANTED NEW CALLER: a rollup call under each name "
          "it is reached by (module attribute, a held module, an imported or "
          "assigned alias, `**options`) that does not name `unreadable=` is "
          "found and read as not passing it - and the same five naming it "
          "are found and read as passing: %r" % (bad_planted,),
          all(len(v) == 1 and v[0][1] is False for v in bad_planted.values())
          and all(len(v) == 1 and v[0][1] is True
                  for v in ok_planted.values())
          and not _rollup_calls(ast.parse("tev_rollup(x)\nx.timing_rollup(y)\n")))

    found, convicted, files = {}, [], []
    roots = (_output.SCRIPTS_DIR, os.path.join(_output.REPO_ROOT, "tools"))
    for root in roots:
        for rel, path in _output.py_files(root):
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            calls = _rollup_calls(tree)
            if calls:
                found[path] = (tree, calls)
                files.append(os.path.basename(path))
            convicted += ["%s:%d" % (os.path.relpath(path, _output.REPO_ROOT),
                                     line) for line, ok in calls if not ok]
    names = sorted(files)
    check("rd2 THE TREE, DERIVED: every call of the status rollup in every "
          ".py under `scripts/` and `tools/` names `unreadable=` - %d call(s) "
          "in %r, convicted at %r. The walk is shown to have found the "
          "callers this was written about, so an empty walk cannot read as "
          "clean" % (sum(len(c) for _t, c in found.values()), names,
                     convicted),
          convicted == []
          and set(["_panel_state.py", "audit-status.py", "bench-report.py",
                   "render-report.py"]) <= set(names))

    # Removing the argument at any ONE existing caller turns that caller, and
    # only that one, into a conviction: the keyword is cut from the parsed
    # tree, the file is read again, and the keyword is put back.
    missed = []
    for path, (tree, calls) in sorted(found.items()):
        for node in [n for n in _rollup_nodes(tree)
                     if any(k.arg == "unreadable" for k in n.keywords)]:
            kept = node.keywords
            node.keywords = [k for k in kept if k.arg != "unreadable"]
            try:
                after = _rollup_calls(tree)
            finally:
                node.keywords = kept
            if [c for c in after if not c[1]] != [(node.lineno, False)]:
                missed.append("%s:%d" % (os.path.basename(path), node.lineno))
    check("rd3 RED-FIRST, AN EXISTING CALLER LOSING THE ARGUMENT: cutting "
          "`unreadable=` from each real caller in turn convicts exactly that "
          "call, and no other: %d caller(s), missed %r"
          % (sum(len(c) for _t, c in found.values()), missed),
          missed == [] and len(found) >= 4)


def _selftest():
    def body(check):
        _harness.stage(check, "rd", _rollup_door_cases)
        _harness.stage(check, "st", _trail_cases)
        _harness.stage(check, "tt", _timing_cases)
        _harness.stage(check, "gx", _gate_exemption_cases)
        _harness.stage(check, "cf", _ci_filed_cases)
        _harness.stage(check, "ho", _held_cases)
        _harness.stage(check, "iu", _intent_unanswered_cases)
        _harness.stage(check, "lf", _left_open_cases)
        _harness.stage(check, "cw", _ci_word_cases)
        _cases(check)
        _derived_status_cases(check)
        _graded_by_cases(check)
        _own_ready_cases(check)
        _harness.stage(check, "lv", _live_body_cases)
        _harness.stage(check, "ch", _copy_headline_cases)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__status_facts.py --selftest\n")
    raise SystemExit(2)
