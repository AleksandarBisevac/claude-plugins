#!/usr/bin/env python3
"""
The cases for `_report_md.py`, moved out of it - an importable helper.

`M` is the module under test; see `test__cli_fmt.py` for why that prefix and not a
`from ... import` list.

A straight move: every case runs `M.render_md` over a literal manifest and reads
the string back. Nothing here touches a path, a file or another module's source.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _report_md as M                             # noqa: E402


# --- cases --------------------------------------------------------------------
def _cases(check):
    # The whole-document cases (what render-report's CLI writes, and that the
    # HTML carries this text base64-encoded) live with the entry point, which is
    # the only thing that can render a whole document. What is asserted here is
    # what this function decides on its own: the table's escaping, its vocabulary
    # and its order.
    manifest = {
        "meta": {"title": "twin", "repo": "r"},
        "phases": [
            {"id": "P2", "title": "second", "status": "in_progress",
             "tasks": [{"id": "P2.1", "title": "a|piped\ntitle",
                        "status": "in_progress"}]},
            {"id": "P1", "title": "first", "status": "done",
             "tasks": [{"id": "P1.1", "title": "t", "status": "done",
                        "commit": "abcdef1234567",
                        "completedAt": "2026-07-09T09:30:00Z"}]},
        ],
        "bugs": [{"id": "BUG-1", "title": "b|ug", "status": "open",
                  "severity": "high"}],
    }
    summary = {
        "valid": True, "findings": 0, "ready": ["P2.1"],
        "tasks": {"total": 2, "byStatus": {"done": 1, "in_progress": 1}},
        "bugs": {"total": 1, "open": 1, "openHighSeverity": 1},
        "phases": [
            {"id": "P2", "title": "second", "status": "in_progress",
             "done": 0, "total": 1},
            {"id": "P1", "title": "first", "status": "done",
             "done": 1, "total": 1},
        ],
    }
    md = M.render_md(manifest, summary)

    # A pipe in a title splits the row into two columns and every value after it
    # lands under the wrong header. Counted per line rather than asserted
    # present: the escape has to survive on the row it is ON, and a filter that
    # deleted the whole title would also satisfy "no bare pipe here".
    _row = [ln for ln in md.splitlines() if ln.startswith("| P2.1 ")][0]
    check("md1 a pipe inside a title is escaped, so one hostile title cannot "
          "shift every cell in its row into the wrong column",
          "a\\|piped" in _row and _row.count("\\|") == 1
          and _row.count("|") == 10)   # 9 separators + the one escaped pipe
    # A newline is the other way a single cell breaks a table: the row simply
    # ends early and the remainder becomes prose.
    check("md2 ...and a newline inside one becomes a space rather than ending "
          "the row",
          "a\\|piped title" in _row and "\n" not in _row)
    check("md3 the bugs table escapes the same way",
          "| BUG-1 | b\\|ug |" in md)
    # `cell(None)` has to print the dash rather than `str(None)`. It needs its
    # own plan: every optional column above arrives pre-defaulted (`t.get("model")
    # or "—"`), so `cell` is never handed a None on that fixture and a `str(v)`
    # mutation would pass — the fixture, not the assertion, is what separates the
    # two implementations. A task with no title at all is the shape that does.
    _blank = M.render_md(
        {"meta": {}, "bugs": [], "phases": [
            {"id": "P0", "title": None, "status": "pending",
             "tasks": [{"id": "P0.1", "title": None, "status": "pending"}]}]},
        {"valid": True, "findings": 0, "ready": [],
         "tasks": {"total": 1, "byStatus": {}},
         "bugs": {"total": 0, "open": 0, "openHighSeverity": 0},
         "phases": [{"id": "P0", "title": None, "status": "pending",
                     "done": 0, "total": 1}]})
    # The second half is the mutation in the other direction: a cell function
    # that dashed EVERYTHING satisfies the first half on its own, so the row
    # that records a commit and a completion date is asserted to still carry
    # them.
    _done_row = [ln for ln in md.splitlines() if ln.startswith("| P1.1 ")][0]
    check("md4 a value the manifest does not record prints an em dash, never "
          "the word None - and a value it DOES record still prints",
          "None" not in _blank and "| P0.1 | — | pending |" in _blank
          and _row.count("—") == 5
          and "| abcdef123 |" in _done_row and "| 2026-07-09 |" in _done_row
          and _done_row.count("—") == 3)
    # The HTML groups its phases into segments (active before archived); this
    # table is read by machines and by diff tools, so it keeps MANIFEST order —
    # P2 before P1 — and reordering it would change every diff against an
    # earlier render for a presentational reason.
    check("md5 phases keep the manifest's own order, not the HTML's segments",
          md.index("## P2 —") < md.index("## P1 —"))
    check("md6 ...and the manifest's own vocabulary: the machine spelling, "
          "because GitHub and `diff` read this, not a person scanning a page",
          "| in_progress |" in md and "In progress" not in md)
    # The Usage block is _report_usage's twin, appended here. Both directions:
    # a plan with no ledger must not grow an empty heading, which is the shape
    # the "always render the section" mutation takes.
    check("md7 no ledger, no Usage block at all", "## Usage" not in md)
    _u = {"totals": {"tokens": 1000, "in": 10, "out": 10, "cacheW5m": 0,
                     "cacheW1h": 0, "cacheR": 980, "msgs": 2, "costUSD": 0.5,
                     "sessions": 1, "authors": 1, "models": 1, "tasks": 1,
                     "phases": 1, "cacheHitPct": 98.0},
          "byPhase": {"P1": {"tokens": 1000, "costUSD": 0.5, "msgs": 2}},
          "byModel": {"claude-opus-5": {"tokens": 1000, "costUSD": 0.5,
                                        "msgs": 2}},
          "byAuthor": {"a@x.io": {"tokens": 1000, "costUSD": 0.5, "msgs": 2}},
          "byAgent": {}, "phaseTitles": {"P1": "first"},
          "phaseModel": {"P1": {"claude-opus-5": 1000}},
          "daily": {"2026-08-01": 1000}, "heatmap": [[0] * 24 for _ in range(7)],
          "showCost": True, "pricingAsOf": "2026-08-06",
          "counts": {"phases": 1, "people": 1, "models": 1, "sessions": 1,
                     "days": 1, "from": "2026-08-01", "to": "2026-08-01"}}
    check("md8 ...and a ledger appends it once, not twice",
          M.render_md(manifest, summary, _u).count("## Usage") == 1)

    # --- the pin that could not be honoured -----------------------------------
    # ONE `summary` key reaches four surfaces; this is the Markdown twin's leg.
    _pnote = dict(summary)
    _pnote["priorityNote"] = "P5 holds priority 1 but is waiting on P2"
    check("md9 SECOND-DIRECTION CASE: with no note the Ready section is exactly "
          "what it always was. It reads vacuous and is the only case that fails "
          "if the note becomes unconditional",
          "> " not in md.split("## Ready now")[1], repr(md.split("## Ready now")[1]))
    check("md10 the note prints under Ready now, once, as a quote",
          M.render_md(manifest, _pnote).count(
              "> P5 holds priority 1 but is waiting on P2") == 1,
          repr(M.render_md(manifest, _pnote).split("## Ready now")[1][:120]))
    _empty = dict(_pnote)
    _empty["ready"] = []
    check("md11 ...and it prints with an EMPTY ready list too, under a heading "
          "of its own: 'nothing is ready' and 'the phase you pinned is blocked' "
          "are different news, and folding the second into the silence of the "
          "first is the failure the note exists to stop",
          "## Ready now" in M.render_md(manifest, _empty)
          and "> P5 holds priority 1" in M.render_md(manifest, _empty),
          repr(M.render_md(manifest, _empty)[-300:]))
    _quiet = dict(summary)
    _quiet["ready"] = []
    check("md12 SECOND-DIRECTION CASE: an empty ready list with NO note draws no "
          "Ready section at all, which is what md11 would otherwise be reading",
          "## Ready now" not in M.render_md(manifest, _quiet))


    # --- tv: the twin gains ONE column and stops there ------------------------
    # THE TWIN DOES NOT MIRROR THE HTML AND MUST NOT START. It is a data table
    # read by machines, so what the whole test-evidence feature is allowed to add
    # here is one machine value per task - the same key the HTML filters by, so
    # the two surfaces cannot end up with two vocabularies.
    _ev = {"tasks": {"P2.1": {"key": "no-checks", "label": "No checks ran"},
                     "P1.1": {"key": "passed", "label": "Passed"}}}
    _tev = M.render_md(manifest, summary, None, _ev)
    check("md13 the column carries the MACHINE spelling, never the badge words "
          "- a reader diffing two renders wants the value, not the sentence",
          "| id | title | status | model | risk | commit | done | tests | ADO |"
          in _tev
          and "| no-checks |" in _tev and "| passed |" in _tev
          and "No checks ran" not in _tev)
    check("md14 SECOND-DIRECTION CASE: with no model the table is exactly the "
          "one it always was - same header, same separator, no cell. This is "
          "the case that fails if the column ever becomes unconditional, which "
          "would move every committed twin in the repository",
          "| id | title | status | model | risk | commit | done | ADO |"
          in M.render_md(manifest, summary)
          and "| tests |" not in M.render_md(manifest, summary)
          and M.render_md(manifest, summary) != _tev)
    # NOT `{"tasks": {}}`: an empty index is falsy, so that fixture renders no
    # column at all and every clause below would pass without the branch under
    # test ever running. The model has to hold a view for ONE of the two tasks.
    _partial = M.render_md(manifest, summary, None,
                           {"tasks": {"P1.1": {"key": "passed"}}})
    check("md15 a task the model has no view for renders the em dash this table "
          "already uses for 'nothing recorded', not an empty cell",
          "| tests |" in _partial
          and "| passed |" in _partial
          and [ln for ln in _partial.splitlines()
               if ln.startswith("| P2.1 ")][0].endswith("| — | — |"))
    # THE TWIN HAS NO TITLE ATTRIBUTE, so the sentence the HTML badge carries as
    # its detail needs a line of its own here - once, above the phases - while
    # the column keeps its one machine value. Absent for a readable ledger, which
    # is what keeps every committed twin byte-identical.
    _ur_basis = "the evidence ledger could not be read: disk gone (fixture)"
    _ur = M.render_md(manifest, summary, None,
                      {"tasks": {"P1.1": {"key": "ledger-unreadable"}},
                       "readError": {"error": "disk gone (fixture)",
                                     "basis": _ur_basis}})
    check("md16 a ledger that could not be read is SAID in the twin, once, with "
          "its basis, and the column carries the machine key the HTML filters "
          "by",
          _ur.count(_ur_basis) == 1
          and "| ledger-unreadable |" in _ur
          and _ur.index(_ur_basis) < _ur.index("## "))
    # The generation stamp is wall-clock unless SOURCE_DATE_EPOCH is set, so the
    # comparison drops that one line rather than racing a minute boundary.

    def _unstamped(text):
        return [ln for ln in text.splitlines() if not ln.startswith("repo: ")]
    check("md17 ALLOW: a readable ledger adds no such line - the twin is the "
          "one it always was",
          # The line's own marker, not its wording: an over-firing line would
          # carry whatever basis it was handed, so the words cannot be the test.
          "**Test evidence:**" not in _tev
          and "**Test evidence:**" not in _partial
          and _unstamped(M.render_md(manifest, summary, None,
                                     {"tasks": {"P1.1": {"key": "passed"}},
                                      "readError": None}))
          == _unstamped(_partial))


def _signoff_cases(check):
    """The Markdown twin names sign-off due, off the rollup's flag."""
    import _status_facts
    m = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "finished", "status": "in_progress",
         "tasks": [{"id": "P1.1", "title": "t", "status": "done"}]},
        {"id": "P2", "title": "open", "status": "in_progress",
         "tasks": [{"id": "P2.1", "title": "t", "status": "pending"}]}],
        "bugs": [], "fileIndex": {}}
    text = M.render_md(m, _status_facts.rollup(m, [], []))
    heads = [ln for ln in text.splitlines() if ln.startswith("## P")]
    check("rm-sd1 the heading of a phase awaiting sign-off says so, and a phase with "
          "open work does not: %r" % (heads,),
          any(h.startswith("## P1") and "sign-off due" in h for h in heads)
          and not any(h.startswith("## P2") and "sign-off due" in h for h in heads))


def _verified_cases(check):
    """The Markdown twin carries `_manifest_vocab.VERIFIED`'s own words - the
    SAME data the HTML reads, off `evidence.phases[id].fullRun`, never a second
    computation of them."""
    m = {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "merged", "status": "done",
         "tasks": [{"id": "P1.1", "title": "t", "status": "done"}]}],
        "bugs": [], "fileIndex": {}}
    import _status_facts
    summary = _status_facts.rollup(m, [], [])
    evidence = {"phases": {"P1": {"own": None, "rollup": [],
                                 "fullRun": {"answer": "provisional",
                                             "mergedHead": "deadbeef00cafe12",
                                             "phaseId": "P1"}}}}
    text = M.render_md(m, summary, None, evidence)
    check("rm-vl1 a merged phase's provisional third-place answer reads in the "
          "twin exactly as it reads in the HTML - the same sentence, not a "
          "second spelling of it: %r" % (text[text.find("## P1"):][:400],),
          "record a full run at deadbeef0" in text
          and "/audit:review P1 --full" in text)
    no_full = M.render_md(m, summary, None, {"phases": {"P1": {"own": None,
                                                               "rollup": []}}})
    check("rm-vl2 a phase with no fullRun at all carries no such line - the "
          "byte-identical case the HTML keeps too",
          "record a full run at" not in no_full
          and "whole at" not in no_full)


def _ready_copy_plan(cross):
    """P1 is read from another copy and holds no ready task of its own; P2.1
    depends on P1.1 when `cross`; P3.1 depends on nothing. So with `cross` P1
    contributes to the ready list only through a dependency, and without it
    P1 contributes nothing."""
    p21 = {"id": "P2.1", "title": "t", "status": "pending"}
    if cross:
        p21["dependsOn"] = ["P1.1"]
    return {"meta": {"version": 2}, "phases": [
        {"id": "P1", "title": "elsewhere", "status": "in_progress",
         "tasks": [{"id": "P1.1", "title": "t", "status": "done"},
                   {"id": "P1.2", "title": "t", "status": "blocked"}]},
        {"id": "P2", "title": "waits", "status": "pending", "tasks": [p21]},
        {"id": "P3", "title": "free", "status": "pending",
         "tasks": [{"id": "P3.1", "title": "t", "status": "pending"}]}],
        "bugs": [], "fileIndex": {}}


def _ready_section(text):
    lines = text.splitlines()
    if "## Ready now" not in lines:
        return []
    rest = lines[lines.index("## Ready now") + 1:]
    nxt = [i for i, ln in enumerate(rest) if ln.startswith("## ")]
    return rest[:nxt[0] if nxt else len(rest)]


def _ready_copy_cases(check):
    """Ready now names the copy of every phase that contributed to it - the
    phase of a ready task AND the phase a ready task depends on - in
    `/audit:status`'s wording; the Overall line says, once, that its counts
    include work read from another copy."""
    import _status_facts
    copies = {"P1": {"live": True, "read": True,
                     "basis": "read from the worktree file X"}}
    plan = _ready_copy_plan(True)
    text = M.render_md(plan, _status_facts.rollup(plan, [], [], copies=copies))
    notes = [ln for ln in _ready_section(text) if "worktree file X" in ln]
    check("rm-rc1 a ready task of another phase that depends on a task read "
          "from another copy brings that copy's note into Ready now, once, in "
          "status's words: %r" % (_ready_section(text),),
          notes == ["- phase P1 read from the worktree file X"])
    over = [ln for ln in text.splitlines() if ln.startswith("**Copies:**")]
    check("rm-rc2 ...and the Overall line is followed by the one sentence "
          "saying the counts include work read from another copy: %r" % (over,),
          len(over) == 1 and "read from another copy" in over[0])
    free = _ready_copy_plan(False)
    text2 = M.render_md(free, _status_facts.rollup(free, [], [],
                                                   copies=copies))
    check("rm-rc3 ...and its twin: with no dependency on P1 nothing ready came "
          "from its copy, so Ready now names none: %r" % (_ready_section(text2),),
          "P2.1, P3.1" in _ready_section(text2) and not [
              ln for ln in _ready_section(text2) if "worktree file X" in ln])
    bare = M.render_md(plan, _status_facts.rollup(plan, [], []))
    check("rm-rc4 ...and with no copy at all neither Ready now nor the "
          "Overall line says anything about one",
          "worktree file X" not in bare and "**Copies:**" not in bare)


def _time_fixture():
    """A plan whose one finished task holds 4 min writer, 1 min gate and 2 min
    queued of a 10 min window - 3 min unattributed - and its summary with the
    rollup's `timing` block; and the same plan with no timing record."""
    import _status_facts
    import _task_timing as _tt
    task = {"id": "P1.1", "title": "t", "status": "done",
            "completedAt": "2026-01-01T00:10:00Z",
            "timing": {"firstStartedAt": "2026-01-01T00:00:00Z", "stages": [
                _tt.make_stage("writer", "2026-01-01T00:00:00Z", 240000, "f"),
                _tt.make_stage("gate", "2026-01-01T00:04:00Z", 60000, "f"),
                _tt.make_stage("queued", "2026-01-01T00:05:00Z", 120000, "f",
                               reason="behind P1.2: a next call about it (x)")]}}
    plan = {"meta": {"title": "t"}, "phases": [
        {"id": "P1", "title": "one", "status": "in_progress", "tasks": [
            task, {"id": "P1.2", "title": "u", "status": "pending"}]}]}
    summary = {"valid": True, "findings": 0, "ready": [],
               "tasks": {"total": 2, "byStatus": {}},
               "bugs": {"total": 0, "open": 0, "openHighSeverity": 0},
               "phases": [{"id": "P1", "title": "one", "status": "in_progress",
                           "done": 1, "total": 2}],
               "timing": _status_facts.timing_rollup(plan)}
    bare = dict(summary)
    del bare["timing"]
    return plan, summary, bare


def _time_cases(check):
    plan, summary, bare = _time_fixture()
    md = M.render_md(plan, summary)
    lines = md.splitlines()
    at = lines.index("## Time by step — P1") if "## Time by step — P1" in lines else -1
    block = lines[at:at + 16] if at >= 0 else []
    check("md-t1 the twin carries a time-by-step section per phase: each step's "
          "tasks, median, mean and share, the unattributed row (3 m, 30%%), the "
          "overhead ratio and the task's own split: %r" % (block,),
          "| writer | 1 | 4 m 00 s | 4 m 00 s | 40.0% |" in block
          and "| unattributed | 1 | 3 m 00 s | 3 m 00 s | 30.0% |" in block
          and any(ln.startswith("overhead (wall - writer) / writer: 1.50")
                  for ln in block)
          and "| P1.1 | 10 m 00 s | writer 4 m 00 s, gate 1 m 00 s, queued 2 m "
              "00 s, unattributed 3 m 00 s |" in block)
    check("md-t2 a plan with no timing record has no such section, so its twin "
          "is the one it always was",
          "Time by step" not in M.render_md(plan, bare))


def _selftest():
    def body(check):
        _time_cases(check)
        _cases(check)
        _signoff_cases(check)
        _verified_cases(check)
        _ready_copy_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__report_md.py --selftest\n")
    raise SystemExit(2)
