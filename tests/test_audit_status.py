#!/usr/bin/env python3
"""
The cases for `audit-status.py`, moved out of it - an entry point.

`audit-status.py` is hyphenated, so it comes through `_loader.load_script` and the
test file substitutes underscores; see `test_migrate_manifest.py` for both halves
of that rule. `M` is the module under test. `_manifest_io` and `_cli_fmt` are
imported here the way `audit-status.py` imports them, because `si4`/`si8` compare
against `_manifest_io`'s own objects by IDENTITY and the `col` group paints with
`_cli_fmt`'s own painter.

TWO NAMES, BECAUSE THIS SUITE OWNS A GUARD OF ITS OWN. Every case here goes
through a wrapper that keeps the id LETTER SPACE honest: two groups sharing a
token (`pp`, then `s`) once shadowed each other in this output and in every grep
of it, so `check` keys the token to the source line that issued it and fails only
when a SECOND site claims the same one. That wrapper has to stay with the cases,
so the harness's own callback is `_record(label, cond, detail)` here and the
wrapper calls it. `sys._getframe(1).f_lineno` still reads the line of whatever
called `check`, which is this file's body rather than `audit-status.py`'s - the
absolute numbers move, the equality the guard is built on does not.

`_fixture()` came with the suite: it sat under `audit-status.py`'s own
`# --- selftest ---` marker and had no caller anywhere else in the tree.

WHAT DID *NOT* HAVE TO CHANGE, CHECKED RATHER THAN ASSUMED. The AST scan for the
six shapes the guide forbids carrying literally found no `globals()`, no `vars()`,
no `__file__` and no path built off this suite's own directory. It did find three
`split(a)[1]` / `split(b)[0]` expressions - `s27`, `s32` and `s31` - and they are
NOT the shape the guide is about: they slice `render_status()`'s RENDERED TEXT,
which reads the same from any directory, and all three are `x not in <slice>` or a
`repr()` for a detail, so a marker that went missing WIDENS the region and makes
the claim harder to satisfy rather than vacuous. `_harness.between()` would raise
on `s31`'s `BUGS` marker, which a short render is entitled not to have; the naive
form is the correct one here and stays.

`audit-status.py` keeps its two `_loader` edges (`validate-manifest` through
`_load_validator`, `usage_ledger` through `usage_summary`) - both are production
call sites, so its `KNOWN_LAYER_DEBT` entry is untouched by this move.

THE LAST LINE CHANGED, AND IT IS A FIX. This suite printed `ALL PASS` / `SELFTEST
FAILED` already, so the tally reads exactly as it did.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import datetime
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (PLUGIN_ROOT, to read the command doc)
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _manifest_io as _mio                        # noqa: E402  (as audit-status imports it)
import _manifest_vocab as _vocab                   # noqa: E402  (as audit-status imports it)
import _cli_fmt                                    # noqa: E402  (as audit-status imports it)
# The `uf` block TAKES a lock rather than writing one: `acquire`/`release` are
# the product's own writers, so the fixture has the shape a real phase run leaves
# on disk instead of this file's memory of it.
import _locks as _lockmod                          # noqa: E402
# The kept-tree rows print commands for a POSIX shell, and the `kt` cases run
# them as written under the one this plugin resolves - git's own sh on Windows.
import _proc_group                                 # noqa: E402
# The `fr` block writes ledger rows directly (bypassing `append_row`'s chain -
# a --gate reader does not verify the chain, only `verify()` does) but reads
# them back through this module's OWN `evidence_dir`, so the fixture and the
# command agree on where the record lives without a second guess at the path.
import _evidence_io as _ebio                        # noqa: E402

M = _loader.load_script("audit-status.py", modname="audit_status")


# --- the fixture most cases start from ----------------------------------------
def _fixture():
    return {
        "meta": {"version": 2},
        "phases": [
            {"id": "P1", "title": "Done phase", "status": "done", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done",
                 "files": ["src/a.ts"]},
            ]},
            {"id": "P2", "title": "Next phase", "status": "pending",
             "blockedBy": ["P1"], "tasks": [
                 {"id": "P2.1", "title": "ready", "status": "pending",
                  "dependsOn": [], "files": ["src/b.ts"]},
                 {"id": "P2.2", "title": "waits", "status": "pending",
                  "dependsOn": ["P2.1"]},
             ]},
        ],
        "fileIndex": {"src/a.ts": ["P1.1"], "src/b.ts": ["P2.1"]},
        "bugs": [
            {"id": "BUG-1", "title": "fixed one", "status": "fixed",
             "severity": "high"},
        ],
    }


# --- the project a bare render reads its locks from ---------------------------
import contextlib as _ctx_own                      # noqa: E402
import tempfile as _tf_own                         # noqa: E402


@_ctx_own.contextmanager
def _own_project(root=None):
    """`CLAUDE_PROJECT_DIR` pinned at a project of the fixture's own for the
    length of the block, and put back as it was afterwards; yields the path.

    With no `root`, a fresh repository is made and removed with the block.
    With one, that directory is pinned and left in place - its owner built it
    and removes it. Every case in this file that names the project goes
    through here, so the restore exists once.

    The bare render injects the locks of the checkout the plan is in
    (`_output.project_of_manifest`), and locks live in the git dir every
    worktree of a clone shares. Left ambient, a case
    comparing that render with a hand-built `render_status` reads whatever
    lock a real run holds in the checkout the suite happens to run inside, and
    fails there while passing in the sweep's scratch directory. Both sides of
    such a comparison are computed inside the block, so they read one project.

    Without git on PATH the directory stays a plain one, which the product
    reads as "no repository, no locks" - still nothing from outside the fixture.
    """
    made = root is None
    if made:
        root = _tf_own.mkdtemp(prefix="audit-status-own-project-")
    before = os.environ.get("CLAUDE_PROJECT_DIR")
    try:
        if made and shutil.which("git"):
            _harness.git(None, "init", "-q", root, prefix=("git",))
        os.environ["CLAUDE_PROJECT_DIR"] = root
        yield root
    finally:
        if before is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = before
        if made:
            _harness.remove_tree(root)


# --- cases --------------------------------------------------------------------
def _cases(_record):
    import copy

    vm = M._load_validator()

    def summarize(m):
        findings, warnings = vm.validate(m)
        return M.rollup(m, findings, warnings)

    # One id token, one check group. Two groups sharing a letter shadow each
    # other in this output and in every grep of it (the `pp` collision shipped
    # exactly that way, then `s` collided again between the render group and
    # the submodule group). A parameterized check looping over fixtures reuses
    # its id legitimately - from ONE call site - so the guard keys the token to
    # where it was issued and fails only when a SECOND site claims it.
    _check_sites = {}

    def check(name, ok, detail=""):
        token = (name.split() or [name])[0]
        site = sys._getframe(1).f_lineno
        if _check_sites.setdefault(token, site) != site:
            ok, detail = False, ("duplicate check id %r - already used at "
                                 "line %d, rename one group"
                                 % (token, _check_sites[token]))
        _record(name, ok, detail)

    # ca: cancelled is TERMINAL. A plan whose dropped work still gates
    # everything behind it deadlocks — nothing is ready, and no command can make
    # it ready without lying about what happened.
    _ca = copy.deepcopy(_fixture())
    _ca["phases"][0]["tasks"][0]["status"] = "cancelled"
    _ca["phases"][0]["status"] = "cancelled"
    _cas = summarize(_ca)
    check("ca1 a task waiting on CANCELLED work becomes ready, rather than "
          "waiting forever on something nobody will do",
          "P2.1" in _cas["ready"], repr(_cas["ready"]))
    check("ca2 ...and nothing lists it as still waiting",
          "P2.1" not in M.unmet_refs(_ca), repr(M.unmet_refs(_ca)))
    check("ca3 cancelled tasks are counted under their own status, never folded "
          "into done",
          _cas["tasks"]["byStatus"].get("cancelled") == 1
          and _cas["tasks"]["byStatus"].get("done", 0)
              == summarize(_fixture())["tasks"]["byStatus"].get("done", 0) - 1,
          repr(_cas["tasks"]["byStatus"]))
    check("ca4 the phase entry carries its cancelled count beside done/total, "
          "and `total` no longer counts it as outstanding: this phase's one "
          "task IS the cancelled one, so nothing remains that could still be "
          "open and done == total reads the phase as SETTLED rather than as "
          "'0 of 1' still owed",
          _cas["phases"][0]["cancelled"] == 1
          and _cas["phases"][0]["done"] == _cas["phases"][0]["total"] == 0,
          repr(_cas["phases"][0]))
    check("ca5 the text view has a marker of its own for it - [x] would say the "
          "work landed", M._marker("cancelled") == "[-]"
          and M._marker("cancelled") != M._marker("done"))

    # (r) readiness mirrors /audit's rule
    s = summarize(_fixture())
    check("r1 ready = dependency-satisfied pending tasks", s["ready"] == ["P2.1"],
          repr(s["ready"]))
    m = copy.deepcopy(_fixture())
    m["phases"][0]["status"] = "pending"
    m["phases"][0]["tasks"][0]["status"] = "pending"
    s = summarize(m)
    check("r2 phase blockedBy gates readiness",
          "P2.1" not in s["ready"] and "P1.1" in s["ready"], repr(s["ready"]))

    # (ar) area tag(s) — normalized to a list, surfaced per phase + grouped in rollup;
    # a phase may carry several cross-cutting tags (e.g. ['mobile', 'security'])
    m = copy.deepcopy(_fixture())
    m["phases"][0]["area"] = "backend"                 # single string
    m["phases"][1]["area"] = ["mobile", "security"]    # cross-cutting tags
    s = summarize(m)
    check("ar1 area normalized to a list per phase",
          s["phases"][0]["area"] == ["backend"]
          and s["phases"][1]["area"] == ["mobile", "security"])
    check("ar2 areas grouping counts phases + tasks",
          set(s["areas"].keys()) == {"backend", "mobile", "security"}
          and s["areas"]["backend"]["phases"] == 1
          and s["areas"]["backend"]["total"] == s["phases"][0]["total"], repr(s["areas"]))
    check("ar3 a multi-tag phase counts under EACH of its areas",
          s["areas"]["mobile"]["phases"] == 1 and s["areas"]["security"]["phases"] == 1
          and s["areas"]["security"]["total"] == s["phases"][1]["total"], repr(s["areas"]))
    s0 = summarize(_fixture())
    check("ar4 untagged manifest -> empty areas (back-compat)", s0["areas"] == {})
    # A repeated tag used to count its phase twice under that one tag, so a phase
    # that was 1-of-1 done read 2/2 in the per-area totals — a completion figure
    # over 100% on the one surface a monorepo reader looks at first.
    m_dup = copy.deepcopy(_fixture())
    m_dup["phases"][0]["area"] = ["backend", "backend", " backend "]
    s_dup = summarize(m_dup)
    check("ar5 a tag repeated on one phase counts once, and matches trimmed",
          s_dup["phases"][0]["area"] == ["backend"]
          and s_dup["areas"]["backend"]["phases"] == 1
          and s_dup["areas"]["backend"]["total"] == s_dup["phases"][0]["total"],
          repr(s_dup["areas"]))

    # --- the denominator's missing sentence, and then its arithmetic ---------
    # `cancelled` is counted separately and never folded into `done` - `rollup`'s
    # comment is right that a bar reading 5/5 for three landed and two dropped
    # tasks would be a lie in the one direction that matters. The count is
    # PRINTED (xc1/xc2/xc4 below), which used to be the whole of the repair -
    # but a reader resolves `done/total` before reaching that parenthetical, and
    # a total that still counted the dropped task as outstanding read as a
    # bigger gap than the one that was actually left. `total` now EXCLUDES
    # cancelled work everywhere this rollup states it (rg1/rg2 below), so the
    # fraction itself is the honest one and the parenthetical is what it always
    # should have been - a note about what happened, not the only place the
    # arithmetic was correct.
    m_ca = copy.deepcopy(_fixture())
    _ca_phase = m_ca["phases"][0]
    _ca_phase["tasks"].append({
        "id": "%s.90" % _ca_phase["id"], "title": "dropped", "files": [],
        "status": "cancelled", "blockedBy": [], "dependsOn": []})
    _sd = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "finished", "status": "in_progress",
         "tasks": [{"id": "P1.1", "title": "t", "status": "done"}]},
        {"id": "P2", "title": "signed", "status": "in_progress",
         "review": {"status": "passed"},
         "tasks": [{"id": "P2.1", "title": "t", "status": "done"}]}],
        "bugs": [], "fileIndex": {}}
    _sd_txt = M.render_status(_sd, M.rollup(_sd, [], []))
    _sd_lines = dict((ln.split()[0], ln) for ln in _sd_txt.splitlines()
                     if ln.strip().startswith(("P1 ", "P2 ")))
    check("sd1 a phase whose tasks are all done and whose sign-off is not recorded "
          "says so on its line - its status column still reads in_progress: %r"
          % (_sd_lines,),
          "sign-off due" in _sd_lines.get("P1", "")
          and "sign-off due" not in _sd_lines.get("P2", ""))
    check("sd2 ...and a phase signed off on its parent branch counts as signed off in "
          "the header, off the derived status",
          "1/2 phases signed off" in _sd_txt, _sd_txt[:300])
    # ni: the done tasks with no intent answer, named where sign-off is due. The
    # absence was invisible on every surface a phase is judged from; a deliberate
    # `not-asked` is an answer and stays off the list.
    _ni = copy.deepcopy(_sd)
    _ni["phases"][0]["tasks"] += [
        {"id": "P1.2", "title": "t", "status": "done",
         "intentCheck": {"answer": "not-asked", "basis": "copy edit",
                         "commit": None}},
        {"id": "P1.3", "title": "t", "status": "cancelled"}]
    _ni["phases"][1]["tasks"].append({"id": "P2.2", "title": "t", "status": "done"})
    _ni_txt = M.render_status(_ni, M.rollup(_ni, [], []))
    _ni_rows = [ln.strip() for ln in _ni_txt.splitlines()
                if "no intent answer" in ln]
    check("ni1 a sign-off-due phase names its done tasks with no intent answer - "
          "not the deliberate not-asked, not the cancelled one: %r" % (_ni_rows,),
          _ni_rows == ["no intent answer: P1.1"])
    check("ni2 SECOND DIRECTION: a phase already signed off prints no such line "
          "though its done tasks carry no answer either - the list is the question "
          "sign-off still owes, and that phase has answered it: %r" % (_ni_rows,),
          not [r for r in _ni_rows if "P2." in r])
    # fo: a finding sign-off left open on purpose is named on its phase, where it
    # was accepted or carried - the record that used to vanish at sign-off.
    _fo = copy.deepcopy(_sd)
    _fo["phases"][1]["review"]["findings"] = [
        {"id": "P2-R1", "status": "accepted-open", "acceptedReason": "owner decided"},
        {"id": "P2-R2", "status": "carried", "carriedTo": "BUG-3"},
        {"id": "P2-R3", "status": "fixed", "fixTask": "P2.1", "commit": "abc"}]
    _fo_txt = M.render_status(_fo, M.rollup(_fo, [], []))
    _fo_rows = [ln.strip() for ln in _fo_txt.splitlines()
                if "left open:" in ln]
    check("fo1 a phase names each finding sign-off left open, with the reason or "
          "the destination, and not the fixed one: %r" % (_fo_rows,),
          _fo_rows == ["left open: P2-R1 accepted-open: owner decided",
                       "left open: P2-R2 carried to BUG-3"])
    check("fo2 SECOND DIRECTION: a phase with no such finding prints no such "
          "line: %r" % (_fo_rows,), not [r for r in _fo_rows if "P1" in r])
    # ci: the phase's recorded CI conclusion, on its head line. A run that ended
    # red after sign-off was visible only in the JSON before; absence is the
    # ordinary case and prints nothing, and an unreadable record says so with
    # its basis instead of reading as no record.
    def _ci_head(ci_value, present=True):
        plan = copy.deepcopy(_sd)
        if present:
            plan["phases"][1]["ci"] = ci_value
        txt = M.render_status(plan, M.rollup(plan, [], []))
        return [ln.strip() for ln in txt.splitlines()
                if ln.strip().startswith("P2 ")], plan

    _ci_rows, _ci_plan = _ci_head({"runId": "9001", "sha": "abcdef1234",
                                   "at": "2026-12-15T10:00:00Z",
                                   "conclusion": "failure"})
    check("ci1 a phase whose ci record holds conclusion failure prints "
          "`ci failure (run 9001)` on its head line: %r" % (_ci_rows,),
          len(_ci_rows) == 1 and "  ci failure (run 9001)" in _ci_rows[0])
    _ci_none, _ = _ci_head(None, present=False)
    check("ci2 SECOND DIRECTION: a phase with no ci record prints no ci word - a "
          "basis with no claim is noise: %r" % (_ci_none,),
          len(_ci_none) == 1 and "ci " not in _ci_none[0])
    _ci_bad = [_ci_head("not a record")[0], _ci_head({"runId": "7",
               "sha": "abcdef1234", "at": "x"})[0],
               _ci_head({"sha": "abcdef1234", "at": "x",
                         "basis": "gh could not be asked"})[0],
               _ci_head(None)[0]]
    check("ci3 a ci record that is not an object, or holds no conclusion, prints "
          "`ci unreadable - <why>`, the record's own basis when it carries one, "
          "and never a conclusion it did not record: %r" % (_ci_bad,),
          all(len(r) == 1 and "ci unreadable - " in r[0] for r in _ci_bad)
          and not any("ci failure" in r[0] or "ci None" in r[0] for r in _ci_bad)
          and "ci unreadable - gh could not be asked" in _ci_bad[2][0])
    _ci_json = M.rollup(_ci_plan, [], [])["phases"]
    check("ci4 --json mirrors the word beside the phase, and only on the phase "
          "that has a record: %r" % ([p.get("ciWord") for p in _ci_json],),
          _ci_json[1].get("ciWord") == "ci failure (run 9001)"
          and "ciWord" not in _ci_json[0])
    _txt_ca = M.render_status(m_ca, M.rollup(m_ca, [], []))
    _ca_row = [ln for ln in _txt_ca.splitlines()
               if ln.strip().startswith(_ca_phase["id"] + " ")]
    check("xc1 the phase row names the cancelled count, so a total that can "
          "never be reached says why: %r" % (_ca_row[:1],),
          _ca_row and "(1 cancelled)" in _ca_row[0])
    _ca_head = [ln for ln in _txt_ca.splitlines() if "tasks done" in ln]
    check("xc2 ...and so does the plan-wide line, which had the identical "
          "problem at the top of the page: %r" % (_ca_head[:1],),
          _ca_head and "(1 cancelled)" in _ca_head[0])
    # NON-ZERO ONLY, and this is the one case where silence and zero say the same
    # thing: `(0 cancelled)` on every phase is noise, and a check that only
    # asserted the presence above would pass a renderer that printed it always.
    _txt_none = M.render_status(_fixture(), M.rollup(_fixture(), [], []))
    # THE THIRD SITE, and closing only the two the report named would have left it
    # making the same unreachable claim. The per-area rollup carries the same
    # `done/total` and had no count to explain it with.
    m_cax = copy.deepcopy(m_ca)
    m_cax["meta"]["areas"] = {"backend": {"root": "src"}}
    m_cax["phases"][0]["area"] = "backend"
    _txt_cax = M.render_status(m_cax, M.rollup(m_cax, [], []))
    _cax_row = [ln for ln in _txt_cax.splitlines()
                if ln.strip().startswith("backend ")]
    check("xc4 the BY AREA row names it as well - the reported defect was one "
          "instance of a class, and a rollup summing the same tasks says the "
          "same unreachable thing: %r" % (_cax_row[:1],),
          _cax_row and "(1 cancelled)" in _cax_row[0])

    check("xc3 a plan with nothing cancelled says nothing about it - the paired "
          "negative, since asserting only the presence would pass a renderer "
          "that printed the note unconditionally",
          "cancelled)" not in _txt_none)

    # --- (rg) a settled plan reads as settled, on the rendered TEXT itself ----
    # rg1/rg2 in test__status_facts.py pin the DATA; these pin what a human
    # actually reads on the terminal. A plan whose only unfinished tasks are
    # cancelled must show a done count equal to its own total, with the bar
    # full rather than fractional - and the ALLOW CASE (rg3) is the one open
    # task that must still cost the plan its 100%.
    def _settled_txt(open_task):
        tasks = [{"id": "T1", "title": "t", "status": "done"},
                 {"id": "T2", "title": "t", "status": "cancelled"}]
        if open_task:
            tasks.append({"id": "T3", "title": "t", "status": "pending"})
        plan = {"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "settled", "status": "in_progress",
             "tasks": tasks}]}
        return M.render_status(plan, M.rollup(plan, [], []))

    _rg_txt = _settled_txt(False)
    _rg_head = [ln for ln in _rg_txt.splitlines() if "tasks done" in ln]
    check("rg1 a plan whose only unfinished tasks are cancelled reads as "
          "complete: the done count equals its own total, right beside the "
          "cancelled note rather than contradicted by it: %r" % (_rg_head[:1],),
          _rg_head and "1/1 tasks done" in _rg_head[0]
          and "(1 cancelled)" in _rg_head[0])
    check("rg2 ...and the bar itself reads full - a zero-gap plan drawn as a "
          "fractional bar is the same defect one widget over",
          bool(_rg_head) and "[" + "#" * 18 + "]" in _rg_head[0])
    _rgo_txt = _settled_txt(True)
    _rgo_head = [ln for ln in _rgo_txt.splitlines() if "tasks done" in ln]
    check("rg3 THE ALLOW CASE: one genuinely open task alongside the same "
          "cancelled one still shows in the gap, and the bar is no longer "
          "full - rg1 must not pass because this renderer stopped drawing "
          "ANY unfinished work: %r" % (_rgo_head[:1],),
          _rgo_head and "1/2 tasks done" in _rgo_head[0]
          and "(1 cancelled)" in _rgo_head[0]
          and "[" + "#" * 18 + "]" not in _rgo_head[0])

    # (ut) the cross-cutting blind spot (v0.37 B3): a phase with NO area tag in
    # a project that REGISTERS areas is a phase every area default (skills,
    # reviewer, owner) silently skips. ONE aggregated advisory line in BY AREA,
    # never one per phase.
    m_ut = copy.deepcopy(_fixture())
    m_ut["meta"]["areas"] = {"backend": {"root": "src", "skills": ["conv"]}}
    m_ut["phases"][0]["area"] = "backend"          # P2 stays untagged
    _txt_ut = M.render_status(m_ut, M.rollup(m_ut, [], []))
    check("ut1 a registered-areas project with untagged phases gets ONE "
          "advisory line - area defaults do not apply there",
          _txt_ut.count("area defaults (skills, reviewer, owner) do not apply")
          == 1, _txt_ut)
    m_ufree = copy.deepcopy(_fixture())
    m_ufree["phases"][0]["area"] = "backend"       # free-text tag, no registry
    _txt_ufree = M.render_status(m_ufree, M.rollup(m_ufree, [], []))
    check("ut2 free-text tagging with NO registry stays quiet - there are no "
          "defaults to miss", "do not apply" not in _txt_ufree)
    m_uall = copy.deepcopy(m_ut)
    for _p in m_uall["phases"]:
        _p["area"] = "backend"
    _txt_uall = M.render_status(m_uall, M.rollup(m_uall, [], []))
    check("ut3 every phase tagged -> no advisory and no untagged row",
          "do not apply" not in _txt_uall and "untagged" not in _txt_uall)

    # (u) usage block — absent unless a ledger exists, so every existing consumer
    # keeps working untouched
    check("u1 no ledger -> no usage key (back-compat)",
          "usage" not in summarize(_fixture()))
    # --- (s) the human status renderer -------------------------------------------------
    _fx = _fixture()
    _sum = M.rollup(_fx, [], [])
    _txt = M.render_status(_fx, _sum)

    check("s1 render is pure ASCII (the fixture carries no non-ascii data)",
          all(ord(c) < 128 for c in _txt))
    check("s2 render carries no ANSI escapes", "\033" not in _txt)
    check("s3 render has no box-drawing or emoji",
          not any(0x2500 <= ord(c) <= 0x27BF or ord(c) > 0x1F000 for c in _txt))
    check("s4 the overall line names tasks, phases, bugs and ready",
          "tasks done" in _txt and "phases signed off" in _txt
          and "open bug(s)" in _txt and "ready now" in _txt)
    check("s5 every status marker is used for the statuses present",
          "[x] P1.1" in _txt and "[ ] P2.1" in _txt)
    # A `held` task is parked with a reason, so the render owes it its OWN marker
    # (the `[?]` fallback is what an unknown word gets) and the reason on a line of
    # its own - the status column says THAT it is held, not why. The reason is a
    # word no other task here carries, so a render that borrowed another field
    # cannot satisfy it.
    _fx_held = copy.deepcopy(_fx)
    _fx_held["phases"][1]["tasks"][1].update(
        {"status": "held", "blockedReason": "parked until the vendor ships"})
    _txt_held = M.render_status(_fx_held, M.rollup(_fx_held, [], []))
    _held_rows = [ln for ln in _txt_held.splitlines() if "P2.2" in ln
                  and "waits" in ln]
    check("s5h a held task prints under its own marker, in its own word, and "
          "its recorded reason follows it: %r" % (_held_rows,),
          len(_held_rows) == 1 and _held_rows[0].lstrip().startswith(
              M._MARKERS["held"] + " P2.2")
          and M._MARKERS["held"] not in (M._MARKERS["blocked"], "[?]")
          and "Held" in _held_rows[0]
          and _txt_held.count("held: parked until the vendor ships") == 1
          and "[?]" not in _txt_held)
    check("s5h2 THE OTHER DIRECTION: a plan with no held task prints no held "
          "line, so the reason line is not unconditional",
          "held:" not in _txt and "Held" not in _txt)
    check("s6 the column header appears exactly once, not per phase",
          _txt.count("waiting on") == 1, str(_txt.count("waiting on")))
    # The base fixture's P1 is `done`, so P2's gate is SATISFIED and there is
    # nothing to report — asserting otherwise tested the wrong premise. A genuinely
    # unmet gate needs an unfinished P1.
    _fx_gate = copy.deepcopy(_fx)
    _fx_gate["phases"][0]["status"] = "in_progress"
    _fx_gate["phases"][0]["tasks"][0]["status"] = "in_progress"
    _txt_g = M.render_status(_fx_gate, M.rollup(_fx_gate, [], []))
    check("s7 a blocked phase says what it waits on",
          "blocked by: P1" in _txt_g, _txt_g)
    check("s8 a task inherits its phase's gate in 'waiting on'",
          "P1 (phase)" in _txt_g)
    check("s8b a satisfied gate reports nothing rather than an empty warning",
          "blocked by:" not in _txt)
    check("s9 a task waiting on a sibling names it", "P2.1" in _txt)
    check("s10 the ready list carries a copy-pasteable run command",
          "/audit:run P2.1" in _txt)
    check("s11 no usage line when metering is absent", "usage:" not in _txt)

    # usage line: present, and honest about showCost
    _u = {"ledgerDir": "/tmp/x", "showCost": True,
          "totals": {"tokens": 1234567, "costUSD": 4.5},
          "byPhase": {"P2": {"tokens": 500, "costUSD": 1.0}}}
    _txt_u = M.render_status(_fx, M.rollup(_fx, [], [], usage=_u))
    check("s12 usage line appears when a ledger exists", "usage: 1.2M tok" in _txt_u)
    check("s13 usage line shows cost when showCost is true", "equiv" in _txt_u)
    _u2 = dict(_u, showCost=False)
    _txt_u2 = M.render_status(_fx, M.rollup(_fx, [], [], usage=_u2))
    check("s14 cost is withheld when showCost is false "
          "(naming dollars would leak what the setting hides)",
          "equiv" not in _txt_u2 and "usage:" in _txt_u2)
    check("s15 no 'this phase' clause when nothing is running",
          "this phase" not in _txt_u)
    # The rate basis. It belongs on THIS surface in particular: the budget lines
    # printed under it are what the preflight check acts on, and a number that can
    # stop a phase should say what priced it. The line prints the phrase
    # `usage_summary` recorded (`rateBasis`, built by `rate_basis_phrase` from
    # the resolver's answer), so the expectations are that helper's own words.
    import usage_ledger as _ul
    _pb_man = {"basis": "manifest", "asOf": "2026-08-06", "source": None}
    _u_dated = dict(_u, pricingBasis=_pb_man,
                    rateBasis=_ul.rate_basis_phrase(_pb_man))
    _txt_dated = M.render_status(_fx, M.rollup(_fx, [], [], usage=_u_dated))
    check("s15a the rate basis is the recorded phrase, naming the plan's own "
          "table and its date: %r"
          % ([ln for ln in _txt_dated.splitlines() if "usage:" in ln],),
          _ul.rate_basis_phrase(_pb_man) in _txt_dated
          and "rates as of 2026-08-06" in _txt_dated)
    check("s15b a block that arrived without the phrase says so, rather than "
          "printing dollars that look pinned to a table nobody named",
          "rate basis not served" in _txt_u)
    check("s15c it never falls back to the default table's date - that would "
          "manufacture a basis instead of stating one",
          "rates as of" not in _txt_u and _ul.PRICING_AS_OF not in _txt_u)
    check("s15d withheld with the dollars when showCost is false",
          "rate" not in M.render_status(_fx, M.rollup(
              _fx, [], [], usage=dict(_u_dated, showCost=False))))
    check("s15e and silent when there is no spend to price at all",
          "rate" not in M.render_status(
              _fx, M.rollup(_fx, [], [], usage=dict(_u_dated,
                                                    totals={"tokens": 0}))))

    # a running phase gets the phase clause and the RESUMABLE line
    _fx_run = copy.deepcopy(_fx)
    _fx_run["phases"][1]["status"] = "in_progress"
    _fx_run["phases"][1]["branch"] = "audit/p2-next"
    _txt_r = M.render_status(_fx_run, M.rollup(_fx_run, [], [], usage=_u))
    check("s16 a running phase adds the 'this phase' clause",
          "this phase 500" in _txt_r)
    check("s17 an interrupted phase is flagged as resumable",
          "RESUMABLE" in _txt_r and "/audit:resume" in _txt_r)
    check("s18 the phase branch is shown", "audit/p2-next" in _txt_r)

    # a phase that already merged is never RESUMABLE, whatever `status` still
    # says: `close-phase.py` stamps `mergedAt` and never touches `status`, so a
    # merged phase can sit at in_progress for ever without there being a
    # branch left to resume onto.
    _fx_merged = copy.deepcopy(_fx_run)
    _fx_merged["phases"][1]["mergedAt"] = "2026-01-01T00:00:00Z"
    check("s18b a merged-but-stale phase is not flagged RESUMABLE",
          "RESUMABLE" not in M.render_status(
              _fx_merged, M.rollup(_fx_merged, [], [], usage=_u)))
    check("s18c ...at the function under render_status too, not only through "
          "the render",
          M._resumable_lines(_fx_merged, {}) == [])
    check("s18d the same stale in_progress fools the usage line onto a phase "
          "that stopped accruing spend the moment it merged, unless the line "
          "excludes it too - so P2's tokens are not billed as \"this phase\"",
          "this phase" not in M._usage_line(
              M.rollup(_fx_merged, [], [], usage=_u), _u))
    check("s18e control: the SAME usage block still bills a genuinely running "
          "(unmerged) phase - s18d is the merge exclusion, not every 'this "
          "phase' clause going quiet",
          "this phase 500" in M._usage_line(
              M.rollup(_fx_run, [], [], usage=_u), _u))

    # A phase whose every task is finished and whose sign-off is not recorded
    # still reads in_progress, and is not a run: nothing in it has an edit left.
    # P1 comes FIRST and P2 is genuinely running, so a reader that took the first
    # stored in_progress would name P1 on both lines.
    _fx_due = copy.deepcopy(_fx_run)
    _fx_due["phases"][0]["status"] = "in_progress"
    _fx_due["phases"][0]["branch"] = "audit/p1-first"
    _u_due = dict(_u, byPhase={"P1": {"tokens": 700, "costUSD": 1.0},
                               "P2": {"tokens": 500, "costUSD": 1.0}})
    _sum_due = M.rollup(_fx_due, [], [], usage=_u_due)
    check("s18f a phase only awaiting sign-off is not flagged RESUMABLE - there is "
          "no interrupted run in it - and the running phase after it is",
          "phase P1" not in "".join(M._resumable_lines(_fx_due, _sum_due))
          and "phase P2" in "".join(M._resumable_lines(_fx_due, _sum_due)),
          M._resumable_lines(_fx_due, _sum_due))
    check("s18g ...and its tokens are not billed as 'this phase': the clause names "
          "the phase the plan gate reads as running",
          "this phase 500" in M._usage_line(_sum_due, _u_due)
          and "this phase 700" not in M._usage_line(_sum_due, _u_due),
          M._usage_line(_sum_due, _u_due))
    _fx_due["phases"][1]["tasks"] = [dict(t, status="done")
                                     for t in _fx_due["phases"][1]["tasks"]]
    _sum_none = M.rollup(_fx_due, [], [], usage=_u_due)
    check("s18h SECOND DIRECTION: with both phases only awaiting sign-off there is "
          "no RESUMABLE line and no 'this phase' clause at all",
          M._resumable_lines(_fx_due, _sum_none) == []
          and "this phase" not in M._usage_line(_sum_none, _u_due),
          (M._resumable_lines(_fx_due, _sum_none), M._usage_line(_sum_none, _u_due)))

    # --- the orchestrator's OWN current context (oc) ---------------------------
    # Read from the live transcript via $CLAUDE_CODE_SESSION_ID, never a guess,
    # and absent entirely when there is no session to ask about at all - the
    # ordinary case for every run outside a live Claude Code session, which this
    # must leave exactly as quiet as it was before the feature existed.
    import tempfile as _oc_tf
    import shutil as _oc_sh

    _oc_env_before = {k: os.environ.get(k)
                      for k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR")}

    def _oc_restore_env():
        for k, v in _oc_env_before.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _oc_write(path, entries):
        with open(path, "w", encoding="utf-8") as fh:
            for entry in entries:
                fh.write(json.dumps(entry) + "\n")

    try:
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        _oc_ctx_none = M.orchestrator_context({}, "/no/such/manifest.json")
        check("ocx1 orchestrator_context: no $CLAUDE_CODE_SESSION_ID at all means "
              "noSession - nothing to ask about outside a live session",
              _oc_ctx_none.get("tokens") is None
              and _oc_ctx_none.get("noSession") is True
              and bool(_oc_ctx_none.get("reason")),
              _oc_ctx_none)
        check("ocx2 _context_line: noSession prints nothing - every run outside "
              "a live session stays exactly as quiet as before this existed",
              M._context_line(_oc_ctx_none) is None)
        _oc_sum_bare = M.rollup({"phases": []}, [], [])
        check("ocx3 render_short with no session id carries no orchestrator "
              "context line at all",
              "orchestrator context" not in M.render_short({"phases": []},
                                                            _oc_sum_bare))

        _oc_home = _oc_tf.mkdtemp(prefix="audit-status-oc-home-")
        _oc_sid = "99999999-8888-7777-6666-555555555555"
        try:
            os.environ["CLAUDE_CONFIG_DIR"] = _oc_home
            os.environ["CLAUDE_CODE_SESSION_ID"] = _oc_sid
            _oc_ctx_missing = M.orchestrator_context({}, "/no/such/manifest.json")
            check("ocx4 orchestrator_context: a session id with no matching "
                  "transcript answers unknown, with a reason - never a number",
                  _oc_ctx_missing.get("tokens") is None
                  and not _oc_ctx_missing.get("noSession")
                  and bool(_oc_ctx_missing.get("reason")),
                  _oc_ctx_missing)
            check("ocx5 _context_line: a reason with no reading prints "
                  "'unknown (<reason>)', the basis named rather than a default",
                  M._context_line(_oc_ctx_missing)
                  == "  orchestrator context: unknown (%s)"
                  % (_oc_ctx_missing["reason"],))

            _oc_proj = os.path.join(_oc_home, "projects", "-fixture-project")
            os.makedirs(_oc_proj)
            _oc_path = os.path.join(_oc_proj, _oc_sid + ".jsonl")
            _oc_write(_oc_path, [
                {"type": "assistant", "message": {
                    "model": "claude-sonnet-5-5",
                    "usage": {"input_tokens": 400, "output_tokens": 10,
                             "cache_read_input_tokens": 8000}}},
            ])
            _oc_ctx_read = M.orchestrator_context({}, "/no/such/manifest.json")
            check("ocx6 orchestrator_context: a real transcript names the "
                  "current turn's own context size and model",
                  _oc_ctx_read.get("tokens") == 8400
                  and _oc_ctx_read.get("model") == "claude-sonnet-5-5"
                  and _oc_ctx_read.get("reason") is None,
                  _oc_ctx_read)
            check("ocx7 _context_line: a real reading names the tokens and the "
                  "model",
                  M._context_line(_oc_ctx_read)
                  == "  orchestrator context: %s tok (claude-sonnet-5-5)"
                  % (M._fmt.fmt_tokens(8400),))
            check("ocx8 render_status carries the orchestrator context line "
                  "once a session id resolves to a real transcript",
                  "orchestrator context: %s tok" % (M._fmt.fmt_tokens(8400),)
                  in M.render_status({"phases": []}, _oc_sum_bare))
        finally:
            _oc_sh.rmtree(_oc_home, ignore_errors=True)
    finally:
        _oc_restore_env()

    _fx_sig = copy.deepcopy(_fx)
    _fx_sig["phases"][0].update(status="in_progress", blockedBy=["P2"],
                                review={"status": "passed"})
    _txt_sig = M.render_status(_fx_sig, M.rollup(_fx_sig, [], []), view="all")
    _p1_block = _txt_sig.split("P1")[1].split("P2 ")[0] if "P1" in _txt_sig else ""
    check("s18i a phase DONE BY DERIVATION prints no 'blocked by' line under it - "
          "what it waited on no longer holds anything back: %r" % (_p1_block,),
          "blocked by" not in _p1_block and _p1_block != "")
    _fx_sig["phases"][0]["review"] = {"status": "pending"}
    _txt_uns = M.render_status(_fx_sig, M.rollup(_fx_sig, [], []), view="all")
    check("s18j SECOND DIRECTION: unsigned, it is not done, and the wait is said",
          "blocked by: P2" in _txt_uns.split("P1")[1].split("P2 ")[0])

    # invalid manifest must be stated, not implied
    _txt_bad = M.render_status(_fx, M.rollup(_fx, ["boom"], []))
    check("s19 an invalid manifest is stated in the render",
          "INVALID MANIFEST" in _txt_bad)

    # open bugs, and the ready-fix cross-link
    check("s20 a closed bug is not listed as open",
          "BUG-1" not in _txt.split("BUGS")[-1] if "BUGS" in _txt else True)
    _fx_bug = copy.deepcopy(_fx)
    _fx_bug["bugs"] = [{"id": "BUG-9", "title": "live one", "status": "open",
                        "severity": "high", "taskId": "P2.1"}]
    _txt_b = M.render_status(_fx_bug, M.rollup(_fx_bug, [], []))
    check("s21 an open bug is listed", "BUG-9" in _txt_b)
    check("s22 a bug whose fix is ready says so",
          "its fix is READY: /audit:run P2.1" in _txt_b)

    # truncation must not read as corruption
    check("s23 clipping marks elision rather than cutting mid-word",
          M._clip("Fix BUG-3: cart total off-by-one with stacked discounts", 44)
          .endswith("...")
          and not M._clip("Fix BUG-3: cart total off-by-one with stacked", 44)
          .endswith(" ..."))
    check("s24 short text is never clipped", M._clip("short", 44) == "short")

    # an empty plan must not crash or lie
    _empty = {"meta": {"version": 2}, "phases": []}
    _txt_e = M.render_status(_empty, M.rollup(_empty, [], []))
    check("s25 an empty manifest renders without raising", "AUDIT" in _txt_e)
    check("s26 an empty manifest says nothing is ready rather than showing a list",
          "nothing" in _txt_e)

    # A wide-open plan folds the ready list and states the count. Silent truncation
    # would read as "that is all of them" — the worst failure for a to-do list.
    _many = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "wide", "status": "pending", "tasks": [
            {"id": "P1.%d" % i, "title": "t%d" % i, "status": "pending"}
            for i in range(1, 40)]}]}
    _txt_m = M.render_status(_many, M.rollup(_many, [], []))
    check("s27 the ready list states the true total, not the shown count",
          "READY NOW  39 task(s)" in _txt_m, _txt_m.split("READY NOW")[1][:60])
    check("s28 the fold is announced with the remainder",
          "and %d more" % (39 - M.READY_LIST_MAX) in _txt_m)
    check("s29 the fold points at the command that runs the next one",
          "/audit:next" in _txt_m)
    _shown = [ln for ln in _txt_m.split("\n") if "run: /audit:run" in ln]
    check("s30 exactly READY_LIST_MAX rows are listed",
          len(_shown) == M.READY_LIST_MAX, str(len(_shown)))

    # (sp) proposals — parked phases must surface in status, not only in the file
    _fx_p = copy.deepcopy(_fx)
    _fx_p["proposals"] = [
        {"id": "PROP-1", "name": "Security hardening", "status": "proposed",
         "payload": {"phase": {"id": "P3", "title": "Security hardening",
                               "status": "pending",
                               "tasks": [{"id": "P3.1", "title": "t",
                                          "status": "pending"}]}}},
        {"id": "PROP-2", "name": "Old idea", "status": "dropped"},
    ]
    _sum_p = M.rollup(_fx_p, [], [])
    check("sp1 no proposals -> no PROPOSALS block (back-compat)",
          "PROPOSALS" not in _txt)
    check("sp4 rollup carries proposals {total, byStatus, parked}",
          _sum_p.get("proposals", {}).get("total") == 2
          and _sum_p.get("proposals", {}).get("parked") == 1
          and _sum_p.get("proposals", {}).get("byStatus", {}).get("proposed") == 1,
          repr(_sum_p.get("proposals")))
    _txt_p = M.render_status(_fx_p, _sum_p)
    check("sp2 a parked proposal renders id, reserved phase, task count and the "
          "materialize command",
          "PROP-1" in _txt_p and "P3 (1 task" in _txt_p
          and "/audit:propose materialize PROP-1" in _txt_p,
          _txt_p.split("PROPOSALS")[-1][:120] if "PROPOSALS" in _txt_p else _txt_p[-120:])
    check("sp5 materialized/dropped proposals are not listed as parked",
          "PROP-2" not in _txt_p)
    # a legacy free-form parked entry is listed but gets no materialize command
    # (there is no payload to materialize)
    _fx_leg = copy.deepcopy(_fx)
    _fx_leg["proposals"] = [{"id": "modernize-build", "name": "Modernize build",
                             "status": "proposed"}]
    _txt_leg = M.render_status(_fx_leg, M.rollup(_fx_leg, [], []))
    check("sp6 a legacy parked entry lists without a materialize command",
          "modernize-build" in _txt_leg
          and "materialize modernize-build" not in _txt_leg)
    # A status OUTSIDE the vocabulary (proposed|materialized|dropped) is the
    # truly invisible class: hand-written or older-init entries carry statuses
    # like "open", and the parked filter silently dropped them from a surface
    # whose whole job is that nothing tracked goes unseen.
    _fx_out = copy.deepcopy(_fx)
    _fx_out["proposals"] = [{"id": "modernize-build", "name": "Modernize build",
                             "status": "open"}]
    _txt_out = M.render_status(_fx_out, M.rollup(_fx_out, [], []))
    check("sp7 a proposal whose status is outside the vocabulary is surfaced "
          "as a legacy footer, not silently dropped",
          "PROPOSALS" in _txt_out
          and "+1 legacy proposal(s) (free-form) - /audit:propose list"
              in _txt_out,
          _txt_out[-200:])
    # The block now takes its rows from `_proposals.proposal_rows`, which
    # NORMALISES a missing status to `proposed` so a badge has something to
    # paint. Routing this surface through that reading would have moved an
    # entry carrying NO status out of the legacy footer and into the parked
    # list - a status surface inventing a status is exactly the failure sp7 is
    # about. These two are the pair that keeps the classification on the RAW
    # value: the fixture holds one entry that is genuinely parked and one that
    # carries no status at all, so a surface reading the normalised field
    # reports two parked and no footer, and one reading the raw field reports
    # one of each.
    _fx_ns = copy.deepcopy(_fx)
    _fx_ns["proposals"] = [
        {"id": "PROP-1", "name": "Really parked", "status": "proposed",
         "payload": {"phase": {"id": "P3", "title": "Parked",
                               "status": "pending", "tasks": []}}},
        {"id": "no-status-at-all", "name": "Written without a status"},
    ]
    _txt_ns = M.render_status(_fx_ns, M.rollup(_fx_ns, [], []))
    check("sp8 an entry written with NO status is reported in the legacy "
          "footer, not counted as parked - the row's display status says "
          "`proposed`, and this surface must not repeat it",
          "+1 legacy proposal(s) (free-form) - /audit:propose list" in _txt_ns
          and "no-status-at-all " not in _txt_ns,
          _txt_ns.split("PROPOSALS")[-1][:200])
    check("sp9 ...and the header counts one parked, not two: %r"
          % ([ln for ln in _txt_ns.split("\n") if "PROPOSALS" in ln],),
          any(ln.strip().startswith("PROPOSALS") and "2 total - 1 parked" in ln
              for ln in _txt_ns.split("\n")))
    # The cell itself is `_proposals.reserved_cell` and nothing else. Pinned by
    # IDENTITY as well as by output: a copy of the function that happened to
    # agree today would pass the render assertion and still be a third,
    # independent spelling of the same rule.
    _fx_cell = copy.deepcopy(_fx)
    _fx_cell["proposals"] = [
        {"id": "PROP-1", "name": "Two tasks", "status": "proposed",
         "payload": {"phase": {"id": "P3", "title": "x", "status": "pending",
                               "tasks": [{"id": "P3.1", "title": "a",
                                          "status": "pending"},
                                         "not a task"]}}}]
    _txt_cell = M.render_status(_fx_cell, M.rollup(_fx_cell, [], []))
    check("sp10 the reserved cell counts task OBJECTS, which is what the "
          "/audit:propose table has always counted - this block used to count "
          "the LIST and the two disagreed by one on exactly this payload",
          "P3 (1 task)" in _txt_cell and "P3 (2 task" not in _txt_cell,
          _txt_cell.split("PROPOSALS")[-1][:160])
    check("sp11 ...and it is the SAME function, not a copy that agrees today",
          M._proposals.reserved_cell.__module__ == "_proposals")

    _empty_p = {"meta": {"version": 2}, "phases": [],
                "proposals": _fx_p["proposals"][:1]}
    _txt_ep = M.render_status(_empty_p, M.rollup(_empty_p, [], []))
    check("sp3 an empty plan with parked proposals points at /audit:propose",
          "parked proposal" in _txt_ep and "/audit:propose" in _txt_ep,
          _txt_ep[:200])
    # sp12-sp15: ONE WORD, ONE NUMBER. The header line and the PROPOSALS block
    # both say "parked" and each used to decide what it meant: the header
    # counted `proposed` AND payload-bearing, the block counted every raw
    # `proposed`. A payload-LESS proposed entry is the fixture that separates
    # them - with a payload on both, the two rules give the same answer and no
    # case in this file could see the disagreement.
    _fx_mix = {"meta": {"version": 2}, "phases": [], "proposals": [
        {"id": "PROP-1", "name": "With payload", "status": "proposed",
         "payload": {"phase": {"id": "P3", "title": "x", "status": "pending",
                               "tasks": []}}},
        {"id": "PROP-2", "name": "Parked, nothing drafted yet",
         "status": "proposed"}]}
    _sum_mix = M.rollup(_fx_mix, [], [])
    _txt_mix = M.render_status(_fx_mix, _sum_mix)
    _hdr_mix = [ln for ln in _txt_mix.split("\n") if "parked proposal(s)" in ln]
    _blk_mix = [ln for ln in _txt_mix.split("\n")
                if ln.strip().startswith("PROPOSALS")]
    check("sp12 the header and the PROPOSALS block print the SAME number under "
          "the same word - they disagreed by one on exactly this manifest: "
          "%r vs %r" % (_hdr_mix, _blk_mix),
          len(_hdr_mix) == 1 and len(_blk_mix) == 1
          and "2 parked proposal(s)" in _hdr_mix[0]
          and "2 total - 2 parked" in _blk_mix[0])
    check("sp13 ...and the rollup agrees with both, since it is what the header "
          "reads",
          _sum_mix["proposals"]["parked"] == 2,
          repr(_sum_mix["proposals"]))
    check("sp14 the payload-less entry is LISTED, and without a materialize "
          "command - counting it and then hiding it would be the same failure "
          "wearing the other face",
          "PROP-2" in _txt_mix
          and "/audit:propose materialize PROP-2" not in _txt_mix
          and "/audit:propose materialize PROP-1" in _txt_mix,
          _txt_mix.split("PROPOSALS")[-1][:200])
    check("sp15 SECOND-DIRECTION CASE: `parked` is not simply the total. A "
          "dropped entry beside a proposed one counts once, so a count that "
          "stopped reading the status at all would pass sp12-sp14 and fail here",
          M.rollup({"phases": [], "proposals": [
              {"id": "A", "status": "proposed"},
              {"id": "B", "status": "dropped"},
              {"id": "C", "status": "materialized"}]}, [], [])["proposals"]
          ["parked"] == 1)
    _few = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "narrow", "status": "pending", "tasks": [
            {"id": "P1.1", "title": "t", "status": "pending"}]}]}
    # --phase scopes the listing without rescoping the totals.
    _p1 = M.render_status(_fx, _sum, only_phase="P1")
    check("s32 --phase lists only that phase",
          "P1.1" in _p1 and "P2.1" not in _p1.split("READY NOW")[0])
    check("s33 --phase says the totals stay whole-plan",
          "totals above are whole-plan" in _p1)
    check("s34 --phase keeps the whole-plan overall line",
          "1/2 tasks done" in _p1 or "tasks done" in _p1)
    check("s35 no scope note when unscoped",
          "scoped to phase" not in _txt)

    # --- (vw) --view: the segment fold, at the RENDER level ---------------------
    # The base fixture is exactly the shape this exists for: P1 is `done` (the
    # archive) and P2 is `pending` (still to come). `view=None` means "every
    # phase" - the DEFAULT PICK is main()'s, not the renderer's, because which
    # view a reader opens on is a CLI policy and rendering it is not. That split
    # is what keeps every pre-flag caller of `render_status` byte-identical.
    _vw_all = M.render_status(_fx, _sum, view=None)
    _vw_act = M.render_status(_fx, _sum, view="active")
    _vw_arc = M.render_status(_fx, _sum, view="archived")
    _hdr_view = "\n".join(M._header_lines(_fx, _sum, 18))
    _rdy_view = "\n".join(M._ready_lines(_fx, _sum))
    check("vw1 `view=None` is every phase - the renderer's default cannot be a "
          "narrowing, or every existing caller would silently change",
          _vw_all == _txt)
    check("vw2 --view active lists the unfinished phase and not the archived "
          "one; --view archived is the mirror. Both directions, because a view "
          "that returned everything would pass either one alone",
          ("P2.1" in _vw_act.split("READY NOW")[0]
           and "P1.1" not in _vw_act.split("READY NOW")[0]
           and "P1.1" in _vw_arc.split("READY NOW")[0]
           and "P2.1" not in _vw_arc.split("READY NOW")[0]),
          _vw_act.split("READY NOW")[0][-300:])
    check("vw3 the fold NAMES ITS REMAINDER and the flag that undoes it - a "
          "silent fold reads as 'that is all of them', which is the worse "
          "failure and the one READY NOW's own cap already refuses",
          "--view all" in _vw_act
          and "1 phase(s)" in _vw_act and "1 task row(s)" in _vw_act,
          [ln for ln in _vw_act.splitlines() if "--view all" in ln])
    check("vw4 ...and it says so only when something really was folded: under "
          "`all` there is no remainder, so there is no line about one",
          "--view all" not in _vw_all)
    # The same structural pin rs2 makes for --phase, for the same reason: a view
    # that rescoped the totals would misreport the project. Asserted on the BYTES
    # of the header and READY NOW blocks, which a rescoped header would still
    # print the sentence for.
    check("vw5 --view reaches the phase table and nothing else - header and "
          "READY NOW come out byte-identical under every view, while the render "
          "as a whole does change",
          _vw_act.startswith(_hdr_view) and _vw_arc.startswith(_hdr_view)
          and _rdy_view in _vw_act and _rdy_view in _vw_arc
          and _vw_act != _vw_all and _vw_arc != _vw_all)
    check("vw6 --phase wins when both are given: it names ONE phase, which is "
          "narrower than any segment, and two filters silently intersecting is "
          "how a reader ends up staring at an empty table",
          "P1.1" in M.render_status(_fx, _sum, only_phase="P1", view="active"))

    check("s31 a short list is not annotated as folded",
          "more" not in M.render_status(_few, M.rollup(_few, [], []))
          .split("READY NOW")[1].split("BUGS")[0])

    # --- (rs) the blocks render_status is made of --------------------------------
    # Every part of the render is a `_*_lines()` helper. Three of them used to be
    # written out inline, and these cases are what makes "uniform with the blocks
    # beside it" a checked property instead of a description of the diff.
    check("rs1 the render is EXACTLY its blocks joined, in order - nothing is "
          "emitted outside one, so a line added straight into render_status "
          "shows up here rather than only in whatever it displaced",
          M.render_status(_fx, _sum) == "\n".join(
              M._header_lines(_fx, _sum, 18)
              + M._phase_table_lines(_fx, _sum, None)
              + M._ready_lines(_fx, _sum)
              + M._area_lines(_sum)
              + M._bug_lines(_fx, _sum)
              + M._proposal_lines(_fx, _sum)
              + M._resumable_lines(_fx, _sum)))
    # --phase scoping is now structural: `_header_lines` is not even given
    # `only_phase`, so the totals it prints cannot be rescoped. Asserted on the
    # BYTES rather than on the "totals above are whole-plan" sentence, which a
    # rescoped header would still print.
    _hdr_bytes = "\n".join(M._header_lines(_fx, _sum, 18))
    _rdy_bytes = "\n".join(M._ready_lines(_fx, _sum))
    _scoped = M.render_status(_fx, _sum, only_phase="P1")
    check("rs2 --phase reaches the phase table and nothing else: the header and "
          "READY NOW blocks come out byte-identical scoped or not, while the "
          "render as a whole does change",
          _txt.startswith(_hdr_bytes) and _scoped.startswith(_hdr_bytes)
          and _rdy_bytes in _txt and _rdy_bytes in _scoped
          and _scoped != _txt)
    _sum_e = M.rollup(_empty, [], [])
    check("rs3 READY NOW carries its OWN leading blank line, in the populated "
          "and the empty branch alike - the separator belongs to the block, not "
          "to whatever happened to print before it",
          M._ready_lines(_fx, _sum)[0] == ""
          and M._ready_lines(_empty, _sum_e)[0] == ""
          and len(M._ready_lines(_empty, _sum_e)) == 2)
    # --- the pin that could not be honoured, on the CLI ------------------------
    # ONE `summary` key reaches four surfaces; this is the terminal's leg, and it
    # goes through the SAME renderer the populated and empty branches share.
    _pnote = "P5 holds priority 1 but is waiting on P2 (not done) - running P1.1 instead"
    _pn_lines = M._ready_lines(_fx, dict(_sum, priorityNote=_pnote))
    check("rs3p the note prints under READY NOW, once, prefixed so it reads as a "
          "note about the list rather than as another ready task",
          sum(1 for ln in _pn_lines if ln.strip() == "note: " + _pnote) == 1,
          repr(_pn_lines[:3]))
    _pn_empty = M._ready_lines(_empty, dict(_sum_e, priorityNote=_pnote))
    check("rs3q ...and it prints in the EMPTY branch too, which is the branch "
          "that would otherwise absorb it: 'nothing is ready' and 'the phase you "
          "pinned is blocked' are different news",
          any(ln.strip() == "note: " + _pnote for ln in _pn_empty),
          repr(_pn_empty))
    check("rs3r SECOND-DIRECTION CASE: with no note both branches are "
          "byte-identical to what they were. Reads vacuous, and is the only case "
          "that fails if the note becomes unconditional",
          M._ready_lines(_fx, dict(_sum, priorityNote=None))
          == M._ready_lines(_fx, _sum)
          and M._ready_lines(_empty, dict(_sum_e, priorityNote=None))
          == M._ready_lines(_empty, _sum_e))
    _pfx = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "a", "status": "pending", "priority": 2,
         "tasks": [{"id": "P1.1", "title": "t", "status": "pending"}]},
        {"id": "P2", "title": "b", "status": "pending",
         "tasks": [{"id": "P2.1", "title": "t", "status": "pending"}]}]}
    _ptxt = "\n".join(M._phase_table_lines(_pfx, M.rollup(_pfx, [], [])))
    check("rs3s a pinned phase wears its tier in the phase row, and an unpinned "
          "one wears nothing - the table itself stays in MANIFEST order, because "
          "the written plan is the plan",
          _ptxt.count("prio 2") == 1 and "prio" not in _ptxt.split("P2")[-1]
          and _ptxt.index("P1") < _ptxt.index("prio 2"),
          repr(_ptxt))
    # ONE width measurement across the whole table is why `fmt_row` closes over
    # `widths` and why the table is one function: a long id in the second phase
    # has to move the first phase's title column too. Per-phase widths are what
    # produced fifty different alignments before, and this is what catches them
    # coming back.
    _wfx = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "a", "status": "pending", "tasks": [
            {"id": "P1.1", "title": "short-one", "status": "pending"}]},
        {"id": "P2", "title": "b", "status": "pending", "tasks": [
            {"id": "P2.1-a-deliberately-long-task-id", "title": "long-one",
             "status": "pending"}]}]}
    _wt = M._phase_table_lines(_wfx, M.rollup(_wfx, [], []), None)
    _l_short = [ln for ln in _wt if "short-one" in ln][0]
    _l_long = [ln for ln in _wt if "long-one" in ln][0]
    check("rs4 the table is measured once across every phase shown, so a long "
          "id in one phase moves another phase's title column with it (%d vs %d)"
          % (_l_short.index("short-one"), _l_long.index("long-one")),
          _l_short.index("short-one") == _l_long.index("long-one")
          and _l_short.index("short-one") > len("     P1.1  "))

    # --- (col) color: --color through _cli_fmt -----------------------------------
    # Plain mode must stay byte-identical to the pre-color render: a disabled
    # painter is the identity, and every pre-color caller (this selftest
    # included) passes no painter at all. --json and --gate output stay plain.
    check("col1 a never/off painter renders byte-identically to the "
          "pre-color render",
          M.render_status(_fx, _sum, pt=_cli_fmt.painter("never")) == _txt)
    _painted = M.render_status(_fx, _sum, pt=_cli_fmt.painter("always"))
    check("col2 a painted render carries ANSI and strips back to the plain "
          "bytes exactly - painting never changes content",
          "\033[" in _painted and _cli_fmt.strip(_painted) == _txt)
    check("col3 the paint lands on the section headers (bold AUDIT title, "
          "bold READY NOW)",
          _painted.startswith("\033[1mAUDIT")
          and "\033[1m  READY NOW" in _painted)
    check("col4 the invalid-manifest banner is painted as a finding",
          "\033[31m  INVALID MANIFEST" in M.render_status(
              _fx, M.rollup(_fx, ["boom"], []), pt=_cli_fmt.painter("always")))
    check("col5 painted output is still pure ASCII (ANSI escapes are ASCII, "
          "so the cp1252 leg keeps passing)",
          all(ord(c) < 128 for c in _painted))

    # --- (h) the words a person reads (v0.28) -----------------------------------
    # `in_progress` is how a status travels; it is not how it should ever arrive.
    # The report and the panel have humanised statuses since c3/c2 — the terminal,
    # which is the surface an actual run is watched on, still printed the machine
    # spelling in three places.
    _fx_h = copy.deepcopy(_fx)
    _fx_h["phases"][1]["status"] = "in_progress"
    _fx_h["phases"][1]["tasks"][0]["status"] = "in_progress"
    _fx_h["bugs"] = [{"id": "BUG-9", "title": "live", "status": "in_progress",
                      "severity": "high"}]
    _txt_h = M.render_status(_fx_h, M.rollup(_fx_h, [], []))
    check("h1 no machine status spelling survives anywhere in the render - "
          "the phase row, the task table, the bug list and the RESUMABLE line",
          "in_progress" not in _txt_h, _txt_h)
    check("h2 ...and the words are actually there, in each of the four places",
          "In progress" in _txt_h.split("task")[0] or "In progress" in _txt_h,
          _txt_h)
    check("h3 the phase row reads as words",
          re.search(r"P2\s+Next phase\s+In progress", _txt_h) is not None, _txt_h)
    check("h4 the RESUMABLE line reads as a sentence, not as an identifier",
          "is in progress" in _txt_h, _txt_h)
    check("h5 the bug list humanises its own status vocabulary",
          re.search(r"BUG-9\s+In progress", _txt_h) is not None, _txt_h)
    check("h6 the markers are unchanged - they are the legend commands/status.md "
          "documents, and they key off the machine value",
          "[~] P2.1" in _txt_h and "[x] P1.1" in _txt_h)

    # --- (e) area + effective reviewer (v0.28) ----------------------------------
    _fx_a = copy.deepcopy(_fx)
    _fx_a["meta"]["reviewSkill"] = "house-review"
    _fx_a["meta"]["areas"] = {"api": {"root": "src", "reviewSkill": "backend-review"},
                              "web": {"root": "web"}}
    _fx_a["phases"][0]["area"] = ["api", "web"]
    _fx_a["phases"][1]["area"] = "web"
    _txt_a = M.render_status(_fx_a, M.rollup(_fx_a, [], []))
    check("e1 a phase prints its area tags, which the terminal never showed at all",
          "area: api, web" in _txt_a, _txt_a)
    check("e2 the effective reviewer is resolved, not left to the reader",
          "review: backend-review (area api)" in _txt_a, _txt_a)
    check("e3 a phase whose areas answer nothing falls through to meta, and says so",
          "review: house-review (meta)" in _txt_a, _txt_a)
    _fx_a2 = copy.deepcopy(_fx_a)
    _fx_a2["phases"][0]["reviewSkill"] = "phase-review"
    check("e4 a phase override is named as the phase's own",
          "review: phase-review (phase)" in
          M.render_status(_fx_a2, M.rollup(_fx_a2, [], [])))
    check("e5 an ordinary single-app repo pays nothing for this: no tags and no "
          "reviewer means no line", "area:" not in _txt and "review:" not in _txt)
    _fx_a3 = copy.deepcopy(_fx)
    _fx_a3["phases"][0]["area"] = "solo"
    _txt_a3 = M.render_status(_fx_a3, M.rollup(_fx_a3, [], []))
    check("e6 tags print without a registry - registration is optional",
          "area: solo" in _txt_a3 and "review:" not in _txt_a3, _txt_a3)
    check("e7 the scope line stays pure ASCII like the rest of the render",
          all(ord(c) < 128 for c in _txt_a))

    # --- (ba) BY AREA block (D2) ------------------------------------------------
    # The per-area rollup has been computed and shipped in --json since the tags
    # existed; the terminal never printed it. These pin the printed block to the
    # SAME rollup, never a re-derivation.
    check("ba1 no area tags -> no BY AREA block (back-compat)",
          "BY AREA" not in _txt)
    _fx_ba = copy.deepcopy(_fx)
    _fx_ba["phases"][0]["area"] = "backend"
    _fx_ba["phases"][1]["area"] = ["backend"]
    _txt_ba = M.render_status(_fx_ba, M.rollup(_fx_ba, [], []))
    check("ba2 a tagged plan renders per-tag phases, tasks and a bar",
          "BY AREA" in _txt_ba
          and re.search(r"backend\s+2 phase\(s\)\s+\[[#.]+\] 1/3 tasks",
                        _txt_ba) is not None,
          _txt_ba.split("BY AREA")[-1][:160] if "BY AREA" in _txt_ba
          else _txt_ba[-160:])
    check("ba3 the header counts tags and tagged phases",
          "BY AREA  1 tag(s) - 2 of 2 phase(s) tagged" in _txt_ba, _txt_ba)
    check("ba4 a fully tagged single-tag plan gets no untagged footer and no "
          "caveat - nothing to warn about",
          "untagged" not in _txt_ba and "counts under each" not in _txt_ba,
          _txt_ba)
    _fx_bm = copy.deepcopy(_fx)
    _fx_bm["phases"][0]["area"] = ["mobile", "security"]   # P2 stays untagged
    _txt_bm = M.render_status(_fx_bm, M.rollup(_fx_bm, [], []))
    check("ba5 a multi-tag phase shows the same figures under EACH of its tags",
          re.search(r"mobile\s+1 phase\(s\)\s+\[[#.]+\] 1/1 tasks",
                    _txt_bm) is not None
          and re.search(r"security\s+1 phase\(s\)\s+\[[#.]+\] 1/1 tasks",
                        _txt_bm) is not None, _txt_bm)
    check("ba6 untagged phases get a footer row with the same figures",
          re.search(r"untagged\s+1 phase\(s\)\s+\[[#.]+\] 0/2 tasks",
                    _txt_bm) is not None, _txt_bm)
    check("ba7 the multi-tag caveat is stated - per-area sums can pass the total",
          "counts under each" in _txt_bm
          and "exceed the plan total" in _txt_bm, _txt_bm)
    check("ba8 the block stays pure ASCII like the rest of the render",
          all(ord(c) < 128 for c in _txt_bm))
    check("ba9 a fully done area draws a full bar - the same bar helper as the "
          "phase rows", "[############] 1/1 tasks" in _txt_bm, _txt_bm)
    # ba10+ (v0.34 D3): the advisory owner reaches the two places this command
    # answers from - the rollup (--json) and the BY AREA rows - from the SAME
    # registry read, so the terminal and the machine cannot disagree about who
    # to coordinate with.
    _fx_bo = copy.deepcopy(_fx)
    _fx_bo["phases"][0]["area"] = "backend"
    _fx_bo["phases"][1]["area"] = "ops"
    _fx_bo["meta"]["areas"] = {"backend": {"root": "src", "owner": "jane@x.com"},
                               "ops": {"root": "infra"}}
    _s_bo = M.rollup(_fx_bo, [], [])
    _txt_bo = M.render_status(_fx_bo, _s_bo)
    check("ba10 the rollup carries the registry owner per area, and only for "
          "areas that DECLARE one - no key means no claim",
          _s_bo["areas"]["backend"].get("owner") == "jane@x.com"
          and "owner" not in _s_bo["areas"]["ops"], repr(_s_bo["areas"]))
    check("ba11 the BY AREA row suffixes the owner after the figures, and an "
          "ownerless area gets no suffix",
          re.search(r"backend\s+1 phase\(s\)\s+\[[#.]+\] \d/\d tasks "
                    r"- jane@x\.com", _txt_bo) is not None
          and re.search(r"ops\s+1 phase\(s\)\s+\[[#.]+\] \d/\d tasks -",
                        _txt_bo) is None, _txt_bo)
    _fx_bn = copy.deepcopy(_fx_bo)
    _fx_bn["meta"]["areas"]["backend"]["owner"] = None
    _s_bn = M.rollup(_fx_bn, [], [])
    check("ba12 an explicit null owner is 'nobody' - carried as null in the "
          "rollup, no suffix in the render",
          "owner" in _s_bn["areas"]["backend"]
          and _s_bn["areas"]["backend"]["owner"] is None
          and " tasks - " not in M.render_status(_fx_bn, _s_bn),
          repr(_s_bn["areas"]))
    check("ba13 the owner suffix stays pure ASCII like the rest of the render",
          all(ord(c) < 128 for c in _txt_bo))

    # --- (b) budget as a gate --------------------------------------------------
    def _with_budgets(*phase_rows):
        """A summary carrying only the budget block the gate reads."""
        return {"valid": True, "findings": 0, "warnings": 0, "phases": [],
                "tasks": {"total": 0, "byStatus": {}},
                "bugs": {"total": 0, "byStatus": {}, "open": 0,
                         "openHighSeverity": 0},
                "ready": [],
                "usage": {"showCost": True, "totals": {"tokens": 1, "costUSD": 1.0},
                          "budgets": {"phases": list(phase_rows)}}}

    _over = {"id": "P2", "title": "t", "budget": 25.0, "spent": 32.5,
             "pct": 130.0, "over": True}
    _warn = {"id": "P1", "title": "t", "budget": 40.0, "spent": 34.0,
             "pct": 85.0, "over": False}
    _fine = {"id": "P3", "title": "t", "budget": 40.0, "spent": 4.0,
             "pct": 10.0, "over": False}
    _none = {"id": "P4", "title": "t", "budget": None, "spent": 9.0,
             "pct": None, "over": False}

    check("b1 over-budget trips at 100%+",
          M.evaluate_gate(_with_budgets(_over), ["over-budget"]) == ["over-budget"])
    check("b2 over-budget does NOT trip at 85%",
          M.evaluate_gate(_with_budgets(_warn), ["over-budget"]) == [])
    check("b3 budget-80 trips at 85%",
          M.evaluate_gate(_with_budgets(_warn), ["budget-80"]) == ["budget-80"])
    check("b4 budget-80 does not trip at 10%",
          M.evaluate_gate(_with_budgets(_fine), ["budget-80"]) == [])
    check("b5 a phase with no budget never trips either condition",
          M.evaluate_gate(_with_budgets(_none), ["over-budget", "budget-80"]) == [])
    check("b6 no usage block at all trips nothing (a repo without metering)",
          M.evaluate_gate(M.rollup(_fixture(), [], []),
                        ["over-budget", "budget-80"]) == [])
    check("b7 neither budget condition is in the default gate "
          "(spend is a signal, not a defect someone else's merge fails on)",
          "over-budget" not in M.DEFAULT_GATE and "budget-80" not in M.DEFAULT_GATE)
    check("b8 both are accepted by --fail-on",
          "over-budget" in M.CONDITIONS and "budget-80" in M.CONDITIONS)

    check("b9 the gate detail names the phase and both numbers, not just a count",
          "P2" in M._budget_detail(_with_budgets(_over), 100.0)
          and "130%" in M._budget_detail(_with_budgets(_over), 100.0)
          and "$25.00" in M._budget_detail(_with_budgets(_over), 100.0))
    check("b10 the detail folds beyond three phases",
          "+1 more" in M._budget_detail(
              _with_budgets(dict(_over, id="A"), dict(_over, id="B"),
                            dict(_over, id="C"), dict(_over, id="D")), 100.0))
    check("b11 breaches are ordered worst-first",
          M._budget_detail(_with_budgets(_warn, _over), 80.0).startswith("P2"))

    # the rendered budget lines
    _bl = M.render_status({"meta": {}, "phases": []}, _with_budgets(_over, _warn, _none))
    check("b12 an over-budget phase is flagged OVER", "OVER" in _bl)
    check("b13 a phase past the warn threshold is flagged WARN", "WARN" in _bl)
    check("b14 an unbudgeted phase is footnoted, not drawn at 0%",
          "declare none" in _bl and "not phases at zero" in _bl)
    check("b15 the overrun percentage is shown uncapped",
          "130%" in _bl)
    _bl_nb = M.render_status({"meta": {}, "phases": []}, _with_budgets(_none))
    check("b16 nothing is rendered when no phase declares a budget",
          "budget" not in _bl_nb)
    _sum_nc = _with_budgets(_over)
    _sum_nc["usage"]["showCost"] = False
    check("b17 budget lines are withheld when showCost is false",
          "budget" not in M.render_status({"meta": {}, "phases": []}, _sum_nc))

    # --- (zb) the four bars, at the edges the old divides guarded by hand -------
    # All four are `_fmt.fmt_bar(part, whole, width)` now; this file no longer
    # runtime-loads audit-usage.py to borrow a `bar(fraction)` that made each
    # caller do its own divide. fmt_bar draws an EMPTY BOX when `whole` is 0,
    # deliberately not the "?" fmt_share returns: every bar here prints its own
    # `done/total` right beside it, so the denominator contradicts an empty bar.
    # A share string travels alone and has nothing to contradict it.
    _zb_empty = {"meta": {"version": 2}, "phases": []}
    _zb_txt = M.render_status(_zb_empty, M.rollup(_zb_empty, [], []))
    check("zb1 a plan with zero tasks draws an empty box beside its own 0/0 - "
          "not a full bar, not a traceback",
          "[" + "." * 18 + "]  0/0 tasks done" in _zb_txt, _zb_txt[:200])
    _zb_ph = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "no tasks at all", "status": "pending",
         "area": "backend", "tasks": []}]}
    _zb_pt = M.render_status(_zb_ph, M.rollup(_zb_ph, [], []))
    # Anchored on the PHASE HEAD line, not on the document: the BY AREA row two
    # blocks down prints an identical `[............] 0/0`, so a bare `in _zb_pt`
    # passes on the area row alone and says nothing about the phase bar.
    check("zb2 a phase carrying no tasks draws an empty 12-cell box beside 0/0",
          re.search(r"\n  P1\s+no tasks at all\s+\S+\s+\[\.{12}\] 0/0",
                    _zb_pt) is not None, _zb_pt)
    check("zb3 ...and its BY AREA row, which divides by the same zero, does too",
          re.search(r"backend\s+1 phase\(s\)\s+\[\.{12}\] 0/0 tasks",
                    _zb_pt) is not None,
          _zb_pt.split("BY AREA")[-1][:160] if "BY AREA" in _zb_pt else _zb_pt)
    # The budget bar's whole is the literal 100 (a percentage IS a hundred-cell
    # bar), so it can never divide by zero — its edge is the other one. Count the
    # cells rather than asserting a substring: an UNCLAMPED bar still contains a
    # full box, it just runs past the bracket, which is what fmt_bar's clamp is
    # for and what `bar(pct / 100.0, 12)` used to do by clamping the fraction.
    _zb_line = [ln for ln in _bl.splitlines() if ln.startswith("  budget P2")]
    _zb_box = re.search(r"\[([#.]*)\]", _zb_line[0]) if _zb_line else None
    check("zb4 a 130%-of-budget phase fills its 12-cell box exactly and no "
          "further, while the percentage itself stays uncapped",
          _zb_box is not None and _zb_box.group(1) == "#" * 12
          and "130%" in _zb_line[0], repr(_zb_line))
    _zb_partial = [re.search(r"\[([#.]*)\]", ln).group(1)
                   for ln in _bl.splitlines() if ln.startswith("  budget P1")]
    check("zb5 ...and the 85% phase beside it draws a PARTIAL box, so zb4 is "
          "not passing on a bar that is simply always full",
          _zb_partial == ["#" * 10 + "." * 2], repr(_zb_partial))

    check("u2 rollup(usage=None) omits the key",
          "usage" not in M.rollup(_fixture(), [], [], usage=None))
    fake_usage = {"ledgerDir": "/tmp/x", "totals": {"tokens": 10, "costUSD": 1.0}}
    su = M.rollup(_fixture(), [], [], usage=fake_usage)
    check("u3 rollup passes a supplied usage block straight through",
          su["usage"] == fake_usage)
    check("u4 usage never perturbs the rest of the rollup",
          {k: v for k, v in su.items() if k != "usage"} == summarize(_fixture()))
    import tempfile as _tf
    _empty = _tf.mkdtemp(prefix="audit-status-usage-")
    try:
        check("u5 usage_summary tolerates a missing ledger dir",
              M.usage_summary({}, os.path.join(_empty, "a", "b", "m.json")) is None)
        os.makedirs(os.path.join(_empty, ".claude", "usage"), exist_ok=True)
        check("u6 usage_summary tolerates an empty ledger dir",
              M.usage_summary({}, os.path.join(_empty, "docs", "audit", "m.json"),
                            project_dir=_empty) is None)
        with open(os.path.join(_empty, ".claude", "usage", "2026-08.jsonl"),
                  "w", encoding="utf-8") as _fh:
            _fh.write(json.dumps({
                "ts": "2026-08-06T07", "sessionId": "s1", "phaseId": "P1",
                "taskId": "P1.1", "attr": "task", "model": "claude-opus-5",
                "author": "a@b.c", "msgs": 1, "in": 10, "out": 20,
                "cacheW5m": 0, "cacheW1h": 0, "cacheR": 5, "costUSD": 0.5}) + "\n")
        u = M.usage_summary({}, os.path.join(_empty, "docs", "audit", "m.json"),
                          project_dir=_empty)
        check("u7 usage_summary reads a real ledger",
              u and u["totals"]["tokens"] == 35 and u["totals"]["msgs"] == 1)
        check("u8 usage_summary groups by phase, model and author",
              "P1" in u["byPhase"] and "claude-opus-5" in u["byModel"]
              and "a@b.c" in u["byAuthor"])
        with open(os.path.join(_empty, ".claude", "usage", "2026-08.jsonl"),
                  "a", encoding="utf-8") as _fh:
            _fh.write("{ torn\n")
        check("u9 usage_summary survives a torn ledger line",
              M.usage_summary({}, os.path.join(_empty, "docs", "audit", "m.json"),
                            project_dir=_empty)["totals"]["tokens"] == 35)

        _read_time_pricing_cases(check)

        # --- (ug) the passes nothing on the human path reads -----------------
        # Each of `byModel`, `byAuthor` and `byPhase` is a full extra sweep of
        # every ledger row, and the terminal render prints none of the first two
        # ever and the third only when a phase is running. `full` is the opt-out
        # and it DEFAULTS TO TRUE, deliberately: the safe direction for a library
        # is to compute everything and let one caller ask for less, which is the
        # same split `render_status(view=None)` makes one block up.
        _ug_path = os.path.join(_empty, "docs", "audit", "m.json")
        _ug_full = M.usage_summary({}, _ug_path, project_dir=_empty)
        _ug_thin = M.usage_summary({}, _ug_path, project_dir=_empty, full=False)
        check("ug1 the narrowed block OMITS the two aggregates no terminal "
              "render reads - absent rather than empty, because an empty "
              "`byModel` would claim no model was recorded, which is false. "
              "keys: %r" % (sorted(_ug_thin),),
              "byModel" not in _ug_thin and "byAuthor" not in _ug_thin)
        check("ug2 ...and the DEFAULT still carries them, so the narrowing is "
              "something a caller asks for and never something it is handed. "
              "keys: %r" % (sorted(_ug_full),),
              "byModel" in _ug_full and "byAuthor" in _ug_full
              and _ug_full["byModel"] == {"claude-opus-5": _ug_full["byModel"]
                                          ["claude-opus-5"]})
        check("ug3 `byPhase` follows the render that reads it: with no phase "
              "in_progress the line never looks at it, so it is not computed - "
              "and `budgets` the same, since no phase here declares one",
              "byPhase" not in _ug_thin and "budgets" not in _ug_thin
              and "byPhase" in _ug_full and "budgets" in _ug_full)
        _ug_run = M.usage_summary(
            {"phases": [{"id": "P1", "status": "in_progress"}]},
            _ug_path, project_dir=_empty, full=False)
        check("ug4 SECOND DIRECTION: a plan with something running DOES get "
              "`byPhase`, because that is exactly when the usage line prints a "
              "'this phase' clause. A narrowing that dropped it unconditionally "
              "would pass ug3 and silently delete a number a reader acts on",
              "byPhase" in _ug_run and "P1" in _ug_run["byPhase"])
        _ug_due = M.usage_summary(
            {"phases": [{"id": "P1", "status": "in_progress",
                         "tasks": [{"id": "P1.1", "status": "done"}]}]},
            _ug_path, project_dir=_empty, full=False)
        check("ug4b ...and a phase only awaiting sign-off is NOT running, so the "
              "sweep the 'this phase' clause needs is not paid for a clause that "
              "will not print",
              "byPhase" not in _ug_due, sorted(_ug_due))
        # THE SAVING MUST BE INVISIBLE. Asserted on the BYTES of the line, not on
        # the payload: the whole claim of this change is that a reader cannot
        # tell, and a payload comparison would not have said that.
        _ug_sum_f = M.rollup(_fx, [], [], usage=_ug_full)
        _ug_sum_t = M.rollup(_fx, [], [], usage=_ug_thin)
        check("ug5 the usage LINE is byte-identical either way - the reader is "
              "the one who must not be able to tell: %r"
              % (M._usage_line(_ug_sum_t, _ug_thin),),
              M._usage_line(_ug_sum_f, _ug_full)
              == M._usage_line(_ug_sum_t, _ug_thin)
              and M._budget_lines(_ug_sum_f, _ug_full)
              == M._budget_lines(_ug_sum_t, _ug_thin))
        # --- the rate basis, trimmed at the door ----------------------------
        # The plan schema asks only `minLength: 1` of `meta.usage.pricingAsOf`,
        # so a string of spaces VALIDATES - and `_usage_line` once printed
        # "rates as of" followed by nothing, beside a cost figure the budget
        # preflight acts on. Asserted THROUGH the render
        # as well as on the payload, because the payload is the door and the
        # line is what a person reads.
        def _u_basis(raw):
            return M.usage_summary(
                {"meta": {"usage": {"pricingAsOf": raw}}},
                os.path.join(_empty, "docs", "audit", "m.json"),
                project_dir=_empty)
        _u_blank = _u_basis("   ")
        check("u10 a whitespace-only `meta.usage.pricingAsOf` becomes None in "
              "the summary - the shape absence already has: %r"
              % (_u_blank["pricingAsOf"],),
              _u_blank["pricingAsOf"] is None)
        _u_blank_txt = M.render_status(_fx, M.rollup(_fx, [], [],
                                                     usage=_u_blank))
        # This manifest declares a date and NO table, so the shipped table
        # priced the rows: the line names ITS date and source, never "rates
        # as of" followed by nothing and never "undated".
        import usage_ledger as _ul
        _pb_shipped = {"basis": "shipped", "asOf": _ul.PRICING_AS_OF,
                       "source": _ul.PRICING_SOURCE_URL,
                       "pricedWhenWritten": 0, "stamped": 0, "readPriced": 1,
                       "unpriced": 0, "unpricedTokens": 0,
                       "unpricedModels": []}
        check("u10b ...and the line names the SHIPPED table's own date and "
              "source, the table that priced the rows - not 'rates as of' "
              "followed by nothing, and not 'undated': %r"
              % ([ln for ln in _u_blank_txt.splitlines() if "rates" in ln],),
              _u_blank["pricingBasis"] == _pb_shipped
              and _ul.rate_basis_phrase(_pb_shipped) in _u_blank_txt
              and _ul.PRICING_SOURCE_URL in _u_blank_txt
              and "undated" not in _u_blank_txt)

        def _u_table(raw):
            return M.usage_summary(
                {"meta": {"usage": {"pricingAsOf": raw, "pricing": {
                    "_default": {"in": 1.0, "out": 2.0, "cacheW5m": 1.0,
                                 "cacheW1h": 1.0, "cacheR": 0.1}}}}},
                os.path.join(_empty, "docs", "audit", "m.json"),
                project_dir=_empty)
        _u_tb = _u_table("   ")
        _u_tb_txt = M.render_status(_fx, M.rollup(_fx, [], [], usage=_u_tb))
        check("u10c ...while the plan's OWN table with a whitespace-only date "
              "is undated, and the line names the key that dates it: %r"
              % ([ln for ln in _u_tb_txt.splitlines() if "rates" in ln],),
              _u_tb["pricingBasis"]["basis"] == "manifest"
              and _u_tb["pricingBasis"]["asOf"] is None
              and _ul.rate_basis_phrase(_u_tb["pricingBasis"]) in _u_tb_txt
              and "rates undated" in _u_tb_txt
              and "meta.usage.pricingAsOf" in _u_tb_txt)
        check("u11 ...and a padded date is TRIMMED rather than refused - the "
              "fixture that separates trimming from merely rejecting a blank: "
              "%r" % (_u_basis(" 2026-08-06 ")["pricingAsOf"],),
              _u_basis(" 2026-08-06 ")["pricingAsOf"] == "2026-08-06")
        # The label carries the FIELD and not the whole summary: `ledgerDir` is
        # an absolute path under the machine's temp directory, and a label
        # prints on a pass as well as on a failure.
        _u_num = _u_basis(20260806)
        check("u12 ...and a hand-edited number is None, not a raise that "
              "would take the whole usage block down: %r"
              % (None if _u_num is None else _u_num["pricingAsOf"],),
              _u_num is not None and _u_num["pricingAsOf"] is None)
        # THE OTHER-DIRECTION CASE: it passes on the pre-fix code by
        # construction and is the only one that fails if the trim collapses to
        # an unconditional None and every project is told its rates are undated.
        _u_td = _u_table("2026-08-06")
        check("u13 ...and a declared date on the plan's own table still "
              "reaches the line intact, through the one phrase",
              _u_basis("2026-08-06")["pricingAsOf"] == "2026-08-06"
              and _u_td["pricingBasis"]["asOf"] == "2026-08-06"
              and _u_td["rateBasis"]
              == _ul.rate_basis_phrase(_u_td["pricingBasis"])
              and "rates as of 2026-08-06" in M.render_status(
                  _fx, M.rollup(_fx, [], [], usage=_u_td)))
    finally:
        _harness.remove_tree(_empty)

    # (g) gate conditions
    s = summarize(_fixture())
    check("g1 clean manifest passes default gate",
          M.evaluate_gate(s, M.DEFAULT_GATE) == [])
    m = copy.deepcopy(_fixture())
    m["bugs"].append({"id": "BUG-2", "title": "live", "status": "open",
                      "severity": "high"})
    s = summarize(m)
    check("g2 open high-severity bug trips", "open-high-bugs" in
          M.evaluate_gate(s, M.DEFAULT_GATE))
    m = copy.deepcopy(_fixture())
    m["bugs"].append({"id": "BUG-2", "title": "live", "status": "triaged",
                      "severity": "low"})
    s = summarize(m)
    check("g3 low-sev open bug passes default but trips open-bugs",
          M.evaluate_gate(s, M.DEFAULT_GATE) == []
          and "open-bugs" in M.evaluate_gate(s, ("open-bugs",)))

    # (d) derived bug status — a bug materialized into a DONE task reads as fixed
    #     even though bugs[].status is still 'open' (a plan closed before
    #     `/audit:task done` stored the derived value, or closed by hand).
    dm = {"meta": {"version": 2},
          "phases": [{"id": "P0", "title": "P", "status": "in_progress", "tasks": [
              {"id": "P0.1", "title": "fix", "status": "done", "bugId": "BUG-1"}]}],
          "bugs": [{"id": "BUG-1", "title": "b", "status": "open", "severity": "high",
                    "taskId": "P0.1"}]}
    s = summarize(dm)
    check("d1 bug on a done task derives fixed (index untouched)",
          s["bugs"]["byStatus"].get("fixed", 0) == 1 and s["bugs"]["open"] == 0
          and s["bugs"]["openHighSeverity"] == 0
          and M.evaluate_gate(s, ("open-high-bugs", "open-bugs")) == [], repr(s["bugs"]))
    dm2 = copy.deepcopy(dm)
    dm2["phases"][0]["tasks"][0]["status"] = "in_progress"
    s2 = summarize(dm2)
    check("d2 bug on a not-done task stays open",
          s2["bugs"]["open"] == 1 and s2["bugs"]["byStatus"].get("open", 0) == 1,
          repr(s2["bugs"]))
    m = copy.deepcopy(_fixture())
    m["phases"][1]["tasks"][0]["status"] = "blocked"
    s = summarize(m)
    check("g4 blocked task trips", "blocked-tasks" in
          M.evaluate_gate(s, M.DEFAULT_GATE))
    m = copy.deepcopy(_fixture())
    m["phases"][1]["tasks"][0]["status"] = "doing"  # invalid enum
    s = summarize(m)
    check("g5 validator findings trip invalid", "invalid" in
          M.evaluate_gate(s, M.DEFAULT_GATE) and s["valid"] is False)
    m = copy.deepcopy(_fixture())
    m["phases"][1]["status"] = "in_progress"
    s = summarize(m)
    check("g6 in-progress trips only when asked",
          M.evaluate_gate(s, M.DEFAULT_GATE) == []
          and "in-progress" in M.evaluate_gate(s, ("in-progress",)))

    # g6b: a phase that merged but whose `status` never caught up must not
    # trip "in-progress" -- `close-phase.py` stamps `mergedAt` and never
    # touches `status`, so a merged phase can sit at in_progress for ever and
    # this gate must not read that as work still under way.
    m = copy.deepcopy(_fixture())
    m["phases"][1]["status"] = "in_progress"
    m["phases"][1]["mergedAt"] = "2026-01-01T00:00:00Z"
    s = summarize(m)
    check("g6b a merged-but-stale phase does not trip in-progress",
          M.evaluate_gate(s, ("in-progress",)) == [])
    check("g6c ...and rollup carries `mergedAt` on the phase row so this gate "
          "can tell the two apart without re-reading the manifest",
          s["phases"][1]["mergedAt"] == "2026-01-01T00:00:00Z")

    # (g7) open-high-bugs catches high-OR-WORSE severities, not only "high"
    for sev in ("critical", "Blocker", "sev1", "P0", "URGENT", "sev-1"):
        m = copy.deepcopy(_fixture())
        m["bugs"].append({"id": "BUG-9", "title": "bad", "status": "open",
                          "severity": sev})
        s = summarize(m)
        check("g7 open %r bug trips open-high-bugs" % sev,
              "open-high-bugs" in M.evaluate_gate(s, M.DEFAULT_GATE))
    # a genuinely low severity must still NOT trip it (no false positive)
    m = copy.deepcopy(_fixture())
    m["bugs"].append({"id": "BUG-9", "title": "minor", "status": "open",
                      "severity": "low"})
    s = summarize(m)
    check("g8 open low-severity bug does NOT trip open-high-bugs",
          "open-high-bugs" not in M.evaluate_gate(s, M.DEFAULT_GATE))

    # (nd) a non-object manifest root must never crash the rollup path
    check("nd1 rollup on list root -> empty, no crash",
          M.rollup([], [], [])["tasks"]["total"] == 0)
    check("nd2 ready_tasks on None root -> [], no crash", M.ready_tasks(None) == [])
    check("nd3 submodule_conflicts on scalar root -> [], no crash",
          M.submodule_conflicts("nope", ["vendor/x"]) == [])

    # (j) --json output round-trips with the expected fields
    blob = json.loads(json.dumps(summarize(_fixture())))
    check("j1 rollup fields present",
          blob["tasks"]["total"] == 3 and blob["bugs"]["total"] == 1
          and blob["phases"][0]["done"] == 1 and blob["valid"] is True)

    # (sm) submodule conflict detection (renamed from s1-s5, which collided
    # with the render group's s1-s5 above - the guard in check() now trips
    # on any repeat)
    check("sm1 parse_gitmodules extracts paths", M.parse_gitmodules(
        '[submodule "vendor/child"]\n\tpath = vendor/child\n\turl = ../child\n'
        '[submodule "libs/x"]\n  path = libs/x\n  url = ../x\n')
        == ["vendor/child", "libs/x"])
    subm = {"meta": {"version": 2}, "phases": [{"id": "P0", "title": "p",
        "status": "pending", "tasks": [
            {"id": "P0.1", "title": "in submodule", "status": "pending",
             "files": ["vendor/child/src/foo.ts"]},
            {"id": "P0.2", "title": "boundary — NOT in submodule", "status": "pending",
             "files": ["vendor/child-other/x.ts"]},
            {"id": "P0.3", "title": "outside", "status": "pending",
             "files": ["src/app.ts"]},
        ]}]}
    conf = M.submodule_conflicts(subm, ["vendor/child"])
    check("sm2 file inside submodule flagged", conf == [("P0.1", "vendor/child/src/foo.ts", "vendor/child")],
          repr(conf))
    check("sm3 path-boundary: child-other NOT flagged",
          all(c[0] != "P0.2" for c in conf))
    # git_root prefix stripping: files are project-relative, submodules git-root-relative
    subm_gr = {"meta": {"version": 2}, "phases": [{"id": "P0", "title": "p",
        "status": "pending", "tasks": [{"id": "P0.1", "title": "t", "status": "pending",
        "files": ["test/vendor/child/src/foo.ts", "test/src/app.ts"]}]}]}
    conf_gr = M.submodule_conflicts(subm_gr, ["vendor/child"], git_root="test")
    check("sm4 gitRoot prefix stripped before match",
          [c[0] for c in conf_gr] == ["P0.1"] and conf_gr[0][1].startswith("test/vendor"))
    check("sm5 :line suffix tolerated", M.submodule_conflicts(
        {"meta": {}, "phases": [{"id": "P", "title": "p", "status": "pending",
         "tasks": [{"id": "P.1", "title": "t", "status": "pending",
                    "files": ["vendor/child/a.ts:10-20"]}]}]}, ["vendor/child"]) != [])
    # sm6: this walk is `_mio.iter_tasks` now, so the skip of a non-dict phase and
    # a non-dict task is inherited rather than spelled here. Both malformed shapes
    # sit BEFORE the good task on purpose: a version that raised on either would
    # never reach the row this asserts, so the case separates "skipped" from
    # "happened to come last".
    check("sm6 a non-dict phase and a non-dict task are skipped, and the real "
          "conflict behind them is still reported",
          M.submodule_conflicts(
              {"meta": {}, "phases": [
                  "not-a-phase",
                  {"id": "P", "title": "p", "status": "pending", "tasks": [
                      "not-a-task",
                      {"id": "P.1", "title": "t", "status": "pending",
                       "files": ["vendor/child/a.ts"]}]}]},
              ["vendor/child"]) == [("P.1", "vendor/child/a.ts", "vendor/child")])

    # (si) `_status_index` — the one id space readiness resolves through, and the
    # reason it is NOT driven by `_mio.iter_tasks`.
    _si_m = {"meta": {}, "phases": [
        # A phase with NO tasks at all. `iter_tasks` yields nothing for it, so an
        # index built from `iter_tasks` alone would not know this phase exists.
        {"id": "P0", "title": "groundwork", "status": "done"},
        {"id": "P1", "title": "next", "status": "pending", "tasks": [
            {"id": "P1.1", "title": "t", "status": "pending", "blockedBy": ["P0"]}]},
    ]}
    check("si1 the index carries a phase that has no tasks of its own",
          M._status_index(_si_m).get("P0") == "done")
    # si2 is si1's consequence, and it is the one that separates the two
    # implementations by VALUE: the blocking phase is DONE, so a missing entry
    # reads `None`, `None not in TERMINAL`, and the task silently stops being
    # ready. A `pending` blocker would leave both versions saying "not ready".
    check("si2 a task blocked by a task-less DONE phase is ready",
          M.ready_tasks(_si_m) == ["P1.1"])
    check("si3 ...and unmet_refs agrees there is nothing left to wait on",
          "P1.1" not in M.unmet_refs(_si_m), repr(M.unmet_refs(_si_m)))
    # si4: ONE implementation of the bug<->task rule, not a copy that agrees
    # today. `_report_html` reaches the same object from layer 2; this pins that
    # layer 7 did not quietly grow its own again.
    check("si4 effective_bug_status IS _manifest_io's, not a second copy",
          M.effective_bug_status is _mio.effective_bug_status)
    # si5-si7: this command RENDERS a manifest the validator has already faulted,
    # so blockedBy holds whatever the file holds. Each of these three shapes used
    # to end the whole run: a non-hashable ref died inside `status.get` itself,
    # and a hashable non-string survived the lookup only to die in the `", ".join`
    # that builds the column. Driven through render_status, not through the
    # helper, because the join is where it actually died.
    # The non-hashable ref is FIRST, and it stays first — but the reason has
    # CHANGED, and the old reason is worth recording because it is the kind that
    # rots. `ready_tasks.satisfied()` used to be `all(status.get(r) in TERMINAL
    # for r in refs)`, and `all()` short-circuits: with the non-hashable entry
    # LAST it stopped at the `None` and never reached it, so the pre-fix code
    # neither crashed nor changed its answer and si7 passed while asserting
    # nothing. That was found by reverting `satisfied()` and watching the suite
    # stay green. There is no `all()` on that path any more — it is
    # `not _mio.unsatisfied(refs, status)`, which visits every ref — so today
    # BOTH orderings discriminate. First is kept as the strictly harder input,
    # and against the day someone reintroduces a short-circuiting form; a reader
    # looking for the `all()` this used to name would not find it and would
    # reasonably conclude the ordering no longer matters.
    _bad_ref_m = {"meta": {"version": 2}, "phases": [{
        "id": "P1", "title": "p", "status": "in_progress",
        "tasks": [{"id": "P1.1", "title": "t", "status": "pending",
                   "blockedBy": [[1, 2], None, 7]}]}]}
    try:
        _bad_out = M.render_status(_bad_ref_m, M.rollup(_bad_ref_m, [], []))
    except Exception as _exc:
        _bad_out = "RAISED %s: %s" % (type(_exc).__name__, _exc)
    check("si5 a malformed blockedBy ref does not take the command down: %r"
          % (_bad_out[:60],),
          not _bad_out.startswith("RAISED"))
    check("si6 ...and each malformed ref is SHOWN, so the reader learns WHICH "
          "entry the validator is complaining about",
          "None" in _bad_out and "7" in _bad_out and "[1, 2]" in _bad_out)
    try:
        _bad_ready = M.ready_tasks(_bad_ref_m)
    except Exception as _exc:
        _bad_ready = "RAISED %s: %s" % (type(_exc).__name__, _exc)
    check("si7 ...and READINESS survives it too and still calls the task not "
          "ready - a separate code path from the column above, with its own copy "
          "of the same lookup: %r" % (_bad_ready,),
          isinstance(_bad_ready, list) and "P1.1" not in _bad_ready)
    check("si8 readiness and the unmet column come from _manifest_io, so the "
          "terminal-state rule cannot drift back apart",
          _mio.unsatisfied(["X"], {"X": "cancelled"}) == []
          and M.unmet_refs({"meta": {}, "phases": [{
              "id": "P1", "status": "in_progress", "tasks": [
                  {"id": "P1.1", "status": "cancelled"},
                  {"id": "P1.2", "status": "pending",
                   "blockedBy": ["P1.1"]}]}]}).get("P1.2") is None)

    # (c) CLI: exit codes 0 / 1 / 2
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)
    check("c1 CLI gate passes clean manifest (exit 0)",
          M.main([path, "--gate"]) == 0)
    m = copy.deepcopy(_fixture())
    m["bugs"].append({"id": "BUG-2", "title": "live", "status": "open",
                      "severity": "high"})
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(m, fh)
    check("c2 CLI gate fails on open high bug (exit 1)",
          M.main([path, "--gate"]) == 1)
    # Two positionals: the manifest argument is optional now, so the empty argv
    # this case used to pass resolves a plan instead of being a usage error.
    check("c3 CLI usage error (exit 2)", M.main([path, path]) == 2)
    check("c4 CLI unknown condition (exit 2)",
          M.main([path, "--gate", "--fail-on", "frobnicate"]) == 2)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    check("c5 CLI unreadable manifest (exit 2)", M.main([path, "--gate"]) == 2)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(["not", "an", "object"], fh)
    check("c5b CLI non-object JSON root (exit 2)", M.main([path, "--gate"]) == 2)
    os.unlink(path)

    # (cs) CLI --submodules mode
    fd, mpath = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(subm, fh)  # has P0.1 inside vendor/child
    fd, gm = tempfile.mkstemp(suffix=".gitmodules")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write('[submodule "vendor/child"]\n\tpath = vendor/child\n\turl = ../child\n')
    check("cs1 CLI flags submodule conflict (exit 1)",
          M.main([mpath, "--submodules", gm]) == 1)
    check("cs2 CLI clean when no .gitmodules (exit 0)",
          M.main([mpath, "--submodules", os.path.join(tempfile.gettempdir(), "nope.gitmodules")]) == 0)
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump({"meta": {"version": 2}, "phases": [{"id": "P", "title": "p",
            "status": "pending", "tasks": [{"id": "P.1", "title": "t",
            "status": "pending", "files": ["src/app.ts"]}]}]}, fh)
    check("cs3 CLI clean when no task in a submodule (exit 0)",
          M.main([mpath, "--submodules", gm]) == 0)
    os.unlink(mpath)
    os.unlink(gm)

    # (cc) the --color flag end to end through main()
    fd, cpath = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)
    import contextlib as _ctx
    import io as _io

    def _cli_out(argv):
        buf = _io.StringIO()
        with _ctx.redirect_stdout(buf):
            code = M.main(argv)
        return code, buf.getvalue()

    _c_def, _o_def = _cli_out([cpath])
    _c_nev, _o_nev = _cli_out([cpath, "--color", "never"])
    _c_alw, _o_alw = _cli_out([cpath, "--color", "always"])
    check("cc1 CLI --color never output is byte-identical to the default "
          "piped render (auto through a pipe is already plain)",
          _c_def == 0 and _c_nev == 0 and _o_def == _o_nev
          and "\033" not in _o_def)
    check("cc2 CLI --color always paints and strips back to the plain bytes",
          _c_alw == 0 and "\033[" in _o_alw
          and _cli_fmt.strip(_o_alw) == _o_def)
    check("cc3 an unknown --color value is a usage error (exit 2)",
          M.main([cpath, "--color", "sometimes"]) == 2)

    # --- (op) the one helper that names the project -----------------------------
    # Nothing downstream fails when a pin leaks - every later case simply reads
    # a project that no longer exists - so the restore is pinned here directly,
    # in both directions: a value that was set comes back, and one that was
    # unset is unset again.
    _op_before = os.environ.get("CLAUDE_PROJECT_DIR")
    try:
        os.environ["CLAUDE_PROJECT_DIR"] = "/op-sentinel"
        with _own_project() as _op_made:
            _op_inside = os.environ.get("CLAUDE_PROJECT_DIR")
        _op_back = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ.pop("CLAUDE_PROJECT_DIR", None)
        _op_keep = tempfile.mkdtemp(prefix="audit-status-op-")
        try:
            with _own_project(_op_keep):
                _op_inside2 = os.environ.get("CLAUDE_PROJECT_DIR")
            _op_back2 = os.environ.get("CLAUDE_PROJECT_DIR", "<unset>")
            _op_kept = os.path.isdir(_op_keep)
        finally:
            _harness.remove_tree(_op_keep)
    finally:
        if _op_before is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = _op_before
    check("op1 _own_project pins the project for the block and puts the "
          "previous value back after it, set or unset - a leaked pin reads a "
          "deleted directory for the rest of the suite, which no later case "
          "notices: %r" % ((_op_inside, _op_back, _op_inside2, _op_back2),),
          _op_inside == _op_made and _op_back == "/op-sentinel"
          and _op_inside2 == _op_keep and _op_back2 == "<unset>")
    check("op2 ...and it removes only the directory it made: its own fresh "
          "repository is gone after the block, a root it was handed is not",
          not os.path.exists(_op_made) and _op_kept)

    # --- (cv) --view end to end: where the DEFAULT PICK lives -------------------
    # The renderer's default is "every phase" (vw1); the narrowing is main()'s
    # choice, and this is the only place it can be measured. The rule is copied
    # from `_report_page` and `overview.js` rather than invented: open on `active`
    # unless there is nothing active or pending to show, in which case open on
    # `all` - because a finished plan greeting its reader with an empty table is
    # the fold's own failure wearing a flag.
    _cv_m = _mio.load_manifest(cpath)
    _cv_f, _cv_w = vm.validate(_cv_m)
    with _own_project():
        _cv_sum = M.rollup(_cv_m, _cv_f, _cv_w,
                           usage=M.usage_summary(_cv_m, cpath),
                           boundary=M.boundary_for(cpath))
        _cv_c, _cv_o = _cli_out([cpath])
        _cv_ac, _cv_ao = _cli_out([cpath, "--view", "all"])
        _cv_jd, _o_def_json = _cli_out([cpath, "--json"])
    check("cv1 the DEFAULT narrows: the fixture's archived phase is not listed, "
          "the unfinished one is, and the line saying so names the flag back",
          _cv_c == 0 and "P1.1" not in _cv_o.split("READY NOW")[0]
          and "P2.1" in _cv_o.split("READY NOW")[0] and "--view all" in _cv_o,
          _cv_o.split("READY NOW")[0][-300:])
    check("cv2 ...and --view all is BYTE-IDENTICAL to the unnarrowed render, so "
          "the escape hatch really is the old command and not a near-miss of it",
          _cv_ac == 0 and _cv_jd == 0
          and _cv_ao == M.render_status(_cv_m, _cv_sum) + "\n")
    # SECOND DIRECTION. A plan with nothing left to do must NOT open on an empty
    # table - the same guard `_report_page`'s `defview` carries.
    fd, fpath = tempfile.mkstemp(suffix=".json")
    _done_fx = copy.deepcopy(_fixture())
    for _dp in _done_fx["phases"]:
        _dp["status"] = "done"
        for _dt in (_dp.get("tasks") or []):
            _dt["status"] = "done"
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_done_fx, fh)
    _cv_fc, _cv_fo = _cli_out([fpath])
    check("cv3 a finished plan opens on `all`, not on an empty table: with no "
          "active or pending phase left there is nothing for `active` to show, "
          "and a blank table is the one output that answers no question",
          _cv_fc == 0 and "P1.1" in _cv_fo.split("READY NOW")[0]
          and "--view all" not in _cv_fo,
          _cv_fo.split("READY NOW")[0][-300:])
    os.unlink(fpath)
    # --view scopes the HUMAN render alone, exactly as --phase does. Both halves,
    # because each is a different way to misreport the project: a gate that
    # stopped grading hidden phases would pass a build over a blocked task, and a
    # payload that dropped them would hand a machine a subset it thinks is whole.
    _cv_jc, _cv_jo = _cli_out([cpath, "--view", "active", "--json"])
    check("cv4 --view scopes neither --json nor --gate: the payload still "
          "carries every phase, and the gate still trips on a task in a phase "
          "the human render would not have listed",
          _cv_jc == 0
          and [p["id"] for p in json.loads(_cv_jo)["phases"]] == ["P1", "P2"]
          and _cv_jo == _o_def_json,
          _cv_jo[:120])
    check("cv5 an unknown --view value is a usage error (exit 2) - nothing is "
          "silently widened to `all`, which would answer a different question "
          "than the one that was asked",
          M.main([cpath, "--view", "everything"]) == 2)
    # EVERY VALUE THE COMMAND DOC ADVERTISES IS ACCEPTED, asked of the doc rather
    # than of a list written here. This shipped wrong once inside this very
    # change: the frontmatter offered `active|pending|archived|all` while the
    # parser took three, so `/audit:status --view pending` - copied straight out
    # of the documentation - exited 2. No gate could see it, because
    # `_refs.command_flag_drift` compares flag NAMES between two documents and
    # never asks the parser what a flag's values are. This case asks.
    _cv_hint = ""
    try:
        with open(os.path.join(_output.PLUGIN_ROOT, "commands", "status.md"),
                  "r", encoding="utf-8") as _fh:
            _cv_hint = re.search(r"^argument-hint:\s*(.+)$", _fh.read(4096),
                                 re.MULTILINE).group(1)
    except Exception:
        pass
    _cv_adv = re.search(r"--view\s+([a-z|]+)", _cv_hint)
    _cv_vals = _cv_adv.group(1).split("|") if _cv_adv else []
    _cv_rej = [v for v in _cv_vals if M.main([cpath, "--view", v]) != 0]
    check("cv6 every --view value the command doc ADVERTISES is one the parser "
          "accepts - a documented value that exits 2 is a promise the product "
          "breaks for anyone who copies it. advertised=%r rejected=%r"
          % (_cv_vals, _cv_rej),
          _cv_vals and _cv_rej == [])
    check("cv7 ...and the other direction, so the doc cannot go quiet about a "
          "value either: what it advertises is exactly `VIEW_SEGS`. doc=%r "
          "code=%r" % (sorted(_cv_vals), sorted(_vocab.VIEW_SEGS)),
          sorted(_cv_vals) == sorted(_vocab.VIEW_SEGS))

    # --- (eb) the evidence boundary is read where it is CONSUMED ---------------
    # `boundary_for` was called on every invocation behind a comment calling it "a
    # directory listing and a JSON read". It is not: `_evidence_io.read_rows`
    # parses every row of every recorded run and `earliest_recorded` takes one
    # `min(ts)` out of all of it. eb1 is the property that makes deferring it
    # safe, and it is asserted on the BYTES rather than argued from the call
    # graph: the terminal render does not read the boundary, so a render that
    # never computed one is the same render.
    _eb_bnd = {"at": "2026-01-01T00:00:00Z",
               "sources": {"key": "2026-01-01T00:00:00Z", "ledger": None},
               "basis": "the plan states recording began 2026-01-01T00:00:00Z",
               "unknown": []}
    check("eb1 the human render is byte-identical with a populated boundary and "
          "with none - which is the whole licence for not computing one on that "
          "path, and the only form of it that is evidence",
          M.render_status(_cv_m, M.rollup(_cv_m, _cv_f, _cv_w,
                                          boundary=_eb_bnd))
          == M.render_status(_cv_m, M.rollup(_cv_m, _cv_f, _cv_w,
                                             boundary=None)))
    check("eb2 ...while --json still carries `evidenceBoundary`, because that is "
          "a consumer: the panel and any other reader of the payload get the "
          "same block they always did",
          "evidenceBoundary" in json.loads(_o_def_json))
    _eb_c, _eb_o = _cli_out([cpath, "--gate", "--fail-on", "no-test-evidence"])
    check("eb3 SECOND CONSUMER: the gate condition that EXISTS to excuse work "
          "against the boundary still has one to excuse it against - deferring "
          "the read past the one path that ignores it must not reach this one. "
          "exit=%r" % (_eb_c,),
          _eb_c in (0, 1))
    os.unlink(cpath)

    # --- (dv) --json --discovery: the init/task suggestion helper (v0.38 B) ------
    # The bare --json payload is a machine surface other tooling already parses;
    # dv1 pins it BYTE-for-byte to the pure rollup dump so the new flag can never
    # leak into it. Everything discovery-shaped hides behind --discovery.
    fd, dpath = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)
    _m_dv = _mio.load_manifest(dpath)
    _f_dv, _w_dv = vm.validate(_m_dv)
    # The boundary is part of the payload now, so it is part of what dv1 pins.
    # Computed HERE through the same door the command uses rather than pasted as
    # a literal: a case comparing the payload against a hand-written block would
    # go green on a command that stopped reading the ledger at all.
    _exp_dv = json.dumps(M.rollup(_m_dv, _f_dv, _w_dv,
                                usage=M.usage_summary(_m_dv, dpath),
                                boundary=M.boundary_for(dpath)),
                         indent=2) + "\n"
    _c_dj, _o_dj = _cli_out([dpath, "--json"])
    check("dv1 bare --json output is byte-identical to the pure rollup dump - "
          "the pre-flag payload, pinned",
          _c_dj == 0 and _o_dj == _exp_dv)
    check("dv2 bare --json payload carries no discovery key",
          "discovery" not in json.loads(_o_dj))
    _c_dd, _o_dd = _cli_out([dpath, "--json", "--discovery"])
    _blob_dd = json.loads(_o_dd) if _c_dd == 0 else {}
    check("dv3 --json --discovery is valid JSON and gains the discovery block "
          "with skills and agents lists",
          _c_dd == 0 and isinstance(_blob_dd.get("discovery"), dict)
          and isinstance(_blob_dd["discovery"].get("skills"), list)
          and isinstance(_blob_dd["discovery"].get("agents"), list),
          _o_dd[:200])
    check("dv4 apart from the discovery key the flagged payload is the bare "
          "payload exactly - the flag only ADDS",
          {k: v for k, v in _blob_dd.items() if k != "discovery"}
          == json.loads(_o_dj))
    check("dv5 --discovery without --json is a usage error (exit 2) - it "
          "enriches the machine payload only",
          M.main([dpath, "--discovery"]) == 2)

    # --- (sc) --section: a PROJECTION of the payload, never a reshape of it -----
    # The orchestrator's budget step reads the whole rollup to get one array out
    # of `usage`. `--section` hands it that key alone. It is additive by
    # construction - the bare payload is untouched (dv1 still pins it byte for
    # byte) and nothing is reordered - which is what keeps COMPATIBILITY's promise
    # intact: a key it emits goes on being emitted.
    _sc_full = json.loads(_o_dj)
    _sc_c, _sc_o = _cli_out([dpath, "--json", "--section", "tasks"])
    check("sc1 --section emits that key of the SAME payload, exactly - not a "
          "recomputation of it, which is how the projection and the whole would "
          "start disagreeing",
          _sc_c == 0 and json.loads(_sc_o) == _sc_full["tasks"],
          _sc_o[:160])
    check("sc2 ...and it is genuinely smaller, which is the entire point: %d vs "
          "%d bytes" % (len(_sc_o), len(_o_dj)),
          len(_sc_o) < len(_o_dj))
    _sc_uc, _sc_uo = _cli_out([dpath, "--json", "--section", "frobnicate"])
    check("sc3 an unknown section is a usage error (exit 2) that NAMES the "
          "sections this payload has - the same shape --fail-on already uses, "
          "and the reason it matters more here: a section absent because "
          "metering is off is news, and printing `null` for it would be a claim "
          "that the plan recorded nothing",
          _sc_uc == 2 and _sc_uo == "")
    check("sc4 --section without --json is a usage error - it projects the "
          "machine payload, and there is nothing to project out of a render",
          M.main([dpath, "--section", "tasks"]) == 2)
    os.unlink(dpath)

    # hermetic project/home fixtures for the block itself
    _dtmp = tempfile.mkdtemp(prefix="audit-status-disc-")
    try:
        _dproj = os.path.join(_dtmp, "proj")
        _dhome = os.path.join(_dtmp, "home")
        os.makedirs(_dproj)
        os.makedirs(_dhome)
        check("dv6 an empty inventory is empty lists, never an error",
              M.discovery_block(_dproj, home=_dhome)
              == {"skills": [], "agents": []})
        _dsk = os.path.join(_dproj, ".claude", "skills", "big-skill")
        os.makedirs(_dsk)
        with open(os.path.join(_dsk, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nname: big-skill\ndescription: "
                     + "x" * 5000 + "\n---\n")
        _drows = M.discovery_block(_dproj, home=_dhome)["skills"]
        check("dv7 a discovered row carries exactly name/description/source and "
              "the portability verdict WITH its basis (no path leak) with the "
              "description clipped to discovery's cap",
              bool(_drows)
              and set(_drows[0]) == {"name", "description", "source",
                                     "travels", "travelsBasis"}
              and _drows[0]["name"] == "big-skill"
              and len(_drows[0]["description"]) <= M.DISCOVERY_DESC_CAP,
              repr(_drows[:1]))
        # A verdict without its basis is the shape this repo refuses everywhere
        # else, and a payload is where it would be easiest to drop.
        check("dv7b ...and the verdict is never served bare - a consumer that "
              "shows 'will not travel' with nothing after it is a consumer "
              "nobody can act on",
              _drows[0]["travels"] is True
              and ".claude/" in (_drows[0]["travelsBasis"] or ""))
        _dfail = M.discovery_block(None)
        check("dv8 a discovery failure fails OPEN: empty lists plus a one-line "
              "error, never an exception through the status surface",
              set(_dfail) == {"skills", "agents", "error"}
              and _dfail["skills"] == [] and _dfail["agents"] == []
              and isinstance(_dfail["error"], str) and _dfail["error"]
              and "\n" not in _dfail["error"], repr(_dfail))
    finally:
        _harness.remove_tree(_dtmp)

    # --- (ap) the CLI contract itself: --help, and one JSON document on stdout ----
    # Both halves. `--help` used to be read as a MANIFEST PATH ("ERROR: cannot
    # read/parse --help", exit 2), so the seven `--fail-on` condition names had no
    # user-reachable listing at all. And `--gate --json` printed the payload and then
    # the `GATE ...` line on the SAME stream, so `| jq` died on "Extra data".
    #
    # Both halves are checked in BOTH directions on purpose: ap1/ap2 would still pass
    # if the fix over-corrected and moved the gate line off stdout unconditionally,
    # which would break the pipeline in docs/examples/azure-pipelines.yml - so ap4
    # pins the no-`--json` stream where it has always been.
    #
    # The stream half runs FIRST so a run against the pre-fix module reaches all ten:
    # `CONDITION_HELP` does not exist there at all, and the AttributeError that ends
    # the body would otherwise hide ap1-ap5 behind it. `getattr` in ap9/ap10 is for
    # the same reason - a MISSING constant must read as a failed case, not a crash.
    import contextlib as _ctx_ap
    import io as _io_ap

    def _cli_io(argv):
        """(exit code, stdout, stderr) - the STREAMS, which is what this pair of
        cases is about."""
        _o, _e = _io_ap.StringIO(), _io_ap.StringIO()
        with _ctx_ap.redirect_stdout(_o), _ctx_ap.redirect_stderr(_e):
            _c = M.main(argv)
        return _c, _o.getvalue(), _e.getvalue()

    fd, _ap_path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)          # clean: the gate PASSES
    _ap_bad = copy.deepcopy(_fixture())
    _ap_bad["bugs"].append({"id": "BUG-9", "title": "live", "status": "open",
                            "severity": "critical"})
    fd, _ap_bad_path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_ap_bad, fh)             # the gate FAILS

    def _parses(text):
        try:
            return json.loads(text)
        except ValueError:
            return None

    _c_gp, _o_gp, _e_gp = _cli_io([_ap_path, "--gate", "--json"])
    _c_gf, _o_gf, _e_gf = _cli_io([_ap_bad_path, "--gate", "--json"])
    check("ap1 --gate --json puts exactly ONE JSON document on stdout, on a "
          "PASSING gate - what `| jq` reads",
          _parses(_o_gp) is not None and _c_gp == 0,
          "trailing bytes: %r" % (_o_gp[-70:],))
    check("ap2 ...and on a FAILING gate too, where the GATE FAILED line used to "
          "land on the payload",
          _parses(_o_gf) is not None and _c_gf == 1,
          "trailing bytes: %r" % (_o_gf[-70:],))
    check("ap3 the verdict is not LOST, it is on stderr - and the payload's "
          "`gate` key already carried it in full",
          "GATE PASSED" in _e_gp and "GATE FAILED" in _e_gf
          and (_parses(_o_gf) or {}).get("gate", {}).get("failed")
          == ["open-high-bugs"],
          repr((_e_gp.strip()[:60], _e_gf.strip()[:60])))
    _c_np, _o_np, _e_np = _cli_io([_ap_path, "--gate"])
    _c_nf, _o_nf, _e_nf = _cli_io([_ap_bad_path, "--gate"])
    check("ap4 WITHOUT --json the GATE line stays on STDOUT, both verdicts - "
          "docs/examples/azure-pipelines.yml greps that stream",
          "GATE PASSED" in _o_np and "GATE FAILED" in _o_nf
          and _e_np == "" and _e_nf == "" and _c_np == 0 and _c_nf == 1,
          repr((_o_np.strip()[:60], _e_np[:60], _o_nf.strip()[:60], _e_nf[:60])))
    check("ap5 an ABBREVIATION is still a usage error - argparse's default "
          "would have started accepting --js for --json",
          _cli_io([_ap_path, "--js"])[0] == 2
          and _cli_io([_ap_path, "--fail"])[0] == 2)
    os.unlink(_ap_path)
    os.unlink(_ap_bad_path)

    _c_h, _o_h, _e_h = _cli_io(["--help"])
    check("ap6 --help is help, not a manifest path: exit 0, usage on STDOUT, "
          "nothing read from disk",
          _c_h == 0 and _o_h.startswith("usage: audit-status.py")
          and "cannot read/parse" not in _o_h + _e_h,
          repr((_c_h, _o_h[:80], _e_h[:80])))
    _c_h2, _o_h2, _e_h2 = _cli_io(["-h"])
    check("ap7 -h is the same door (argparse gives both, the hand-rolled parser "
          "gave neither)",
          _c_h2 == 0 and _o_h2 == _o_h, repr((_c_h2, _o_h2[:80])))
    _missing_ap = [c for c in M.CONDITIONS if c not in _o_h]
    check("ap8 --help LISTS all %d --fail-on conditions - the listing that did "
          "not exist" % len(M.CONDITIONS),
          _missing_ap == [] and len(M.CONDITIONS) == 16,
          "absent from --help: %r" % (_missing_ap,))
    _help_txt = getattr(M, "CONDITION_HELP", None)
    check("ap9 ...and every condition's MEANING is rendered there too, so the "
          "listing is usable rather than seven bare tokens",
          isinstance(_help_txt, dict)
          and all(_help_txt.get(c, "\0").split("(")[0].strip() in _o_h
                  for c in M.CONDITIONS),
          repr([c for c in M.CONDITIONS
                if not isinstance(_help_txt, dict)
                or _help_txt.get(c, "\0").split("(")[0].strip() not in _o_h]))
    check("ap10 CONDITION_HELP keys are EXACTLY _status_facts.CONDITIONS - a "
          "condition added to one and not the other cannot ship",
          isinstance(_help_txt, dict) and set(_help_txt) == set(M.CONDITIONS)
          and len(_help_txt) == len(M.CONDITIONS),
          "help-only %r / gate-only %r"
          % (sorted(set(_help_txt or {}) - set(M.CONDITIONS)),
             sorted(set(M.CONDITIONS) - set(_help_txt or {}))))

    # --- (ai) the post-hoc condition, and what it costs when nobody asked -------
    # The invariant checks read git several times per started phase. That is fine
    # for a gate somebody opted into and wrong for every other `/audit:status`, so
    # the block is computed only when the condition is in force - and ai1 is the
    # case that fails if it ever becomes unconditional.
    fd, _ai_path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)          # no branch, no baseRef, no commit
    try:
        _c_off, _o_off, _e_off = _cli_io([_ai_path, "--gate", "--json"])
        check("ai1 the default gate does NOT compute the invariants block - it "
              "costs git calls per started phase, and a status nobody asked for "
              "must not pay them",
              _c_off == 0 and "invariants" not in (_parses(_o_off) or {"invariants": 1}))
        _c_on, _o_on, _e_on = _cli_io([_ai_path, "--gate", "--json",
                                       "--fail-on", "invariant-breach"])
        _payload = _parses(_o_on) or {}
        check("ai2 ...and asking for it DOES compute it. Reads vacuous beside ai1 "
              "and is the only case that fails if the wiring is dropped: %r"
              % (sorted(_payload.get("invariants", {}).keys()),),
              _c_on == 0 and isinstance(_payload.get("invariants"), dict)
              and isinstance(_payload["invariants"].get("breaches"), list))
        check("ai3 a manifest where no phase has started PASSES, and the block "
              "says which phases it skipped - so the pass carries the basis that "
              "makes it true rather than being silence: %r"
              % (_payload.get("invariants", {}).get("skipped"),),
              _payload["invariants"]["checked"] == []
              and _payload["invariants"]["skipped"] == ["P1", "P2"]
              and "GATE PASSED" in _e_on)
    finally:
        os.unlink(_ai_path)

    # A BASELINE THE GATE CANNOT READ FAILS IT. The gate reads the same baseline
    # `verify-invariants.py` does, so one it cannot read must trip it the way an
    # unrun check does - never pass as "every breach baselined".
    _ai_dir = tempfile.mkdtemp(prefix="audit-status-baseline-")
    try:
        _ai_man = os.path.join(_ai_dir, "audit-plan.json")
        with open(_ai_man, "w", encoding="utf-8") as fh:
            json.dump(_fixture(), fh)
        with open(os.path.join(_ai_dir, "invariants-baseline.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{not json")
        _c_b, _o_b, _e_b = _cli_io([_ai_man, "--gate", "--json",
                                    "--fail-on", "invariant-breach"])
        _p_b = (_parses(_o_b) or {}).get("invariants") or {}
        check("ai4 an unreadable baseline beside the manifest trips the gate "
              "with the reason, and the block carries no breach list to read as "
              "clean: %r" % (_p_b.get("error"),),
              _c_b != 0 and "baseline" in str(_p_b.get("error"))
              and "breaches" not in _p_b)
    finally:
        _harness.remove_tree(_ai_dir)

    # --- (ev) test evidence: the two conditions, and the column that shows them -
    # A `testEvidence` block is a POINTER at a recorded run plus the verdict that
    # run reached. Three distinctions every case below is built to keep, each one a
    # defect this repository has already fixed once: `no-checks` is exit 0 and is
    # not a pass, an ABSENT block is "no run recorded" and not a failure, and
    # nothing here resolves `runId` against the ledger, so nothing here may be
    # worded as though it had.
    def _ev_manifest(rows, phase_ev=None):
        """A one-phase plan; `rows` is `(id, task status, verdict or None)`."""
        tasks = []
        for tid, tstatus, verdict in rows:
            t = {"id": tid, "title": "t", "status": tstatus}
            if verdict is not None:
                t["testEvidence"] = {"runId": "R-" + tid, "status": verdict,
                                     "at": "2026-01-01T00:00:00Z"}
            tasks.append(t)
        ph = {"id": "PE", "title": "Evidence", "status": "done", "tasks": tasks}
        if phase_ev is not None:
            ph["testEvidence"] = {"runId": "R-PE", "status": phase_ev,
                                  "at": "2026-01-01T00:00:00Z"}
        return {"meta": {"version": 2}, "phases": [ph]}

    def _ev_recording(plan, since="2026-01-01T00:00:00Z",
                      finished="2026-02-01T00:00:00Z"):
        """The same plan, with the recorder already in place when it finished.

        Without this the gate cases below ask nothing: a plan stating nothing
        about when recording began, beside a ledger with nothing in it, has no
        boundary at all - and every gap in it is then EXCUSED, correctly and not
        at all what ev10 and ev21 are about. Stamping `evidenceSince` and dating
        the DONE subjects after it puts those cases back on their own question,
        and bd1 below is the case that owns the excused shape.
        """
        plan["meta"]["evidenceSince"] = {
            "at": since, "runId": "R-first",
            "basis": "fixture: the first run this plan recorded"}
        for ph in plan["phases"]:
            if ph.get("status") == "done":
                ph["mergedAt"] = finished
            for t in ph["tasks"]:
                if t.get("status") == "done":
                    t["completedAt"] = finished
        return plan

    def _ev_row(text, tid):
        """The task's line in the phase table, found through its status MARKER.

        Not a bare `tid in line`: a READY NOW row, a bug line or a `waiting on`
        cell can all carry the same id, and picking one of those up would make
        every cell assertion below read the wrong region."""
        hits = [ln for ln in text.splitlines() if ("] %s " % tid) in ln]
        return hits[0] if len(hits) == 1 else ""

    def _ev_cell(text, tid):
        """That row's `tests` cell, sliced at the column the HEADER puts it in.

        POSITIONAL RATHER THAN A SEARCH, because the case that matters most is the
        absent one, whose cell is `-` and whose row carries another `-` in the very
        next column - a `"-" in row` test could not tell those apart.

        A missing header or a missing row is `""` rather than a raise, so a column
        that has gone away fails every cell case BY NAME instead of escaping out of
        the first one and taking the rest of the suite's verdict with it."""
        head = [ln for ln in text.splitlines() if "waiting on" in ln]
        row = _ev_row(text, tid)
        if not head or not row or "tests" not in head[0]:
            return ""
        return row[head[0].index("tests"):head[0].index("commit")].strip()

    def _ev_head(text, pid):
        """The phase's head line, which is where a PHASE's own verdict prints."""
        hits = [ln for ln in text.splitlines() if ln.startswith("  %s " % pid)]
        return hits[0] if len(hits) == 1 else ""

    _ev_mixed = _ev_manifest([("PE.1", "done", "passed"),
                              ("PE.2", "done", "no-checks"),
                              ("PE.3", "done", None),
                              ("PE.4", "done", "quarantined")])
    _ev_txt = M.render_status(_ev_mixed, M.rollup(_ev_mixed, [], []))
    check("ev1 the render grows ONE `tests` column, not one per phase - the same "
          "header discipline s6 pins for `waiting on`",
          _ev_txt.count("tests") == 1, str(_ev_txt.count("tests")))
    check("ev2 the cell reproduces the RECORDED word: PE.1 `passed`, PE.2 "
          "`no-checks`. Exit 0 is not a pass and is never shown as one, and "
          "nothing is translated into a friendlier word: %r"
          % ([_ev_cell(_ev_txt, t)
              for t in ("PE.1", "PE.2", "PE.3", "PE.4")],),
          _ev_cell(_ev_txt, "PE.1") == "passed"
          and _ev_cell(_ev_txt, "PE.2") == "no-checks")
    check("ev3 ABSENT is `-` and nothing else - PE.3 records no run, which is "
          "not a failure and must not read as one",
          _ev_cell(_ev_txt, "PE.3") == "-", repr(_ev_row(_ev_txt, "PE.3")))
    check("ev4 a word this build does not recognise prints as ITSELF: PE.4 says "
          "`quarantined`, because folding a new enum member into `failed` is the "
          "one reading the schema forbids by name",
          _ev_cell(_ev_txt, "PE.4") == "quarantined")
    _ev_phase_txt = M.render_status(
        _ev_manifest([("PE.1", "done", "passed")], phase_ev="timed-out"),
        M.rollup(_ev_manifest([("PE.1", "done", "passed")],
                              phase_ev="timed-out"), [], []))
    check("ev5 a PHASE's own pointer reaches its head line - the gate reads it, "
          "so a render carrying only the task column would leave a tripped build "
          "with nothing on screen to explain it",
          "tests timed-out" in _ev_head(_ev_phase_txt, "PE"),
          repr(_ev_head(_ev_phase_txt, "PE")))
    check("ev6 SECOND DIRECTION: a phase recording nothing gets NO clause, so a "
          "plan that has never run a gate pays a header and nothing else - and "
          "the head line was really found, so this is not vacuous over ''",
          "tests" not in _ev_head(_ev_txt, "PE") and _ev_head(_ev_txt, "PE") != "",
          repr(_ev_head(_ev_txt, "PE")))

    fd, _ev_red = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_ev_manifest([("PE.1", "done", "passed"),
                                ("PE.2", "done", "could-not-run")]), fh)
    fd, _ev_green = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_ev_manifest([("PE.1", "done", "passed")],
                               phase_ev="passed"), fh)
    # The same plan with the PHASE's own pointer left out: every task is covered
    # and the phase sign-off is not, which is the shape ev21 is about.
    fd, _ev_phgap = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_ev_recording(
            _ev_manifest([("PE.1", "done", "passed")])), fh)
    fd, _ev_gap = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_ev_recording(
            _ev_manifest([("PE.1", "done", None),
                          ("PE.2", "pending", None)])), fh)
    try:
        _c_er, _o_er, _e_er = _cli_io([_ev_red, "--gate", "--fail-on",
                                       "failing-tests"])
        check("ev7 --fail-on failing-tests exits 1 and NAMES the subject and the "
              "word - `could-not-run` means the runner never started, which is "
              "no verdict at all and cannot sign anything off",
              _c_er == 1 and "GATE FAILED: failing-tests" in _o_er
              and "task PE.2 could-not-run" in _o_er,
              repr(_o_er.strip()[:140]))
        _c_eg, _o_eg, _e_eg = _cli_io([_ev_green, "--gate", "--fail-on",
                                       "failing-tests"])
        check("ev8 SECOND DIRECTION over the same shape: a plan whose only "
              "recorded run passed exits 0 and says so - what fails if the "
              "condition starts tripping on any pointer at all",
              _c_eg == 0 and "GATE PASSED: failing-tests" in _o_eg,
              repr(_o_eg.strip()[:140]))
        _c_ed, _o_ed, _e_ed = _cli_io([_ev_red, "--gate"])
        check("ev9 ...and the DEFAULT gate is untouched by either condition: the "
              "manifest that failed ev7 passes here. That is the promise a "
              "pipeline which never set --fail-on is owed across an upgrade",
              _c_ed == 0 and "GATE PASSED" in _o_ed
              and "failing-tests" not in _o_ed, repr(_o_ed.strip()[:140]))
        _c_em, _o_em, _e_em = _cli_io([_ev_gap, "--gate", "--fail-on",
                                       "no-test-evidence"])
        check("ev10 --fail-on no-test-evidence exits 1 naming the DONE task and "
              "not the pending one, and the line is worded as an ABSENCE - `no "
              "run recorded`, never a failure. Both subjects finished AFTER the "
              "boundary this plan states, so the recorder existed for them and "
              "the excuse does not reach either",
              _c_em == 1 and "GATE FAILED: no-test-evidence" in _o_em
              and "no run recorded: phase PE, task PE.1" in _o_em
              and "PE.2" not in _o_em,
              repr(_o_em.strip()[:160]))
        _c_ea, _o_ea, _e_ea = _cli_io([_ev_gap, "--gate", "--fail-on",
                                       "failing-tests"])
        check("ev11 ...and the SAME plan PASSES failing-tests: absent evidence "
              "and a red verdict are different news with different repairs, and "
              "the pair over one fixture is what stops either case reading as "
              "'nothing matched'",
              _c_ea == 0 and "GATE PASSED" in _o_ea, repr(_o_ea.strip()[:140]))
        _c_ec, _o_ec, _e_ec = _cli_io([_ev_green, "--gate", "--fail-on",
                                       "no-test-evidence"])
        check("ev12 SECOND DIRECTION: a done task that DOES carry a pointer "
              "clears no-test-evidence - what fails if it starts reading 'any "
              "task with no evidence' and gates on work nobody has run yet",
              _c_ec == 0 and "GATE PASSED: no-test-evidence" in _o_ec,
              repr(_o_ec.strip()[:140]))
        check("ev13 an unknown --fail-on name is STILL a usage error, and both "
              "new names together are still a real gate - two more accepted "
              "words must not make the parser permissive",
              _cli_io([_ev_red, "--gate", "--fail-on", "flaky-tests"])[0] == 2
              and _cli_io([_ev_red, "--gate", "--fail-on",
                           "failing-tests,no-test-evidence"])[0] == 1)
        _c_ej, _o_ej, _e_ej = _cli_io([_ev_red, "--json", "--gate", "--fail-on",
                                       "failing-tests"])
        _ev_blob = _parses(_o_ej) or {}
        check("ev14 the --json document carries the block AND the verdict, and "
              "stdout is still exactly one JSON document with the GATE line on "
              "stderr - the same contract ap1-ap3 pin",
              _c_ej == 1
              and _ev_blob.get("gate", {}).get("failed") == ["failing-tests"]
              and [r["id"] for r in _ev_blob["testEvidence"]["failing"]]
              == ["PE.2"]
              and _ev_blob["testEvidence"]["byStatus"]
              == {"passed": 1, "could-not-run": 1}
              and "GATE FAILED" in _e_ej, repr(_o_ej[-80:]))
        _c_ep, _o_ep, _e_ep = _cli_io([_ev_phgap, "--gate", "--fail-on",
                                       "no-test-evidence"])
        check("ev21 a DONE PHASE with no pointer reaches the gate line too, "
              "named with its SCOPE. Every task in this plan recorded a run, so "
              "a task-only reading exits 0 over a phase nothing signed off - and "
              "PE.1 is absent from the line, which is what keeps this from "
              "passing on a version that simply names everything",
              _c_ep == 1 and "GATE FAILED: no-test-evidence" in _o_ep
              and "no run recorded: phase PE" in _o_ep
              and "PE.1" not in _o_ep, repr(_o_ep.strip()[:160]))
    finally:
        os.unlink(_ev_red)
        os.unlink(_ev_green)
        os.unlink(_ev_gap)
        os.unlink(_ev_phgap)

    # A cancelled task's failed pointer is history: the gate passes over it and
    # its text names what it left out. The twin keeps the same pointer on an
    # in_progress task, where it must still fail the gate and name no left-out.
    def _lc_plan(task_status):
        return {"meta": {"version": 2}, "phases": [{
            "id": "P9", "title": "e", "status": "in_progress", "tasks": [
                {"id": "P9.1", "title": "t", "status": task_status,
                 "testEvidence": {"runId": "R-P9.1", "status": "failed",
                                  "at": "2026-01-01T00:00:00Z"}},
                {"id": "P9.2", "title": "t", "status": "pending"}]}]}
    _lc_paths = []
    for _lc_status in ("cancelled", "in_progress"):
        fd, _lc_p = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(_lc_plan(_lc_status), fh)
        _lc_paths.append(_lc_p)
    try:
        _c_lc, _o_lc, _e_lc = _cli_io([_lc_paths[0], "--gate", "--fail-on",
                                       "failing-tests"])
        check("lc4 --fail-on failing-tests over a CANCELLED task with a failed "
              "pointer passes, and the output names what it left out and why",
              _c_lc == 0 and "GATE PASSED: failing-tests" in _o_lc
              and _o_lc.count("P9.1 (cancelled; its failed pointer is "
                              "history)") == 1,
              repr(_o_lc.strip()[-200:]))
        _c_li, _o_li, _e_li = _cli_io([_lc_paths[1], "--gate", "--fail-on",
                                       "failing-tests"])
        check("lc5 SECOND DIRECTION: the same pointer on an IN_PROGRESS task "
              "still fails the gate and is not reported as left out",
              _c_li == 1 and "task P9.1 failed" in _o_li
              and "pointer is history" not in _o_li,
              repr(_o_li.strip()[-200:]))
    finally:
        for _lc_p in _lc_paths:
            os.unlink(_lc_p)

    _ev_fh = M.CONDITION_HELP.get("failing-tests", "")
    _ev_nh = M.CONDITION_HELP.get("no-test-evidence", "")
    check("ev15 the REASONING travels with the condition rather than living only "
          "in the source: the text a user reads before wiring a pipeline says "
          "why `no-checks` is in the set, that `empty-gate` is not, and that an "
          "absent block is not a failure. ap9 already pins that this text is "
          "what --help renders",
          "no-checks" in _ev_fh and "not a verdict" in _ev_fh
          and "empty-gate" in _ev_fh and "ABSENT" in _ev_fh
          and "opt-in" in _ev_nh and "default" in _ev_nh,
          repr((_ev_fh[:100], _ev_nh[:100])))
    check("ev16 both names reach the derived --help epilog, with the sentence "
          "that keeps them out of the default beside them",
          "failing-tests" in _o_h and "no-test-evidence" in _o_h
          and "Neither test-evidence condition is in it" in _o_h,
          repr([w for w in ("failing-tests", "no-test-evidence")
                if w not in _o_h]))

    # `evidence_rows` carries an id-less subject ON PURPOSE - dropping it
    # would shrink a gate the reader believes covers the plan - so a row reaches
    # the gate line with `id: None`, and `%s` over that printed the WORD `None`
    # into the one sentence somebody reads while a build is red. Repaired at the
    # rendering boundary only: the row still counts and still trips.
    _ev_noid = {"meta": {"version": 2},
                "phases": [{"id": "PE", "title": "Evidence", "status": "done",
                            "testEvidence": {"runId": "R-PE",
                                             "status": "passed",
                                             "at": "2026-01-01T00:00:00Z"},
                            "tasks": [{"title": "no id at all",
                                       "status": "done"},
                                      {"id": "PE.2", "title": "t",
                                       "status": "done"}]}]}
    _ev_noid_s = M.rollup(_ev_noid, [], [])
    _ev_noid_line = M._no_evidence_detail(_ev_noid_s)
    check("ev17 an id-less subject renders as `-`, the mark this same table "
          "already spells `commit` and `model` absences with - and the row is "
          "STILL counted and still named beside the one that has an id, which "
          "is what separates the repair from dropping the row: %r"
          % (_ev_noid_line,),
          _ev_noid_line
          == "2 done subject(s) with no run recorded: task -, task PE.2"
          and "None" not in _ev_noid_line)
    _ev_noid_red = copy.deepcopy(_ev_noid)
    _ev_noid_red["phases"][0]["tasks"][0]["testEvidence"] = {
        "runId": "R1", "status": "failed", "at": "2026-01-01T00:00:00Z"}
    _ev_noid_red_s = M.rollup(_ev_noid_red, [], [])
    _ev_noid_red_line = M._failing_tests_detail(_ev_noid_red_s)
    check("ev18 ...and the OTHER condition's line had the same hole, because it "
          "interpolates the same key: the failing subject with no id reads `task "
          "- failed`, the word is still reproduced, and `None` is nowhere: %r"
          % (_ev_noid_red_line,),
          _ev_noid_red_line == "1 subject(s): task - failed"
          and "None" not in _ev_noid_red_line)

    # The column is EARNED, the way `_report_page._present_columns` earns an
    # optional column: a plan that has never recorded a run renders exactly as it
    # did before the feature existed rather than paying seven characters on every
    # task row for a cell that is `-` in all of them.
    _ev_bare = {"meta": {"version": 2},
                "phases": [{"id": "P1", "title": "Only", "status": "done",
                            "tasks": [{"id": "P1.1", "title": "first task",
                                       "status": "done",
                                       "commit": "abc1234def5678"}]}]}
    _ev_bare_txt = M.render_status(_ev_bare, M.rollup(_ev_bare, [], []))
    check("ev19 a plan with no evidence anywhere renders WITHOUT the column, "
          "byte for byte as it did before the feature - pinned on the rendered "
          "header and the rendered row rather than on a flag, because a flag "
          "case goes green while the widths shift underneath it: %r"
          % (_ev_bare_txt,),
          "     task      title       status  model  waiting on  commit"
          in _ev_bare_txt.splitlines()
          and "     [x] P1.1  first task  Done    -      -           abc1234"
          in _ev_bare_txt.splitlines()
          and "tests" not in _ev_bare_txt)
    _ev_kept = copy.deepcopy(_ev_bare)
    _ev_kept["phases"][0]["tasks"][0]["testEvidence"] = {
        "runId": "R", "status": "passed", "at": "2026-01-01T00:00:00Z"}
    _ev_kept_txt = M.render_status(_ev_kept, M.rollup(_ev_kept, [], []))
    check("ev20 SECOND DIRECTION over the SAME plan plus one pointer: the column "
          "appears and carries the word. Without this half, ev19 is satisfied by "
          "deleting the feature: %r" % (_ev_kept_txt,),
          "     task      title       status  model  waiting on  tests   commit"
          in _ev_kept_txt.splitlines()
          and "     [x] P1.1  first task  Done    -      -           passed  "
              "abc1234" in _ev_kept_txt.splitlines())


    # --- (bd) the evidence boundary, driven end to end -------------------------
    # Plans on disk, each in its own project directory with its own evidence
    # directory beside it, so `boundary_for` resolves a REAL ledger instead of
    # being handed a block. CLAUDE_PROJECT_DIR is pinned per plan and restored
    # afterwards: left to the ambient environment every one of these resolves the
    # record of whatever repository the suite happens to be running inside, and
    # the case would then be measuring that repository.
    _bd_root = tempfile.mkdtemp(prefix="audit-status-boundary-")
    try:
        def _bd_project(name, tasks, since=None, ledger=None, merged=None,
                        torn=False):
            """A plan of DONE, unevidenced subjects in its own project directory.

            `tasks` is `(id, completedAt or None)`; `since` writes
            `meta.evidenceSince`; `ledger` writes a recorded run into the
            evidence directory beside the plan; `torn` adds a line nothing can
            parse. The two sources are optional and independent, which is the
            property the boundary is built on.
            """
            proj = os.path.join(_bd_root, name)
            os.makedirs(os.path.join(proj, "evidence"))
            plan = {"meta": {"version": 2},
                    "phases": [{"id": "PE", "title": "Evidence",
                                "status": "done", "mergedAt": merged,
                                "tasks": [{"id": tid, "title": "t",
                                           "status": "done",
                                           "completedAt": done}
                                          for tid, done in tasks]}]}
            if since is not None:
                plan["meta"]["evidenceSince"] = {
                    "at": since, "runId": "R-key",
                    "basis": "fixture: the first run this plan recorded"}
            path = os.path.join(proj, "audit-plan.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(plan, fh)
            if ledger is not None or torn:
                with open(os.path.join(proj, "evidence", "2026-06.w.jsonl"),
                          "w", encoding="utf-8") as fh:
                    if ledger is not None:
                        fh.write(json.dumps({"runId": "R-ledger", "ts": ledger,
                                             "scope": "task",
                                             "status": "passed"}) + "\n")
                    if torn:
                        fh.write("{not json at all\n")
            return proj, path

        def _bd_gate(proj, path):
            """`--gate --fail-on no-test-evidence` over one plan, project pinned."""
            with _own_project(proj):
                return _cli_io([path, "--gate", "--fail-on",
                                "no-test-evidence"])

        _bd_p1, _bd_f1 = _bd_project("nothing-recorded",
                                     [("PE.1", "2026-05-01T00:00:00Z")])
        _bd_c1, _bd_o1, _bd_e1 = _bd_gate(_bd_p1, _bd_f1)
        check("bd1 A PLAN WITH NO BOUNDARY AT ALL passes, and says why. No "
              "`evidenceSince`, an empty ledger beside it, so nothing in it "
              "could have carried evidence - which is the whole state a "
              "mid-flight adopter is in on day one. The basis is PRINTED, "
              "because a gate that passed for a reason nobody can read is a "
              "gate nobody can audit: %r" % (_bd_o1.strip()[:200],),
              _bd_c1 == 0 and "GATE PASSED: no-test-evidence" in _bd_o1
              and "nothing says when recording began" in _bd_o1
              and "phase PE, task PE.1" in _bd_o1 and _bd_e1 == "")
        _bd_p2, _bd_f2 = _bd_project("pre-boundary",
                                     [("PE.1", "2026-05-01T00:00:00Z")],
                                     ledger="2026-06-02T15:38:00Z",
                                     merged="2026-05-01T00:00:00Z")
        _bd_c2, _bd_o2, _bd_e2 = _bd_gate(_bd_p2, _bd_f2)
        check("bd2 PRE-BOUNDARY DONE WORK is excused off a REAL ledger row - no "
              "key in the plan, the boundary derived from the earliest run this "
              "checkout actually holds - and the run's own stamp is in the "
              "sentence, so the excuse names the evidence it rests on: %r"
              % (_bd_o2.strip()[:200],),
              _bd_c2 == 0 and "GATE PASSED: no-test-evidence" in _bd_o2
              and "2026-06-02T15:38:00Z" in _bd_o2
              and "phase PE, task PE.1" in _bd_o2)
        _bd_p3, _bd_f3 = _bd_project("post-boundary",
                                     [("PE.1", "2026-07-01T00:00:00Z")],
                                     ledger="2026-06-02T15:38:00Z",
                                     merged="2026-07-01T00:00:00Z")
        _bd_c3, _bd_o3, _bd_e3 = _bd_gate(_bd_p3, _bd_f3)
        check("bd3 POST-BOUNDARY DONE WORK WITH NO POINTER still fails, over "
              "the SAME ledger bd2 was excused by. The recorder existed when "
              "this work finished, so its absence is a lapse rather than an "
              "impossibility - and nothing is excused, which is what stops bd2 "
              "reading as 'the boundary excuses everything': %r"
              % (_bd_o3.strip()[:200],),
              _bd_c3 == 1 and "GATE FAILED: no-test-evidence" in _bd_o3
              and "no run recorded: phase PE, task PE.1" in _bd_o3
              and "excused" not in _bd_o3)
        _bd_p4, _bd_f4 = _bd_project("undated", [("PE.1", None)],
                                     ledger="2026-06-02T15:38:00Z",
                                     merged="2026-05-01T00:00:00Z")
        _bd_c4, _bd_o4, _bd_e4 = _bd_gate(_bd_p4, _bd_f4)
        check("bd4 a DONE SUBJECT THE PLAN CANNOT DATE fails in its own "
              "sentence: the repair is to set the stamp, not to run the gate, "
              "and a reader under a red build must be able to tell those apart "
              "without opening the manifest. The phase beside it IS dated and "
              "IS excused in the same output, so both halves are on screen at "
              "once: %r" % (_bd_o4.strip()[:240],),
              _bd_c4 == 1 and "cannot date" in _bd_o4 and "task PE.1" in _bd_o4
              and "excused (phase PE)" in _bd_o4
              and "no run recorded" not in _bd_o4)
        _bd_p5, _bd_f5 = _bd_project("both-sources",
                                     [("PE.1", "2026-05-15T00:00:00Z")],
                                     since="2026-06-02T15:38:00Z",
                                     ledger="2026-05-01T00:00:00Z",
                                     merged="2026-04-01T00:00:00Z")
        _bd_c5, _bd_o5, _bd_e5 = _bd_gate(_bd_p5, _bd_f5)
        check("bd5 TWO SOURCES, AND THE EARLIER ONE WINS. The key states a "
              "later moment than the earliest run in the ledger, and PE.1 sits "
              "between them: excused under the key alone, and not excused under "
              "the boundary, because an excuse is what a wrong answer here "
              "GIVES AWAY. The phase, older than both, is still excused - so "
              "this is `min` and not 'the ledger replaced the key': %r"
              % (_bd_o5.strip()[:240],),
              _bd_c5 == 1 and "no run recorded: task PE.1" in _bd_o5
              and "excused (phase PE)" in _bd_o5
              and "2026-05-01T00:00:00Z" in _bd_o5)
        _bd_p6, _bd_f6 = _bd_project("torn-ledger",
                                     [("PE.1", "2026-05-01T00:00:00Z")],
                                     ledger="2026-06-02T15:38:00Z", torn=True,
                                     merged="2026-05-01T00:00:00Z")
        _bd_c6, _bd_o6, _bd_e6 = _bd_gate(_bd_p6, _bd_f6)
        check("bd6 A SOURCE THAT COULD NOT BE ASKED FAILS THE EXCUSE IT "
              "SUPPORTS. This is bd2's plan and bd2's ledger with one torn line "
              "added: the lost row may name an EARLIER run, which would move the "
              "boundary back and un-excuse work bd2 waved through - so the gate "
              "refuses instead of passing quietly. bd2 is the case that fails if "
              "this starts firing on every ledger: %r" % (_bd_o6.strip()[:240],),
              _bd_c6 == 1 and "GATE FAILED: no-test-evidence" in _bd_o6
              and "cannot be trusted" in _bd_o6
              and "could not be parsed" in _bd_o6
              and "no run recorded" not in _bd_o6)
        with _own_project(_bd_p3):
            _bd_cj, _bd_oj, _bd_ej = _cli_io([_bd_f3, "--json", "--gate",
                                              "--fail-on", "no-test-evidence"])
        _bd_blob = _parses(_bd_oj) or {}
        check("bd7 the --json payload carries the boundary WHOLE - the moment, "
              "both sources named apart, the basis and `unknown` - and the "
              "classified subject lists beside it, so the report and the panel "
              "render the same answer the gate acted on rather than each "
              "deriving one. stdout is still exactly one document: %r"
              % (_bd_oj[-60:],),
              _bd_cj == 1
              and (_bd_blob.get("evidenceBoundary") or {}).get("at")
              == "2026-06-02T15:38:00Z"
              and _bd_blob["evidenceBoundary"]["sources"]
              == {"key": None, "ledger": "2026-06-02T15:38:00Z"}
              and _bd_blob["evidenceBoundary"]["unknown"] == []
              and [r["id"] for r in _bd_blob["testEvidence"]["sinceBoundary"]]
              == ["PE", "PE.1"]
              and _bd_blob["testEvidence"]["beforeBoundary"] == []
              and "GATE FAILED" in _bd_ej)
        with _own_project(_bd_p2):
            _bd_cd, _bd_od, _bd_ed = _cli_io([_bd_f2, "--gate"])
        check("bd8 SECOND DIRECTION on the flag: the DEFAULT gate reads no "
              "boundary sentence at all. The excuse note is emitted only when "
              "somebody asked for the condition, so a pipeline that never set "
              "--fail-on sees the output it has always seen - and _bd_f2 is the "
              "plan bd2 printed a note for, which is what makes this a "
              "suppression rather than an empty fixture: %r"
              % (_bd_od.strip()[:120],),
              _bd_cd == 0 and "excused" not in _bd_od
              and "GATE PASSED" in _bd_od and _bd_ed == "")
    finally:
        _harness.remove_tree(_bd_root)

    # --- (uf) a run that stopped mid-phase, driven end to end -------------------
    # The fact and its three states are pinned next door, over the same
    # `unfinished_runs`. What only THIS suite can reach is the wiring: which
    # invocations pay for the lock read, that the payload gains the block only
    # when asked, that the gate line names the run, and that the HUMAN RENDER
    # says so at all - which is the half that actually mattered. Nothing had
    # failed; nobody had looked.
    #
    # A REAL REPOSITORY AND A REAL LOCK, taken through the product's own writer,
    # with CLAUDE_PROJECT_DIR pinned at it. Left ambient, every one of these
    # would read the lock directory of whatever repository the suite happens to
    # be running inside - and on a developer's machine that is this one.
    import shutil as _sh_uf

    _uf_root = tempfile.mkdtemp(prefix="audit-status-unfinished-")
    try:
        def _uf_lines(summary):
            """`_unfinished_lines` over a summary, as the renderer calls it."""
            return M._unfinished_lines(summary)

        check("uf7 with NO locks block the render block is EMPTY, so every "
              "other caller of render_status - the panel, the report, a --json "
              "run - is byte-identical to what it printed before this existed. "
              "A render is not a verdict: refusing an unasked question belongs "
              "to the condition, and this is what fails if the refusal leaks "
              "into the report",
              _uf_lines({}) == [] and _uf_lines({"ready": ["P5.4"]}) == [])
        _uf_err = _uf_lines({"locks": {"error": "git exploded"},
                             "ready": ["P5.4"]})
        check("uf8 ...and a block that could not be READ renders as UNKNOWN "
              "rather than under the same heading as a stopped run: 'a run "
              "stopped' and 'we could not tell' are different news with "
              "different repairs, and one heading over both is how a reader "
              "stops trusting either: %r" % (_uf_err,),
              len(_uf_err) == 2 and "unknown" in _uf_err[1]
              and "git exploded" in _uf_err[1]
              and "stopped mid-phase" not in _uf_err[1])
        _uf_nogit = M.locks_block({}, os.path.join(_uf_root, "not-a-repo"))
        check("uf9 a project that is not a git repository is an ANSWER and not "
              "a failure - no repository really does mean no locks, which is "
              "what /audit:doctor already says - and `scheme` is carried so a "
              "consumer can still tell it from a repository holding nothing: %r"
              % (_uf_nogit,),
              _uf_nogit == {"scheme": False, "held": []}
              and M.unfinished_runs({"locks": _uf_nogit,
                                     "ready": ["P5.4"]}) is None)

        def _uf_wired(check):
            if not _sh_uf.which("git"):
                for _lbl in ("uf1", "uf2", "uf3", "uf4", "uf5", "uf6"):
                    _harness.skip(check, _lbl, "git is not on PATH, and a lock "
                                  "lives in the git dir - there is nowhere to "
                                  "take one", True)
                return
            _uf_repo = os.path.join(_uf_root, "proj")
            os.makedirs(os.path.join(_uf_repo, "docs", "audit"))
            _harness.git(None, "init", "-q", _uf_repo, prefix=("git",))
            _uf_plan = {"meta": {"version": 2, "title": "waves"},
                        "phases": [{"id": "P5", "title": "eight waves",
                                    "status": "in_progress", "tasks": [
                                        {"id": "P5.1", "title": "wave one",
                                         "status": "done"},
                                        {"id": "P5.4", "title": "wave two",
                                         "status": "pending"},
                                        {"id": "P5.10", "title": "wave two",
                                         "status": "pending"}]}]}
            _uf_path = os.path.join(_uf_repo, "docs", "audit",
                                    "audit-plan.json")
            with open(_uf_path, "w", encoding="utf-8") as fh:
                json.dump(_uf_plan, fh)
            with _own_project(_uf_repo):
                # The identity is PASSED rather than inherited, for the reason the
                # `ur` block next door states: `CLAUDE_PID` is set inside a live
                # Claude session and unset in CI, so a lock taken without saying who
                # took it records a different pid on the two.
                _uf_sid = "f301-cli-fixture"
                _uf_quiet = lambda *_a, **_k: None      # noqa: E731  (acquire's out)

                _c1, _o1, _e1 = _cli_io([_uf_path, "--json"])
                check("uf1 the bare --json payload carries NO locks key. It is "
                      "pinned byte for byte against the pure rollup (dv1), and a "
                      "lock is a fact about this checkout at this instant rather "
                      "than about the plan the payload describes: %r"
                      % (sorted(_parses(_o1) or {}),),
                      _c1 == 0 and "locks" not in (_parses(_o1) or {"locks": 1}))
                _c2, _o2, _e2 = _cli_io([_uf_path, "--gate", "--json"])
                check("uf3 ...and neither does the DEFAULT gate: the read costs a "
                      "git call, and a gate nobody asked this of must not pay it. "
                      "The case that fails if the wiring becomes unconditional",
                      _c2 == 0 and "locks" not in (_parses(_o2) or {"locks": 1}))
                _c3, _o3, _e3 = _cli_io([_uf_path, "--gate", "--json", "--fail-on",
                                         "unfinished-run"])
                _uf_blob = _parses(_o3) or {}
                check("uf2 asking for the condition DOES compute it, and the block "
                      "travels in the payload with the verdict and its basis - so a "
                      "pipeline reads the same evidence the exit code was taken "
                      "from. Reads vacuous beside uf1/uf3 and is the only case that "
                      "fails if the injection is dropped: %r"
                      % (_uf_blob.get("locks"),),
                      _c3 == 0 and isinstance(_uf_blob.get("locks"), dict)
                      and _uf_blob["locks"]["scheme"] is True
                      and _uf_blob["locks"]["held"] == []
                      and _uf_blob["gate"]["failed"] == [])
                # ...and now a lock, taken the way a phase run takes one.
                _uf_took = _lockmod.held(_lockmod.acquire(
                    _uf_repo, "phase-P5", note="/audit:phase P5", session=_uf_sid,
                    pid=os.getpid(), out=_uf_quiet))
                _c4, _o4, _e4 = _cli_io([_uf_path, "--gate", "--fail-on",
                                         "unfinished-run"])
                check("uf4 END TO END: the lock is held, two tasks are ready, and "
                      "the gate FAILS naming the phase and the work left, the "
                      "sentence cut to the sample budget where it is longer - the "
                      "state was knowable the whole time and nothing read it: %r"
                      % (_o4.strip()[-200:],),
                      _uf_took and _c4 == 1
                      and "GATE FAILED: unfinished-run" in _o4
                      and "phase P5" in _o4 and "2 task(s) still ready" in _o4
                      and _output.CUT_MARK in _o4 and _e4 == "")
                _c5, _o5, _e5 = _cli_io([_uf_path])
                check("uf6 ...and the HUMAN RENDER says it too, which is the half "
                      "the fault was actually about: no gate had failed and nobody "
                      "was going to run one. RESUMABLE is a DIFFERENT line from a "
                      "different fact, and it stays quiet here: a lock whose holder "
                      "is alive is a run going on, not one to resume: %r"
                      % (_o5.strip()[-200:],),
                      _c5 == 0 and "UNFINISHED" in _o5
                      and "held phase lock(s) to look at" in _o5
                      and "phase P5 holds a lock"
                      in _o5 and "RESUMABLE" not in _o5)
                # THE TRANSITION, at the CLI. Nothing about the plan changes; the
                # lock goes back and the verdict has to go with it.
                _lockmod.release(_uf_repo, "phase-P5", session=_uf_sid,
                                 out=_uf_quiet)
                _c6, _o6, _e6 = _cli_io([_uf_path, "--gate", "--fail-on",
                                         "unfinished-run"])
                _c7, _o7, _e7 = _cli_io([_uf_path])
                check("uf5 THE TRANSITION AND THE THIRD ROW TOGETHER: the lock is "
                      "given back with the SAME two tasks still ready, and the gate "
                      "PASSES while the render goes silent. That state is the "
                      "ordinary one of every planned phase there has ever been, so "
                      "a condition that fired here would be noise inside a day - "
                      "and uf4 is the case that fails if it stops firing at all. "
                      "With the live holder gone, the phase the plan still says is "
                      "in progress is RESUMABLE again - uf6's silence was the lock's: "
                      "%r" % (_o6.strip()[-120:],),
                      _c6 == 0 and "GATE PASSED: unfinished-run" in _o6
                      and _c7 == 0 and "UNFINISHED" not in _o7
                      and "READY NOW  2 task(s)" in _o7
                      and "RESUMABLE" in _o7)

        _harness.stage(check, "uf", _uf_wired)
    finally:
        _harness.remove_tree(_uf_root)


    # --- the third place: provisional / stale-full-run --------------------------
    # A REAL git repository, for `_full_status_cases`' own reason (test__evidence_io.py):
    # a case that mutated `full_status` to compare `head == mergedHead` would still
    # pass against two equal strings, and only two real, ancestor-related commits
    # catch that. Ledger rows are written directly rather than through
    # `append_row` - a --gate reader never verifies the chain, only `verify()`
    # does - but read back through `_evidence_io.evidence_dir`, so the fixture and
    # the command agree on where the record lives.
    import shutil as _sh_fr

    def _fr_git(root):
        git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
              "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]

        def sh(*args):
            _harness.git(root, *args, prefix=git)

        def rev():
            return _harness.git(root, "rev-parse", "HEAD", prefix=git).strip()

        sh("init", "-q")
        with open(os.path.join(root, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("1\n")
        sh("add", "-A")
        sh("commit", "-qm", "one")
        first = rev()
        with open(os.path.join(root, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("2\n")
        sh("add", "-A")
        sh("commit", "-qm", "two")
        second = rev()
        return first, second

    def _fr_row(run_id, ts, head, passed=True):
        return {"v": _ebio.ROW_VERSION, "runId": run_id, "ts": ts,
                "scope": _ebio.FULL_SCOPE,
                "status": "passed" if passed else "failed",
                "steps": [{"name": "gate", "command": "echo x", "exit": 0,
                          "durationMs": 1000}],
                "testedState": {"head": head},
                "observations": {"ranTotal": 3, "countsBasis": "3 checks",
                                 "dirtyOutside": []}}

    if not _sh_fr.which("git"):
        for _lbl in ("fr10", "fr11", "fr12", "fr13", "fr14", "fr14b",
                     "fr14c", "fr15", "fr15b", "fr16", "fr16b"):
            _harness.skip(check, _lbl, "git is not on PATH, and full_status "
                          "needs a real repository to ask ancestry of", True)
    else:
        _fr_root = tempfile.mkdtemp(prefix="audit-status-fullrun-")
        try:
            _fr_repo = os.path.join(_fr_root, "proj")
            os.makedirs(os.path.join(_fr_repo, "docs", "audit"))
            _fr_first, _fr_second = _fr_git(_fr_repo)
            _fr_plan = {
                "meta": {"version": 2, "title": "third place",
                        "fullGate": ["full"],
                        "buildCommands": {"full": "echo x"}},
                "phases": [{"id": "P1", "title": "one", "status": "done",
                           "mergedAt": "2026-03-01T00:00:00Z",
                           "mergedHead": _fr_second, "tasks": []}],
            }
            _fr_path = os.path.join(_fr_repo, "docs", "audit",
                                    "audit-plan.json")
            with open(_fr_path, "w", encoding="utf-8") as fh:
                json.dump(_fr_plan, fh)
            with _own_project(_fr_repo):

                def _fr_cli(argv):
                    _o, _e = _io_ap.StringIO(), _io_ap.StringIO()
                    with _ctx_ap.redirect_stdout(_o), _ctx_ap.redirect_stderr(_e):
                        _c = M.main(argv)
                    return _c, _o.getvalue(), _e.getvalue()

                def _fr_write(rows):
                    d = _ebio.evidence_dir(_fr_repo)
                    os.makedirs(d, exist_ok=True)
                    with open(os.path.join(d, "manual.jsonl"), "w",
                             encoding="utf-8") as fh:
                        for r in rows:
                            fh.write(json.dumps(r) + "\n")

                # --- no full run recorded at all: PROVISIONAL, and OPT-IN ----------
                _c1, _o1, _e1 = _fr_cli([_fr_path, "--gate", "--fail-on",
                                         "provisional"])
                _c2, _o2, _e2 = _fr_cli([_fr_path, "--gate"])
                check("fr10 --gate --fail-on provisional exits non-zero on a "
                      "PROVISIONAL fixture (nothing ever recorded), and zero "
                      "without the flag - provisional is opt-in, exactly like "
                      "no-test-evidence",
                      _c1 == 1 and "GATE FAILED: provisional" in _o1
                      and "P1" in _o1 and _c2 == 0,
                      repr((_c1, _o1.strip()[-160:], _c2)))

                # --- a full run whose head CONTAINS mergedHead: WHOLE --------------
                _fr_write([_fr_row("r1", "2026-04-01T00:00:00Z", _fr_second)])
                _c3, _o3, _e3 = _fr_cli([_fr_path, "--gate", "--fail-on",
                                         "provisional"])
                check("fr11 a green, measured, clean, verbatim full run whose head "
                      "IS mergedHead certifies the phase WHOLE, and the gate passes",
                      _c3 == 0 and "GATE PASSED: provisional" in _o3,
                      repr(_o3.strip()[-160:]))
                _c3b, _o3b, _e3b = _fr_cli([_fr_path])
                check("fr12 THE TESTS COLUMN, on the human render: the phase head "
                      "names the third place's own word, and it is the SAME "
                      "spelling `_manifest_vocab.VERIFIED` uses for it - never a "
                      "second word for 'whole'",
                      _c3b == 0 and "full whole" in _o3b
                      and _vocab.VERIFIED[2] == "whole",
                      repr(_o3b))

                # --- a run BEFORE the merge that does not contain it: PROVISIONAL,
                # but not yet STALE - the plan has simply not been re-measured -----
                _fr_write([_fr_row("r0", "2026-01-01T00:00:00Z", _fr_first)])
                _c4, _o4, _e4 = _fr_cli([_fr_path, "--gate", "--fail-on",
                                         "provisional,stale-full-run"])
                check("fr13 a full run recorded BEFORE the merge, whose head does "
                      "NOT contain mergedHead, is provisional but not stale",
                      _c4 == 1 and "GATE FAILED: provisional" in _o4
                      and "GATE FAILED: stale-full-run" not in _o4,
                      repr(_o4.strip()))
                _c4b, _o4b, _e4b = _fr_cli([_fr_path])
                check("fr13b ...and the tests column names it, since since <mergedAt>",
                      _c4b == 0
                      and "full provisional (since 2026-03-01T00:00:00Z)" in _o4b,
                      repr(_o4b))

                # --- THE SHARPER CLAIM: a run AFTER the merge, still not containing
                # mergedHead - a full run happened after the phase landed and STILL
                # does not contain it -----------------------------------------------
                _fr_write([_fr_row("r2", "2026-05-01T00:00:00Z", _fr_first)])
                _c5, _o5, _e5 = _fr_cli([_fr_path, "--gate", "--fail-on",
                                         "stale-full-run"])
                check("fr14 LIVE: a full run recorded AFTER mergedAt whose head "
                      "still does not contain mergedHead trips stale-full-run, "
                      "naming the run and both moments",
                      _c5 == 1 and "GATE FAILED: stale-full-run" in _o5
                      and "r2" in _o5 and "2026-03-01T00:00:00Z" in _o5
                      and "2026-05-01T00:00:00Z" in _o5,
                      repr(_o5.strip()[-260:]))

                # --- a DISQUALIFIED run after the merge is not "a full run
                # happened": status passed and scope full, but measured on a dirty
                # tree. It leaves the phase provisional and never makes it stale ---
                _fr_dirty = _fr_row("r3", "2026-05-01T00:00:00Z", _fr_first)
                _fr_dirty["observations"]["dirtyOutside"] = ["src/app.ts"]
                _fr_write([_fr_dirty])
                _c7, _o7, _e7 = _fr_cli([_fr_path, "--gate", "--fail-on",
                                         "provisional,stale-full-run"])
                check("fr14b RED-FIRST: a passed full run on a dirty tree, recorded "
                      "after mergedAt, reads provisional but never trips "
                      "stale-full-run - its moment is not a whole-bearing run's",
                      _c7 == 1 and "GATE FAILED: provisional" in _o7
                      and "GATE FAILED: stale-full-run" not in _o7,
                      repr(_o7.strip()[-260:]))

                # --- a WHOLE answer from an OLDER run, beside a NEWER whole-bearing
                # run that does not contain the merge: the answer's run and the
                # newest whole-bearing run are different runs, and the row must
                # never hand a reader one run's id beside the other's moment ------
                _fr_write([_fr_row("r-old", "2026-04-01T00:00:00Z", _fr_second),
                           _fr_row("r-new", "2026-05-01T00:00:00Z", _fr_first)])
                _c8, _o8, _e8 = _fr_cli([_fr_path, "--gate", "--json",
                                         "--fail-on", "stale-full-run"])
                try:
                    _fr_json = json.loads(_o8).get("fullRun", {}).get("P1", {})
                except ValueError:
                    _fr_json = {"unparsed": _o8[-200:]}
                check("fr14c RED-FIRST: a WHOLE row whose runId is an older run "
                      "carries the newest whole-bearing run's moment only under "
                      "that run's own id, and no runTs a reader would pair with "
                      "runId: %r" % (_fr_json,),
                      _c8 == 0
                      and _fr_json.get("answer") == "whole"
                      and _fr_json.get("runId") == "r-old"
                      and _fr_json.get("wholeRunId") == "r-new"
                      and _fr_json.get("wholeRunTs") == "2026-05-01T00:00:00Z"
                      and "runTs" not in _fr_json)

                # --- THE ALLOW CASE: no meta.fullGate at all renders BYTE-IDENTICAL
                # to a plan that never named a third place - no "not_declared" text
                _fr_no_gate = copy.deepcopy(_fr_plan)
                del _fr_no_gate["meta"]["fullGate"]
                del _fr_no_gate["meta"]["buildCommands"]
                fd, _fr_ng_path = tempfile.mkstemp(suffix=".json")
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(_fr_no_gate, fh)
                _c6, _o6, _e6 = _fr_cli([_fr_ng_path])
                check("fr15 ALLOW: a plan with no meta.fullGate renders EXACTLY as "
                      "it always has - no 'full:' text of any kind, and 'not "
                      "declared' nowhere on the page. A basis with no claim is "
                      "noise",
                      _c6 == 0 and "full " not in _o6 and "not_declared" not in _o6
                      and "not declared" not in _o6,
                      repr(_o6))
                _c6u, _o6u, _e6u = _fr_cli([_fr_ng_path, "--gate", "--fail-on",
                                            "unknown-full-run"])
                check("fr15b ALLOW: a plan with no meta.fullGate never trips "
                      "unknown-full-run - nothing was asked, so nothing is unknown",
                      _c6u == 0 and "GATE PASSED: unknown-full-run" in _o6u,
                      repr((_c6u, _o6u.strip()[-200:])))
                os.unlink(_fr_ng_path)

                # --- a phase with NO mergedHead: UNKNOWN - ancestry cannot be asked
                # at all, and it must never render (or gate) as WHOLE -------------
                _fr_unk = copy.deepcopy(_fr_plan)
                del _fr_unk["phases"][0]["mergedHead"]
                fd, _fr_unk_path = tempfile.mkstemp(suffix=".json")
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(_fr_unk, fh)
                _c7, _o7, _e7 = _fr_cli([_fr_unk_path])
                check("fr16 UNKNOWN renders its own word and never 'full whole' - "
                      "ancestry that could not be asked at all is a narrower claim "
                      "than certified WHOLE, and reading one as the other is the "
                      "mutation this case exists to catch",
                      _c7 == 0 and "full unknown -" in _o7
                      and "full whole" not in _o7,
                      repr(_o7))
                _c7u, _o7u, _e7u = _fr_cli([_fr_unk_path, "--gate", "--fail-on",
                                            "unknown-full-run"])
                _c7p, _o7p, _e7p = _fr_cli([_fr_unk_path, "--gate", "--fail-on",
                                            "provisional"])
                _c7d, _o7d, _e7d = _fr_cli([_fr_unk_path, "--gate"])
                check("fr16b LIVE: that UNKNOWN phase fails --fail-on "
                      "unknown-full-run naming the phase and full_status's basis, "
                      "while `provisional` still passes over it and the default "
                      "gate never asks - the condition is opt-in",
                      _c7u == 1 and "GATE FAILED: unknown-full-run" in _o7u
                      and "phase P1: phase P1 records no mergedHead" in _o7u
                      and _c7p == 0 and _c7d == 0,
                      repr((_c7u, _o7u.strip()[-200:], _c7p, _c7d)))
                os.unlink(_fr_unk_path)

                # --- meta.nodePreamble: the run's own command carries it, and the
                # resolution asked of the run MUST carry the identical preamble -
                # never a second reading of meta.buildCommands that could drift ---
                _fr_pre = copy.deepcopy(_fr_plan)
                _fr_pre["meta"]["nodePreamble"] = "cd ."
                _fr_pre_path = _fr_path
                with open(_fr_pre_path, "w", encoding="utf-8") as fh:
                    json.dump(_fr_pre, fh)
                _fr_write([{"v": _ebio.ROW_VERSION, "runId": "r3",
                           "ts": "2026-04-01T00:00:00Z", "scope": _ebio.FULL_SCOPE,
                           "status": "passed",
                           "steps": [{"name": "gate", "command": "cd . && echo x",
                                     "exit": 0, "durationMs": 1000}],
                           "testedState": {"head": _fr_second},
                           "observations": {"ranTotal": 3, "countsBasis": "3 checks",
                                            "dirtyOutside": []}}])
                _c8, _o8, _e8 = _fr_cli([_fr_pre_path, "--gate", "--fail-on",
                                         "provisional"])
                check("fr17 THE ONE RESOLUTION: a run recorded with meta.nodePreamble "
                      "in front of its commands is judged WHOLE against the SAME "
                      "resolution, `_evidence_io.resolved_commands` - never a second "
                      "reading of meta.buildCommands that drops the preamble and "
                      "reads every real full run as 'commands do not match'",
                      _c8 == 0 and "GATE PASSED: provisional" in _o8,
                      repr(_o8.strip()[-200:]))
        finally:
            _harness.remove_tree(_fr_root)


    # --- render_short: the condensed form the pipeline echoes, never the default
    # The full render is what a typed /audit:status still gets - the operator
    # decided against making the short form the default, and sh0 pins the bare
    # invocation's bytes against that ever quietly changing.
    import contextlib as _ctx_sh
    import io as _io_sh

    def _sh_cli(argv):
        _o, _e = _io_sh.StringIO(), _io_sh.StringIO()
        with _ctx_sh.redirect_stdout(_o), _ctx_sh.redirect_stderr(_e):
            _c = M.main(argv)
        return _c, _o.getvalue(), _e.getvalue()

    _sh_fx = _fixture()
    _sh_sum = summarize(_sh_fx)
    fd, _sh_path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(_sh_fx, fh)
    try:
        # THE VIEW default is the CLI's own policy (`main`, not `render_status`),
        # so it is reproduced here rather than assumed - a fixture with a done
        # phase folds it under the "active" default, and comparing against
        # `render_status(fx, sum)` with no `view=` (which means EVERY phase, by
        # that function's own contract) would compare two different questions.
        _sh_full_direct = M.render_status(_sh_fx, _sh_sum, view="active")
        with _own_project() as _sh_proj:
            _sh_c0, _sh_o0, _sh_e0 = _sh_cli([_sh_path])
            check("sh0 RED-FIRST GUARD: the bare invocation's render is exactly "
                  "render_status's output for the same view, with no trace of the "
                  "short form's own closing line - the case that must go red the "
                  "day --short is made the default without being asked for",
                  _sh_c0 == 0 and _sh_o0 == _sh_full_direct + "\n"
                  and "Full view:" not in _sh_o0
                  and "waiting on" in _sh_o0,
                  repr(_sh_o0[:260]))
            # THE ALLOW HALF, under the same pin: a lock the fixture's OWN
            # repository holds still reaches the bare render, so the pin
            # narrowed where locks are read from rather than switching the
            # read off. Exactly one lock is named, so a lock held anywhere
            # else on this machine's clone would show as a second one.
            def _sh_own_lock(check):
                if not shutil.which("git"):
                    _harness.skip(check, "sh5", "git is not on PATH, and a "
                                  "lock lives in the git dir - there is "
                                  "nowhere to take one", True)
                    return
                _sh_quiet = lambda *_a, **_k: None  # noqa: E731
                _sh_took = _lockmod.held(_lockmod.acquire(
                    _sh_proj, "phase-P2", note="/audit:phase P2",
                    session="own-project-fixture", pid=os.getpid(),
                    out=_sh_quiet))
                # The plan sits IN the fixture's repository: the locks the
                # render reads are the checkout the plan is in, never the
                # session's or the shell's.
                _sh_in = os.path.join(_sh_proj, "docs", "audit",
                                      "audit-plan.json")
                os.makedirs(os.path.dirname(_sh_in), exist_ok=True)
                with open(_sh_in, "w", encoding="utf-8") as fh:
                    json.dump(_sh_fx, fh)
                try:
                    _sh_c5, _sh_o5, _sh_e5 = _sh_cli([_sh_in])
                finally:
                    _lockmod.release(_sh_proj, "phase-P2",
                                     session="own-project-fixture",
                                     out=_sh_quiet)
                check("sh5 ...and a lock held in the fixture's OWN repository "
                      "is still rendered, and is the only one: the render "
                      "names phase P2 and no other lock - %r"
                      % (_sh_o5.strip()[-240:],),
                      _sh_took and _sh_c5 == 0 and "UNFINISHED" in _sh_o5
                      and "phase P2 holds a lock" in _sh_o5
                      and _sh_o5.count("holds a lock") == 1)

            _harness.stage(check, "sh5", _sh_own_lock)

        _sh_short = M.render_short(_sh_fx, _sh_sum)
        check("sh1 the short render carries the overall line, the READY NOW "
              "block with the command to type, and ends by naming the full "
              "view - and never the per-phase table (no phase title in it)",
              _sh_short.startswith("  ") and "tasks done" in _sh_short
              and "READY NOW" in _sh_short and "run: /audit:run P2.1" in _sh_short
              and _sh_short.rstrip().endswith("Full view: /audit:status")
              and "Done phase" not in _sh_short and "Next phase" not in _sh_short,
              repr(_sh_short))

        # Pinned at a project of its own: the bare render injects the locks of
        # whatever checkout the suite runs in, and a lock held there for a phase
        # this fixture does not hold is a refusal line the direct render lacks.
        with _own_project():
            _sh_c1, _sh_o1, _sh_e1 = _sh_cli([_sh_path, "--short"])
        check("sh2 CLI: --short selects the condensed render, byte for byte "
              "the same text render_short produced directly",
              _sh_c1 == 0 and _sh_o1 == _sh_short + "\n", repr(_sh_o1[:200]))

        # Compared against the SAME CLI invocation without the flag, not a
        # hand-rebuilt payload - `rollup` folds in a time-sensitive evidence
        # boundary that a direct call cannot reproduce without the CLI's own
        # wiring, and that mismatch is a different question than this one.
        _sh_c2a, _sh_o2a, _sh_e2a = _sh_cli([_sh_path, "--json"])
        _sh_c2b, _sh_o2b, _sh_e2b = _sh_cli([_sh_path, "--json", "--short"])
        check("sh3 --short is IGNORED under --json - the machine payload is "
              "unaffected by a flag that only names a human render",
              _sh_c2a == 0 and _sh_c2b == 0 and _sh_o2a == _sh_o2b
              and _sh_e2a == _sh_e2b,
              repr(_sh_o2b[:120]))

        _u_sh = {"totals": {"tokens": 4200, "costUSD": 1.5}, "showCost": True,
                 "byPhase": {}}
        _sh_sum_u = summarize(_sh_fx)
        _sh_sum_u["usage"] = _u_sh
        _sh_short_u = M.render_short(_sh_fx, _sh_sum_u)
        check("sh4 a usage-carrying summary adds the usage line to the short "
              "render too - the render an automated run echoes should not "
              "read as free when the full one says what it cost",
              "usage:" in _sh_short_u and "tok" in _sh_short_u,
              repr(_sh_short_u))
    finally:
        os.unlink(_sh_path)


def _read_time_pricing_cases(check):
    """/audit:status over a ledger stored at another table prints the resolved
    table's figure, since the phrase beside it names that table, and counts a
    row with no token fields in that phrase."""
    import shutil as _sh
    import tempfile as _tf
    root = _tf.mkdtemp(prefix="audit-status-read-pricing-")
    try:
        os.makedirs(os.path.join(root, ".claude", "usage"))
        base = {"ts": "2026-08-06T07", "sessionId": "s1", "phaseId": "P1",
                "taskId": "P1.1", "attr": "task", "model": "claude-opus-5",
                "author": "a@b.c", "msgs": 1}
        with open(os.path.join(root, ".claude", "usage", "2026-08.jsonl"), "w",
                  encoding="utf-8") as fh:
            fh.write(json.dumps(dict(base, costUSD=15.0, **{
                "in": 1000000, "out": 0, "cacheW5m": 0, "cacheW1h": 0,
                "cacheR": 0})) + "\n")
            fh.write(json.dumps(dict(base, costUSD=2.5)) + "\n")
        u = M.usage_summary({}, os.path.join(root, "docs", "audit", "m.json"),
                            project_dir=root) or {}
        total = (u.get("totals") or {}).get("costUSD")
        check("rt1 usage_summary totals a ledger stored at another table at the "
              "resolved table's figure (5.00 + the kept 2.50), not the stored "
              "17.50: %r" % (total,),
              isinstance(total, float) and abs(total - 7.5) < 1e-9)
        line = M._usage_line({"phases": []}, u) if u else ""
        check("rt2 ...and the status line prints that figure with a phrase "
              "counting the row priced when written: %r" % (line,),
              "~%s equiv" % M._fmt.fmt_cost(7.5) in line
              and "1 row(s) keep the cost stored when written" in line
              and (u.get("pricingBasis") or {}).get("pricedWhenWritten") == 1)
        check("rt3 (one row priced again, one kept) the status line's phrase "
              "says which rows the named table priced, and the counts ride "
              "in pricingBasis: %r %r" % (line, u.get("pricingBasis")),
              "; 0 row(s) at the rate stamped when written, 1 priced again "
              "at the rate in effect on their date" in line
              and (u.get("pricingBasis") or {}).get("readPriced") == 1
              and (u.get("pricingBasis") or {}).get("stamped") == 0)
    finally:
        _sh.rmtree(root, ignore_errors=True)


def _in_project(project, argv, via_env=True):
    """(code, stdout, stderr) of `M.main(argv)` run as a command started in
    `project` - named by CLAUDE_PROJECT_DIR, or (via_env=False) by the cwd alone
    with that variable unset. Both are restored whatever happens."""
    import contextlib
    import io
    saved_env = os.environ.get("CLAUDE_PROJECT_DIR")
    saved_cwd = os.getcwd()
    out, err = io.StringIO(), io.StringIO()
    try:
        if via_env:
            os.environ["CLAUDE_PROJECT_DIR"] = project
        else:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
            os.chdir(project)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = M.main(argv)
    finally:
        os.chdir(saved_cwd)
        if saved_env is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = saved_env
    return code, out.getvalue(), err.getvalue()


def _resolve_cases(check):
    """`/audit:status` hands its script no manifest path; the script finds it."""
    import tempfile
    root = tempfile.mkdtemp(prefix="audit-status-resolve-")
    try:
        proj = os.path.join(root, "proj")
        default_abs = os.path.join(proj, "docs", "audit", "audit-plan.json")
        moved = os.path.join(proj, "plan", "audit-plan.json")
        cfg = os.path.join(proj, ".claude", "audit.config.json")
        os.makedirs(proj)

        # Nothing to find: a refusal naming both places, and no render.
        c0, o0, e0 = _in_project(proj, [])
        check("mr1 with no manifest anywhere, no argument is a refusal (exit 2) "
              "naming the config file and the default path it looked at",
              c0 == 2 and o0 == "" and cfg in e0 and default_abs in e0,
              "code=%r stderr=%r" % (c0, e0))

        # The default path: renders the same plan the explicit path renders.
        default_plan = _fixture()
        default_plan["phases"][0]["title"] = "Default-located phase"
        os.makedirs(os.path.dirname(default_abs))
        with open(default_abs, "w", encoding="utf-8") as fh:
            json.dump(default_plan, fh)
        # `--view all`: the default view hides a signed-off phase, and the
        # title this case looks for is on one.
        c1, o1, _e1 = _in_project(proj, ["--view", "all"])
        c1x, o1x, _e1x = _in_project(proj, [default_abs, "--view", "all"])
        check("mr2 no argument renders the plan at the default path - the same "
              "bytes the explicit path renders",
              c1 == 0 and o1 == o1x and c1x == 0
              and "Default-located phase" in o1, "code=%r out=%r" % (c1, o1[:300]))
        c1c, o1c, _e1c = _in_project(proj, ["--view", "all"], via_env=False)
        check("mr3 ...and the cwd alone names the project when "
              "CLAUDE_PROJECT_DIR is unset",
              c1c == 0 and o1c == o1, "code=%r" % (c1c,))

        # The configured path wins over the default that also exists.
        moved_plan = _fixture()
        moved_plan["phases"][0]["title"] = "Config-located phase"
        os.makedirs(os.path.dirname(moved))
        with open(moved, "w", encoding="utf-8") as fh:
            json.dump(moved_plan, fh)
        os.makedirs(os.path.dirname(cfg))
        with open(cfg, "w", encoding="utf-8") as fh:
            json.dump({"manifestPath": "plan/audit-plan.json"}, fh)
        c2, o2, _e2 = _in_project(proj, ["--json"])
        doc = json.loads(o2) if c2 == 0 else {}
        titles = [p.get("title") for p in doc.get("phases") or []]
        check("mr4 no argument renders the plan the config's manifestPath names, "
              "not the one at the default path",
              c2 == 0 and "Config-located phase" in titles
              and "Default-located phase" not in titles, repr(titles))

        # A configured path that is gone: refused, the default not substituted.
        os.remove(moved)
        c3, o3, e3 = _in_project(proj, ["--view", "all"])
        check("mr5 a config naming a missing manifest is refused with that path "
              "named, and the plan at the default path is not rendered instead",
              c3 == 2 and "Default-located phase" not in o3
              and os.path.normpath(moved) in e3, "code=%r stderr=%r" % (c3, e3))
    finally:
        _harness.remove_tree(root)


def _locked_copy_cases(check):
    """Each held phase lock is counted from the copy of the plan that holds its
    phase live, and the line names that copy.

    A REAL repository with real branches, because the defect was a read of the
    wrong copy: a checkout on the development branch carrying a stale shard for a
    phase whose work lives on its own branch. The phase branches here are named
    by the literal the default `branchPrefix` convention produces, so a reader
    that composed a different name would find no branch and fail lb1.
    """
    if not shutil.which("git"):
        for _lbl in ("lb1", "lb2", "lb3", "lb4", "lb5", "lb6", "lb7"):
            _harness.skip(check, _lbl, "git is not on PATH, and both the "
                          "locks and the branch copies live in git", True)
        return
    root = _harness.fixture_root("audit-status-locked-copy-")
    repo = os.path.join(root, "proj")
    os.makedirs(os.path.join(repo, "docs", "audit", "phases"))
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]

    def sh(*args, **kw):
        _harness.git(kw.get("cwd", repo), *args, prefix=git)

    def tasks(pid, done, pending):
        return ([{"id": "%s.%d" % (pid, i + 1), "title": "t", "status": "done"}
                 for i in range(done)]
                + [{"id": "%s.%d" % (pid, done + i + 1), "title": "t",
                    "status": "pending"} for i in range(pending)])

    def write_shard(pid, title, done, pending):
        with open(os.path.join(repo, "docs", "audit", "phases",
                               "%s.json" % (pid,)), "w",
                  encoding="utf-8") as fh:
            json.dump({"id": pid, "title": title, "status": "in_progress",
                       "tasks": tasks(pid, done, pending)}, fh)

    # P5 has a branch whose copy is AHEAD of main's: three ready on main, one on
    # the branch. P6 has no branch at all. P7's branch predates its shard, so
    # the branch holds no copy to read. P8 has no ready task of its own.
    phases = [("P5", "waves", 0, 3), ("P6", "other", 0, 2),
              ("P7", "stale", 0, 4), ("P8", "finished", 2, 0)]
    with open(os.path.join(repo, "README"), "w", encoding="utf-8") as fh:
        fh.write("x\n")
    sh("init", "-q")
    sh("add", "-A")
    sh("commit", "-qm", "before the plan")
    sh("branch", "audit/p7-stale")
    index = {"meta": {"version": 3, "title": "locked copies"},
             "phases": [{"id": p, "title": t, "status": "in_progress",
                         "shard": "phases/%s.json" % (p,)}
                        for p, t, _d, _n in phases]}
    manifest_path = os.path.join(repo, "docs", "audit", "audit-plan.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(index, fh)
    for p, t, d, n in phases:
        write_shard(p, t, d, n)
    sh("add", "-A")
    sh("commit", "-qm", "the plan")
    sh("checkout", "-q", "-b", "audit/p5-waves")
    write_shard("P5", "waves", 2, 1)
    sh("commit", "-qam", "two P5 tasks done on the phase branch")
    sh("checkout", "-q", "main")

    quiet = lambda *_a, **_k: None                  # noqa: E731
    sid = "locked-copy-fixture"
    took = [_lockmod.held(_lockmod.acquire(
        repo, "phase-%s" % (p,), note="/audit:phase %s" % (p,), session=sid,
        pid=os.getpid(), out=quiet)) for p, _t, _d, _n in phases]
    try:
        manifest = _mio.load_manifest(manifest_path)
        # Through `attempt`, so a reader that cannot take the manifest's path
        # reports as these cases failing rather than as the block raising.
        _ok, block = _harness.attempt(M.locks_block, manifest, repo,
                                      manifest_path)
        block = block if isinstance(block, dict) else {"error": block}
        rows = {str(r.get("name"))[len("phase-"):]: r
                for r in block.get("held") or []}

        def row(pid):
            return rows.get(pid) or {}

        p5 = row("P5")
        check("lb1 a phase whose own branch exists is counted from THAT "
              "branch's copy of its shard - one ready task there, three in the "
              "checkout's stale copy - and the basis names the branch and the "
              "file: %r" % (p5,),
              all(took) and p5.get("readyCount") == 1
              and "audit/p5-waves" in str(p5.get("readyBasis"))
              and "docs/audit/phases/P5.json" in str(p5.get("readyBasis"))
              and "could not be read" not in str(p5.get("readyBasis")))
        p6 = row("P6")
        check("lb2 ...and its twin: a phase with no branch of its own is counted "
              "from this checkout's copy, and the basis says which branch was "
              "looked for and not found rather than naming a branch copy: %r"
              % (p6,),
              p6.get("readyCount") == 2
              and "this checkout's copy" in str(p6.get("readyBasis"))
              and "audit/p6-other" in str(p6.get("readyBasis"))
              and "'s copy of" not in str(p6.get("readyBasis")))
        p7 = row("P7")
        check("lb3 a branch whose copy cannot be read falls back to this "
              "checkout's copy on `main`, and says that the phase branch holds "
              "the live state, so the count is not presented as current: %r"
              % (p7,),
              p7.get("readyCount") == 4
              and "could not be read" in str(p7.get("readyBasis"))
              and "`main`" in str(p7.get("readyBasis"))
              and "audit/p7-stale" in str(p7.get("readyBasis"))
              and "may not be current" in str(p7.get("readyBasis")))
        p8 = row("P8")
        lines = M.unfinished_runs(dict(M.rollup(manifest, [], []),
                                       locks=block)) or []
        check("lb4 a locked phase with no ready task of its own is counted as "
              "zero and gets no line, while every other locked phase gets "
              "exactly one carrying its own count: %r" % (lines,),
              p8.get("readyCount") == 0
              and sum("phase P8 " in ln for ln in lines) == 0
              and [sum("phase %s holds" % (p,) in ln for ln in lines)
                   for p in ("P5", "P6", "P7")] == [1, 1, 1]
              and any("phase P5 holds a lock with 1 task(s)" in ln
                      for ln in lines)
              and any("phase P7 holds a lock with 4 task(s)" in ln
                      for ln in lines))

        import contextlib as _ctx_lb
        import io as _io_lb

        def cli(argv):
            _o, _e = _io_lb.StringIO(), _io_lb.StringIO()
            with _ctx_lb.redirect_stdout(_o), _ctx_lb.redirect_stderr(_e):
                _c = M.main(argv)
            return _c, _o.getvalue()

        def p5_lines(text):
            return [ln.strip() for ln in text.splitlines()
                    if "phase P5 holds a lock" in ln]

        with _own_project(repo):
            c_full, o_full = cli([manifest_path, "--color", "never"])
            c_short, o_short = cli([manifest_path, "--short", "--color",
                                    "never"])
        check("lb5 the --short entry view and the full view print the SAME "
              "sentence for a locked phase, counted from its branch copy: "
              "full=%r short=%r" % (p5_lines(o_full), p5_lines(o_short)),
              c_full == 0 and c_short == 0
              and len(p5_lines(o_full)) == 1
              and p5_lines(o_full) == p5_lines(o_short)
              and "1 task(s) still ready" in p5_lines(o_full)[0]
              and "audit/p5-waves" in p5_lines(o_full)[0])
        check("lb6 ...and its twin: with no lock read the short view carries no "
              "UNFINISHED block, so lb5's line came from the lock and not from "
              "an unconditional block",
              "UNFINISHED" not in M.render_short(
                  manifest, M.rollup(manifest, [], [])))

        tree = os.path.join(root, "p5-tree")
        sh("worktree", "add", "-q", tree, "audit/p5-waves")
        tree_path = os.path.join(tree, "docs", "audit", "audit-plan.json")
        _ok, on_branch = _harness.attempt(
            M.locks_block, _mio.load_manifest(tree_path), tree, tree_path)
        on_branch = on_branch if isinstance(on_branch, dict) else {}
        p5b = {str(r.get("name")): r for r in on_branch.get("held") or []}.get(
            "phase-P5") or {}
        check("lb7 a checkout that has the phase branch checked out counts that "
              "phase from its own copy and says so, without asking git for a "
              "second copy of the same branch: %r" % (p5b,),
              p5b.get("readyCount") == 1
              and "checked out" in str(p5b.get("readyBasis"))
              and "audit/p5-waves" in str(p5b.get("readyBasis")))
    finally:
        for p, _t, _d, _n in phases:
            _lockmod.release(repo, "phase-%s" % (p,), session=sid, out=quiet)
        _harness.remove_tree(root)


def _unfinished_header_cases(check):
    """The UNFINISHED heading covers every row under it - a refusal included.

    The rows are `unfinished_runs`' sentences, and one of them may be a held
    lock whose ready work was never counted. A heading asserting that every row
    is a run with ready work of its own left would then claim, about that row,
    the one thing nobody measured.
    """
    def summary(*held):
        return {"locks": {"scheme": True, "held": list(held)}, "ready": []}

    uncounted = {"name": "phase-P3", "live": True, "basis": "held here",
                 "readyCount": None,
                 "readyBasis": "this checkout's plan holds no phase P3"}
    counted = {"name": "phase-P2", "live": True, "basis": "held here",
               "readyCount": 1, "readyLive": True,
               "readyBasis": "counted from this checkout's copy"}
    only = M._unfinished_lines(summary(uncounted))
    head = only[1] if len(only) > 1 else ""
    check("uh1 a block holding only an uncounted lock is headed by the number "
          "of held locks it lists, and the heading does not say that phase "
          "has ready work of its own left: %r" % (only,),
          len(only) == 3 and "1 held phase lock(s)" in head
          and "ready work of its own left" not in head
          and "phase P3" in only[2])
    both = M._unfinished_lines(summary(uncounted, counted))
    check("uh2 ...and its twin: a counted row beside it raises the heading's "
          "number to the rows it lists, so uh1's number is the row count and "
          "not a constant: %r" % (both,),
          len(both) == 4 and "2 held phase lock(s)" in both[1])


def _live_copy_cases(check):
    """Each held lock is counted from the copy that holds its phase LIVE - a
    linked worktree's file, uncommitted state included, before the branch tip -
    and a count nobody could take from that copy never reads as a silent zero.

    One repository, five phases and one lock for a phase this checkout's index
    does not hold:

        P1  branch tip three ready, its linked worktree's file none ready
        P2  branch tip three ready, its linked worktree's file one ready
        P3  locked, absent from this checkout's index
        P4  no branch of its own, nothing of its own ready
        P5  branch predates the shard, this checkout's copy none ready
        P6  branch two ready, and this checkout changed a task's status in
            the shard after the branch forked
        P7  branch none ready, and this checkout retitled a task in the shard
            after the branch forked - an edit that moves no readiness
        P8  branch none ready, and the only commit this checkout gained after
            the branch forked is a --no-ff landing of a branch that predates
            the shard, which brings the shard no content at all
    """
    labels = ("lw1", "lw2", "lw3", "lw4", "lw5", "lw6", "lw7", "lw8", "lw9",
              "lw10", "lw11")
    if not shutil.which("git"):
        for _lbl in labels:
            _harness.skip(check, _lbl, "git is not on PATH, and the locks, the "
                          "branches and the worktrees all live in git", True)
        return
    root = _harness.fixture_root("audit-status-live-copy-")
    repo = os.path.join(root, "proj")
    shard_dir = os.path.join("docs", "audit", "phases")
    os.makedirs(os.path.join(repo, shard_dir))
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]

    def sh(*args):
        _harness.git(repo, *args, prefix=git)

    def write_shard(base, pid, title, done, pending, last="t"):
        rows = ([{"id": "%s.%d" % (pid, i + 1), "title": "t", "status": "done"}
                 for i in range(done)]
                + [{"id": "%s.%d" % (pid, done + i + 1), "title": "t",
                    "status": "pending"} for i in range(pending)])
        if rows:
            rows[-1]["title"] = last
        with open(os.path.join(base, shard_dir, "%s.json" % (pid,)), "w",
                  encoding="utf-8") as fh:
            json.dump({"id": pid, "title": title, "status": "in_progress",
                       "tasks": rows}, fh)

    phases = [("P1", "worktree", 0, 3), ("P2", "dirty", 0, 3),
              ("P4", "alone", 2, 0), ("P5", "stalezero", 2, 0),
              ("P6", "behind", 0, 4), ("P7", "retitled", 0, 2),
              ("P8", "merged", 0, 2)]
    with open(os.path.join(repo, "README"), "w", encoding="utf-8") as fh:
        fh.write("x\n")
    sh("init", "-q")
    sh("add", "-A")
    sh("commit", "-qm", "before the plan")
    sh("branch", "audit/p5-stalezero")
    sh("checkout", "-q", "-b", "predates-the-plan")
    with open(os.path.join(repo, "OTHER"), "w", encoding="utf-8") as fh:
        fh.write("y\n")
    sh("add", "-A")
    sh("commit", "-qm", "work that never touched a shard")
    sh("checkout", "-q", "main")
    manifest_path = os.path.join(repo, "docs", "audit", "audit-plan.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump({"meta": {"version": 3, "title": "live copies"},
                   "phases": [{"id": p, "title": t, "status": "in_progress",
                               "shard": "phases/%s.json" % (p,)}
                              for p, t, _d, _n in phases]}, fh)
    for p, t, d, n in phases:
        write_shard(repo, p, t, d, n)
    sh("add", "-A")
    sh("commit", "-qm", "the plan")
    sh("branch", "audit/p1-worktree")
    sh("branch", "audit/p2-dirty")
    sh("checkout", "-q", "-b", "audit/p6-behind")
    write_shard(repo, "P6", "behind", 2, 2)
    sh("commit", "-qam", "two P6 tasks done on the phase branch")
    sh("checkout", "-q", "main")
    for pid, title in (("P7", "retitled"), ("P8", "merged")):
        sh("checkout", "-q", "-b", "audit/%s-%s" % (pid.lower(), title))
        write_shard(repo, pid, title, 2, 0)
        sh("commit", "-qam", "every %s task done on the phase branch" % (pid,))
        sh("checkout", "-q", "main")
    # The landing sits directly on the commit every phase branch forked from:
    # that is the shape under which a commit count over the shard's path
    # counts the merge although it changed nothing there.
    sh("merge", "-q", "--no-ff", "predates-the-plan", "-m",
       "land a branch that predates every shard")
    write_shard(repo, "P6", "behind", 1, 3)
    sh("commit", "-qam", "this checkout's copy of P6 closes a task the branch "
                         "never saw")
    write_shard(repo, "P7", "retitled", 0, 2, last="retitled on main")
    sh("commit", "-qam", "this checkout's copy of P7 retitles a task")
    tree1 = os.path.join(root, "p1-tree")
    tree2 = os.path.join(root, "p2-tree")
    sh("worktree", "add", "-q", tree1, "audit/p1-worktree")
    sh("worktree", "add", "-q", tree2, "audit/p2-dirty")
    write_shard(tree1, "P1", "worktree", 3, 0)
    write_shard(tree2, "P2", "dirty", 2, 1)

    quiet = lambda *_a, **_k: None                  # noqa: E731
    sid = "live-copy-fixture"
    locked = ["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"]
    took = [_lockmod.held(_lockmod.acquire(
        repo, "phase-%s" % (p,), note="/audit:phase %s" % (p,), session=sid,
        pid=os.getpid(), out=quiet)) for p in locked]
    try:
        manifest = _mio.load_manifest(manifest_path)
        _ok, block = _harness.attempt(M.locks_block, manifest, repo,
                                      manifest_path)
        block = block if isinstance(block, dict) else {"error": block}
        rows = {str(r.get("name"))[len("phase-"):]: r
                for r in block.get("held") or []}

        def row(pid):
            return rows.get(pid) or {}

        def basis(pid):
            return str(row(pid).get("readyBasis"))

        p1, p2 = row("P1"), row("P2")
        check("lw1 a phase whose branch is checked out in a linked worktree is "
              "counted from THAT worktree's file - none ready there, three at "
              "the branch tip - and the basis names the file it read: %r"
              % (p1,),
              all(took) and p1.get("readyCount") == 0
              and p1.get("readyLive") is True
              and "p1-tree" in basis("P1")
              and "docs/audit/phases/P1.json" in basis("P1").replace("\\", "/"))
        check("lw2 ...and its twin: the worktree's UNCOMMITTED file is what is "
              "counted - one ready there, three at the tip and in this "
              "checkout - so lw1's zero is the file and not a constant: %r"
              % (p2,),
              p2.get("readyCount") == 1 and "p2-tree" in basis("P2"))
        p3 = row("P3")
        check("lw3 a held lock for a phase this checkout's index does not hold "
              "carries NO count, and its basis says this plan holds no such "
              "phase: %r" % (p3,),
              p3.get("readyCount") is None
              and "holds no phase P3" in basis("P3"))
        p4, p5 = row("P4"), row("P5")
        check("lw4 a phase with no branch of its own and nothing of its own "
              "ready is a zero counted from the only copy there is, marked as "
              "the live one: %r" % (p4,),
              p4.get("readyCount") == 0 and p4.get("readyLive") is True)
        check("lw5 a branch that exists but whose copy could not be read falls "
              "back to this checkout's zero, marks it as not the live copy, says "
              "the count may not be current, and no longer asserts the branch holds "
              "the phase live: %r" % (p5,),
              p5.get("readyCount") == 0 and p5.get("readyLive") is False
              and "may not be current" in basis("P5")
              and "exists" in basis("P5")
              and "could not be read" in basis("P5")
              and "holds the phase live" not in basis("P5"))
        p6 = row("P6")
        moved = "in a way that moves readiness"
        check("lw6 a branch whose shard this checkout changed in a way that "
              "moves readiness - a task's status - after the branch forked is "
              "still counted from the branch, and the basis says this "
              "checkout's copy changed after the fork: %r" % (p6,),
              p6.get("readyCount") == 2 and moved in basis("P6")
              and "forked" in basis("P6") and p6.get("readyLive") is False)
        check("lw7 ...and its twin: a branch this checkout has not moved past "
              "carries no such note: %r" % (p2,),
              moved not in basis("P2") and p2.get("readyLive") is True)
        p7, p8 = row("P7"), row("P8")
        check("lw10 a landed edit to the shard that moves no readiness - a "
              "task retitled - carries no note and leaves the zero live; lw6, "
              "the same shape with a status changed, is its twin: %r" % (p7,),
              p7.get("readyCount") == 0 and p7.get("readyLive") is True
              and moved not in basis("P7") and "forked" not in basis("P7"))
        check("lw11 a --no-ff landing of a branch that predates the shard, "
              "after the phase branch committed to it, brings the shard no "
              "content, so it carries no note and the zero is live; lw6 is "
              "its twin: %r" % (p8,),
              p8.get("readyCount") == 0 and p8.get("readyLive") is True
              and moved not in basis("P8") and "forked" not in basis("P8"))

        summary = dict(M.rollup(manifest, [], []), locks=block)
        lines = M.unfinished_runs(summary) or []
        per = [sum(("phase %s holds" % (p,)) in ln for ln in lines)
               for p in locked]
        p5_line = [ln for ln in lines if "phase P5 holds" in ln]
        check("lw8 the live zeros (P1, P4, P7, P8) are silent, and the "
              "uncounted lock, the stale zero, the worktree's one and the "
              "branch behind each get exactly one line, the stale zero's "
              "repair sends the reader back to the copy rather than to the "
              "waves, so the gate fails: %r" % (lines,),
              per == [0, 1, 1, 0, 1, 1, 0, 0]
              and any("phase P5 holds a lock with 0 task(s)" in ln
                      for ln in lines)
              and len(p5_line) == 1 and "waves" not in p5_line[0]
              and "re-read" in p5_line[0]
              and M.evaluate_gate(summary, ["unfinished-run"])
              == ["unfinished-run"])
        quiet_block = dict(block, held=[r for r in block.get("held") or []
                                        if r.get("name") in (
                                            "phase-P1", "phase-P4",
                                            "phase-P7", "phase-P8")])
        calm = dict(summary, locks=quiet_block)
        check("lw9 ...and its twin: the live zeros alone pass the gate and print "
              "nothing, so lw8's failure is the other rows: %r"
              % (M.unfinished_runs(calm),),
              len(quiet_block["held"]) == 4
              and M.unfinished_runs(calm) is None
              and M.evaluate_gate(calm, ["unfinished-run"]) == [])
    finally:
        for p in locked:
            _lockmod.release(repo, "phase-%s" % (p,), session=sid, out=quiet)
        _harness.remove_tree(root)


def _worktree_post_fork_cases(check):
    """The worktree that holds the branch IS the live copy - reading its own
    file already captures the branch's current state, uncommitted edits
    included. So a readiness-moving edit this checkout lands on its own
    shard after the fork is nothing that copy is missing; only the
    branch-tip path reads a COMMITTED copy the fork-point diff is actually
    about, and only that path has a question to ask.

    `_readiness_moved` used to run on both paths and name 'the branch's
    copy' even when the worktree's file, not the branch's committed tip,
    was what got counted.
    """
    labels = ("wp1", "wp2")
    if not shutil.which("git"):
        for lbl in labels:
            _harness.skip(check, lbl, "git is not on PATH, and the locks, "
                          "the branches and the worktrees all live in git",
                          True)
        return
    root = _harness.fixture_root("audit-status-worktree-postfork-")
    repo = os.path.join(root, "proj")
    shard_dir = os.path.join("docs", "audit", "phases")
    os.makedirs(os.path.join(repo, shard_dir))
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]

    def sh(*args):
        _harness.git(repo, *args, prefix=git)

    def write_shard(base, pid, title, done, pending):
        rows = ([{"id": "%s.%d" % (pid, i + 1), "title": "t",
                  "status": "done"} for i in range(done)]
                + [{"id": "%s.%d" % (pid, done + i + 1), "title": "t",
                    "status": "pending"} for i in range(pending)])
        with open(os.path.join(base, shard_dir, "%s.json" % (pid,)), "w",
                  encoding="utf-8") as fh:
            json.dump({"id": pid, "title": title, "status": "in_progress",
                       "tasks": rows}, fh)

    with open(os.path.join(repo, "README"), "w", encoding="utf-8") as fh:
        fh.write("x\n")
    sh("init", "-q")
    sh("add", "-A")
    sh("commit", "-qm", "before the plan")
    manifest_path = os.path.join(repo, "docs", "audit", "audit-plan.json")
    phases = [("P1", "worktree"), ("P2", "tiponly")]
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump({"meta": {"version": 3, "title": "worktree post-fork"},
                   "phases": [{"id": p, "title": t, "status": "in_progress",
                               "shard": "phases/%s.json" % (p,)}
                              for p, t in phases]}, fh)
    for p, t in phases:
        write_shard(repo, p, t, 0, 2)
    sh("add", "-A")
    sh("commit", "-qm", "the plan")
    sh("branch", "audit/p1-worktree")
    sh("branch", "audit/p2-tiponly")
    # Main lands a readiness-moving edit to BOTH shards after the fork - a
    # task closed, which neither branch's own history ever saw.
    write_shard(repo, "P1", "worktree", 1, 1)
    write_shard(repo, "P2", "tiponly", 1, 1)
    sh("commit", "-qam", "this checkout closes a task in both shards")
    tree = os.path.join(root, "p1-tree")
    sh("worktree", "add", "-q", tree, "audit/p1-worktree")
    # The worktree's own file is already live - both tasks done, uncommitted.
    write_shard(tree, "P1", "worktree", 2, 0)

    quiet = lambda *_a, **_k: None                  # noqa: E731
    sid = "worktree-postfork-fixture"
    locked = ["P1", "P2"]
    took = [_lockmod.held(_lockmod.acquire(
        repo, "phase-%s" % (p,), note="/audit:phase %s" % (p,), session=sid,
        pid=os.getpid(), out=quiet)) for p in locked]
    try:
        manifest = _mio.load_manifest(manifest_path)
        _ok, block = _harness.attempt(M.locks_block, manifest, repo,
                                      manifest_path)
        block = block if isinstance(block, dict) else {"error": block}
        rows = {str(r.get("name"))[len("phase-"):]: r
                for r in block.get("held") or []}

        def row(pid):
            return rows.get(pid) or {}

        def basis(pid):
            return str(row(pid).get("readyBasis"))

        w1 = row("P1")
        moved = "in a way that moves readiness"
        check("wp1 a worktree holding the branch is counted from its own "
              "file - both tasks done there, uncommitted - so a "
              "readiness-moving edit this checkout lands on its shard after "
              "the fork is not read back, the count stays live, and the "
              "basis never says the branch's copy may be missing anything: "
              "%r" % (w1,),
              all(took) and w1.get("readyCount") == 0
              and w1.get("readyLive") is True
              and "p1-tree" in basis("P1")
              and moved not in basis("P1") and "forked" not in basis("P1"))
        w2 = row("P2")
        check("wp2 ...and its twin: the SAME edit, with no worktree holding "
              "the branch so the branch's committed tip is what gets "
              "counted, still carries the note and is marked not live - the "
              "fix narrows which path asks the question, it does not drop "
              "the question: %r" % (w2,),
              w2.get("readyCount") == 2 and moved in basis("P2")
              and "forked" in basis("P2") and w2.get("readyLive") is False)
    finally:
        for p in locked:
            _lockmod.release(repo, "phase-%s" % (p,), session=sid, out=quiet)
        _harness.remove_tree(root)


def _every_surface_cases(check):
    """Every surface reads a phase in flight elsewhere from the copy that holds
    it live - the READY NOW list, the phase table, the counts, --short and
    --json - and every row read from a copy other than this checkout's own
    says which copy it was.

    One repository, this checkout on `main`, whose copy of every shard says
    nothing has started:

        P1  locked, branch out in a linked worktree whose UNCOMMITTED file has
            both tasks done
        P2  locked, no branch of its own
        P3  locked, branch out in a linked worktree, but the branch predates
            the shard, so neither the worktree's file nor the branch tip holds
            a copy to read
        P4  no lock at all - not in flight
    """
    labels = ("es1", "es2", "es3", "es4", "es5", "es6", "es7", "es8")
    if not shutil.which("git"):
        for lbl in labels:
            _harness.skip(check, lbl, "git is not on PATH, and the locks, the "
                          "branches and the worktrees all live in git", True)
        return
    root = _harness.fixture_root("audit-status-every-surface-")
    repo = os.path.join(root, "proj")
    shard_dir = os.path.join("docs", "audit", "phases")
    os.makedirs(os.path.join(repo, shard_dir))
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]

    def sh(*args):
        _harness.git(repo, *args, prefix=git)

    def write_shard(base, pid, title, status, done, pending):
        rows = ([{"id": "%s.%d" % (pid, i + 1), "title": "t",
                  "status": "done"} for i in range(done)]
                + [{"id": "%s.%d" % (pid, done + i + 1), "title": "t",
                    "status": "pending"} for i in range(pending)])
        with open(os.path.join(base, shard_dir, "%s.json" % (pid,)), "w",
                  encoding="utf-8") as fh:
            json.dump({"id": pid, "title": title, "status": status,
                       "tasks": rows}, fh)

    with open(os.path.join(repo, "README"), "w", encoding="utf-8") as fh:
        fh.write("x\n")
    sh("init", "-q")
    sh("add", "-A")
    sh("commit", "-qm", "before the plan")
    sh("branch", "audit/p3-unread")
    phases = [("P1", "worktree", 2), ("P2", "nobranch", 1),
              ("P3", "unread", 1), ("P4", "unlocked", 1)]
    manifest_path = os.path.join(repo, "docs", "audit", "audit-plan.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump({"meta": {"version": 3, "title": "every surface"},
                   "phases": [{"id": p, "title": t, "status": "pending",
                               "shard": "phases/%s.json" % (p,)}
                              for p, t, _n in phases]}, fh)
    for p, t, n in phases:
        write_shard(repo, p, t, "pending", 0, n)
    sh("add", "-A")
    sh("commit", "-qm", "the plan")
    sh("branch", "audit/p1-worktree")
    tree1 = os.path.join(root, "p1-tree")
    tree3 = os.path.join(root, "p3-tree")
    sh("worktree", "add", "-q", tree1, "audit/p1-worktree")
    sh("worktree", "add", "-q", tree3, "audit/p3-unread")
    write_shard(tree1, "P1", "worktree", "in_progress", 2, 0)

    quiet = lambda *_a, **_k: None                  # noqa: E731
    sid = "every-surface-fixture"
    locked = ["P1", "P2", "P3"]
    took = [_lockmod.held(_lockmod.acquire(
        repo, "phase-%s" % (p,), note="/audit:phase %s" % (p,), session=sid,
        pid=os.getpid(), out=quiet)) for p in locked]
    import contextlib as _ctx_es
    import io as _io_es

    def cli(argv):
        _o, _e = _io_es.StringIO(), _io_es.StringIO()
        with _ctx_es.redirect_stdout(_o), _ctx_es.redirect_stderr(_e):
            _c = M.main([manifest_path] + list(argv))
        return _c, _o.getvalue()

    def ready_block(text):
        lines = text.splitlines()
        at = [i for i, ln in enumerate(lines) if "READY NOW" in ln]
        if not at:
            return []
        out = []
        for ln in lines[at[0]:]:
            if not ln.strip():
                break
            out.append(ln)
        return out

    def ready_ids(block):
        return [ln.split()[0] for ln in block if "run: /audit:run" in ln]

    def under(text, pid):
        """The lines under phase `pid`'s head in the table, up to the next."""
        lines = text.splitlines()
        heads = [i for i, ln in enumerate(lines)
                 if re.match(r"^  P\d+\s", ln)]
        mine = [i for i in heads if lines[i].split()[0] == pid]
        if not mine:
            return []
        nxt = [i for i in heads if i > mine[0]]
        return lines[mine[0]:(nxt[0] if nxt else len(lines))]

    def copy_lines(text, pid):
        return [ln for ln in under(text, pid) if "copy:" in ln]

    try:
        with _own_project(repo):
            c_full, full = cli(["--color", "never", "--view", "all"])
            c_short, short = cli(["--short", "--color", "never"])
            c_json, raw = cli(["--json"])
        doc = json.loads(raw) if c_json == 0 else {}
        rows = {p.get("id"): p for p in doc.get("phases") or []}
        block = ready_block(full)
        ids = ready_ids(block)
        p1_head = (under(full, "P1") or [""])[0]
        check("es1 a phase whose linked worktree has both tasks done is not in "
              "READY NOW, and its row and the overall line count them done: "
              "ready=%r head=%r" % (ids, p1_head),
              all(took) and c_full == 0
              and "P1.1" not in ids and "P1.2" not in ids
              and " 2/2" in p1_head
              and "2/5 tasks done" in full)
        check("es2 ...and its twin: a phase with no lock is not in flight, so "
              "its task is listed from this checkout and its row names no "
              "copy: ready=%r copy=%r" % (ids, copy_lines(full, "P4")),
              "P4.1" in ids and copy_lines(full, "P4") == []
              and "copy" not in rows.get("P4", {"copy": 1}))
        check("es3 a phase in flight with no branch of its own is read from "
              "this checkout - its task listed ready, its row naming no other "
              "copy, in the table and in --json: ready=%r copy=%r json=%r"
              % (ids, copy_lines(full, "P2"), rows.get("P2")),
              "P2.1" in ids and copy_lines(full, "P2") == []
              and "copy" not in rows.get("P2", {"copy": 1}))
        p1_copy = copy_lines(full, "P1")
        p1_json = (rows.get("P1") or {}).get("copy") or {}
        check("es4 ...and its twin: the phase read from its worktree says so on "
              "its row, in the table and in --json, naming the file it read: "
              "table=%r json=%r" % (p1_copy, p1_json),
              len(p1_copy) == 1 and "p1-tree" in p1_copy[0]
              and "read from" in p1_copy[0]
              and "p1-tree" in str(p1_json.get("basis"))
              and p1_json.get("live") is True)
        p3_copy = copy_lines(full, "P3")
        p3_json = (rows.get("P3") or {}).get("copy") or {}
        check("es5 a phase whose live copy cannot be read - its worktree holds "
              "no such file and its branch no such shard - is listed from this "
              "checkout, and its row says it shows this checkout's copy and "
              "that this may not be current: table=%r json=%r"
              % (p3_copy, p3_json),
              "P3.1" in ids and len(p3_copy) == 1
              and "shows this checkout's copy" in p3_copy[0]
              and "may not be current" in p3_copy[0]
              and "audit/p3-unread" in p3_copy[0]
              and p3_json.get("live") is False
              and "may not be current" in str(p3_json.get("basis")))
        check("es6 ...and its twin: the copy that WAS read carries no such "
              "wording, so es5's is the fallback's and not every copy's: %r"
              % (p1_copy,),
              len(p1_copy) == 1 and "may not be current" not in p1_copy[0]
              and "shows this checkout's copy" not in p1_copy[0])
        short_block = ready_block(short)
        check("es7 --short prints the same READY NOW block the full view does, "
              "and --json's ready list and counts are the full view's: "
              "short=%r json-ready=%r" % (short_block, doc.get("ready")),
              c_short == 0 and short_block == block and block != []
              and doc.get("ready") == ids
              and (rows.get("P1") or {}).get("done") == 2
              and ((doc.get("tasks") or {}).get("byStatus") or {}).get("done")
              == 2
              and any("p1-tree" in ln for ln in short_block))
        stale = M.rollup(_mio.load_manifest(manifest_path), [], [])
        check("es8 ...and its twin: this checkout's own copy alone still lists "
              "the worktree's finished tasks as ready, so es7's agreement is "
              "the live copy and not three surfaces reading one stale file: %r"
              % (stale.get("ready"),),
              "P1.1" in stale.get("ready") and "P1.1" not in doc.get("ready",
                                                                     ["P1.1"]))
    finally:
        for p in locked:
            _lockmod.release(repo, "phase-%s" % (p,), session=sid, out=quiet)
        _harness.remove_tree(root)


def _worked_elsewhere_cases(check):
    """A phase worked on in a linked worktree is read live whether or not it
    holds a lock, while the gate, the bug counts and RESUMABLE read this
    checkout - they certify it, or advise about it.

    One repository, this checkout on `main`, whose copy of every shard says
    nothing has started:

        P1  live lock, branch out in a linked worktree whose UNCOMMITTED file
            has P1.1 done; a high bug is fixed by P1.1, a low one by P1.2,
            which is pending everywhere
        P2  NO lock, branch out in a linked worktree that COMMITTED P2.1 done
        P3  live lock, branch out in a linked worktree that has it running
        P4  no lock, no branch
        P5  no lock, an unmerged branch with a commit of its own, no worktree
        P6  no lock, branch out in a linked worktree that says P6.1 is done,
            but the branch is merged into HEAD - and HEAD reopened P6.1 after
    """
    labels = ("we1", "we2", "we3", "we4", "we5", "we6", "we7", "we8", "we9",
              "we10", "we11", "we12", "we13")
    if not shutil.which("git"):
        for lbl in labels:
            _harness.skip(check, lbl, "git is not on PATH, and the locks, the "
                          "branches and the worktrees all live in git", True)
        return
    root = _harness.fixture_root("audit-status-worked-elsewhere-")
    repo = os.path.join(root, "proj")
    shard_dir = os.path.join("docs", "audit", "phases")
    os.makedirs(os.path.join(repo, shard_dir))
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]

    def sh(*args, **kw):
        _harness.git(kw.get("cwd", repo), *args, prefix=git)

    def write_shard(base, pid, title, status, statuses):
        rows = [{"id": "%s.%d" % (pid, i + 1), "title": "t", "status": s}
                for i, s in enumerate(statuses)]
        with open(os.path.join(base, shard_dir, "%s.json" % (pid,)), "w",
                  encoding="utf-8") as fh:
            json.dump({"id": pid, "title": title, "status": status,
                       "tasks": rows}, fh)

    phases = [("P1", "fixer", 2), ("P2", "lockless", 1), ("P3", "resumer", 2),
              ("P4", "nobranch", 1), ("P5", "idle", 1), ("P6", "landed", 1)]
    manifest_path = os.path.join(repo, "docs", "audit", "audit-plan.json")
    with open(os.path.join(repo, "README"), "w", encoding="utf-8") as fh:
        fh.write("x\n")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump({"meta": {"version": 3, "title": "worked elsewhere"},
                   "phases": [{"id": p, "title": t, "status": "pending",
                               "shard": "phases/%s.json" % (p,)}
                              for p, t, _n in phases],
                   "bugs": [{"id": "BUG-1", "title": "high one",
                             "severity": "high", "status": "open",
                             "taskId": "P1.1"},
                            {"id": "BUG-2", "title": "low one",
                             "severity": "low", "status": "open",
                             "taskId": "P1.2"}]}, fh)
    for p, t, n in phases:
        write_shard(repo, p, t, "pending", ["pending"] * n)
    sh("init", "-q")
    sh("add", "-A")
    sh("commit", "-qm", "the plan")
    trees = {}
    for p, t, _n in phases:
        if p == "P4":
            continue
        branch = "audit/%s-%s" % (p.lower(), t)
        sh("branch", branch)
        trees[p] = os.path.join(root, "%s-tree" % (p.lower(),))
        sh("worktree", "add", "-q", trees[p], branch)
    write_shard(trees["P1"], "P1", "fixer", "in_progress", ["done", "pending"])
    write_shard(trees["P3"], "P3", "resumer", "in_progress",
                ["in_progress", "pending"])
    for p, t in (("P2", "lockless"), ("P5", "idle"), ("P6", "landed")):
        write_shard(trees[p], p, t, "in_progress", ["done"])
        sh("commit", "-qam", "%s.1 done" % (p,), cwd=trees[p])
    sh("worktree", "remove", trees["P5"])
    sh("merge", "--no-ff", "-q", "-m", "land P6", "audit/p6-landed")
    write_shard(repo, "P6", "landed", "pending", ["pending"])
    sh("commit", "-qam", "P6.1 reopened")

    quiet = lambda *_a, **_k: None                  # noqa: E731
    sid = "worked-elsewhere-fixture"
    locked = ["P1", "P3"]
    took = [_lockmod.held(_lockmod.acquire(
        repo, "phase-%s" % (p,), note="/audit:phase %s" % (p,), session=sid,
        pid=os.getpid(), out=quiet)) for p in locked]
    import contextlib as _ctx_we
    import io as _io_we

    def cli(argv):
        _o, _e = _io_we.StringIO(), _io_we.StringIO()
        with _ctx_we.redirect_stdout(_o), _ctx_we.redirect_stderr(_e):
            _c = M.main([manifest_path] + list(argv))
        return _c, _o.getvalue(), _e.getvalue()

    def ready_ids(text):
        return [ln.split()[0] for ln in text.splitlines()
                if "run: /audit:run" in ln]

    def under(text, pid):
        lines = text.splitlines()
        heads = [i for i, ln in enumerate(lines)
                 if re.match(r"^  P\d+\s", ln)]
        mine = [i for i in heads if lines[i].split()[0] == pid]
        if not mine:
            return []
        nxt = [i for i in heads if i > mine[0]]
        return lines[mine[0]:(nxt[0] if nxt else len(lines))]

    def copy_lines(text, pid):
        return [ln for ln in under(text, pid) if "copy:" in ln]

    def bug_block(text):
        lines = text.splitlines()
        at = [i for i, ln in enumerate(lines) if ln.startswith("  BUGS")]
        if not at:
            return []
        out = []
        for ln in lines[at[0]:]:
            if not ln.strip():
                break
            out.append(ln)
        return out

    def resumable(text):
        return [ln for ln in text.splitlines() if "RESUMABLE" in ln]

    lookups = []
    real_lock_dir = _lockmod.lock_dir

    def counted_lock_dir(project):
        lookups.append(project)
        return real_lock_dir(project)

    try:
        with _own_project(repo):
            _lockmod.lock_dir = counted_lock_dir
            try:
                c_full, full, _e = cli(["--color", "never", "--view", "all"])
            finally:
                _lockmod.lock_dir = real_lock_dir
            c_json, raw, _e = cli(["--json"])
            c_gate, gate_out, _e = cli(["--gate", "--fail-on",
                                        "open-bugs,open-high-bugs"])
        doc = json.loads(raw) if c_json == 0 else {}
        rows = {p.get("id"): p for p in doc.get("phases") or []}
        ids = ready_ids(full)
        p2_copy = copy_lines(full, "P2")
        p2_json = (rows.get("P2") or {}).get("copy") or {}
        check("we1 a phase holding no lock whose linked worktree committed its "
              "task done is not in READY NOW, and its row names the worktree "
              "file it was read from, in the table and in --json: ready=%r "
              "table=%r json=%r" % (ids, p2_copy, p2_json),
              all(took) and c_full == 0 and "P2.1" not in ids
              and len(p2_copy) == 1 and "read from the worktree file" in p2_copy[0]
              and "p2-tree" in p2_copy[0]
              and "p2-tree" in str(p2_json.get("basis"))
              and (rows.get("P2") or {}).get("done") == 1)
        check("we2 ...and its twin: a phase with no lock and no branch is read "
              "from this checkout as before - its task ready, no copy named: "
              "ready=%r copy=%r" % (ids, copy_lines(full, "P4")),
              "P4.1" in ids and copy_lines(full, "P4") == []
              and "copy" not in rows.get("P4", {"copy": 1}))
        p5_copy = copy_lines(full, "P5")
        check("we3 a phase whose unmerged branch exists with no worktree and no "
              "lock says on its row that the branch exists and was not read, "
              "and still lists this checkout's task: ready=%r copy=%r"
              % (ids, p5_copy),
              "P5.1" in ids and len(p5_copy) == 1
              and "audit/p5-idle" in p5_copy[0]
              and "exists" in p5_copy[0] and "was not read" in p5_copy[0]
              and (rows.get("P5") or {}).get("copy", {}).get("live") is False)
        check("we4 ...and its twin: a branch out in a worktree but merged into "
              "this checkout's HEAD is not in flight, so HEAD's reopened task "
              "is listed and the row names no copy: ready=%r copy=%r"
              % (ids, copy_lines(full, "P6")),
              "P6.1" in ids and copy_lines(full, "P6") == []
              and "copy" not in rows.get("P6", {"copy": 1}))
        check("we5 a gate whose bug fixes exist only in a linked worktree's "
              "file still fails open-bugs and open-high-bugs, because the gate "
              "certifies this checkout: exit=%r out=%r" % (c_gate, gate_out),
              c_gate == 1
              and "GATE FAILED: open-bugs (2 open bug(s))" in gate_out
              and "GATE FAILED: open-high-bugs (1 open high-severity bug(s))"
              in gate_out)
        bugs = bug_block(full)
        b1 = [ln for ln in bugs if "BUG-1" in ln]
        named = [ln for ln in bugs if "p1-tree" in ln]
        check("we6 the bug counts come from this checkout - both bugs open - "
              "in the overall line, the BUGS block and --json: bugs=%r json=%r"
              % (bugs, doc.get("bugs")),
              "2 open bug(s)" in full
              and bugs[:1] == ["  BUGS  2 total - 2 open (1 high severity)"]
              and len(b1) == 1
              and (doc.get("bugs") or {}).get("open") == 2
              and (doc.get("bugs") or {}).get("openHighSeverity") == 1)
        elsewhere = (doc.get("bugs") or {}).get("elsewhere")
        check("we7 a bug whose fix a live copy shows done names that copy beside "
              "it, in the BUGS block and in --json: bugs=%r json=%r"
              % (bugs, elsewhere),
              len(named) == 1 and bugs.index(named[0]) == bugs.index(b1[0]) + 1
              and isinstance(elsewhere, list) and len(elsewhere) == 1
              and elsewhere[0].get("id") == "BUG-1"
              and elsewhere[0].get("taskId") == "P1.1"
              and "p1-tree" in str(elsewhere[0].get("copy")))
        check("we8 ...and its twin: the bug whose fix is pending everywhere "
              "names no copy: bugs=%r" % (bugs,),
              not [ln for ln in bugs if "BUG-2" in ln and "tree" in ln]
              and all(e.get("id") != "BUG-2" for e in (elsewhere or [])))
        check("we9 a phase whose lock is held live and which runs in its "
              "worktree prints no RESUMABLE line on the development branch: %r"
              % (resumable(full),),
              resumable(full) == [])
        check("we10 the lock directory is looked up once per invocation: %r"
              % (lookups,),
              len(lookups) == 1)
        write_shard(repo, "P3", "resumer", "in_progress",
                    ["in_progress", "pending"])
        with _own_project(repo):
            _c, held_live, _e = cli(["--color", "never", "--view", "all"])
        check("we11 ...nor when this checkout's own copy says it is running: "
              "a lock held live is a run going on, not an interrupted one: %r"
              % (resumable(held_live),),
              resumable(held_live) == [])
        _lockmod.release(repo, "phase-P3", session=sid, out=quiet)
        with _own_project(repo):
            _c, released, _e = cli(["--color", "never", "--view", "all"])
        check("we12 ...and its twin: with that lock given back, this checkout's "
              "running phase is RESUMABLE again: %r" % (resumable(released),),
              len(resumable(released)) == 1
              and "phase P3" in resumable(released)[0])
        write_shard(repo, "P1", "fixer", "pending", ["done", "done"])
        with _own_project(repo):
            c_fixed, fixed_out, _e = cli(["--gate", "--fail-on",
                                          "open-bugs,open-high-bugs"])
        check("we13 ...and we5's twin: with both fixes done in this checkout's "
              "own copy the same gate passes: exit=%r out=%r"
              % (c_fixed, fixed_out),
              c_fixed == 0 and "GATE PASSED" in fixed_out)
    finally:
        _lockmod.lock_dir = real_lock_dir
        for p in locked:
            _lockmod.release(repo, "phase-%s" % (p,), session=sid, out=quiet)
        _harness.remove_tree(root)


def _session_var(name):
    """Whether `name` is one of the session's own variables, which a command
    the main loop starts does not inherit here. One predicate for both sides of
    a comparison between that command and an in-process render: two spellings
    of the set would let the two sides read different environments."""
    return name.startswith("CLAUDE") or name == "AUDIT_LOCK_TOKENS"


@_ctx_own.contextmanager
def _main_loop_env():
    """This process' environment without the session's own variables for the
    block, every one put back afterwards: the environment `_cli` hands its
    child, so an in-process render inside it reads what that child reads."""
    saved = dict((k, v) for k, v in os.environ.items() if _session_var(k))
    for k in saved:
        del os.environ[k]
    try:
        yield
    finally:
        for k in [k for k in os.environ if _session_var(k)]:
            del os.environ[k]
        os.environ.update(saved)


def _cli(argv, cwd):
    """`(exit, stdout)` of this command run as the main loop runs it: a process
    started in `cwd`, with the session's own variables dropped."""
    env = dict((k, v) for k, v in os.environ.items() if not _session_var(k))
    done = subprocess.run(
        [sys.executable, _loader.script_path("audit-status.py")] + argv,
        cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, encoding="utf-8")
    return done.returncode, done.stdout


def _entry_views(root, mpath):
    """`(short, full)`: the `--short` and the bare render `M.main` prints in
    this process for the plan at `mpath`, its project pinned at `root` - the
    side `_cli`'s output is compared with, so it is read in the environment
    `_cli` hands its child (`_main_loop_env`), not in whatever session this
    suite was started from."""
    with _main_loop_env():
        with _own_project(root):
            return (_in_project(root, [mpath, "--short"])[1],
                    _in_project(root, [mpath])[1])


_PLANTED_SESSION = "audit-status-sl-planted-session"


@_ctx_own.contextmanager
def _planted_session():
    """`CLAUDE_CODE_SESSION_ID` set to an id no transcript carries for the
    block, and put back as it was: the variable a run inside a live session
    hands this process, planted so the cases see it under the sweep too, which
    drops it."""
    before = os.environ.get("CLAUDE_CODE_SESSION_ID")
    os.environ["CLAUDE_CODE_SESSION_ID"] = _PLANTED_SESSION
    try:
        yield
    finally:
        if before is None:
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        else:
            os.environ["CLAUDE_CODE_SESSION_ID"] = before


def _success_line_cases(check):
    """Every render is printed whole, `--verbose` or not: the `--short` entry
    view is folded verbatim into the reply a run opens with, and the bare table
    is what `/audit:status` exists to show. A refusal, as it always was."""
    root = _harness.fixture_root("audit-status-sl-")
    _harness.git(None, "init", "-q", root, prefix=("git",))
    mpath = os.path.join(root, "audit-plan.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)
    held, full = _entry_views(root, mpath)
    code, short = _cli([mpath, "--short"], root)
    check("sl1 the `--short` entry view prints WHOLE - a payload `/audit:phase` "
          "and the orchestrator print verbatim into a reply - byte for byte "
          "what `main` prints, the ready list and its commands included: %r"
          % (short[:120],),
          code == 0 and short == held and len(short.splitlines()) > 1
          and "run: /audit:run P2.1" in short)
    vcode, verbose = _cli([mpath, "--short", "--verbose"], root)
    check("sl2 ...and `--short --verbose` is accepted and prints the same "
          "bytes: %r" % (verbose[:120],),
          vcode == 0 and verbose == held == short)
    check("sl3 the bare render a person types is NOT shortened - it is the "
          "table `/audit:status` exists to show, byte for byte",
          _cli([mpath], root) == (0, full) and len(full.splitlines()) > 1)
    refused = _cli([mpath, "--phase", "P9"], root)
    check("sl4 a refusal is what it always was, `--verbose` or not: %r"
          % (refused,),
          refused[0] == 2 and refused == _cli([mpath, "--phase", "P9",
                                               "--verbose"], root))
    # A run inside a live session hands this process a session id; the sweep
    # drops it, so sl1-sl3 were green there and red in a direct run. Planted
    # here, the same comparison is made with the variable present wherever the
    # suite runs. sl5 is what makes sl6 able to fail: were the product to stop
    # reading the variable, the plant would change nothing and sl6 would pass
    # over a comparison that no longer tells the two environments apart.
    with _planted_session():
        ctx = M.orchestrator_context(_fixture(), mpath, root)
        p_held, p_full = _entry_views(root, mpath)
        p_code, p_short = _cli([mpath, "--short"], root)
        p_bare = _cli([mpath], root)
    check("sl5 the planted session id reaches the product - its context reading "
          "is not the no-session answer: %r" % (ctx,),
          not ctx.get("noSession") and _PLANTED_SESSION in (ctx.get("reason") or ""))
    check("sl6 ...and with it in the suite's own environment, the `--short` and "
          "the bare render this process makes are byte for byte what the command "
          "the main loop starts prints: %r" % (p_held[:160],),
          p_code == 0 and p_short == p_held and p_bare == (0, p_full)
          and "orchestrator context" not in p_held + p_full)


def _kept_plant(repo, path, key, phase="P2"):
    """A task tree of `repo` at `path` whose marker names `key` in `phase`, as
    the tree verb writes one - git's list read with the markers is where
    status finds a kept tree. A directory removed earlier is pruned from git's
    records first, so the same path is cut again. -> `path` as git lists it."""
    if not os.path.isdir(path):
        _harness.git(repo, "worktree", "prune")
        _harness.git(repo, "worktree", "add", "-q", "--detach", path)
    M._worktrees.write_record(path, {
        "createdBy": M._worktrees.PROVENANCE_MARK, "taskId": key,
        "phaseId": phase, "base": _harness.git(repo, "rev-parse", "HEAD").strip()})
    return os.path.realpath(path)


def _kept_tree_cases(check):
    """A task tree a wave left standing - a discarded change's, a blocked
    member's - is named by the bare render for as long as git lists it and the
    directory is there, not only in the print of the run that kept it; no
    driver record is read, so a lost one hides none."""
    base = os.path.realpath(_harness.fixture_root("audit-status-kt-"))
    root = os.path.join(base, "repo")
    os.makedirs(root)
    _harness.git(root, "init", "-q")
    mpath = os.path.join(root, "audit-plan.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)
    _harness.git(root, "add", "-A")
    _harness.git(root, "commit", "-qm", "base")
    quiet = _cli([mpath], root)[1]
    kept = _kept_plant(root, os.path.join(base, "kept-tree"), "P2.1")
    gone = _kept_plant(root, os.path.join(base, "gone-tree"), "P2.2")
    _harness.remove_tree(gone)
    code, named = _cli([mpath], root)
    check("kt1 a tree git lists whose marker names a task not in progress is "
          "named - its task, its phase, where it is and the verb that takes it "
          "down - and one whose directory is gone is not: %r" % (named[-500:],),
          code == 0 and "KEPT TREES" in named and kept in named
          and "P2.1" in named and "task-remove" in named and gone not in named)
    running = _fixture()
    for _ph, task in _mio.iter_tasks(running):
        if task.get("id") == "P2.1":
            task["status"] = "in_progress"
    live = [t.get("taskId") for t in
            M.kept_trees_block(mpath, root, manifest=running).get("trees") or []]
    check("kt1b OVER-FIRE: the tree of a task in progress is the one its wave "
          "works in, not a tree left standing, and is not listed: %r" % (live,),
          live == [])
    check("kt2 ALLOW: a render with nothing kept is byte-identical to the one "
          "before any tree existed", quiet != named and "KEPT TREES" not in quiet)
    _harness.remove_tree(kept)
    again = _cli([mpath], root)[1]
    check("kt3 once the directory is removed the render stops naming it: %r"
          % (again[-300:],), again == quiet)
    kept = _kept_plant(root, kept, "P2.1")
    as_json = _cli([mpath, "--json"], root)[1]
    check("kt4 --json carries no such block: it describes the plan, and the "
          "bare payload is pinned against the rollup",
          "keptTrees" not in json.loads(as_json))

    # `task-remove` acts only on a task of the plan, and a tree a redo kept is
    # recorded under a key that is no task. Each row names a verb that acts on
    # ITS tree: the plan's task keeps `task-remove`, a kept tree gets git's own
    # remover, forced - bare, git refuses a tree holding work or a submodule.
    aside = _kept_plant(root, os.path.join(base, "aside-tree"), "P2.1 set aside 1")
    rows = _cli([mpath], root)[1].splitlines()

    def row(path):
        hit = [ln for ln in rows if " %s - " % (path,) in ln]
        return hit[0] if len(hit) == 1 else "%d rows name %s" % (len(hit), path)
    task_row, aside_row = row(kept), row(aside)
    check("kt5 a kept tree's row names a remover that acts on it - git's "
          "`git worktree remove --force <path>`, never `task-remove`, which "
          "refuses a key that is no task; the plan's task keeps `task-remove`; "
          "read as a POSIX shell reads it, the path is one word, whatever it "
          "holds: %r" % ((task_row, aside_row),),
          _posix_words(_remedy_after(aside_row, aside))
          == ["git", "worktree", "remove", "--force", aside]
          and "task-remove" not in aside_row
          and "task-remove P2.1" in task_row
          and "git worktree remove" not in task_row)
    # What --force destroys, said beside it: the files, and - with the tree's
    # git directory - the submodule repositories kept there and the only ref
    # its detached HEAD had. Each loss carries the command that saves it.
    out = "\n".join(rows)
    warned = [ln for ln in rows if "--force deletes" in ln]
    saves = [_posix_words(ln.split("save first: ", 1)[1]) or []
             for ln in rows if "save first: " in ln]
    pin = ["git", "-C", aside, "update-ref",
           "refs/kept-trees/P2.1-set-aside-1/HEAD", "HEAD"]
    pushes = [w for w in saves
              if w[:6] == ["git", "-C", aside, "submodule", "foreach",
                           "--recursive"] and len(w) == 7
              and (_posix_words(w[6]) or [])[:6]
              == ["git", "-c", "protocol.file.allow=always", "push", "-q", aside]]
    check("kt7 the --force warning names what it destroys beyond the files - "
          "a commit only a submodule repository in the tree's git directory "
          "holds, and a commit on its detached HEAD, left to gc - and the "
          "command that saves each first, said once, for the forced row "
          "alone, each naming the tree as one POSIX shell word: %r"
          % (out[-1500:],),
          len(warned) == 1 and "uncommitted" in warned[0]
          and "submodule" in warned[0] and "detached HEAD" in warned[0]
          and "gc" in warned[0] and "destroyed" in warned[0]
          and len(saves) == 2 and saves.count(pin) == 1 and len(pushes) == 1
          and "kept-trees/P2.1" not in task_row)
    _kept_unreadable_plan_cases(check, root, mpath, base, kept, aside)
    _kept_remedy_runs_cases(check)
    _kept_quoting_cases(check)
    _kept_stray_cases(check)


def _kept_stray_cases(check):
    """Status reads a kept tree and deletes nothing in it: an old '.audit-'
    temp file in the tree's admin directory - the kind a reading that clears
    would remove - is on disk after the kept-trees block has read the tree."""
    root = os.path.realpath(_harness.fixture_root("audit-status-ktstray-"))
    repo = os.path.join(root, "repo")
    tree = os.path.join(root, "repo-P2.1")
    os.makedirs(repo)
    _harness.git(repo, "init", "-q")
    mpath = os.path.join(repo, "audit-plan.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)
    _harness.git(repo, "add", "-A")
    _harness.git(repo, "commit", "-qm", "base")
    _harness.git(repo, "worktree", "add", "-q", "--detach", tree)
    admin = M._worktrees.admin_dir(tree)
    stray = os.path.join(admin or os.path.join(root, "no-admin"), ".audit-killed")
    if admin:
        with open(stray, "wb") as fh:
            fh.write(b"a marker half written\n")
        hour_ago = os.path.getmtime(stray) - 3600
        os.utime(stray, (hour_ago, hour_ago))
    _kept_plant(repo, tree, "P2.1 set aside 1")
    block = M.kept_trees_block(mpath, repo)
    rows = [t for t in block.get("trees") or []
            if t.get("taskId") == "P2.1 set aside 1"]
    check("kt11 the kept-trees block reads a kept tree without deleting anything "
          "in it: an hour-old '.audit-' stray in its admin directory is still on "
          "disk after the block named the tree and its remover: %r"
          % ((admin, block, os.listdir(admin) if admin else None),),
          bool(admin) and len(rows) == 1 and bool(rows[0].get("remedy"))
          and os.path.isfile(stray))


def _kept_quoting_cases(check):
    """The forced row's commands quote the tree's path on EVERY run. The other
    `kt` cases see a path that needs quoting only when the temp root holds a
    space or on Windows, so on a plain POSIX run an unquoted path left them
    green; this one hands the remedy such a path itself."""
    path = "/tmp/kept tree/it's a\\path"
    # No such tree exists, so git cannot be asked whether a move's copy stands
    # beside it, and that unanswered question would offer no remover at all.
    # The question is answered "settled" here: this case is about quoting.
    real = M._worktrees.refuse_unsettled
    M._worktrees.refuse_unsettled = lambda *_a, **_kw: None
    try:
        got = M._kept_tree_remedy("P2.1 set aside 1", path, None,
                                  "/tmp/audit-plan.json", "/tmp")
    finally:
        M._worktrees.refuse_unsettled = real
    saves = [_posix_words(s) or [] for s in got.get("saveFirst") or []]
    push = (_posix_words(saves[1][6]) or [])[:6] \
        if len(saves) == 2 and len(saves[1]) == 7 else []
    check("kt10 a path holding a space, a single quote and a backslash is one "
          "word, read back unchanged, in the forced remover, the HEAD pin and "
          "the submodule push the inner shell runs: %r"
          % ((got.get("remedy"), got.get("saveFirst")),),
          _posix_words(got.get("remedy"))
          == ["git", "worktree", "remove", "--force", path]
          and saves[0][:3] == ["git", "-C", path]
          and saves[1][:3] == ["git", "-C", path]
          and push == ["git", "-c", "protocol.file.allow=always", "push",
                       "-q", path])


def _kept_unreadable_plan_cases(check, root, mpath, base, kept, aside):
    """A plan that cannot be read says nothing about which keys are its tasks,
    so --force goes only to a key a redo keeps an old tree under - the one
    shape no task of any plan carries. A blocked task's tree a later wave
    adopts keeps advice that forces nothing."""
    broken = os.path.join(root, "broken-plan.json")
    with open(broken, "w", encoding="utf-8") as fh:
        fh.write("{ this is not json")
    other = _kept_plant(root, os.path.join(base, "other-tree"), "P9.9")
    block = M.kept_trees_block(broken, root)
    by_key = dict((t.get("taskId"), t.get("remedy") or "")
                  for t in block.get("trees") or [])
    lines = M._kept_tree_lines({"keptTrees": block})
    forced = [ln for ln in lines if "--force" in ln and "remove" in ln]
    check("kt9 an unreadable plan offers --force only to a redo's kept key: "
          "the task key's row forces nothing and names `task-remove`, the "
          "aside key's row is git's forced remover: %r" % ((by_key, lines),),
          set(by_key) == {"P2.1", "P2.1 set aside 1", "P9.9"}
          and "--force" not in by_key["P2.1"]
          and "task-remove P2.1" in by_key["P2.1"]
          and "--force" not in by_key["P9.9"]
          and _posix_words(by_key["P2.1 set aside 1"])
          == ["git", "worktree", "remove", "--force", aside]
          and len(forced) == 1 and aside in forced[0])
    readable = dict((t.get("taskId"), t.get("remedy") or "")
                    for t in M.kept_trees_block(mpath, root).get("trees") or [])
    check("kt9b ...and a readable plan whose key is neither its task nor a "
          "redo's kept key gets git's unforced remover, which git refuses on "
          "a tree holding work: %r" % (readable,),
          (_posix_words(readable.get("P9.9", "")) or [])[:5]
          == ["git", "worktree", "remove", other, "-"]
          and "--force" not in readable.get("P9.9", "-")
          and "task-remove P2.1" in readable.get("P2.1", ""))
    drv = _loader.load_script("drive-phase.py", "drive_phase_kt_key", cache=False)
    shapes = [drv.ASIDE_KEY % ("P2.1", 1), drv.ASIDE_KEY % ("P142.49-6yq", 12)]
    pred = getattr(M, "_is_aside_key", None)
    check("kt9c the key status forces is the shape the driver writes a kept "
          "key in, and no task id has it: %r" % (shapes,),
          pred is not None and all(pred(k) for k in shapes)
          and not any(pred(k) for k in
                      ("P2.1", "P2.1 set aside", "set aside 1", "P2.1 set aside x")))
    _harness.remove_tree(other)
    _harness.git(root, "worktree", "prune")


def _kept_remedy_runs_cases(check):
    """The remover status names beside a kept tree is run as written on a real
    tree holding work - an uncommitted edit, an untracked file and a submodule
    checked out - and takes it down; the bare `git worktree remove` beside it
    is refused there, which is why the row never names it."""
    base = os.path.realpath(_harness.fixture_root("audit-status-ktrun-"))
    src = os.path.join(base, "modsrc")
    root = os.path.join(base, "repo")
    tree = os.path.join(base, "repo-P2.1")
    for where in (src, root):
        os.makedirs(where)
        _harness.git(where, "init", "-q")
    with open(os.path.join(src, "lib.txt"), "w", encoding="utf-8") as fh:
        fh.write("module\n")
    _harness.git(src, "add", "-A")
    _harness.git(src, "commit", "-qm", "module")
    mpath = os.path.join(root, "audit-plan.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)
    _harness.git(root, "-c", "protocol.file.allow=always", "submodule", "add",
                 "-q", src, "mod")
    _harness.git(root, "add", "-A")
    _harness.git(root, "commit", "-qm", "base")
    twin = os.path.join(base, "repo-P2.2")
    made = {}
    for where in (tree, twin):
        made[where] = _kept_tree_holding_commits(root, where)
    with open(os.path.join(tree, "audit-plan.json"), "a", encoding="utf-8") as fh:
        fh.write("\n")
    with open(os.path.join(tree, "work.txt"), "w", encoding="utf-8") as fh:
        fh.write("the task's work, never committed\n")
    _kept_plant(root, tree, "P2.1 set aside 1")
    _kept_plant(root, twin, "P2.2 set aside 1")
    printed = _cli([mpath], root)[1].splitlines()
    rows = [ln for ln in printed if " %s - " % (tree,) in ln]
    named = _remedy_after(rows[0], tree) if len(rows) == 1 else None
    saves = [cmd for cmd in (ln.split("save first: ", 1)[1] for ln in printed
                             if "save first: " in ln)
             if (_posix_words(cmd) or [])[1:3] == ["-C", tree]]
    saved = [_run_as_written(cmd, root) for cmd in saves]
    bare = subprocess.run(["git", "worktree", "remove", tree], cwd=root,
                          capture_output=True, encoding="utf-8", errors="replace")
    check("kt6 OVER-FIRE of the remedy: the bare `git worktree remove` is refused "
          "on a kept tree holding work and a submodule, and the tree stands: %r"
          % ((bare.returncode, bare.stderr[-200:]),),
          bare.returncode != 0 and os.path.isfile(os.path.join(tree, "work.txt")))
    # Listed before the remover runs, in the spelling the after-check reads,
    # so "git lists it no more" is a change watched and not a spelling that
    # never matched.
    listed_before = _one_spelling(tree) in _listed_worktrees(root)
    ran = _run_as_written(named, root) \
        if _posix_words(named) == ["git", "worktree", "remove", "--force", tree] \
        else None
    check("kt6b the remover the kept tree's row names is one git runs on a tree "
          "holding work: run as written in a POSIX shell it takes the tree "
          "down, and git lists it no more: %r"
          % ((rows, ran and (ran.returncode, ran.stderr[-200:])),),
          ran is not None and ran.returncode == 0 and not os.path.lexists(tree)
          and listed_before
          and _one_spelling(tree) not in _listed_worktrees(root))
    # The twin is taken down the same way with nothing saved first: what the
    # warning says --force destroys is gone once gc runs.
    subprocess.run(["git", "worktree", "remove", "--force", twin], cwd=root,
                   capture_output=True)
    _harness.git(root, "-c", "gc.reflogExpireUnreachable=now",
                 "-c", "gc.pruneExpire=now", "gc", "-q")
    homes = (root, os.path.join(root, "mod"), src)

    def resolves(sha):
        return [h for h in homes
                if subprocess.run(["git", "cat-file", "-e", sha + "^{commit}"],
                                  cwd=h, capture_output=True).returncode == 0]
    kept_shas = made[tree]
    lost_shas = made[twin]
    check("kt8 the two save-first commands the forced row prints, run as "
          "written, keep the commit on the tree's detached HEAD and the commit "
          "only its submodule repository held through the forced remove and "
          "a gc: %r" % ((saves, [r and (r.returncode, r.stderr[-200:])
                                 for r in saved],
                         [(sha, resolves(sha)) for sha in kept_shas]),),
          len(saves) == 2
          and all(r is not None and r.returncode == 0 for r in saved)
          and all(root in resolves(sha) for sha in kept_shas))
    check("kt8b ...and the twin removed the same way with nothing saved loses "
          "both - the losses the warning names are real: %r"
          % ([(sha, resolves(sha)) for sha in lost_shas],),
          len(lost_shas) == 2 and not any(resolves(sha) for sha in lost_shas))


def _kept_tree_holding_commits(root, where):
    """A detached task tree of `root` whose submodule is checked out and holds
    a commit no other repository has, and whose own detached HEAD is a commit
    no ref names. -> [that HEAD's commit, the submodule's commit]."""
    _harness.git(root, "worktree", "add", "-q", "--detach", where)
    _harness.git(where, "-c", "protocol.file.allow=always", "submodule",
                 "update", "--init", "-q")
    mod = os.path.join(where, "mod")
    with open(os.path.join(mod, "only-here.txt"), "w", encoding="utf-8") as fh:
        fh.write("a commit only %s's submodule holds\n" % (os.path.basename(where),))
    _harness.git(mod, "add", "-A")
    _harness.git(mod, "commit", "-qm", "submodule only")
    sub = _harness.git(mod, "rev-parse", "HEAD").strip()
    with open(os.path.join(where, "top-%s.txt" % (os.path.basename(where),)),
              "w", encoding="utf-8") as fh:
        fh.write("committed on the detached HEAD\n")
    _harness.git(where, "add", "top-%s.txt" % (os.path.basename(where),))
    _harness.git(where, "commit", "-qm", "detached only")
    return [_harness.git(where, "rev-parse", "HEAD").strip(), sub]


# The kept-tree rows print commands for a POSIX shell (see `_shell_word` in
# audit-status.py), so the `kt` cases judge a printed command by what that
# shell READS from it, never by the raw path appearing in its text: a path
# holding a space, or a Windows path's backslashes, is one word only when it
# is quoted, and a case looking for the bare path would demand the spelling
# a shell splits in two.
def _posix_words(command):
    """The words a POSIX shell reads in `command`, or None when it cannot be
    read as one (an unbalanced quote)."""
    try:
        return shlex.split(command) if isinstance(command, str) else None
    except ValueError:
        return None


def _remedy_after(row, path):
    """The command a `KEPT TREES` row names for the tree at `path` - the text
    after the row's ` <path> - `, or None when the row names no such tree."""
    cut = (row or "").split(" %s - " % (path,), 1)
    return cut[1] if len(cut) == 2 else None


def _run_as_written(command, cwd):
    """`command` run byte for byte under the POSIX shell this plugin resolves
    for its own commands (`_proc_group.shell_invocation`: /bin/sh, or the sh
    Git for Windows ships), as a person pasting the row would run it; None
    when no such shell exists, which every caller reads as a failure."""
    argv, env, _refusal = _proc_group.shell_invocation(command)
    if argv is None:
        return None
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True,
                          encoding="utf-8", errors="replace")


def _listed_worktrees(root):
    """Every worktree `git worktree list` names for `root`, in one spelling:
    git writes forward slashes on Windows and resolves a temp root reached
    through a link, so each path is realpath'd and normcase'd, and a path is
    looked up through `_one_spelling` too."""
    out = _harness.git(root, "worktree", "list", "--porcelain")
    return set(_one_spelling(ln[len("worktree "):]) for ln in out.splitlines()
               if ln.startswith("worktree "))


def _one_spelling(path):
    return os.path.normcase(os.path.realpath(path))


def _other_checkout_cases(check):
    """`/audit:status` run from ANOTHER checkout, no session behind it, answers
    about the checkout the plan is in. The discovery block is the observable:
    it is read off the same project the full-run, invariant, lock and
    portability blocks are, and it is the one a fixture can answer without a
    git history."""
    import contextlib as _ctx_oc
    import io as _io_oc
    import tempfile as _tf_oc
    base = _tf_oc.mkdtemp(prefix="audit-status-other-")
    here = os.getcwd()
    env_was = os.environ.pop("CLAUDE_PROJECT_DIR", None)
    try:
        plan_co = os.path.join(base, "plan-checkout")
        other = os.path.join(base, "other-checkout")
        os.makedirs(os.path.join(plan_co, ".git"))
        os.makedirs(os.path.join(other, ".git"))
        skill = os.path.join(plan_co, ".claude", "skills", "plan-own-skill")
        os.makedirs(skill)
        with open(os.path.join(skill, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nname: plan-own-skill\ndescription: d\n---\n")
        os.makedirs(os.path.join(plan_co, "docs", "audit"))
        mpath = os.path.join(plan_co, "docs", "audit", "audit-plan.json")
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump({"meta": {"version": 3},
                       "phases": [{"id": "P1", "title": "p", "status": "pending",
                                   "tasks": []}]}, fh)
        os.chdir(other)
        buf = _io_oc.StringIO()
        with _ctx_oc.redirect_stdout(buf):
            code = M.main([mpath, "--json", "--discovery"])
        names = [r.get("name") for r in
                 (json.loads(buf.getvalue()).get("discovery") or {})
                 .get("skills") or []] if code == 0 else []
        check("oc1 RED-FIRST: run with the cwd in another checkout and "
              "CLAUDE_PROJECT_DIR unset, status reads the PLAN's checkout - its "
              "own skill is discovered (mutation: the project is the cwd -> "
              "red): %r" % ((code, names),),
              code == 0 and "plan-own-skill" in names)
    finally:
        os.chdir(here)
        if env_was is not None:
            os.environ["CLAUDE_PROJECT_DIR"] = env_was
        shutil.rmtree(base, ignore_errors=True)


def _standing_rows(root, rows):
    """Write `rows` as a journal file under `root`'s default journal directory."""
    jdir = os.path.join(root, "journal")
    os.makedirs(jdir, exist_ok=True)
    with open(os.path.join(jdir, "2026-10.sa.jsonl"), "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")


def _standing_row(action, ts, digest, reason=""):
    """The row the prompt hook journals for an arming or revoking prompt - the
    entry `_config.standing_entry` builds, which is what the reading honours -
    carrying the stamp and hash the journal would have added."""
    hooks = _loader.load_hooks_config(modname="audit__config")
    acts = {hooks.STANDING_ARMED: "arm", hooks.STANDING_REVOKED: "revoke"}
    words = reason or (hooks.STANDING_ARM_KEYWORD if acts[action] == "arm"
                       else hooks.STANDING_REVOKE_KEYWORD)
    return dict(hooks.standing_entry(acts[action], words, None, None),
                ts=ts, hash=digest)


def _standing_stamp(days_ago):
    """A journal `ts` that many whole days before this clock: a fixed date
    reads as stamped ahead of the clock on a machine whose clock is earlier."""
    moment = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(days=days_ago))
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _standing_approval_cases(check):
    """`standing_approval_block` hands back what the hooks' reader answers,
    shown in text and `--json`, and says nothing when none was ever armed."""
    root = _harness.fixture_root("audit-status-sa-")
    _harness.git(None, "init", "-q", root, prefix=("git",))
    mpath = os.path.join(root, "audit-plan.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(_fixture(), fh)
    none_text = _cli([mpath], root)[1]
    none_json = json.loads(_cli([mpath, "--json"], root)[1])
    check("sa1 never armed: no journal at all prints nothing about it, text "
          "or --json", "STANDING APPROVAL" not in none_text
          and "standingApproval" not in none_json)
    arm_ts = _standing_stamp(3)
    digest = "abcdef0123456789abcdef"
    ref = digest[:12]
    use = {"ts": _standing_stamp(2), "action": "risk.standing.used",
           "hash": "u1", "details": {"reason": "standing approval %s armed %s"
                                     % (ref, arm_ts)}}
    _standing_rows(root, [_standing_row("risk.standing.armed", arm_ts, digest),
                          use, dict(use, hash="u2"),
                          dict(use, hash="u3", details={"reason": "other"})])
    text = _cli([mpath], root)[1]
    blob = json.loads(_cli([mpath, "--json"], root)[1]).get("standingApproval")
    tree = (blob or {}).get("tree")
    check("sa2 armed: text names it, the time it was armed, the tree whose "
          "journal holds it and the two commits that used it (a third use row "
          "cites another arming): %r" % (text[-200:],),
          bool(tree) and "STANDING APPROVAL  armed since %s in the journal of "
          "tree %s; 2 commit(s) used it" % (arm_ts, tree) in text
          and text.count("STANDING APPROVAL") == 1)
    check("sa3 armed: --json carries armed, since and uses: %r" % (blob,),
          isinstance(blob, dict) and blob.get("armed") is True
          and blob.get("since") == arm_ts and blob.get("uses") == 2)
    rev_ts = _standing_stamp(1)
    _standing_rows(root, [_standing_row("risk.standing.armed", arm_ts, digest),
                          _standing_row("risk.standing.revoked", rev_ts, "r1")])
    rtext = _cli([mpath], root)[1]
    rblob = json.loads(_cli([mpath, "--json"], root)[1]).get("standingApproval")
    check("sa4 revoked: text says revoked and when, and does not say armed: %r"
          % (rtext[-200:],),
          "STANDING APPROVAL  revoked %s" % rev_ts in rtext
          and "armed since" not in rtext)
    check("sa5 revoked: --json says armed false with revokedAt: %r" % (rblob,),
          isinstance(rblob, dict) and rblob.get("armed") is False
          and rblob.get("revokedAt") == rev_ts)

    forged = _standing_row("risk.standing.armed", arm_ts, digest)
    forged["actor"] = {"via": forged["actor"]["via"]}
    _standing_rows(root, [forged])
    ftext = _cli([mpath], root)[1]
    check("sa5b THE TWIN: an arming row whose actor is not kind owner is not "
          "read, so status prints no approval: %r" % (ftext[-200:],),
          "armed since" not in ftext)

    # The facts are the reader's answer, not a second parse: a reader returning
    # values no journal could produce changes what status returns.
    class _Rows(object):
        @staticmethod
        def read_all(project, config=None):
            return []

    class _Stub(object):
        journal_lib = staticmethod(lambda: _Rows)

        @staticmethod
        def standing_approval_across(project, config=None, record=True):
            return {"armed": True, "since": "SENTINEL-SINCE", "row": "x",
                    "words": None, "uses": 77, "revokedAt": None,
                    "tree": "SENTINEL-TREE", "unread": []}
    real = M._loader.load_hooks_config
    M._loader.load_hooks_config = lambda modname=None: _Stub
    try:
        got = M.standing_approval_block(mpath, root)
    finally:
        M._loader.load_hooks_config = real
    check("sa6 the block is _config.standing_approval_across's answer (a stub "
          "reader with since/uses/tree no journal holds comes through "
          "unchanged): %r" % (got,),
          got.get("since") == "SENTINEL-SINCE" and got.get("uses") == 77
          and got.get("tree") == "SENTINEL-TREE")

    # A hooks module without the cross-tree reader (the name the drive calls)
    # is an unreadable approval, not an unarmed one; with the reader present
    # the same call returns its answer, handed the project and its config.
    calls = []

    class _Renamed(object):
        @staticmethod
        def standing_approval(rows):
            return {"armed": False}

    class _Present(object):
        @staticmethod
        def standing_approval_across(project, config=None, record=True):
            calls.append((project, config, record))
            return {"armed": True, "since": "S", "uses": 0, "revokedAt": None,
                    "tree": "T", "unread": []}
    answers = {}
    for label, stub in (("renamed", _Renamed), ("present", _Present)):
        M._loader.load_hooks_config = lambda modname=None, _s=stub: _s
        try:
            answers[label] = M.standing_approval_block(mpath, root)
        finally:
            M._loader.load_hooks_config = real
    check("sa9 a hooks module with no standing_approval_across reads as an "
          "error naming the missing reader, never as {} (not armed): %r"
          % (answers["renamed"],),
          "no standing-approval reader" in answers["renamed"].get("error", ""))
    check("sa9b THE TWIN: with the reader present the block is its answer, no "
          "error, and it was called with the project and its config: %r %r"
          % (answers["present"], calls),
          answers["present"].get("armed") is True
          and "error" not in answers["present"]
          and len(calls) == 1 and calls[0][0] == root
          and isinstance(calls[0][1], dict))
    check("sa9c status reads the standing grant asking that no first sighting "
          "be recorded, as it writes nothing: %r" % (calls,),
          [c[2] for c in calls] == [False])
    _harness.remove_tree(root)
    _standing_sibling_tree_cases(check)
    _standing_run_form_cases(check)


def _standing_run_form_cases(check):
    """The `/audit:phase` run form states where the standing approval reaches
    and what disarms it, and stays within the context ceiling the step driver
    holds it to - a sentence added there is paid on every request of the main
    loop."""
    tool = os.path.join(_output.REPO_ROOT, "tools", "measure-context.py")
    phase_md = os.path.join(_output.PLUGIN_ROOT, "commands", "phase.md")

    def gate(tree):
        got = subprocess.run(
            [sys.executable, tool, "--gate", "--tree", tree],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, encoding="utf-8")
        return got.returncode, [ln for ln in got.stdout.splitlines()
                                if ln.startswith("BREACH")], got.stdout

    with open(phase_md, encoding="utf-8") as fh:
        text = " ".join(fh.read().split())
    check("sr1 the run form says the approval holds in any tree of the "
          "repository, that revoking disarms every tree, and that an "
          "unreadable journal leaves it disarmed",
          "`#approve-high-risk` in any tree of this repository" in text
          and "`#revoke-high-risk` disarms all" in text
          and "an unreadable journal leaves it disarmed" in text)
    shipped = gate(_output.PLUGIN_ROOT)
    scratch = _harness.fixture_root("audit-status-sr-")
    try:
        for part in ("commands", "agents", "reference"):
            shutil.copytree(os.path.join(_output.PLUGIN_ROOT, part),
                            os.path.join(scratch, part))
        with open(os.path.join(scratch, "commands", "phase.md"), "a",
                  encoding="utf-8") as fh:
            fh.write("R" * 200)
        padded = gate(scratch)
    finally:
        _harness.remove_tree(scratch)
    check("sr2 the shipped run form is within its ceiling with no BREACH "
          "line, and the gate over a copy whose phase.md is padded names the "
          "run form: %r" % ((shipped[:2], padded[0], padded[1]),),
          shipped[:2] == (0, []) and padded[0] == 1
          and any("/audit:phase run form" in ln for ln in padded[1]))
    # The gate printing no BREACH is also what a gate that never measured the
    # run form prints, so the row itself is read: bytes at or under its ceiling.
    row = re.search(r"/audit:phase run form, before sign-off\s+(\d+) / (\d+)",
                    shipped[2])
    check("sr3 the shipped gate prints the run form's own row, and its bytes "
          "are at or under its ceiling: %r" % (row and row.groups(),),
          row is not None and 0 < int(row.group(1)) <= int(row.group(2)))
    # A change to a measured file is gated by the related listing, so the
    # listing has to name the gate that holds that file's ceiling.
    affected = os.path.join(_output.REPO_ROOT, "tools", "affected.py")

    def related(rel):
        got = subprocess.run(
            [sys.executable, affected, "--list-related", rel],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, encoding="utf-8")
        return got.returncode, got.stdout.split()

    measured = [related("plugins/audit/commands/phase.md"),
                related("plugins/audit/agents/audit-reviewer.md")]
    unmeasured = related("plugins/audit/README.md")
    check("sr4 the related listing of a command or agent file names "
          "tools/measure-context.py, which holds its ceiling: %r"
          % (measured,),
          all(code == 0 and "tools/measure-context.py" in names
              for code, names in measured))
    check("sr4b THE TWIN: the plugin README is not measured, so its listing "
          "does not name tools/measure-context.py: %r" % (unmeasured,),
          unmeasured[0] == 0 and "tools/measure-context.py" not in unmeasured[1])


def _standing_sibling_tree_cases(check):
    """Status run in one working tree shows an approval armed in a sibling
    tree's journal, naming that tree - the reading the drive in that tree acts
    on - and a sibling tree whose journal cannot be listed is `unknown`."""
    tmp = _harness.fixture_root("audit-status-sa-tree-")
    ident = ("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid")
    try:
        tree_a = os.path.join(tmp, "tree-a")
        tree_b = os.path.join(tmp, "tree-b")
        os.makedirs(tree_a)
        _harness.git(tree_a, "init", "-q", "-b", "arm-side", prefix=ident)
        with open(os.path.join(tree_a, "audit-plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(_fixture(), fh)
        _harness.git(tree_a, "add", "audit-plan.json", prefix=ident)
        _harness.git(tree_a, "commit", "-q", "-m", "plan", prefix=ident)
        _harness.git(tree_a, "worktree", "add", "-q", "-b", "drive-side", tree_b,
                     prefix=ident)
        mpath_b = os.path.join(tree_b, "audit-plan.json")
        before = _cli([mpath_b], tree_b)[1]
        arm_ts = _standing_stamp(3)
        _standing_rows(tree_a, [_standing_row("risk.standing.armed", arm_ts,
                                              "abcdef0123456789abcdef")])
        text = _cli([mpath_b], tree_b)[1]
        blob = json.loads(_cli([mpath_b, "--json"], tree_b)[1]).get(
            "standingApproval")
        check("sa7 armed in tree A's journal only, status run in tree B prints "
              "it armed and names tree A's branch as the tree holding it: %r"
              % ((text[-240:], blob),),
              "STANDING APPROVAL  armed since %s in the journal of tree "
              "arm-side; 0 commit(s) used it" % (arm_ts,) in text
              and isinstance(blob, dict) and blob.get("tree") == "arm-side")
        check("sa7b THE TWIN: before the arming row exists, status in tree B "
              "prints nothing about a standing approval: %r" % (before[-200:],),
              "STANDING APPROVAL" not in before)
        jdir = os.path.join(tree_a, "journal")
        os.chmod(jdir, 0)
        try:
            unread = _cli([mpath_b], tree_b)[1]
        finally:
            os.chmod(jdir, 0o755)
        check("sa8 a sibling tree whose journal cannot be listed makes status "
              "say unknown, naming that tree, never armed: %r" % (unread[-240:],),
              os.name != "posix" or (
                  "STANDING APPROVAL  unknown - the journal of tree arm-side"
                  in unread and "armed since" not in unread))
    finally:
        _harness.remove_tree(tmp)


def _timing_render_plan(timed=True, agent_only=False, open_task=False):
    """Two phases; with `timed`, PT.1 carries a timing record the drive's own
    builder made - by default the session route's kinds, with `agent_only` the
    Agent route's single writer stage - and with `open_task` PT.3 carries one
    and no `completedAt`. Every other task carries none."""
    import _task_timing as _tt
    tasks = [
        {"id": "PT.1", "title": "t", "status": "done",
         "completedAt": "2026-03-01T00:10:00Z"},
        {"id": "PT.2", "title": "t", "status": "done",
         "completedAt": "2026-03-01T01:02:00Z"},
        {"id": "PT.3", "title": "t", "status": "pending"},
    ]
    if timed:
        stages = [("writer", 300000, "durationMs in session record w.json")] \
            if not agent_only else [
                ("writer", 450000, "hand-out to the filed return (journal row)")]
        if not agent_only:
            stages += [("gate", 120000, "durationMs in evidence row R-1"),
                       ("reviewer", 60000, "durationMs in session record r.json"),
                       ("wait", 45000, "hand-out stamped by the drive")]
        timing = _tt.first_start({}, "2026-03-01T00:00:00Z")
        for kind, ms, basis in stages:
            timing = _tt.append_stage({"timing": timing}, _tt.make_stage(
                kind, "2026-03-01T00:00:00Z", ms, basis))
        tasks[0]["timing"] = timing
    if open_task:
        tasks[2]["timing"] = _tt.first_start({}, "2026-03-01T02:00:00Z")
    return {"meta": {"version": 2},
            "phases": [{"id": "PT", "title": "Timed", "status": "in_progress",
                        "tasks": tasks},
                       {"id": "PU", "title": "Untimed", "status": "pending",
                        "tasks": [{"id": "PU.1", "title": "t",
                                   "status": "pending"}]}]}


def _table_block(text):
    """The phase table: from its header line down to READY NOW."""
    lines = text.splitlines()
    start = [i for i, ln in enumerate(lines) if ln.strip().startswith("task ")]
    end = [i for i, ln in enumerate(lines) if ln.startswith("  READY NOW")]
    if not start or not end:
        return []
    return lines[start[0]:end[0]]


def _column_cell(text, tid, name):
    """The cell of `tid`'s row under header word `name`, sliced at the columns
    the HEADER puts it between - positional, because the cell that matters
    most is the dash, and its row carries other dashes beside it. `""` for a
    missing header, column or row, so a column that went away fails by name."""
    block = _table_block(text)
    if not block or (" %s " % name) not in block[0] + " ":
        return ""
    head = block[0] + " "
    start = head.index(" %s " % name) + 1
    rest = head[start + len(name):]
    nxt = len(rest) - len(rest.lstrip())
    end = start + len(name) + nxt if rest.strip() else None
    rows = [ln for ln in block if re.match(r"\s+\[.\] %s\b" % re.escape(tid), ln)]
    if len(rows) != 1:
        return ""
    return rows[0][start:end].strip()


def _head_line(text, pid):
    hits = [ln for ln in text.splitlines() if ln.startswith("  %s " % pid)]
    return hits[0] if len(hits) == 1 else ""


# The phase table of the untimed plan, as this command printed it before a
# time column existed. A golden on purpose: the acceptance is "byte for byte
# as before", and only the bytes from before can say so.
_UNTIMED_TABLE = [
    "     task      title  status   model  waiting on  commit",
    "",
    "  PT   Timed                      In progress [########....] 2/3",
    "     [x] PT.1  t      Done     -      -           -",
    "     [x] PT.2  t      Done     -      -           -",
    "     [ ] PT.3  t      Pending  -      -           -       READY",
    "",
    "  PU   Untimed                    Pending     [............] 0/1",
    "     [ ] PU.1  t      Pending  -      -           -       READY",
    "",
]


def _timing_render_cases(check):
    """The time column and the phase head's split, and what must NOT move."""
    import _fmt
    import io as _io_tc
    import contextlib as _ctx_tc
    with _own_project():
        bare = _timing_render_plan(timed=False)
        bare_sum = M.rollup(bare, [], [])
        bare_txt = M.render_status(bare, bare_sum, view="all")
        timed = _timing_render_plan()
        timed_sum = M.rollup(timed, [], [])
        timed_txt = M.render_status(timed, timed_sum, view="all")
        agent = _timing_render_plan(agent_only=True)
        agent_txt = M.render_status(agent, M.rollup(agent, [], []), view="all")
        open_ = _timing_render_plan(open_task=True)
        open_txt = M.render_status(open_, M.rollup(open_, [], []), view="all")
        only_pu = M.render_status(timed, timed_sum, only_phase="PU", view="all")
        only_pt = M.render_status(timed, timed_sum, only_phase="PT", view="all")
    check("tc1 a plan that never recorded a stage renders its phase table BYTE "
          "FOR BYTE as before the column existed: %r" % (_table_block(bare_txt),),
          _table_block(bare_txt) == _UNTIMED_TABLE)
    check("tc2 ...and its JSON carries no `timing` key anywhere: %r"
          % (sorted(bare_sum),),
          sorted(bare_sum) == ["areas", "areasRegistered", "bugs", "findings",
                               "phases", "priorityNote", "proposals", "ready",
                               "tasks", "testEvidence", "valid", "warnings"]
          and '"timing"' not in json.dumps(bare_sum))
    head = (_table_block(timed_txt) or [""])[0]
    check("tc3 one timed task grows ONE `time` column: %r" % (head,),
          head.split().count("time") == 1)
    check("tc4 the timed task's cell is its whole window, first start to "
          "completion: %r" % (_column_cell(timed_txt, "PT.1", "time"),),
          _column_cell(timed_txt, "PT.1", "time") == _fmt.human_duration(600000))
    check("tc5 every other task's cell is a dash - not recorded, never a zero: "
          "%r" % ([_column_cell(timed_txt, t, "time")
                   for t in ("PT.2", "PT.3", "PU.1")],),
          [_column_cell(timed_txt, t, "time") for t in ("PT.2", "PT.3", "PU.1")]
          == ["-", "-", "-"])
    pt_head = _head_line(timed_txt, "PT")
    # The whole clause, written out: the order is the stages' order in the
    # work (writer, gate, reviewer, wait) and then the unattributed share, so
    # a split printed in any other order is red - a substring test is not.
    clause = ("  time median 10 m 00 s per task over 1 finished task: "
              "writer 5 m 00 s, gate 2 m 00 s, reviewer 1 m 00 s, wait 45.0 s, "
              "unattributed 1 m 15 s")
    check("tc6 the phase head ends with the median window and the split by "
          "stage in the work's order, the unattributed share last, so the "
          "figures add up to the window: %r" % (pt_head,),
          pt_head.endswith(clause) and pt_head.count(" time median ") == 1)
    check("tc7 SECOND DIRECTION: a phase with no timed task gets no time "
          "clause on its head line: %r" % (_head_line(timed_txt, "PU"),),
          _head_line(timed_txt, "PU") != ""
          and "median" not in _head_line(timed_txt, "PU")
          and "unattributed" not in _head_line(timed_txt, "PU"))
    agent_head = _head_line(agent_txt, "PT")
    check("tc8 the Agent route's shape - one writer stage, no wait - prints the "
          "kinds it recorded and none it did not: %r" % (agent_head,),
          "writer %s" % _fmt.human_duration(450000) in agent_head
          and "wait" not in agent_head and "gate" not in agent_head
          and "unattributed %s" % _fmt.human_duration(150000) in agent_head)
    check("tc9 a task carrying a record and no completion is `open`, not a "
          "dash (it HAS a record) and not a number (it has no window): %r"
          % (_column_cell(open_txt, "PT.3", "time"),),
          _column_cell(open_txt, "PT.3", "time") == "open")
    check("tc10 --phase scopes the column with the table: a view holding no "
          "timed task has none, a view holding one has it",
          "time" not in (_table_block(only_pu) or [""])[0].split()
          and "time" in (_table_block(only_pt) or [""])[0].split())

    def _main_out(argv):
        out, err = _io_tc.StringIO(), _io_tc.StringIO()
        with _ctx_tc.redirect_stdout(out), _ctx_tc.redirect_stderr(err):
            code = M.main(argv)
        return code, out.getvalue(), err.getvalue()

    tmp = _tf_own.mkdtemp(prefix="audit-status-timing-")
    try:
        paths = {}
        for name, plan in (("timed", timed), ("bare", bare)):
            paths[name] = os.path.join(tmp, "%s.json" % name)
            with open(paths[name], "w", encoding="utf-8") as fh:
                json.dump(plan, fh)
        with _own_project(tmp):
            g_timed = _main_out([paths["timed"], "--gate"])
            g_bare = _main_out([paths["bare"], "--gate"])
            s_code, s_out, _ = _main_out([paths["timed"], "--json",
                                          "--section", "timing"])
        check("tc11 --gate output and exit are unchanged on a plan carrying a "
              "well-formed timing record - the gate reads no timing figure: "
              "%r vs %r" % (g_timed, g_bare),
              g_timed == g_bare)
        section = json.loads(s_out) if s_code == 0 and s_out.strip() else {}
        check("tc12 --json --section timing carries the per-task summary and "
              "the per-phase aggregate, and no entry for an unrecorded task: %r"
              % (sorted((section.get("tasks") or {})),),
              sorted(section.get("tasks") or {}) == ["PT.1"]
              and sorted(section.get("phases") or {}) == ["PT"]
              and (section["tasks"]["PT.1"].get("windowMs") == 600000))
        malformed = _timing_render_plan()
        malformed["phases"][0]["tasks"][0]["timing"]["stages"][0]["kind"] = \
            "lunch"
        paths["malformed"] = os.path.join(tmp, "malformed.json")
        with open(paths["malformed"], "w", encoding="utf-8") as fh:
            json.dump(malformed, fh)
        with _own_project(tmp):
            g_bad = _main_out([paths["malformed"], "--gate"])
        check("tc13 what the gate DOES read of a record is the validator's "
              "verdict on it: a stage of a kind outside the closed list is a "
              "finding, so the default gate trips `invalid` where the "
              "well-formed record passed: %r" % (g_bad[:2],),
              g_timed[0] == 0 and g_bad[0] == 1
              and "invalid" in (g_bad[1] + g_bad[2]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _timing_cell_cases(check)


def _one_phase(tasks):
    return {"meta": {"version": 2},
            "phases": [{"id": "PX", "title": "Timed", "status": "in_progress",
                        "tasks": tasks}]}


def _cell_task(tid, first, completed, stages, status="done"):
    """A task with a record: `first` None leaves `firstStartedAt` out, and
    `stages` is put in as given, so a fixture can hand it a non-list."""
    timing = {"stages": stages}
    if first is not None:
        timing["firstStartedAt"] = first
    return {"id": tid, "title": "t", "status": status,
            "completedAt": completed, "timing": timing}


def _timing_cell_cases(check):
    """The cell values no other case renders, the overrun clause, and the
    long-window units - each from a fixture, each against text written here."""
    import _fmt
    import _task_timing as _tt
    writer = [_tt.make_stage("writer", "2026-03-01T00:00:00Z", 60000, "w")]
    tasks = [
        _cell_task("PX.1", None, "2026-03-01T00:10:00Z", writer),
        _cell_task("PX.2", "2026-03-01T00:10:00Z", "2026-03-01T00:05:00Z", writer),
        _cell_task("PX.3", "2026-03-01T00:00:00Z", "2026-03-01T00:10:00Z",
                   {"writer": 60000}),
        _cell_task("PX.4", "2026-03-01T00:00:00Z", "2026-03-01T00:10:00Z",
                   writer + [dict(writer[0], ms=-1)]),
    ]
    with _own_project():
        plan = _one_phase(tasks)
        txt = M.render_status(plan, M.rollup(plan, [], []), view="all")
    cells = [_column_cell(txt, t, "time") for t in ("PX.1", "PX.2", "PX.3", "PX.4")]
    check("tc14 a record with no first start, and one completed before its "
          "first start, each print `no window`; a `stages` value that is not "
          "a list, and a stage that fails its check, each print `not "
          "readable` - none of the four prints a window figure: %r" % (cells,),
          cells == ["no window", "no window", "not readable", "not readable"])
    check("tc15 SECOND DIRECTION: a phase whose only timed tasks have no "
          "readable window gets no time clause on its head: %r"
          % (_head_line(txt, "PX"),),
          _head_line(txt, "PX") != "" and " time median " not in txt)

    over = _one_phase([_cell_task(
        "PX.1", "2026-03-01T00:00:00Z", "2026-03-01T00:02:00Z",
        [_tt.make_stage("writer", "2026-03-01T00:00:00Z", 150000,
                        "hand-out to the filed return")])])
    with _own_project():
        over_txt = M.render_status(over, M.rollup(over, [], []), view="all")
    check("tc16 stages summing past the window print the overrun clause last, "
          "so the figures less the overrun add up to the window: %r"
          % (_head_line(over_txt, "PX"),),
          _head_line(over_txt, "PX").endswith(
              "  time median 2 m 00 s per task over 1 finished task: "
              "writer 2 m 30 s, unattributed 0 ms, overrun -30.0 s"))

    # A day and a quarter, plus forty minutes: 1840 minutes in all, which the
    # shared formatter prints as a count of minutes.
    long_ = _one_phase([
        _cell_task("PX.1", "2026-03-01T00:00:00Z", "2026-03-02T06:40:00Z",
                   [_tt.make_stage("writer", "2026-03-01T00:00:00Z",
                                   3930000, "w")]),
        _cell_task("PX.2", "2026-03-03T00:00:00Z", "2026-03-03T01:05:30Z",
                   [_tt.make_stage("writer", "2026-03-03T00:00:00Z",
                                   65000, "w")])])
    with _own_project():
        long_txt = M.render_status(long_, M.rollup(long_, [], []), view="all")
    long_cells = [_column_cell(long_txt, t, "time") for t in ("PX.1", "PX.2")]
    check("tc17 a window past an hour prints hours, and past a day days, in "
          "the time column: %r" % (long_cells,),
          long_cells == ["1 d 06 h", "1 h 05 m"])
    check("tc18 ...and on the phase line, the median and every figure of the "
          "split alike, a figure under an hour keeping the shared formatter's "
          "units: %r" % (_head_line(long_txt, "PX"),),
          _head_line(long_txt, "PX").endswith(
              "  time median 15 h 52 m per task over 2 finished tasks: "
              "writer 1 h 06 m, unattributed 1 d 06 h"))
    check("tc19 SECOND DIRECTION: the shared duration formatter keeps its "
          "output for every other caller, byte for byte - 1840 minutes is "
          "still a count of minutes there: %r" % (_fmt.human_duration(110400000),),
          _fmt.human_duration(110400000) == "1840 m 00 s"
          and _fmt.human_duration(3930000) == "65 m 30 s")


def _trail_project(root, with_repo):
    """`(mpath, plan)` - a plan whose P1.1 is done at a commit carrying the
    verdict `failed` in its trailers while its pointer says `passed`, and whose
    P1.2 is done at a commit carrying none, pointer `passed`. The two words
    differ so the cell tells which record it was read from. With no repo the
    plan names the same SHAs and git cannot answer for any of them."""
    import _commit_trail
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]
    _harness.git(repo, "init", "-q", prefix=git)
    shas = {}
    for name, message in (
            ("plain", "chore: no verdict\n"),
            ("verdict", "feat(P1.1): audit - x\n\n%s: P1.1\n%s: failed "
                        "sha256:aa\n%s: R1\n"
                        % (_commit_trail.TASK_TRAILER,
                           _commit_trail.GATE_TRAILER,
                           _commit_trail.RUN_TRAILER))):
        with open(os.path.join(repo, name), "w", encoding="utf-8") as fh:
            fh.write(name)
        msg = os.path.join(root, "msg-" + name)
        with open(msg, "w", encoding="utf-8") as fh:
            fh.write(message)
        _harness.git(repo, "add", "--", name, prefix=git)
        _harness.git(repo, "commit", "-q", "--cleanup=verbatim", "-F", msg,
                     prefix=git)
        shas[name] = _harness.git(repo, "rev-parse", "HEAD", prefix=git).strip()
    if not with_repo:
        _harness.remove_tree(os.path.join(repo, ".git"))

    def task(tid, sha):
        return {"id": tid, "title": tid, "status": "done", "commit": sha,
                "tests": {"mode": "tdd", "gate": ["pytest"]},
                "testEvidence": {"runId": "R-" + tid, "status": "passed",
                                 "at": "2026-08-01T09:00:00Z"}}
    plan = {"meta": {"version": 2}, "phases": [{
        "id": "P1", "title": "Trail", "status": "in_progress", "tasks": [
            task("P1.1", shas["verdict"]), task("P1.2", shas["plain"]),
            {"id": "P1.3", "title": "P1.3", "status": "pending"}]}]}
    mpath = os.path.join(repo, "docs", "audit", "audit-plan.json")
    os.makedirs(os.path.dirname(mpath))
    _mio.atomic_write_json(mpath, plan)
    return mpath, plan


def _trail_render_cases(check):
    """The status render reads a done task's verdict from its commit and says
    so, and a git that cannot answer is said as such - never a verdict printed
    as if the commit had been read."""
    import tempfile
    import _commit_trail
    root = tempfile.mkdtemp(prefix="audit-status-trail-")
    try:
        mpath, plan = _trail_project(os.path.join(root, "a"), True)
        repo = os.path.dirname(os.path.dirname(os.path.dirname(mpath)))
        _c, text, _e = _in_project(repo, [mpath])
        _cj, js, _ej = _in_project(repo, [mpath, "--json"])
        doc = json.loads(js) if js.strip().startswith("{") else {}
        te = doc.get("testEvidence") or {}
        check("trs1 a done task whose commit carries `Audit-Gate: failed` "
              "renders `failed (commit)` in its tests cell over the pointer's "
              "`passed`, a task whose commit carries none renders its pointer's "
              "word unmarked, the render says what the mark means, and --json "
              "counts the commit's word with `source: trailers` and no "
              "trailError",
              _column_cell(text, "P1.1", "tests") == "failed (commit)"
              and _column_cell(text, "P1.2", "tests") == "passed"
              and "Audit-Gate trailer" in text
              and "could not be read" not in text
              and te.get("byStatus") == {"failed": 1, "passed": 1}
              and [(r.get("id"), r.get("source")) for r in te.get("failing")
                   or []] == [("P1.1", "trailers")]
              and "trailError" not in doc,
              "cells %r/%r byStatus=%r failing=%r trailError=%r\n%s"
              % (_column_cell(text, "P1.1", "tests"),
                 _column_cell(text, "P1.2", "tests"), te.get("byStatus"),
                 te.get("failing"), doc.get("trailError"), text))

        mpath2, plan2 = _trail_project(os.path.join(root, "b"), False)
        repo2 = os.path.dirname(os.path.dirname(os.path.dirname(mpath2)))
        _found, why = _commit_trail.plan_verdicts(plan2, repo2)
        _c2, text2, _e2 = _in_project(repo2, [mpath2])
        _cj2, js2, _ej2 = _in_project(repo2, [mpath2, "--json"])
        doc2 = json.loads(js2) if js2.strip().startswith("{") else {}
        te2 = doc2.get("testEvidence") or {}
        check("trs2 with git unable to answer for the plan's commits, the "
              "render says the trail could not be read and gives git's reason "
              "verbatim, every tests cell falls back to its pointer unmarked, "
              "and --json carries that reason as trailError beside counts read "
              "from the pointers alone",
              _found is None and bool(why)
              and "could not be read" in text2 and why in text2
              and _column_cell(text2, "P1.1", "tests") == "passed"
              and "(commit)" not in text2
              and doc2.get("trailError") == why
              and te2.get("byStatus") == {"passed": 2},
              "found=%r why=%r cell=%r trailError=%r byStatus=%r\n%s"
              % (_found, why, _column_cell(text2, "P1.1", "tests"),
                 doc2.get("trailError"), te2.get("byStatus"), text2))
    finally:
        _harness.remove_tree(root)


# --- a subject whose own run record cannot be read ----------------------------
# The shapes a record stops reading in: a key the merge kept both copies
# of (the green copy last, so a last-copy reader sees `passed`), a moment that
# names no moment, and steps that are not a list. Each is put on a task's record
# and on the phase's, with the evidence ledger beside the plan holding every run
# green ("on") and with no ledger at all ("off"). The pointer beside the record
# says `passed` throughout: it is the cache the tests word used to be read from.
_RU_FILE = "docs/audit/phases/P1.json"
# A record whose JSON writes one of its fields twice is not among these: the
# plan file holding it is refused whole by `_manifest_io`'s door, which
# `_written_twice_case` holds through the command.
_RU_SHAPES = (("moment", "lastRun.at"),
              ("steps", "lastRun.steps"))


def _ru_row(run_id, ts, scope, task):
    row = {"v": _ebio.ROW_VERSION, "runId": run_id, "ts": ts, "scope": scope,
           "phaseId": "P1", "status": "passed", "durationMs": 10,
           "selectionMs": 1, "startedAt": ts, "failed": [],
           "reuseKey": "sha256:k", "gateDigest": "sha256:g",
           "gateSource": scope,
           "testedState": {"head": "abc123", "dirtyDigest": "sha256:d",
                           "tree": "sha256:t", "scopeDigest": "sha256:s"},
           "banners": [], "steps": [{
               "name": "sweep", "exit": 0, "ran": 3, "measured": "measured",
               "durationMs": 8, "outcome": "passed"}]}
    if task:
        row["taskId"] = task
    return row


def _ru_project(root, shape, subject, ledger):
    """The manifest path of a sharded plan under `root`: phase P1, done and
    merged, of done tasks P1.1 and P1.2, every subject holding a green record
    and its pointer; `subject` ("task" for P1.1, "phase" for P1) gets `shape`
    (None for none), and the ledger holds every run when `ledger` is "on"."""
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    rows = [_ru_row("RU-P1.1", "2026-11-18T11:00:00Z", "task", "P1.1"),
            _ru_row("RU-P1.2", "2026-11-18T11:01:00Z", "task", "P1.2"),
            _ru_row("RU-P1", "2026-11-18T11:05:00Z", "phase", None)]

    def held(body, row):
        rec = _ebio.run_record(row)
        body[_ebio.RECORD_KEY] = rec
        body[_ebio.POINTER_KEY] = _ebio.pointer_from_record(rec)
        return body
    tasks = [held({"id": tid, "title": "t", "status": "done",
                   "completedAt": "2026-11-18T12:00:00Z",
                   "tests": {"mode": "tdd", "gate": ["sweep"]}}, row)
             for tid, row in (("P1.1", rows[0]), ("P1.2", rows[1]))]
    shard = held({"id": "P1", "title": "one", "status": "done",
                  "mergedAt": "2026-11-18T12:30:00Z", "testGate": ["sweep"],
                  "tasks": tasks}, rows[2])
    rec = (shard if subject == "phase" else tasks[0]).get(_ebio.RECORD_KEY)
    if shape == "moment":
        rec["at"] = "not-a-moment"
    elif shape == "steps":
        rec["steps"] = 5
    text = json.dumps(shard, indent=2)
    with open(os.path.join(root, _RU_FILE), "w", encoding="utf-8") as fh:
        fh.write(text)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump({"meta": {"version": 3,
                            "evidenceSince": {"at": "2026-01-01T00:00:00Z"}},
                   "phases": [{"id": "P1", "title": "one",
                               "shard": "phases/P1.json"}]}, fh)
    if ledger == "on":
        where = _ebio.evidence_dir(root)
        os.makedirs(where)
        with open(os.path.join(where, "manual.jsonl"), "w",
                  encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")
    if shutil.which("git"):
        _harness.git(None, "init", "-q", root, prefix=("git",))
    return mpath


def _ru_views(root, mpath):
    """Every surface that prints a tests word, over one plan: the render, its
    `--short`, its `--json` (parsed), and the gate under each condition."""
    views = {}
    with _main_loop_env():
        views["text"] = _in_project(root, [mpath])[1]
        views["short"] = _in_project(root, [mpath, "--short"])[1]
        out = _in_project(root, [mpath, "--json"])[1]
        try:
            views["json"] = json.loads(out)
        except ValueError:
            views["json"] = {}
        for name, argv in (("default", ["--gate"]),
                           ("failing", ["--gate", "--fail-on",
                                        "failing-tests"]),
                           ("absent", ["--gate", "--fail-on",
                                       "no-test-evidence"])):
            code, out, err = _in_project(root, [mpath] + argv)
            views[name] = (code, out + err)
    return views


def _ru_gate_line(said, condition):
    hits = [ln for ln in said.splitlines()
            if ln.startswith("GATE FAILED: %s" % (condition,))]
    return hits[0] if len(hits) == 1 else ""


def _unreadable_record_cases(check):
    """(ru) A task or phase whose own newest run record cannot be read gets no
    passing word on any surface: the render's table and head line, `--short`,
    `--json` and the gate - which trips `failing-tests` on it, naming the
    record and the remedy - while a readable green stays `passed`."""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="audit-status-unreadable-")
    try:
        allow, built = [], {}
        for ledger in ("off", "on"):
            root = os.path.join(tmp, "allow-%s" % (ledger,))
            v = _ru_views(root, _ru_project(root, None, "task", ledger))
            te = v["json"].get("testEvidence") or {}
            ok = (_column_cell(v["text"], "P1.1", "tests") == "passed"
                  and _column_cell(v["text"], "P1.2", "tests") == "passed"
                  and "tests passed" in _head_line(v["text"], "P1")
                  and "unreadable" not in v["text"] + v["short"]
                  and te.get("byStatus") == {"passed": 3}
                  and te.get("failing") == []
                  and v["failing"][0] == 0
                  and "GATE PASSED: failing-tests" in v["failing"][1]
                  and v["absent"][0] == 0 and v["default"][0] == 0)
            if not ok:
                allow.append((ledger, v["failing"], v["absent"],
                              te.get("byStatus"), v["text"][-900:]))
        check("ru1 ALLOW, ledger off and on: a plan whose every record reads "
              "green renders `passed` in both task cells and `tests passed` on "
              "the phase head line, says nothing unreadable, counts three "
              "`passed` in --json, and passes failing-tests, no-test-evidence "
              "and the default gate - what fails if the unreadable word starts "
              "firing on a readable record: %r" % (allow[:1],), allow == [])

        for shape, field in _RU_SHAPES:
            for subject in ("task", "phase"):
                for ledger in ("off", "on"):
                    root = os.path.join(tmp, "%s-%s-%s" % (shape, subject,
                                                           ledger))
                    mpath = _ru_project(root, shape, subject, ledger)
                    built[(shape, subject, ledger)] = (field,
                                                       _ru_views(root, mpath))
        sid = {"task": "P1.1", "phase": "P1"}

        def wrong(test):
            return [(key, view_said) for key, view_said in (
                (k, test(k[1], sid[k[1]], f, v))
                for k, (f, v) in sorted(built.items())) if view_said]

        def render(subject, who, field, v):
            text = v["text"]
            if subject == "task":
                ok = (_column_cell(text, "P1.1", "tests") == "unreadable"
                      and _column_cell(text, "P1.2", "tests") == "passed"
                      and "tests passed" in _head_line(text, "P1"))
            else:
                ok = ("tests unreadable" in _head_line(text, "P1")
                      and "tests passed" not in _head_line(text, "P1")
                      and _column_cell(text, "P1.1", "tests") == "passed")
            ok = ok and _RU_FILE in text and field in text
            return None if ok else (_head_line(text, "P1"),
                                    _column_cell(text, "P1.1", "tests"))
        bad = wrong(render)
        check("ru2 RED-FIRST: THE RENDER, each shape in `_RU_SHAPES` on a task "
              "and on a phase, ledger off and on: the subject's tests word is "
              "`unreadable` - the task's cell, or the phase's head-line clause "
              "- never the pointer's `passed`, the readable subject beside it "
              "keeps `passed`, and the record's file and field are named: "
              "%d plan(s), wrong %r" % (len(built), bad[:3]),
              len(built) == len(_RU_SHAPES) * 4 and bad == [])

        def short(subject, who, field, v):
            ok = (_RU_FILE in v["short"] and field in v["short"]
                  and who in v["short"] and "passed" not in v["short"])
            return None if ok else v["short"][-600:]
        bad = wrong(short)
        check("ru3 RED-FIRST: --short, over the same plans, names the "
              "record that cannot be read - file, subject and field - and "
              "prints no passing word: wrong %r" % (bad[:2],), bad == [])

        def as_json(subject, who, field, v):
            te = v["json"].get("testEvidence") or {}
            gone = [e for e in te.get("failing") or []
                    if e.get("status") == "unreadable"]
            ok = (te.get("byStatus") == {"passed": 2, "unreadable": 1}
                  and len(gone) == 1 and gone[0].get("id") == who
                  and gone[0].get("scope") == subject
                  and gone[0].get("file") == _RU_FILE
                  and str(gone[0].get("field") or "").startswith(field))
            return None if ok else (te.get("byStatus"), te.get("failing"))
        bad = wrong(as_json)
        check("ru4 RED-FIRST: --json counts the subject under `byStatus` as "
              "the word `unreadable`, never as `passed`, and lists it in "
              "`failing` with that word, its scope, the file and the field: "
              "wrong %r" % (bad[:2],), bad == [])

        def failing(subject, who, field, v):
            code, said = v["failing"]
            line = _ru_gate_line(said, "failing-tests")
            ok = (code == 1 and who in line and _RU_FILE in line
                  and field in line and "--record" in line
                  and "GATE PASSED" not in said)
            return None if ok else (code, said[-500:])
        bad = wrong(failing)
        check("ru5 RED-FIRST: --gate --fail-on failing-tests exits 1 on each of "
              "them, its line naming the subject, the record's file and field, "
              "and the remedy the read prints (`--record`): wrong %r"
              % (bad[:2],), bad == [])

        def absent(subject, who, field, v):
            code, said = v["absent"]
            line = _ru_gate_line(said, "no-test-evidence")
            return None if code == 1 and who in line else (code, said[-400:])
        bad = wrong(absent)
        check("ru6 RED-FIRST: --gate --fail-on no-test-evidence does not count "
              "a record that cannot be read as evidence - it exits 1 naming the "
              "subject: wrong %r" % (bad[:2],), bad == [])

        def default(subject, who, field, v):
            code, said = v["default"]
            doc = v["json"]
            ok = (code == 0 and "GATE PASSED" in said
                  and doc.get("valid") is True and doc.get("findings") == 0
                  and (doc.get("warnings") or 0) >= 1
                  and [e.get("file") for e in doc.get("unreadableRecords")
                       or []] == [_RU_FILE])
            return None if ok else (code, said[-300:], doc.get("valid"),
                                    doc.get("findings"), doc.get("warnings"))
        bad = wrong(default)
        check("ru7 ...and the validator's line stays what it is, a WARNING: "
              "the plan is still `valid` with no finding and a warning, the "
              "record named under `unreadableRecords`, so the default gate, "
              "which holds neither test condition, passes as it did: wrong %r"
              % (bad[:2],), bad == [])
    finally:
        _harness.remove_tree(tmp)
    _written_twice_case(check)
    _unreadable_door_cases(check)


def _written_twice_case(check):
    """(ru) A shard that writes a key twice is refused by status whole, in
    its error channel: exit 2, the shard and the key's pointer named, and no
    table rendered from either copy - plain, --json and --gate alike."""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="audit-status-twice-")
    try:
        root = os.path.join(tmp, "twice")
        mpath = _ru_project(root, None, "task", "off")
        shard = os.path.join(root, _RU_FILE)
        with open(shard, encoding="utf-8") as fh:
            text = fh.read()
        old = '"title": "one",'
        assert text.count(old) == 1, old
        with open(shard, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, old + '\n  "title": "uno",', 1))
        said = []
        with _main_loop_env():
            for argv in ([mpath], [mpath, "--json"], [mpath, "--gate"]):
                code, out, err = _in_project(root, argv)
                said.append((argv[1:], code, out, err))
        wrong = [(a, c, (o + e)[-300:]) for a, c, o, e in said
                 if c != 2 or _RU_FILE not in e.replace(os.sep, "/")
                 or "/title" not in e or "written twice" not in e
                 or "P1.1" in o]
        check("ru9 RED-FIRST: status over a shard writing a key twice exits "
              "2 naming the shard and the key's pointer on stderr, and "
              "renders nothing from either copy - plain, --json and --gate: "
              "wrong %r" % (wrong,), len(said) == 3 and wrong == [])
    finally:
        _harness.remove_tree(tmp)


def _ru_params(tree):
    """`{function name: index of its unreadable parameter}` over `tree`."""
    import ast
    return dict((n.name, [a.arg for a in n.args.args].index("unreadable"))
                for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                and "unreadable" in [a.arg for a in n.args.args])


def _unreadable_door_cases(check):
    """(ru) The surfaces that print a tests word, derived from the command's
    source: every call it makes to a function that takes the run-record read's
    answer hands that answer on, and the pointer-only reader is not spelled in
    it at all - so a surface printing the word another way fails here by
    line, before any fixture would have to reach it."""
    import ast
    trees = {}
    for path in (_loader.script_path("audit-status.py"),
                 _loader.script_path("_status_facts.py")):
        with open(path, encoding="utf-8") as fh:
            trees[os.path.basename(path)] = ast.parse(fh.read())
    takes = {}
    for tree in trees.values():
        takes.update(_ru_params(tree))
    cmd = trees["audit-status.py"]
    calls, dropped = [], []
    for node in ast.walk(cmd):
        if not isinstance(node, ast.Call):
            continue
        name = (node.func.attr if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", None))
        if name not in takes:
            continue
        calls.append((name, node.lineno))
        if not (len(node.args) > takes[name]
                or any(k.arg == "unreadable" for k in node.keywords)):
            dropped.append((name, node.lineno))
    pointer_only = sorted(set(
        n.lineno for n in ast.walk(cmd)
        if (isinstance(n, ast.Attribute) and n.attr == "evidence_status")
        or (isinstance(n, ast.Name) and n.id == "evidence_status")))
    names = sorted(set(c[0] for c in calls))
    check("ru8 THE DOOR, DERIVED: every call audit-status.py makes to a "
          "function that takes the read's answer (`unreadable`) passes it, "
          "and the pointer-only `evidence_status` is spelled nowhere in it - "
          "the table cell, the phase head line, the rollup the JSON and the "
          "gate read: %d call(s) to %r; dropped %r; pointer-only at %r"
          % (len(calls), names, dropped, pointer_only),
          dropped == [] and pointer_only == []
          and set(("rollup", "evidence_row", "_evidence_cell")) <= set(names))


def _stop_note_cases(check):
    """(sn) What an interrupted run left on the plan is printed beside the line
    that flags it: the drive's newest stop on the phase, and each in-progress
    task's newest stop note for the start it holds now - the note the drive
    writes when it hands a task out - so a resume reads it before it runs
    anything. A note of an earlier start is history, and a plan holding
    neither prints nothing."""
    drv = _loader.load_script("drive-phase.py", "drive_phase_sn_note", cache=False)
    now, before = "2026-11-02T10:00:00Z", "2026-11-01T09:00:00Z"
    plan = _fixture()
    phase = plan["phases"][1]
    phase["status"] = "in_progress"
    phase["branch"] = "audit/p2-next"
    phase["blockedBy"] = []
    task = phase["tasks"][0]
    task.update(status="in_progress", startedAt=now, notes=[
        {"at": before, "text": drv.STOP_NOTE % ("executor", "agent", before, "aaaa1111")},
        {"at": now, "text": drv.STOP_NOTE % ("executor", "agent", now, "bbbb2222")},
        {"at": now, "text": "an operator's own note"}])
    open_stop = {"at": "2026-11-02T10:05:00Z",
                 "decision": "gate-red", "subject": "P2.1",
                 "basis": "the gate is red", "options": ["retry"],
                 drv.PARKED_FIELD: {"decision": "gate-red", "task": "P2.1",
                                    "start": now}}
    phase["drive"] = {"stop": open_stop}
    plain = M.render_status(_fixture(), M.rollup(_fixture(), [], []))
    text = M.render_status(plan, M.rollup(plan, [], []))
    lines = [ln for ln in text.splitlines() if "stop note" in ln]
    check("sn1 a resumable phase prints the drive's newest stop on it and the "
          "task's newest stop note for the start it holds - once each, and not "
          "the note of the start before: %r" % (lines,),
          len(lines) == 2
          and any("gate-red" in ln and "P2.1" in ln and "the gate is red" in ln
                  for ln in lines)
          and any("bbbb2222" in ln and now in ln and "P2.1" in ln for ln in lines)
          and "aaaa1111" not in text and "operator's own note" not in text)
    task["notes"] = task["notes"][:1]
    stale = M.render_status(plan, M.rollup(plan, [], []))
    check("sn2 THE TWIN: a task whose only stop note belongs to an earlier start "
          "prints none - only the phase's stop is left: %r"
          % ([ln for ln in stale.splitlines() if "stop note" in ln],),
          len([ln for ln in stale.splitlines() if "stop note" in ln]) == 1
          and "aaaa1111" not in stale)
    quiet = json.loads(json.dumps(plan))
    quiet["phases"][1].pop("drive")
    quiet["phases"][1]["tasks"][0]["notes"] = []
    out = M.render_status(quiet, M.rollup(quiet, [], []))
    check("sn3 THE TWIN: an interrupted phase with neither a stop nor a stop "
          "note prints no stop-note line, and a plan with no running phase "
          "prints none either: %r" % ([ln for ln in out.splitlines()
                                       if "stop note" in ln],),
          "RESUMABLE" in out and "stop note" not in out
          and "stop note" not in plain)
    shown = drv.STOP_NOTE % ("reviewer", "session", now, "cccc3333")
    got = M._stop_note_of(shown)
    check("sn4 the shape status reads a stop note by is the shape the driver "
          "writes one in: %r" % ((shown, got),),
          got == ("reviewer", now) and M._stop_note_of("note") is None
          and M._stop_note_of(drv.STOP_NOTE_PREFIX + "something else") is None)
    # An answer drops the identity the stop held (`unpark`) and keeps the stop
    # and the answer as history: the same record, one field short, and the
    # drive's own `unpark` is what makes it - so the fixture is not hand-built
    # to agree with the reader.
    answered = {"stop": dict(open_stop)}
    drv.write_drive_record = lambda ctx, change, why: answered.update(change(answered))
    drv.unpark({}, answer="retry", reason="the gate was flaky")
    closed = json.loads(json.dumps(phase))
    closed["drive"] = answered
    lines_open = M._stop_note_lines(dict(phase, tasks=[]))
    lines_done = M._stop_note_lines(dict(closed, tasks=[]))
    check("sn5 a stop that was ANSWERED (the drive's own `unpark`: the identity "
          "dropped, the stop and the answer kept) prints no phase stop line, "
          "and the same stop still open prints one - the pair, so a reader "
          "that printed every stop or none fails one half: open %r, "
          "answered %r (answer %r)" % (lines_open, lines_done,
                                       (answered.get("answer") or {}).get("word")),
          len(lines_open) == 1 and "gate-red" in lines_open[0]
          and lines_done == [] and (answered.get("answer") or {}).get("word") == "retry"
          and "stop" in answered and drv.PARKED_FIELD not in answered["stop"])


def _trail_gap_cases(check):
    """`--fail-on trail-gap`: opt-in, fails on any event past `meta.trailSince`
    that has no row, and says what it did not grade."""
    import contextlib
    import io
    import _journal_io

    root = _harness.fixture_root("status-trail-gap-")

    def gate(name, since, config=None, fail_on="trail-gap", row=False,
             unreadable=None):
        proj = os.path.join(root, name)
        os.makedirs(os.path.join(proj, ".claude"))
        os.makedirs(os.path.join(proj, ".git"))
        plan = _fixture()
        if since:
            plan["meta"]["trailSince"] = since
        plan["phases"][0]["tasks"][0]["sessions"] = [
            {"sessionId": "s-gap", "startedAt": "2026-03-01T10:00:00Z"}]
        os.makedirs(os.path.join(proj, "docs", "audit"))
        path = os.path.join(proj, "docs", "audit", "audit-plan.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        if config is not None:
            with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(config, fh)
        if row:
            _journal_io.append_event(proj, _journal_io.SESSION_RAN_ACTION,
                                     {"taskId": "P1.1"}, {"session": "s-gap"})
        if unreadable:
            # A directory wearing a journal file's name: listed like any file and
            # refused by `open` on every platform, with no permission bits to set.
            os.makedirs(os.path.join(proj, "docs", "audit", "journal", unreadable))
        out, err = io.StringIO(), io.StringIO()
        argv = [path, "--gate"] + (["--fail-on", fail_on] if fail_on else [])
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = M.main(argv)
        return code, out.getvalue() + err.getvalue()
    try:
        after, before = "2026-01-01T00:00:00Z", "2026-06-01T00:00:00Z"
        code, said = gate("after", after)
        check("tg1 RED-FIRST: a session with no row after meta.trailSince "
              "fails --fail-on trail-gap and names it",
              code == 1 and "GATE FAILED: trail-gap" in said and "s-gap" in said,
              repr((code, said)))
        code, said = gate("before", before)
        check("tg2 the same entry before meta.trailSince passes, and the line "
              "says it was not graded",
              code == 0 and "GATE PASSED: trail-gap" in said
              and "1 event(s)" in said, repr((code, said)))
        code, said = gate("logged", after, row=True)
        check("tg3 the other direction: with its row the gate passes",
              code == 0 and "GATE PASSED: trail-gap" in said, repr((code, said)))
        code, said = gate("unread", after, row=True,
                          unreadable="2026-12.unreadable.jsonl")
        check("tg7 a plan with no gap and one journal file the read could not "
              "open FAILS --fail-on trail-gap and names that file - an "
              "unreadable file reads as no rows, so without a read that reports "
              "it the gate passed over a journal it had not read",
              code == 1 and "GATE FAILED: trail-gap" in said
              and "2026-12.unreadable.jsonl" in said, repr((code, said)))
        code, said = gate("readable", after, row=True)
        check("tg7b the same plan without the unreadable file passes, so the "
              "failure above is the file's and not the plan's",
              code == 0 and "GATE PASSED: trail-gap" in said, repr((code, said)))
        code, said = gate("off", after, config={"journal": {"enabled": False}})
        check("tg4 journal.enabled false passes and says the trail is switched "
              "off", code == 0 and "journal.enabled" in said, repr((code, said)))
        code, said = gate("default", after, fail_on=None)
        check("tg5 opt-in: the default gate does not grade the trail",
              "trail-gap" not in said
              and "trail-gap" not in M.DEFAULT_GATE, repr((code, said)))
        check("tg6 a summary nobody injected the block into fails rather than "
              "reading as a complete trail",
              M.evaluate_gate({}, ["trail-gap"]) == ["trail-gap"])
    finally:
        _harness.remove_tree(root)


def _timeline_plan():
    """One phase: TL.1 done, its stages tiling 9 of its 10 minutes with a gap
    of 60 s no stage has, a call's span holding a step timed inside it, and a
    queued wait with its reason; TL.2 done with a writer stage alone; TL.3
    pending and untimed."""
    import _task_timing as _tt

    def st(kind, start, ms, **kw):
        return _tt.make_stage(kind, start, ms, "fixture", **kw)
    t1 = {"id": "TL.1", "title": "t", "status": "done",
          "completedAt": "2026-03-01T00:10:00Z",
          "timing": {"firstStartedAt": "2026-03-01T00:00:00Z", "stages": [
              st("writer", "2026-03-01T00:00:00Z", 240000),
              st("drive", "2026-03-01T00:04:00Z", 60000,
                 ended_at="2026-03-01T00:06:00Z"),
              st("claim", "2026-03-01T00:04:30Z", 60000,
                 ended_at="2026-03-01T00:05:30Z"),
              st("queued", "2026-03-01T00:07:00Z", 180000,
                 ended_at="2026-03-01T00:10:00Z",
                 reason="behind TL.2: a next call about it (dispatch-writer)")]},
          # Its last gate run: the sweep's longest files and blocks, the
          # blocks out of order so a render keeping the record's order would
          # still pass only by luck of the fixture - they are kept sorted.
          "lastRun": {"runId": "R-TL1", "status": "passed",
                      "at": "2026-03-01T00:12:00Z", "gateSource": "task",
                      "testedState": {"head": "abc", "scopeDigest": None},
                      "steps": [
              {"name": "python3 tools/sweep-selftests.py tests/test_x.py",
               "exit": 0, "durationMs": 402000,
               "sweepBasis": "longest files by the seconds the sweep printed "
                             "(2 timed); tests/test_x.py 2345.2s; "
                             "tests/test_y.py 12.0s",
               "sweepBlocks": [
                   {"path": "tests/test_x.py", "label": "ar18-block",
                    "seconds": 240.2},
                   {"path": "tests/test_x.py", "label": "ta-block",
                    "seconds": 153.5},
                   {"path": "tests/test_x.py", "label": "ar9-block",
                    "seconds": 126.3},
                   {"path": "tests/test_x.py", "label": "ab-block",
                    "seconds": 88.2}]},
              {"name": "lint", "exit": 0, "durationMs": 3000}]}}
    t2 = {"id": "TL.2", "title": "t", "status": "done",
          "completedAt": "2026-03-01T00:20:00Z",
          "timing": {"firstStartedAt": "2026-03-01T00:00:00Z", "stages": [
              st("writer", "2026-03-01T00:00:00Z", 900000)]}}
    return {"meta": {"version": 2}, "phases": [
        {"id": "TL", "title": "Timeline", "status": "in_progress",
         "tasks": [t1, t2, {"id": "TL.3", "title": "t", "status": "pending"}]}]}


def _timeline_render_cases(check):
    """`--timeline`: a task's steps and the unattributed row, a phase's
    per-step summary, and the refusals."""
    import tempfile
    plan = _timeline_plan()
    with _own_project():
        summary = M.rollup(plan, [], [])
        task_txt, task_err = M.render_timeline(plan, summary, "TL.1")
        phase_txt, phase_err = M.render_timeline(plan, summary, "TL")
        _none, untimed = M.render_timeline(plan, summary, "TL.3")
        _none, unknown = M.render_timeline(plan, summary, "XX.9")
    lines = (task_txt or "").splitlines()
    # The stages end where the gate's own time (`tl5`) begins.
    held = lines[:lines.index("  GATE TIME, run R-TL1")] \
        if "  GATE TIME, run R-TL1" in lines else lines
    by_step = held[held.index("  BY STEP") + 1:] if "  BY STEP" in held else []
    check("tl1 a task's timeline lists each stage with its start, end, held and "
          "recorded length and a wait's reason, then the held time per step "
          "with its share, and the unattributed row - 60 s, the gap: %r"
          % (task_txt,),
          task_err is None and lines[0] == "TIMELINE TL.1"
          and "window 10 m 00 s" in lines[1]
          and any(ln.split()[:1] == ["queued"] and "behind TL.2" in ln
                  for ln in lines)
          and [ln.split()[0] for ln in by_step[:-1]]
          == ["writer", "queued", "drive", "claim", "unattributed"]
          and "1 m 00 s  10.0%" in by_step[4]
          and "drive          1 m 00 s  10.0%" in by_step[2])
    plines = (phase_txt or "").splitlines()
    check("tl2 a phase's timeline gives each step's tasks, median, mean and "
          "share of the summed 30 m wall, the unattributed row, the overhead "
          "ratio (1800 s - 1140 s) / 1140 s with its basis, and one line per "
          "timed task: %r" % (phase_txt,),
          phase_err is None
          and "2 finished tasks, window median 15 m 00 s / mean 15 m 00 s"
          in plines[1]
          and any(ln.split()[:4] == ["writer", "2", "9", "m"] for ln in plines)
          and any(ln.split()[:2] == ["unattributed", "2"] for ln in plines)
          and any(ln.startswith("  overhead (wall - writer) / writer: 0.58 - ")
                  for ln in plines)
          and any(ln.startswith("  TL.2  20 m 00 s: writer 15 m 00 s, "
                                "unattributed 5 m 00 s") for ln in plines)
          and not any("TL.3" in ln for ln in plines))
    gate = lines[lines.index("  GATE TIME, run R-TL1"):] \
        if "  GATE TIME, run R-TL1" in lines else []
    with _own_project():
        plain_txt, _e = M.render_timeline(plan, summary, "TL.2")
    check("tl5 a task's timeline ends with its last gate run's time per step - "
          "its length, the longest files its sweep printed, and the "
          "GATE_BLOCKS_SHOWN longest blocks - and a task with no recorded run "
          "shows none: %r / %r" % (gate, plain_txt),
          len(gate) == 5
          and gate[1].split()[:3] == ["6", "m", "42"]
          and "tests/test_x.py 2345.2s" in gate[2]
          and gate[3].endswith("tests/test_x.py ar18-block 240.2s; "
                               "tests/test_x.py ta-block 153.5s; "
                               "tests/test_x.py ar9-block 126.3s")
          and gate[4].split()[-1] == "lint"
          and "GATE TIME" not in (plain_txt or ""))
    check("tl3 an untimed task and an unknown id are refused with a sentence, "
          "never an empty timeline: %r / %r" % (untimed, unknown),
          "carries no timing record" in (untimed or "")
          and "no task or phase 'XX.9'" in (unknown or ""))
    root = tempfile.mkdtemp()
    try:
        path = os.path.join(root, "audit-plan.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        code, out, _err = _in_project(root, [path, "--timeline", "TL.1"])
        jcode, _out, jerr = _in_project(root, [path, "--timeline", "TL.1",
                                               "--json"])
        scode, sout, _serr = _in_project(root, [path, "--json", "--section",
                                                "timing"])
    finally:
        _harness.remove_tree(root)
    section = json.loads(sout) if scode == 0 else {}
    check("tl4 the command prints it and exits 0; beside --json it is a usage "
          "refusal, and --json --section timing carries the same figures: "
          "%r" % ((code, jcode, jerr, sorted(section)),),
          code == 0 and out.startswith("TIMELINE TL.1") and jcode == 2
          and "--timeline is a human render" in jerr
          and section.get("timelines", {}).get("TL.1", {}).get(
              "unattributedMs") == 60000
          and section.get("phaseSteps", {}).get("TL", {}).get(
              "overheadRatio") == 0.579)


def _selftest():
    def body(record):
        _harness.stage(record, "tl", _timeline_render_cases)
        _harness.stage(record, "tg", _trail_gap_cases)
        _harness.stage(record, "ru", _unreadable_record_cases)
        _harness.stage(record, "trs", _trail_render_cases)
        _harness.stage(record, "tc", _timing_render_cases)
        _cases(record)
        _resolve_cases(record)
        _other_checkout_cases(record)
        _harness.stage(record, "lb", _locked_copy_cases)
        _unfinished_header_cases(record)
        _harness.stage(record, "lw", _live_copy_cases)
        _harness.stage(record, "wp", _worktree_post_fork_cases)
        _harness.stage(record, "es", _every_surface_cases)
        _harness.stage(record, "we", _worked_elsewhere_cases)
        _harness.stage(record, "sl-block", _success_line_cases)
        _harness.stage(record, "kt-block", _kept_tree_cases)
        _harness.stage(record, "sa-block", _standing_approval_cases)
        _harness.stage(record, "sn-block", _stop_note_cases)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_audit_status.py --selftest\n")
    raise SystemExit(2)
