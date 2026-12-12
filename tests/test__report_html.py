#!/usr/bin/env python3
"""
The cases for `_report_html.py`, moved out of it - an importable helper.

`M` is the module under test; see `test__cli_fmt.py` for why that prefix and not a
`from ... import` list. `_areas`, `_manifest_io` and `_ui_theme` are imported the
way the module under test imports them, because three cases assert IDENTITY
against them (`_tasks_by_id is _manifest_io.tasks_by_id`, `_areas_of is
_areas.areas_of`) or read a shared label - and an identity case only means
anything against the same module object production reached for.

A straight move otherwise: not one case here reads `__file__`, rebinds a global
or builds a path, so nothing in it changed meaning by sitting one directory over.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import html
import json
import re
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (PLUGIN_ROOT: the schema these words must agree with)
from _output import safe_stdio                     # noqa: E402
import _report_html as M                           # noqa: E402
import _ui_theme as _theme                         # noqa: E402  (as _report_html imports it)
import _areas                                      # noqa: E402
import _manifest_io                                # noqa: E402
import _manifest_vocab as _vocab                   # noqa: E402  (owns the segment fold this module binds to)
import _fmt                                        # noqa: E402  (as _report_html imports it: the one duration spelling)
# `_report_html` may NOT import this - the two are layer-mates and the import
# graph refuses the edge - so the evidence-gap vocabulary is spelled in both and
# compared HERE. A suite may import anything, which is what makes this the only
# place the two spellings can be held equal.
import _status_facts                                # noqa: E402
import _evidence_io                                 # noqa: E402  (the read's own sentence, as the view carries it)
import _evidence_view                               # noqa: E402  (builds the view of a subject whose record cannot be read)


def _visible_text(markup):
    """What a reader sees of `markup`: every tag removed, and with it every
    attribute value, which a tooltip is and a sentence on the page is not."""
    return html.unescape(re.sub(r"<[^>]*>", "", markup))


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- e(): escaping is the whole point --------------------------------------
    check("e() escapes a script tag", M.e("<script>alert(1)</script>") ==
          "&lt;script&gt;alert(1)&lt;/script&gt;")
    check("e() escapes quotes (attribute context)",
          M.e('a "quoted" value') == "a &quot;quoted&quot; value")
    check("e() turns None into an empty string, not the word None",
          M.e(None) == "")
    check("e() stringifies non-strings before escaping", M.e(42) == "42")

    # --- e_title(): break opportunities inside one unbroken run ----------------
    _tok = "0123456789abcdef" * 5
    _rt = M.e_title("fix " + _tok + " now")
    check("e_title puts <wbr> inside an unbroken run past the threshold: %r" % (_rt,),
          _rt.count("<wbr>") >= 4 and _rt.replace("<wbr>", "") == "fix " + _tok + " now")
    _plain = "Deduplicate the ledger rows, then re-check the plugins/audit/scripts tree"
    check("e_title leaves ordinary words alone (no <wbr>)",
          M.e_title(_plain) == M.e(_plain))
    _hostile = M.e_title("<b>" + "&" * 60 + "</b>")
    check("e_title still escapes, and never cuts an entity in half: %r" % (_hostile,),
          "<b>" not in _hostile and "&amp;<wbr>" in _hostile
          and "&am<wbr>" not in _hostile and "&a<wbr>" not in _hostile)
    check("e_title of None is empty, like e()", M.e_title(None) == "")
    check("e() itself never emits <wbr> (attributes use it)",
          "<wbr>" not in M.e(_tok))

    # --- _safe_url(): the one gate a URL passes before becoming an href -------
    check("_safe_url accepts https", M._safe_url("https://x.io/a") == "https://x.io/a")
    check("_safe_url accepts http", M._safe_url("http://x.io/a") == "http://x.io/a")
    check("_safe_url rejects javascript:", M._safe_url("javascript:alert(1)") is None)
    check("_safe_url rejects a bare string", M._safe_url("not a url") is None)
    check("_safe_url rejects None", M._safe_url(None) is None)

    # --- _report_basename(): sanitized to a bare filename ----------------------
    check("_report_basename prefers --basename over meta",
          M._report_basename({"reportBasename": "meta-name"}, "cli-name") == "cli-name")
    check("_report_basename falls back to meta.reportBasename",
          M._report_basename({"reportBasename": "meta-name"}, None) == "meta-name")
    check("_report_basename falls back to 'audit-report' with neither",
          M._report_basename({}, None) == "audit-report")
    check("_report_basename strips a leading path (cannot escape --out-dir)",
          M._report_basename({}, "../../etc/passwd") == "passwd")
    check("_report_basename tolerates a given extension",
          M._report_basename({}, "name.html") == "name")
    check("_report_basename strips characters outside [A-Za-z0-9-_]",
          M._report_basename({}, "a b!c") == "abc")

    # --- _tasks_by_id / _areas_of -----------------------------------------------
    _m = {"phases": [{"id": "P1", "tasks": [{"id": "P1.1", "title": "t"}]},
                     "not-a-dict"]}
    check("_tasks_by_id indexes every task across every phase",
          M._tasks_by_id(_m) == {"P1.1": {"id": "P1.1", "title": "t"}})
    check("_tasks_by_id tolerates a malformed phase entry",
          isinstance(M._tasks_by_id({"phases": [None, "x"]}), dict))
    check("_tasks_by_id is the shared implementation, not a copy of it",
          M._tasks_by_id is _manifest_io.tasks_by_id)
    # The ONE input the local copy answered differently: a JSON document whose
    # root is a list survives load_manifest unchanged, and `manifest.get(...)`
    # raised AttributeError on it — render-report crashed where it can now
    # render an empty report. A list is the fixture rather than None because
    # `None.get` and `[].get` both raise, and a list is the shape a real
    # hand-written manifest actually reaches the renderer as.
    def _index_of(manifest):
        """The index, or the raised exception's NAME — never a dict.

        The behaviour under test is "does not raise", so calling it bare would
        take the whole suite down with it and report nothing at all, including
        the ninety-odd cases that have nothing to do with this one. The
        exception name is a sentinel the success path can never produce.
        """
        try:
            return M._tasks_by_id(manifest)
        except Exception as exc:
            return type(exc).__name__

    check("_tasks_by_id returns {} for a non-object manifest root, where the "
          "local copy raised AttributeError",
          _index_of([{"id": "P1"}]) == {} and _index_of(None) == {})
    check("_areas_of wraps a bare string", M._areas_of("frontend") == ["frontend"])
    check("_areas_of passes a list of strings through, dropping junk",
          M._areas_of(["a", 1, "b", None]) == ["a", "b"])
    check("_areas_of returns [] for absent/other types", M._areas_of(None) == []
          and M._areas_of(3) == [])
    # The three cases above ALL pass on the pre-fix local copy — not one of them
    # repeats a tag or pads one, which is how the report kept drawing two chips
    # for `["api","api"]` while every other surface drew one, protected by a
    # green case. The three below are the ones that can tell the copy from
    # `_areas.areas_of`. The dedupe fixture is `["web","api","api"]` rather than
    # the alphabetical `["api","api","web"]` because a set-based dedupe answers
    # that one correctly by accident, and chip order is written order.
    check("_areas_of DEDUPES in written order - a repeated tag is one chip, not "
          "two (the local copy of this function shipped un-deduped)",
          M._areas_of(["api", "api"]) == ["api"]
          and M._areas_of(["web", "api", "api"]) == ["web", "api"])
    check("_areas_of TRIMS, so ' api' and 'api' are the same tag - written "
          "spacing must not split one area into two chips",
          M._areas_of([" api", "api"]) == ["api"]
          and M._areas_of(" frontend ") == ["frontend"])
    check("_areas_of is the shared implementation, not a copy of it",
          M._areas_of is _areas.areas_of)

    # --- _bug_view(): the shared derivation + this file's presentation ----------
    _tbi = {"T1": {"status": "done", "commit": "abc1234"}}
    check("_bug_view reads fixed from a done task when nothing is stored",
          M._bug_view({"taskId": "T1"}, _tbi) == ("fixed", "abc1234"))
    check("_bug_view prefers a stored fixedIn over the task's commit",
          M._bug_view({"taskId": "T1", "fixedIn": "manual"}, _tbi) ==
          ("fixed", "manual"))
    check("_bug_view leaves a wontfix bug alone even if its task is done",
          M._bug_view({"taskId": "T1", "status": "wontfix"}, _tbi) ==
          ("wontfix", "—"))
    check("_bug_view falls back to em dash with no task and no fixedIn",
          M._bug_view({"taskId": "nope", "status": "open"}, _tbi) == ("open", "—"))
    # The falsy-taskId guard this file did not have. The index is built the way
    # audit-status's ready list builds one — WITHOUT the truthy-id filter — so it
    # carries a falsy key, and the bug carries no taskId at all. Unguarded, the
    # lookup finds the ghost task, sees `done`, and reports a bug nobody linked to
    # anything as fixed in someone else's commit. Both stored statuses are
    # deliberately NOT "open": a broken implementation that fell back to "open"
    # would be indistinguishable from a correct one on that value.
    _tbi_unfiltered = {None: {"status": "done", "commit": "ghost1"},
                       "": {"status": "done", "commit": "ghost2"}}
    # The STATUS half must be the shared rule's answer on EVERY input, not merely
    # on a well-formed one. Swept rather than spot-checked: on the tidy rows the
    # old local copy agreed, and a single-fixture case would have been green
    # against exactly the implementation being replaced.
    check("_bug_view defers the status, without exception, to the one shared rule",
          all(M._bug_view(_b, _ix)[0] == _manifest_io.effective_bug_status(_b, _ix)
              for _b, _ix in (({"taskId": "T1", "status": "open"}, _tbi),
                              ({"taskId": "T1", "status": "wontfix"}, _tbi),
                              ({"taskId": "nope", "status": "triaged"}, _tbi),
                              ({"status": "triaged"}, _tbi_unfiltered),
                              ({"status": "in_progress", "taskId": ""},
                               _tbi_unfiltered))))
    check("_bug_view: a bug with NO taskId never matches a None key in an index "
          "built without the truthy-id filter",
          M._bug_view({"status": "triaged"}, _tbi_unfiltered) == ("triaged", "—"))
    check("_bug_view: an EMPTY taskId never matches an '' key either",
          M._bug_view({"status": "in_progress", "taskId": ""}, _tbi_unfiltered)
          == ("in_progress", "—"))
    # The decision on an empty stored `fixedIn`, in both directions. "" means
    # "nothing recorded" and falls through to the task's commit; a real string
    # wins over it. The commit here is a value the em-dash branch cannot produce
    # by accident, so the two readings disagree on a VALUE rather than on a type.
    check("_bug_view: an empty-string fixedIn means 'nothing recorded' and falls "
          "through to the linked task's commit",
          M._bug_view({"taskId": "T1", "fixedIn": ""}, _tbi) == ("fixed", "abc1234"))
    check("_bug_view: an empty fixedIn with no commit to borrow is the placeholder",
          M._bug_view({"taskId": "nope", "status": "triaged", "fixedIn": ""}, _tbi)
          == ("triaged", "—"))
    # The commit is borrowed only where the DERIVATION fired. A stored 'fixed' on
    # a task that is still running must not print that task's commit as the fix.
    check("_bug_view: a stored 'fixed' does not borrow a running task's commit",
          M._bug_view({"taskId": "T2", "status": "fixed"},
                    {"T2": {"status": "in_progress", "commit": "wip5678"}})
          == ("fixed", "—"))

    # --- chips / badges ----------------------------------------------------------
    check("_chip carries the machine value in the attribute and the label in text",
          M._chip("in_progress") == '<span class="chip" data-status="in_progress">%s</span>'
          % M.e(_theme.label("in_progress")))
    check("_chip_buttons humanizes vocabulary but not identifiers",
          "opus</button>" in M._chip_buttons(["opus"], "data-m", "fchip", humanize=False)
          and "opus</button>" not in M._chip_buttons(["done"], "data-s", "fchip"))
    check("_chip_buttons escapes a hostile status value",
          "&lt;script&gt;" in M._chip_buttons(["<script>"], "data-s", "fchip",
                                            humanize=False))
    check("_risk_chip renders only the three known levels",
          '<span class="rchip" data-risk="high">high</span>' == M._risk_chip("high")
          and M._risk_chip("HIGH") == M._risk_chip("high"))
    check("_risk_chip is an em dash for an unknown/null risk",
          '<span class="muted">—</span>' == M._risk_chip(None) == M._risk_chip("extreme"))

    # --- _ado_cell(): a link only when the url is safe --------------------------
    check("_ado_cell links a safe https ado url",
          M._ado_cell({"ado": {"id": 7, "url": "https://dev.azure.com/x/7"}}) ==
          '<a href="https://dev.azure.com/x/7">#7</a>')
    check("_ado_cell renders text-only for an unsafe url (never an href)",
          "href=" not in M._ado_cell({"ado": {"id": 7, "url": "javascript:alert(1)"}})
          and "#7" in M._ado_cell({"ado": {"id": 7, "url": "javascript:alert(1)"}}))
    check("_ado_cell is an em dash with no ado id",
          '<span class="muted">—</span>' == M._ado_cell({}))

    # --- _outcome_text(): descriptive over technical, truncated -----------------
    check("_outcome_text prefers descriptive over technical",
          M._outcome_text({"outcome": {"descriptive": "d", "technical": "t"}}) == "d")
    check("_outcome_text falls back to technical",
          M._outcome_text({"outcome": {"technical": "t"}}) == "t")
    _long = "x" * 100
    check("_outcome_text truncates past 70 chars with an ellipsis",
          M._outcome_text({"outcome": {"descriptive": _long}}) ==
          (_long[:70] + "…"))
    check("_outcome_text is '' with no outcome at all", M._outcome_text({}) == "")

    # --- _short_date() / _timing_cell() -----------------------------------------
    check("_short_date splits an ISO timestamp at T",
          M._short_date("2026-06-28T10:00:00Z") == "2026-06-28")
    check("_short_date passes a bare date through unchanged",
          M._short_date("2026-06-28") == "2026-06-28")
    check("_short_date is '' for None", M._short_date(None) == "")
    check("_timing_cell shows the completed date when done",
          "2026-07-09" in M._timing_cell({"completedAt": "2026-07-09T09:30:00Z"}))
    check("_timing_cell shows a muted started date when only started",
          "muted" in M._timing_cell({"startedAt": "2026-07-01T00:00:00Z"})
          and "2026-07-01" in M._timing_cell({"startedAt": "2026-07-01T00:00:00Z"}))
    check("_timing_cell is an em dash with neither",
          '<span class="muted">—</span>' == M._timing_cell({}))

    # --- _filter_attrs() / _filter_panel(): server-rendered filter state --------
    check("_filter_attrs emits only what is present",
          M._filter_attrs({}) == ""
          and 'data-model="opus"' in M._filter_attrs({"model": "opus"}))
    check("_filter_attrs cuts dates to their date part",
          'data-completed="2026-07-09"' in
          M._filter_attrs({"completedAt": "2026-07-09T09:30:00Z"}))
    _plain = {"phases": [{"tasks": [{"id": "t1"}]}]}
    check("_filter_panel is '' for a plan with no models and no dates",
          M._filter_panel(_plain) == "")
    _withmodel = {"phases": [{"tasks": [{"model": "opus"}]}]}
    check("_filter_panel renders the model chip row when a task has a model",
          'data-m="opus"' in M._filter_panel(_withmodel))
    _withdates = {"phases": [{"tasks": [
        {"startedAt": "2026-07-01T00:00:00Z", "completedAt": "2026-07-09T00:00:00Z"}]}]}
    check("_filter_panel's date range spans the earliest to the latest date",
          'min="2026-07-01" max="2026-07-09"' in M._filter_panel(_withdates))
    # D1: the Area chip row. A tag is enough on its own to earn the panel — the
    # plan below has no models and no dates — and the chips keep the tags'
    # first-seen order, deduped across phases by _areas.used_tags.
    _witharea = {"phases": [
        {"id": "P1", "area": "backend", "tasks": [{"id": "P1.1"}]},
        {"id": "P2", "area": ["web", "backend"], "tasks": []}]}
    _area_panel = M._filter_panel(_witharea)
    check("_filter_panel renders the Area chip row when any phase carries a tag "
          "(a tag alone earns the panel)",
          'id="audit-areas"' in _area_panel
          and 'class="fchip" data-a="backend"' in _area_panel
          and 'data-a="web"' in _area_panel)
    check("_filter_panel keeps area tags in first-seen order, deduped, spelled "
          "as identifiers rather than humanized",
          _area_panel.index('data-a="backend"') < _area_panel.index('data-a="web"')
          and _area_panel.count('data-a="backend"') == 1
          and ">backend</button>" in _area_panel)
    check("_filter_panel omits the Area row for a plan without tags",
          'id="audit-areas"' not in M._filter_panel(_withmodel))

    # --- _global_filter_row(): the sticky bar's compact filter line (C1/C2) ----
    _grow = M._global_filter_row(["b@x.io", "a@x.io"], ["api", "web"],
                               "2026-07-01", "2026-08-02")
    check("_global_filter_row renders author select, area select and the date "
          "pair with the data's own bounds",
          'id="audit-au-select"' in _grow and 'id="audit-area-select"' in _grow
          and 'id="audit-gfrom"' in _grow and 'id="audit-gto"' in _grow
          and _grow.count('min="2026-07-01" max="2026-08-02"') == 2)
    check("_global_filter_row keeps the callers' ordering (authors by spend, "
          "tags first-seen) instead of re-sorting identifiers",
          _grow.index('value="b@x.io"') < _grow.index('value="a@x.io"')
          and _grow.index('value="api"') < _grow.index('value="web"'))
    check("_global_filter_row offers the way back from a range (the All time "
          "reset, hidden until a range is on)",
          'id="audit-gclear" hidden' in _grow)
    _one = M._global_filter_row(["only@x.io"], ["api"], None, None)
    check("_global_filter_row renders no author select for a single author "
          "(a set of one has nothing to filter)",
          'id="audit-au-select"' not in _one)
    # ...but the header still ANSWERS "who worked on this". Reported by a reader
    # who wanted Author beside Area/From/To and, on a solo project, found the
    # whole control missing. A one-option dropdown would be a control whose every
    # use is a no-op - the same defect as a status chip the view can never
    # satisfy - so the bar states the name instead of offering to filter by it.
    check("_global_filter_row STATES the single author rather than offering a "
          "dropdown that could only pick the value it already shows",
          'id="audit-au-only"' in _one and "only@x.io" in _one
          and "Author" in _one
          and "nothing to filter between" in _one)
    check("...and that value is escaped like every other identifier here",
          "&lt;b&gt;" in M._global_filter_row(["<b>"], [], None, None)
          and "<b>" not in M._global_filter_row(["<b>"], [], None, None)
             .replace("&lt;b&gt;", ""))
    check("...and no authors at all still renders nothing, because there is no "
          "fact to state either",
          'id="audit-au-only"' not in M._global_filter_row([], ["api"], None, None))
    check("_global_filter_row is '' with nothing to filter by",
          M._global_filter_row([], [], None, None) == "")
    check("_global_filter_row escapes a hostile tag before it reaches an "
          "attribute",
          "&lt;script&gt;" in M._global_filter_row([], ["<script>"], None, None))

    # --- what each header control scopes, said where it is read -----------------
    # The row used to be labelled "Global filters" while Author narrowed only the
    # Usage section and Area only the phases table. A label is the only place a
    # reader learns the scope, so each visible label carries it, in the words the
    # side nav names those sections with.
    _labels = [m for m in re.findall(r'<span class="tbl">(.*?)</span>(?=<select|<input)',
                                     _grow)]
    check("sc1 each header control's VISIBLE label names the section it narrows "
          "- Author the usage, Area the phases, the date pair both: %r" % (_labels,),
          _labels == ['Author <span class="gfscope">(usage)</span>',
                      'Area <span class="gfscope">(phases)</span>',
                      "Worked from", "to"]
          and _grow.count('<span class="gfscope">(phases &amp; usage)</span>') == 1
          and _grow.index("audit-gto")
          < _grow.index('<span class="gfscope">(phases &amp; usage)'))
    check("sc2 SECOND-DIRECTION CASE: nothing in the row calls itself global any "
          "more - the word was the claim that every control narrows everything, "
          "which none of them does",
          "global" not in _grow.lower())
    check("sc3 each control's accessible name STARTS with its visible label, so a "
          "reader who says what they see reaches the control (label in name): %r"
          % (re.findall(r'aria-label="([^"]*)"', _grow),),
          'aria-label="Author (usage): ' in _grow
          and 'aria-label="Area (phases): ' in _grow
          and 'aria-label="Worked from (phases &amp; usage): ' in _grow
          and 'aria-label="to (phases &amp; usage): ' in _grow)
    # One state, two controls: the header pair and the More-filters pair write the
    # same range. Worded differently they read as two filters that might disagree.
    _fp_dates = M._filter_panel(_withdates)
    check("sc4 the date range is worded ONE way in both of its controls - "
          "'Worked from' and 'to', never 'From', 'between' or 'and': %r"
          % (re.findall(r'<span class="tbl">([^<]*)</span>', _fp_dates),),
          '<span class="tbl">Worked from:</span><input type="date" id="audit-from"'
          in _fp_dates
          and '<span class="tbl">to</span><input type="date" id="audit-to"' in _fp_dates
          and "between" not in _fp_dates and ">and<" not in _fp_dates
          and ">From<" not in _grow)

    # --- the filter controls, announced ------------------------------------------
    # aria-label on a <summary> REPLACES its text as the accessible name, so the
    # active count the script writes into the summary was never announced.
    _fp_all = M._filter_panel({"phases": [
        {"id": "P1", "area": "api", "tasks": [
            {"id": "P1.1", "model": "opus", "startedAt": "2026-07-01T00:00:00Z",
             "completedAt": "2026-07-09T00:00:00Z"}]}]})
    _summ = re.findall(r"<summary\b[^>]*>.*?</summary>", _fp_all)
    check("ax1 the More filters summary carries no aria-label, so its name is its "
          "text - the words AND the active-count slot the script fills: %r" % (_summ,),
          _summ == ['<summary>More filters<span class="fcount" id="audit-fcount">'
                    "</span></summary>"])
    _groups = re.findall(r'<span id="(audit-[a-z]+)" role="group" aria-label="([^"]+)">',
                         _fp_all)
    check("ax2 every chip row in More filters is a labelled group, named by the "
          "label a sighted reader sees beside it: %r" % (_groups,),
          _groups == [("audit-areas", "Area"), ("audit-model", "Model"),
                      ("audit-presets", "Last")]
          and _fp_all.count('role="group"') == 3)

    # --- _ready_now_dl(): the Ready-now definition list (C4) --------------------
    _rm = {"phases": [
        {"id": "P1", "title": "Alpha", "status": "done", "area": ["api", "web"],
         "tasks": [{"id": "P1.1", "title": "done dep", "status": "done"}]},
        {"id": "P2", "title": "Beta", "status": "pending",
         "blockedBy": ["P1"],
         "tasks": [
             {"id": "P2.1", "title": "cleared one", "status": "pending",
              "blockedBy": ["P1.1"], "dependsOn": ["P1.1"]},
             {"id": "P2.2", "title": "free one", "status": "pending"}]}]}
    _rdl = M._ready_now_dl(_rm, ["P2.1", "P2.2"])
    check("_ready_now_dl is a definition list with one term per ready task, "
          "id and title both named",
          _rdl.startswith('<dl class="ready">')
          and _rdl.count("<dt>") == 2 and _rdl.count("<dd>") == 2
          and ">P2.1</code>" in _rdl and "<strong>cleared one</strong>" in _rdl)
    check("_ready_now_dl states the blockers that cleared, with the evidence",
          "depends on P1.1 (done)" in _rdl
          and "blocked by P1.1 (done)" in _rdl
          and "phase blocked by P1 (done)" in _rdl)
    _rdl_area = M._ready_now_dl(
        {"phases": [{"id": "P1", "area": "api",
                     "tasks": [{"id": "P1.1", "title": "t",
                                "status": "pending"}]}]}, ["P1.1"])
    # P2.2 above does NOT earn this line: its own list is empty but its PHASE
    # cleared a blocker, and that context is the more useful sentence. Only a
    # task with no blockers anywhere says nothing ever blocked it.
    check("_ready_now_dl says when nothing ever blocked a task, and only when "
          "nothing did (a cleared phase blocker still counts as context)",
          "Nothing blocked it" in _rdl_area
          and "Nothing blocked it" not in _rdl)
    check("_ready_now_dl carries the phase's area tags in the same chip style "
          "areas wear everywhere else",
          '<span class="area-tag">api</span>' in _rdl_area)
    check("_ready_now_dl names the phase the task sits in",
          'In <span class="mono">P2</span>' in _rdl)
    check("_ready_now_dl is '' for an empty list (the hero line is the empty "
          "state)", M._ready_now_dl(_rm, []) == "")
    check("_ready_now_dl escapes a hostile title",
          "&lt;script&gt;" in M._ready_now_dl(
              {"phases": [{"id": "P1", "tasks": [
                  {"id": "P1.1", "title": "<script>", "status": "pending"}]}]},
              ["P1.1"]))

    # --- _owner_map() / _area_tag_span(): advisory area owners (D4, v0.36) ------
    _own_m = {"meta": {"areas": {"api": {"owner": " ana@x.io "},
                                 "web": {"owner": None},
                                 "db": {"owner": 3},
                                 "ops": {"description": "no owner key"}}}}
    check("_owner_map keeps only tags declaring a non-empty string owner, "
          "trimmed - null, junk and undeclared all read as nobody",
          M._owner_map(_own_m) == {"api": "ana@x.io"})
    check("_owner_map is {} for a manifest without a registry",
          M._owner_map({}) == {} and M._owner_map(None) == {})
    check("_area_tag_span with no owner is byte-identical to the bare chip",
          M._area_tag_span("web", {"api": "a@x.io"})
          == '<span class="area-tag">web</span>')
    check("_area_tag_span with an owner wears the advisory suffix and the "
          "panel's exact title wording",
          M._area_tag_span("api", {"api": "ana@x.io"})
          == '<span class="area-tag" title="owner: ana@x.io">api'
             '<span class="aown"> — ana@x.io</span></span>')
    check("_area_tag_span escapes a hostile owner",
          "&lt;script&gt;" in M._area_tag_span("api", {"api": "<script>"})
          and "<script>" not in M._area_tag_span("api", {"api": "<script>"}))
    check("_chip_buttons titles: an entry in `titles` becomes the chip's title "
          "attribute, and an untitled chip keeps the pinned untitled shape",
          '<button type="button" class="fchip" data-a="api" '
          'title="owner: a@x.io" aria-pressed="false">api</button>'
          == M._chip_buttons(["api"], "data-a", "fchip", humanize=False,
                           titles={"api": "owner: a@x.io"})
          and '<button type="button" class="fchip" data-a="api" '
              'aria-pressed="false">api</button>'
          == M._chip_buttons(["api"], "data-a", "fchip", humanize=False))
    check("_filter_panel titles its area chips from the registry",
          'data-a="backend" title="owner: bo@x.io"' in M._filter_panel(
              dict(_witharea, meta={"areas": {"backend": {"owner": "bo@x.io"}}}))
          and 'title="owner:' not in _area_panel)
    check("_global_filter_row titles its options the same way, and only where "
          "an owner is declared",
          '<option value="api" title="owner: ana@x.io">api</option>'
          in M._global_filter_row([], ["api", "web"], None, None,
                                owners={"api": "ana@x.io"})
          and '<option value="web">web</option>'
          in M._global_filter_row([], ["api", "web"], None, None,
                                owners={"api": "ana@x.io"}))
    check("_ready_now_dl wears the same suffix on its tags",
          '<span class="aown"> — ro@x.io</span>' in M._ready_now_dl(
              {"meta": {"areas": {"api": {"owner": "ro@x.io"}}},
               "phases": [{"id": "P1", "area": "api",
                           "tasks": [{"id": "P1.1", "title": "t",
                                      "status": "pending"}]}]}, ["P1.1"]))

    # --- _seg_of(): the segment a phase row files under (D1, v0.36) -------------
    check("_seg_of maps in_progress and blocked to active, BOTH terminal states "
          "to the archive, and everything else - pending, unknown, None - to "
          "pending",
          M._seg_of("in_progress") == "active" and M._seg_of("blocked") == "active"
          and M._seg_of("done") == "archived" and M._seg_of("cancelled") == "archived"
          and M._seg_of("pending") == "pending"
          and M._seg_of("weird") == "pending" and M._seg_of(None) == "pending")
    check("VIEW_SEGS names the three views, and 'active' covers the two "
          "segments of unfinished work - a reader asking what is left means "
          "pending too",
          set(M.VIEW_SEGS) == {"active", "archived", "all"}
          and M.VIEW_SEGS["active"] == ("active", "pending")
          and M.VIEW_SEGS["all"] == M.SEG_ORDER)
    # ...and all three are the LAYER-1 vocabulary, not a copy of it. Pinned with
    # `is`, which is the only assertion that can tell the two apart: a pasted-back
    # literal satisfies every equality above and fails here. This matters because
    # the fold now has a third reader - `/audit:status --view` - and the moment two
    # of the three carry their own copy, they agree until one of them learns a word.
    # `_manifest_rules`' re-exports are pinned the same way, for the same reason.
    check("the segment fold IS `_manifest_vocab`'s and is not re-stated here: a "
          "second copy is how a vocabulary stops being one, and only `is` can "
          "see the difference. _seg_of=%r vs segment_of=%r"
          % (M._seg_of, _vocab.segment_of),
          M._seg_of is _vocab.segment_of
          and M.SEG_ORDER is _vocab.SEGMENTS
          and M.VIEW_SEGS is _vocab.VIEW_SEGS)

    # --- tm / sha: the two table cells a reader has to ACT on --------------------
    check("tm the completion cell carries the clock, not just the day - two "
          "tasks finishing on one day is the case the column is read for",
          M._stamp("2026-06-28T10:04:59Z") == "2026-06-28 10:04"
          and M._stamp("2026-06-28") == "2026-06-28" and M._stamp(None) == ""
          and "2026-06-28 10:04" in M._timing_cell({"completedAt": "2026-06-28T10:04:59Z"}))
    check("tm ...and the full stamps stay on hover, both of them",
          "started 2026-06-28T09:00:00Z" in M._timing_cell(
              {"startedAt": "2026-06-28T09:00:00Z",
               "completedAt": "2026-06-28T10:04:59Z"}))
    check("sha the commit cell shows nine characters and copies FORTY - nine is "
          "not what cherry-pick wants",
          "abc1234de" in M._commit_cell({"commit": "abc1234de567890"})
          and 'data-copy="abc1234de567890"' in M._commit_cell(
              {"commit": "abc1234de567890"})
          and "btn-copy" in M._commit_cell({"commit": "abc1234de567890"}))
    check("sha a task with no commit gets an em dash and no button to press",
          "btn-copy" not in M._commit_cell({})
          and "\u2014" in M._commit_cell({"commit": "  "}))

    # --- _phase_meta_div() / _bar() ----------------------------------------------
    check("_phase_meta_div is '' with nothing to say",
          M._phase_meta_div({}) == "")
    check("_phase_meta_div joins present bits with a middot, all escaped",
          "branch audit/p1" in M._phase_meta_div({"branch": "audit/p1"})
          and "&lt;script&gt;" in M._phase_meta_div({"summary": "<script>"}))
    check("_bar computes a rounded percentage",
          '--w:50%' in M._bar(1, 2) and "1/2" in M._bar(1, 2))
    check("_bar is 0% for a zero total (never a ZeroDivisionError)",
          '--w:0%' in M._bar(0, 0) and "0/0" in M._bar(0, 0))
    check("_phase_meta_div leads with the priority pin - the only bit that "
          "answers WHEN this runs rather than what it is",
          M._phase_meta_div({"priority": 2, "branch": "audit/p1"})
          .index("priority 2")
          < M._phase_meta_div({"priority": 2, "branch": "audit/p1"})
          .index("branch audit/p1"),
          M._phase_meta_div({"priority": 2, "branch": "audit/p1"}))
    check("...and a `priority` the run does not honour draws NO badge, because "
          "it is read through `_priority.tier_of` rather than off the field - a "
          "badge from the raw value would advertise a pin nothing follows",
          M._phase_meta_div({"priority": "2"}) == ""
          and M._phase_meta_div({"priority": 0}) == "",
          M._phase_meta_div({"priority": "2"}))
    check("SECOND-DIRECTION CASE: an unpinned phase's sub-line is what it always "
          "was. Reads vacuous, and is the only case that fails if the badge "
          "becomes unconditional and every phase grows a 'priority None'",
          M._phase_meta_div({"branch": "audit/p1"}) == M._phase_meta_div(
              {"branch": "audit/p1", "priority": None}),
          M._phase_meta_div({"branch": "audit/p1"}))
    check("a merged phase whose status never caught up to done names the gap "
          "beside its own merge timestamp, rather than leaving 'in progress' "
          "(the chip two cells over) and 'merged ...' to contradict each "
          "other unremarked",
          "sign-off not recorded" in M._phase_meta_div(
              {"status": "in_progress", "mergedAt": "2026-01-01T00:00:00Z"}),
          M._phase_meta_div({"status": "in_progress",
                             "mergedAt": "2026-01-01T00:00:00Z"}))
    check("SECOND-DIRECTION CASE: a phase that merged AND whose status DID "
          "flip to done gets no such note - the case that fails if the gap "
          "note fires on every merged phase instead of only the stale ones",
          "sign-off not recorded" not in M._phase_meta_div(
              {"status": "done", "mergedAt": "2026-01-01T00:00:00Z"}),
          M._phase_meta_div({"status": "done",
                             "mergedAt": "2026-01-01T00:00:00Z"}))
    check("...and a phase with no mergedAt at all gets no note either, "
          "whatever its status - the note is about a merge that outran its "
          "own bookkeeping, not about status alone",
          "sign-off not recorded" not in M._phase_meta_div(
              {"status": "in_progress"}))
    _signed_merged = {"status": "in_progress", "mergedAt": "2026-01-01T00:00:00Z",
                      "branch": "audit/p1", "review": {"status": "passed"},
                      "tasks": [{"id": "P1.1", "status": "done"}]}
    check("rh-ds1 a phase signed off AND merged is done by derivation, so it carries "
          "no 'sign-off not recorded' note even though its stored status never "
          "moved - the note is about a missing sign-off, and this one has it",
          "sign-off not recorded" not in M._phase_meta_div(_signed_merged),
          M._phase_meta_div(_signed_merged))
    _due = {"status": "in_progress", "tasks": [{"id": "P1.1", "status": "done"},
                                               {"id": "P1.2", "status": "cancelled"}]}
    check("rh-ds2 a phase whose every task is terminal and whose sign-off is not "
          "recorded says 'sign-off due' on its meta line - the chip still reads "
          "in progress and would otherwise be taken for work in flight",
          "sign-off due" in M._phase_meta_div(_due), M._phase_meta_div(_due))
    check("rh-ds3 SECOND DIRECTION: a phase with open work says no such thing",
          "sign-off due" not in M._phase_meta_div(
              {"status": "in_progress", "tasks": [{"id": "P1.1", "status": "pending"}]}))

    # --- any_phase_pinned() / phase_ranks(): the sort option's basis ------------
    # The rank the page hands its sort control, and the one predicate that
    # decides whether the control is offered at all. Both halves have to come
    # from ONE answer: a select with no ranks on the rows is a dropdown that
    # reorders nothing, and ranks with no select is dead weight.
    _pinned = {"phases": [{"id": "A"}, {"id": "B", "priority": 3},
                          {"id": "C"}, {"id": "D", "priority": 1}]}
    check("pr-h1 phase_ranks puts the pinned phases first by tier and leaves the "
          "rest in manifest order - D (tier 1), then B (tier 3), then A and C "
          "where they were written",
          M.phase_ranks(_pinned) == [2, 1, 3, 0],
          repr(M.phase_ranks(_pinned)))
    # ABSENT MEANS ZERO, COMPUTED rather than described. dd60a11 shipped two case
    # labels that named the ordering a mutation produces and named it wrongly, so
    # the naive comparator is built here and the two are compared - a computed
    # disagreement cannot rot into agreement the way a sentence can.
    _items = _pinned["phases"]
    _as_zero = [0] * len(_items)
    for _r, _i in enumerate(sorted(range(len(_items)),
                                   key=lambda i: (_items[i].get("priority") or 0, i))):
        _as_zero[_i] = _r
    check("pr-h1b ...and an absent tier is a CLASS, not tier 0: under a "
          "comparator that read a missing priority as zero this same plan ranks "
          "differently, which is what makes the fixture able to tell the two "
          "implementations apart at all",
          M.phase_ranks(_pinned) != _as_zero,
          "honoured=%r  absent-as-zero=%r" % (M.phase_ranks(_pinned), _as_zero))
    check("pr-h2 ...and the ranks are positional against the SAME filtered list "
          "the rollup and the table rows are zipped from, so a non-dict entry "
          "cannot slide the alignment by one",
          M.phase_ranks({"phases": ["junk", {"id": "B", "priority": 1},
                                    {"id": "A"}]}) == [0, 1],
          repr(M.phase_ranks({"phases": ["junk", {"id": "B", "priority": 1},
                                         {"id": "A"}]})))
    check("pr-h3 a tier the run does not honour is not a pin: read through "
          "_priority.tier_of, so `priority: \"1\"` and `priority: 0` leave the "
          "plan with nothing to sort by and the control unoffered",
          M.any_phase_pinned({"phases": [{"id": "A", "priority": "1"},
                                         {"id": "B", "priority": 0}]}) is False
          and M.phase_ranks({"phases": [{"id": "A", "priority": "1"}]}) == [])
    check("pr-h4 SECOND-DIRECTION CASE: a plan with no priority at all gets NO "
          "ranks, so no row grows the attribute and no control is drawn. Reads "
          "vacuous, passes by construction on the code before the sort option, "
          "and is the one case that fails if an absent tier ever becomes tier 0 "
          "- which would pin every phase in every plan ever rendered",
          M.phase_ranks({"phases": [{"id": "A"}, {"id": "B"}]}) == []
          and M.any_phase_pinned({"phases": [{"id": "A"}, {"id": "B"}]}) is False
          and M.any_phase_pinned({}) is False)


    # --- tv: the test-gate vocabulary, and the derivation behind the badge ----
    # THE BADGE IS THE STATUS AND THE MARKERS ARE NOT. Every case below is a
    # PAIR over one input: change exactly one field and assert the answer moves,
    # because the failure this whole area guards against is two states rendering
    # alike.
    check("tv1 a pointer with no runId points at nothing, so it reads as no "
          "block at all - and one WITH a runId reads as a pointer, so this is "
          "not a function that always answers None",
          M.tev_pointer({"testEvidence": {"status": "passed"}}) is None
          and M.tev_pointer({"testEvidence": {"runId": "R"}}) == {"runId": "R"}
          and M.tev_pointer({}) is None
          and M.tev_pointer("not-a-dict") is None)
    # THE SCHEMA SAYS `runId` IS A STRING, and the panel reads it as one. A
    # truthy number or boolean used to count as a pointer here and as none on
    # the panel - two words for one subject. One rule, both surfaces.
    check("tv1b a runId that is not a string points at nothing either - a "
          "number or a boolean is not a run id the ledger could hold",
          M.tev_pointer({"testEvidence": {"runId": 7}}) is None
          and M.tev_pointer({"testEvidence": {"runId": True}}) is None
          and M.tev_pointer({"testEvidence": {"runId": "7"}}) == {"runId": "7"})
    check("tv2 a gate is configured when the TASK declares one, when its PHASE "
          "declares one, and not when neither does - absent and empty are one "
          "answer, exactly as run-test-gate.gate_of takes them",
          M.tev_configured({"tests": {"gate": ["x"]}}, {}) is True
          and M.tev_configured({}, {"testGate": ["x"]}) is True
          and M.tev_configured({"tests": {"gate": []}}, {"testGate": []}) is False
          and M.tev_configured({}, {}) is False)
    check("tv2b ...and an ALL-BLANK gate is no gate, on the task and on the phase - "
          "the runner never runs a blank entry, and a report that counted one "
          "would show 'configured' over a task nothing can measure",
          M.tev_configured({"tests": {"gate": ["  ", ""]}},
                           {"testGate": ["  "]}) is False
          and M.tev_configured({"tests": {"gate": ["  "]}},
                               {"testGate": ["x"]}) is True)

    # `ran` / `treeMutated` / `coverage`: one row, one field moved at a time.
    def _row(**over):
        obs = {"ranTotal": 3, "treeMutated": [], "coverage": ["a.py"]}
        obs.update(over)
        return {"status": "passed", "observations": obs,
                "treeMutated": obs["treeMutated"]}

    check("tv3 treeMutated None is 'tree unknown' and treeMutated [] is NO "
          "marker at all - a truthy test would make these one answer, which is "
          "the merge run-test-gate refuses in its own renderer",
          ("tree-unknown", "tree unknown") in M.tev_flags(_row(treeMutated=None))
          and not [k for k, _w in M.tev_flags(_row(treeMutated=[]))
                   if k.startswith("tree-")])
    check("tv3b ...and a populated list is the third answer",
          ("tree-mutated", "tree mutated")
          in M.tev_flags(_row(treeMutated=["a.py"])))
    check("tv4 coverage None is 'coverage unknown' and coverage [] is 'no "
          "overlap' - the question nobody could ask against the question "
          "answered no",
          ("coverage-unknown", "coverage unknown")
          in M.tev_flags(_row(coverage=None))
          and ("no-overlap", "no overlap") in M.tev_flags(_row(coverage=[]))
          and not [k for k, _w in M.tev_flags(_row(coverage=["a.py"]))
                   if k in ("no-overlap", "coverage-unknown")])
    check("tv5 ranTotal None earns 'checks unknown' and a POSITIVE ZERO does "
          "not - zero is a count the runner really reported and null is no "
          "count at all",
          ("checks-unknown", "checks unknown") in M.tev_flags(_row(ranTotal=None))
          and "checks-unknown" not in [k for k, _w in M.tev_flags(_row(ranTotal=0))]
          and "checks-unknown" not in [k for k, _w in M.tev_flags(_row(ranTotal=3))])

    _ptr = {"runId": "R", "status": "passed", "at": "t"}
    check("tv6 the three no-run states are three keys, three sentences and "
          "three different sets of words - never one grey blob",
          [M.tev_view(None, None, True)["key"],
           M.tev_view(None, None, False)["key"],
           M.tev_view(_ptr, None, True)["key"]]
          == ["no-evidence", "no-gate", "dangling"]
          and len({M.tev_view(None, None, True)["why"],
                   M.tev_view(None, None, False)["why"],
                   M.tev_view(_ptr, None, True)["why"]}) == 3)
    # ANOTHER NO-RUN STATE, AND IT IS NOT `dangling`. A pointer whose run could
    # not be looked up because the READ failed says nothing about whether the
    # ledger holds it, so the badge word itself has to differ - a sentence only
    # in the title leaves the visible word claiming the evidence is missing.
    _tv_ur = M.tev_view(_ptr, None, True, read_error="disk gone (fixture)")
    _tv_urcell = M._tev_cell(_tv_ur)
    check("tv6a a pointer whose ledger could not be READ is its own key and its "
          "own word, with the read error's one basis sentence as its detail, "
          "and it ranks in the no-run tail beside `dangling`: %r" % (_tv_ur,),
          (_tv_ur["key"], _tv_ur["label"])
          == ("ledger-unreadable", "Ledger unreadable")
          and M.TEV_LABELS.get("ledger-unreadable") == "Ledger unreadable"
          and M.ledger_read_basis("disk gone (fixture)") in _tv_ur["why"]
          and "run R" in _tv_ur["why"]
          and _tv_ur["row"] is None and _tv_ur["flags"] == []
          and _tv_urcell.count('data-tev="ledger-unreadable"') == 1
          and _tv_urcell.count(">Ledger unreadable<") == 1
          and "ledger-unreadable" in M.TEV_ORDER
          and M.TEV_ORDER.index("could-not-run")
          < M.TEV_ORDER.index("ledger-unreadable")
          < M.TEV_ORDER.index("no-gate"))
    check("tv6a2 ALLOW: with no read error the same pointer is still "
          "`dangling`, and a row that WAS found wins over a read error nobody "
          "should have passed beside it",
          M.tev_view(_ptr, None, True)["key"] == "dangling"
          and M.tev_view(_ptr, None, True, read_error=None)["label"]
          == "Pointer without evidence"
          and M.tev_view(_ptr, {"runId": "R", "status": "passed"}, True,
                         read_error="x")["key"] == "passed")
    check("tv6a3 the read error travels as ONE payload shape, built in one "
          "place for both surfaces: the error verbatim and the basis sentence",
          M.tev_read_error("disk gone (fixture)")
          == {"error": "disk gone (fixture)",
              "basis": M.ledger_read_basis("disk gone (fixture)")}
          and "could not be read" in M.ledger_read_basis("x")
          # ...and the words are the vocabulary's template, not this module's.
          and M.ledger_read_basis("x") == _vocab.LEDGER_READ_FAILED % ("x",))
    # ONE WORDING IN THE TREE. The sentence is a `%s` template in
    # `_manifest_vocab` and every surface fills it; a second copy anywhere under
    # scripts/ or hooks/ is two wordings of one failure the day either is edited.
    # Read as TEXT over the template's own tail, which is the shape a copy takes.
    # The third shape is the PARAPHRASE: the same fact worded actively, which a
    # scan for the template's own tail would never see.
    _lr_tails = ("ledger could not be read: %s", "ledger lives could not be resolved: %s",
                 "could not read the evidence ledger")
    _lr_homes = []
    for _lr_dir in (_output.SCRIPTS_DIR, _output.HOOKS_DIR):
        for _lr_root, _lr_subs, _lr_files in os.walk(_lr_dir):
            for _lr_name in _lr_files:
                if not _lr_name.endswith(".py"):
                    continue
                with open(os.path.join(_lr_root, _lr_name),
                          encoding="utf-8") as _lr_fh:
                    _lr_text = _lr_fh.read()
                    _lr_homes += [_lr_name for _t in _lr_tails if _t in _lr_text]
    check("tv6a4 the ledger-read failure, and the failure to locate that ledger, "
          "are each worded in ONE place - a template in _manifest_vocab - and "
          "nowhere else under scripts/ or hooks/, paraphrased or not: %r"
          % (sorted(_lr_homes),),
          sorted(_lr_homes) == ["_manifest_vocab.py", "_manifest_vocab.py"])
    # --- tv6b..tv6g: the evidence boundary, as the badge tells it ------------
    # FOUR SENTENCES WHERE THERE WERE THREE. `No evidence` used to answer for
    # work finished before this plan could record anything, which is the state a
    # mid-flight adopter's plan is FULL of - and it reads as neglect while the
    # gate reports green. The class is `_status_facts.evidence_gap`'s, never
    # re-derived here, so the badge and the gate's verdict cannot disagree.
    check("tv6b the gap classes and the badge keys are ONE table, total over "
          "`_status_facts.GAP_CLASSES` - a class added there without a word "
          "here would render as a class this build silently calls `no-evidence`",
          sorted(M.TEV_GAP_KEYS) == sorted(_status_facts.GAP_CLASSES),
          "%r vs %r" % (sorted(M.TEV_GAP_KEYS),
                        sorted(_status_facts.GAP_CLASSES)))
    check("tv6b2 ...and so is the table of REASONS, which is keyed by the class "
          "and not by the badge key precisely because two classes share one word",
          sorted(M._TEV_GAP_WHY) == sorted(_status_facts.GAP_CLASSES),
          repr(sorted(M._TEV_GAP_WHY)))
    check("tv6c each class earns a different SENTENCE, and two of the three a "
          "different word - `sinceBoundary` shares `No evidence` on purpose, "
          "because its repair is the same one and its reason is not",
          len(set(M._TEV_GAP_WHY.values())) == len(M._TEV_GAP_WHY)
          and sorted(set(M.TEV_GAP_KEYS.values())) == ["before-recording",
                                                       "no-evidence", "undated"])
    check("tv6c2 ...and the class that shares the word does not share the "
          "sentence with the subject NOBODY classified - 'why was my neighbour "
          "excused and this one not' is the question a mid-flight reader has",
          M.tev_view(None, None, True,
                     gap=_status_facts.GAP_SINCE, basis="B")["why"]
          != M.tev_view(None, None, True, gap=None)["why"]
          and M.tev_view(None, None, True,
                         gap=_status_facts.GAP_SINCE,
                         basis="B")["label"]
          == M.tev_view(None, None, True, gap=None)["label"])
    check("tv6d a done subject with a gate and no pointer reads `Before "
          "recording` when the boundary excused it and `No evidence` when it "
          "did not - the two are what a reader acts on differently",
          M.tev_view(None, None, True,
                     gap=_status_facts.GAP_BEFORE)["label"] == "Before recording"
          and M.tev_view(None, None, True,
                         gap=_status_facts.GAP_SINCE)["label"] == "No evidence"
          and M.tev_view(None, None, True, gap=None)["label"] == "No evidence")
    check("tv6e ...and the third class is said too: `undated` is a FAILURE the "
          "gate names apart, and a reader shown `No evidence` for it is sent to "
          "run a gate when the repair is to set the completion stamp",
          M.tev_view(None, None, True,
                     gap=_status_facts.GAP_UNDATED)["key"] == "undated"
          and M.tev_view(None, None, True,
                         gap=_status_facts.GAP_UNDATED)["label"]
          != M.TEV_LABELS["no-evidence"])
    check("tv6f a subject NOTHING GRADES stays `No gate configured` whatever "
          "the boundary says - a gate that was never declared could not have "
          "run before OR after recording began, so the boundary changes no "
          "repair here",
          [M.tev_view(None, None, False, gap=g)["key"]
           for g in _status_facts.GAP_CLASSES] == ["no-gate"] * 3)
    check("tv6g the excuse carries the BASIS that licenses it, and says so when "
          "it was handed none - an excuse with nothing behind it is the claim "
          "this whole mechanism exists to refuse",
          "the earliest recorded run is X" in M.tev_view(
              None, None, True, gap=_status_facts.GAP_BEFORE,
              basis="the earliest recorded run is X")["why"]
          and "no basis" in M.tev_view(
              None, None, True, gap=_status_facts.GAP_BEFORE)["why"])
    check("tv6h a gap class this build does not know is NAMED rather than "
          "folded into `no-evidence`, the same reading tv8 takes of a status "
          "word from a newer plugin",
          M.tev_view(None, None, True, gap="afterTheHeatDeath")["known"] is False
          and M.tev_view(None, None, True,
                         gap="afterTheHeatDeath")["key"] == "afterTheHeatDeath"
          and M.tev_view(None, None, True,
                         gap=_status_facts.GAP_BEFORE)["known"] is True)
    check("tv7 the LEDGER decides the verdict, not the cached pointer: a "
          "pointer saying passed over a row saying failed renders Failed",
          M.tev_view({"runId": "R", "status": "passed"},
                     {"status": "failed"}, True)["key"] == "failed"
          and M.tev_view({"runId": "R", "status": "failed"},
                         {"status": "passed"}, True)["key"] == "passed")
    check("tv8 a word this build does not know is NAMED, never folded into "
          "failed - the schema promises the enum may gain members",
          M.tev_view(_ptr, {"status": "sandbagged"}, True)["key"] == "sandbagged"
          and M.tev_view(_ptr, {"status": "sandbagged"}, True)["known"] is False
          and M.tev_view(_ptr, {"status": "failed"}, True)["known"] is True)
    check("tv8b ...and it still renders words a person can read rather than "
          "an empty badge",
          M.tev_view(_ptr, {"status": "sandbagged"}, True)["label"] == "Sandbagged"
          and M.tev_view(_ptr, {"status": ""}, True)["label"]
          == "Unrecognised status")
    # AND THE CLASS THIS CLOSES. `TEV_RUN_STATUSES`, `TEV_LABELS` and
    # `TEV_ORDER` are three LITERAL tables spelled here rather than read - the
    # layer graph refuses the edge to the module that owns the enum, and this
    # file walks no schema. Nothing held them against the schema, so the enum
    # gained `gate-mutated` and every case here stayed green while the report
    # rendered a refusing verdict through the UNRECOGNISED arm: "this build does
    # not recognise the status", said by the build that ships the schema
    # declaring it, in the pending grey, sorted after `no-gate`. tv8b passed on
    # that, because a humanised word IS readable words. The panel's own suite
    # already derived this comparison (`test__panel_page.py:ev2`); the report's
    # did not, and that asymmetry is the defect rather than the missing row.
    with open(os.path.join(_output.PLUGIN_ROOT, "schema",
                           "audit-plan.schema.json"), encoding="utf-8") as _fh:
        _tv_enum = (((((json.load(_fh).get("$defs") or {})
                       .get("testEvidence") or {}).get("properties") or {})
                     .get("status") or {}).get("enum") or [])
    check("tv8c the words a run may answer with are the SCHEMA's, compared "
          "rather than commented - so the enum gaining a member goes red HERE "
          "and somebody decides what this surface calls it, instead of the "
          "report quietly reporting a word it ships the declaration for as one "
          "it has never heard of: %r vs %r" % (sorted(M.TEV_RUN_STATUSES),
                                               sorted(_tv_enum)),
          bool(_tv_enum) and sorted(M.TEV_RUN_STATUSES) == sorted(_tv_enum))
    _tv_unlabelled = [w for w in M.TEV_RUN_STATUSES if w not in M.TEV_LABELS]
    _tv_unordered = [w for w in M.TEV_RUN_STATUSES if w not in M.TEV_ORDER]
    check("tv8d ...and all three tables are TOTAL over it. A status with no "
          "label renders an empty badge and one with no place in the order "
          "sorts into the unknown tail, and either is the same silence tv8c "
          "exists to break: unlabelled %r, unordered %r"
          % (_tv_unlabelled, _tv_unordered),
          _tv_unlabelled == [] and _tv_unordered == [])
    # `status` at the TOP level, the way tv9 spells it: `_row(**over)` folds its
    # keyword arguments into `observations`, so `_row(status=...)` would leave
    # the row saying `passed` and this case would be about the fixture.
    _tv_gm = M.tev_view(_ptr, dict(_row(treeMutated=["src/a.py"]),
                                   status="gate-mutated"), True)
    # RANKED THROUGH A DICT AND NOT `.index()`, so a word missing from the table
    # ranks PAST the end and fails the comparison instead of raising. `.index()`
    # here took the rest of the body down with it when the mutation that drops
    # the word from `TEV_ORDER` was run, which loses every case below this one -
    # tv8d had already named that mutation, so the verdict was still honest, but
    # a case that raises is a case that stops the suite.
    _tv_last = len(M.TEV_ORDER)
    _tv_rank = dict((k, i) for i, k in enumerate(M.TEV_ORDER))
    _tv_tail = min(_tv_rank.get(k, _tv_last) for k in
                   ("dangling", "undated", "no-evidence", "before-recording",
                    "no-gate"))
    check("tv8e a `gate-mutated` run is a verdict this build KNOWS - labelled, "
          "not humanised - and it is ordered among the verdicts rather than in "
          "the no-run tail, because a run reached it having executed every "
          "command. The mark still rides beside the badge, which is the rule "
          "that let the fault hide: the tree was always said and the VERDICT "
          "was not: %r" % ((_tv_gm["key"], _tv_gm["label"], _tv_gm["known"]),),
          _tv_gm["key"] == "gate-mutated"
          and _tv_gm["label"] == "Gate mutated the tree"
          and _tv_gm["known"] is True
          # ...and NOT the two readings either side of it. `failed` is the word
          # the schema forbids folding it into; `Gate mutated` is what the
          # humaniser produces, so a table row that was never added would answer
          # the label clause by accident.
          and _tv_gm["key"] != "failed"
          and _tv_gm["label"] != _theme.label("gate-mutated")
          and _tv_rank.get("gate-mutated", _tv_last) < _tv_tail
          and "tree-mutated" in set(k for k, _w in _tv_gm["flags"]))
    check("tv9 the badge carries the STATUS and the markers are rendered "
          "beside it, so a run that failed AND rewrote the tree says both",
          M._tev_cell(M.tev_view(_ptr, _row(status="failed", treeMutated=["a"]),
                                 True)).count("<span") == 2
          and 'data-tev="failed"' in M._tev_cell(
              M.tev_view(_ptr, dict(_row(treeMutated=["a"]), status="failed"), True))
          and 'data-tevf="tree-mutated"' in M._tev_cell(
              M.tev_view(_ptr, dict(_row(treeMutated=["a"]), status="failed"), True)))
    check("tv9b ...and a clean run carries the badge alone, so tv9 is counting "
          "a marker and not counting spans",
          M._tev_cell(M.tev_view(_ptr, _row(), True)).count("<span") == 1)
    # The drawer already prints `scope`, which is the POINTER SUBJECT, so a
    # reader looking for "which gate ran" met a field answering a different
    # question. These cases hold the new line to what the row SAYS and to nothing
    # else - the row is where the claim has to come from, and a renderer that
    # inferred provenance from `scope` would publish the exact misreading the
    # field exists to end.
    check("tv9c the drawer names WHICH declaration the steps came from, and the "
          "fallback says the task declares none - `the phase's testGate` beside "
          "a task is a different claim from that task's own gate having passed",
          M._tev_gate_text({"gateSource": "task"}) == "this task's own tests.gate"
          and "declares none" in M._tev_gate_text({"gateSource": "phase",
                                                   "taskId": "P1.2"})
          and "declares none" not in M._tev_gate_text({"gateSource": "phase"}))
    check("tv9d ...and a row that does not SAY renders no line at all rather "
          "than borrowing `scope`. Every row recorded before the field existed "
          "carries a scope and no provenance, so a renderer falling back to it "
          "would put a provenance claim on the whole committed ledger",
          M._tev_gate_text({"scope": "task"}) == ""
          and M._tev_gate_text({}) == ""
          and M._tev_gate_text({"gateSource": "", "scope": "phase"}) == "")
    check("tv9e ...and a word this build does not know is NAMED, the reading "
          "tv8 already takes of a status from a newer plugin: the vocabulary is "
          "declared open, so folding an unknown into one of the two known "
          "answers would publish a provenance nobody recorded",
          M._tev_gate_text({"gateSource": "derived"}) == "derived")
    _prov_row = dict(_row(), gateSource="phase", taskId="P1.2",
                     runId="R", ts="t", durationMs=5)
    _prov_html = M._tev_detail_col(M.tev_view(_ptr, _prov_row, True))
    _bare_html = M._tev_detail_col(M.tev_view(_ptr, dict(_row(), runId="R",
                                                         ts="t", durationMs=5),
                                              True))
    check("tv9f ...and the drawer actually carries the line when the row has it "
          "and NONE when it does not, counted rather than found: the cell is "
          "dropped by the same empty-value rule every other pair obeys, which "
          "is what keeps a row recorded before the field rendering as it did: "
          "%r" % ((_prov_html.count(">gate<"), _bare_html.count(">gate<")),),
          _prov_html.count(">gate<") == 1 and _bare_html.count(">gate<") == 0)
    # --- what a step COST, on the surface an audience is asked to trust -------
    # The gate runner's terminal prints a step's duration and so does the control
    # panel; this page rendered the run's total and dropped the per-step number -
    # so a gate running one suite twice looked exactly like a gate running two,
    # in the one place nobody can go and re-measure. The value was already on the
    # row, which is what makes this rendering rather than measurement.
    _tk_steps = M._tev_step_rows({"steps": [
        {"name": "lint", "exit": 0, "ran": 3, "durationMs": 5120,
         "command": "npm run lint"},
        {"name": "test", "exit": 0, "ran": 41, "durationMs": 125000,
         "command": "npm test"},
        {"name": "old", "exit": 0, "ran": 1, "command": "npm run old"}]})
    check("tk1 every step carries what it cost, in the unit two steps are "
          "compared in rather than as a raw millisecond count: %r"
          % (_tk_steps,),
          "5.1 s" in _tk_steps and "2 m 05 s" in _tk_steps)
    check("tk2 ...and a step whose row records NO duration renders the "
          "absence. A fabricated zero in a shared document is a claim about a "
          "measurement nobody made, and it is the one reading that makes a "
          "step look free: %r" % (_tk_steps[-200:],),
          "not timed" in _tk_steps and ">0 ms<" not in _tk_steps
          and "0 ms" not in _tk_steps)
    check("tk3 SECOND-DIRECTION CASE: the absence is rendered ONCE, for the "
          "one step that recorded nothing - a renderer that printed it for "
          "every step would be the same silence with more words: %r"
          % (_tk_steps.count("not timed"),),
          _tk_steps.count("not timed") == 1)
    _tk_run = M._tev_detail_col(M.tev_view(
        _ptr, dict(_row(), runId="R", ts="t", durationMs=47310), True))
    check("tk4 ...and the RUN's own cost is spelled the same way, so the "
          "drawer does not carry two units for one quantity while a reader is "
          "comparing a run against the steps that make it up: %r"
          % (_tk_run[_tk_run.find("took"):][:120],),
          "47.3 s" in _tk_run and "47310 ms" not in _tk_run)
    check("tk5 the spelling is `_fmt`'s, asked of that module rather than "
          "re-derived here: the terminal and this page render one field, and a "
          "second table is the defect that module was written to end: %r"
          % ((_fmt.human_duration(5120), _fmt.human_duration(None)),),
          _fmt.human_duration(5120) == "5.1 s"
          and _fmt.human_duration(None) is None
          and _fmt.human_duration(True) is None
          and _fmt.human_duration(-1) is None)

    check("tv10 the rollup counts in vocabulary order with an unknown word "
          "last, rather than alphabetically - `cancelled` above `passed` reads "
          "as a ranking nobody chose",
          [k for k, _l, _n in M.tev_rollup(
              [{"key": "no-gate", "flags": []}, {"key": "zz", "flags": []},
               {"key": "failed", "flags": []}, {"key": "passed", "flags": []},
               {"key": "passed", "flags": []}])]
          == ["passed", "failed", "no-gate", "zz"]
          and M.tev_rollup([{"key": "passed", "flags": []},
                            {"key": "passed", "flags": []}])[0][2] == 2)
    check("tv11 the row's two filter axes are two attributes, and a task with "
          "no observations carries only the first",
          M._filter_attrs({}, M.tev_view(_ptr, _row(treeMutated=["a"]), True))
          == ' data-tev="passed" data-tev-flags="tree-mutated"'
          and M._filter_attrs({}, M.tev_view(_ptr, _row(), True))
          == ' data-tev="passed"'
          and M._filter_attrs({}) == "")
    check("tv12 a bug borrows its fixing task's view and says so; with no task "
          "id, and with an id this plan does not carry, it says two different "
          "things and neither of them is a verdict",
          M.tev_bug_view({"taskId": "T1"}, {"T1": {"key": "failed"}})[1] == "T1"
          and M.tev_bug_view({"taskId": None}, {})[0] is None
          and M.tev_bug_view({"taskId": "T9"}, {})[1] != M.tev_bug_view(
              {"taskId": None}, {})[1])
    check("tv13 the chip factory humanises out of the table it is HANDED, so "
          "the evidence chips read as English while the manifest's own chips "
          "are untouched by the new argument",
          ">No checks ran</button>" in M._chip_buttons(
              ["no-checks"], "data-tev", "fchip", mapping=M.TEV_LABELS)
          and M._chip_buttons(["done"], "data-ps", "fchip")
          == M._chip_buttons(["done"], "data-ps", "fchip", mapping=None))

    # --- _verified_line(): the one line VERIFIED speaks for a merged phase ----
    # A merged phase whose full run contains its mergedHead names the run's own
    # SHA and its own sign-off counts - a phase this build cannot answer WHOLE
    # for renders no such line at all, which is the repro this case is: it FAILS
    # on any build that has not yet learned the word.
    _fr_whole = {"answer": "whole", "head": "abcdef0123456789",
                 "testGateBasis": "derived", "listed": 3, "full": 5,
                 "signOffStatus": "passed", "signOffTs": "2026-01-01T00:00:00Z"}
    check("vl1 a WHOLE answer names the run's own sha and the phase's own "
          "sign-off counts, never a bare word: %r" % (M._verified_line(_fr_whole),),
          "whole at abcdef012" in M._verified_line(_fr_whole)
          and "sign-off: derived, 3 of 5 suites, passed "
              "2026-01-01T00:00:00Z" in M._verified_line(_fr_whole))
    # NO COUNTS RECORDED IS THE NORMAL STATE, not a gap: without a
    # `meta.phaseGate` a sign-off run records no narrowed or shadow counts, so
    # printing two question marks would put a placeholder where a claim goes on
    # every such line. The clause is dropped; a HALF-recorded pair is an anomaly
    # and keeps its question mark, because that one is worth a reader's look.
    _fr_uncounted = dict(_fr_whole, testGateBasis=None, listed=None, full=None)
    check("vl1b a WHOLE answer with NO suite counts recorded drops the count "
          "clause rather than printing two question marks: %r"
          % (M._verified_line(_fr_uncounted),),
          M._verified_line(_fr_uncounted)
          == "sign-off: wide, passed 2026-01-01T00:00:00Z; whole at abcdef012"
          and "?" not in M._verified_line(_fr_uncounted))
    check("vl1c ...but a HALF-recorded pair keeps its question mark, because "
          "that is an anomaly and not the ordinary absence",
          "sign-off: derived, ? of 5 suites, passed "
          in M._verified_line(dict(_fr_whole, listed=None)))
    check("vl2 the mode word falls back to wide for anything that is not "
          "literally 'derived' - a phase this build has never seen narrowed "
          "is a wide gate, not a blank",
          "sign-off: wide" in M._verified_line(dict(_fr_whole, testGateBasis=None)))
    # A PROVISIONAL phase names no mergedHead to record a run AT until this
    # line exists to say so - the repro half of this case.
    _fr_prov = {"answer": "provisional", "mergedHead": "deadbeef00cafe12",
               "phaseId": "P3"}
    check("vl3 a PROVISIONAL answer is the repair, not just the gap: it names "
          "the mergedHead to record a run against and the command that would "
          "do it: %r" % (M._verified_line(_fr_prov),),
          "record a full run at deadbeef0" in M._verified_line(_fr_prov)
          and "/audit:review P3 --full" in M._verified_line(_fr_prov))
    check("vl4 an UNKNOWN answer carries `full_status`'s own basis verbatim, "
          "never a second opinion about why ancestry could not be asked",
          M._verified_line({"answer": "unknown", "basis": "git could not be "
                            "asked"}) == "unknown - git could not be asked")
    check("vl5 no fullRun at all (this plan names no meta.fullGate, or this "
          "phase never merged) renders no line - the byte-identical case",
          M._verified_line(None) == "" and M._verified_line({}) == "")
    check("vl6 not_declared (or any word this build does not recognise) "
          "renders no line either - NOT_DECLARED is the ABSENT-means-inert "
          "reading this plugin promises everywhere else",
          M._verified_line({"answer": "not_declared"}) == ""
          and M._verified_line({"answer": "some-future-word"}) == "")

    # --- _tev_phase_marks(): the third mark, and only when there is one --------
    check("pm1 a phase row with a fullRun answer wears a third mark carrying "
          "the same words _verified_line renders, in the existing .ptev chip "
          "class - no new class for the stylesheet to learn",
          "sign-off: derived" in M._tev_phase_marks({"own": None, "rollup": [],
                                                     "fullRun": _fr_whole})
          and M._tev_phase_marks(
              {"own": None, "rollup": [],
               "fullRun": _fr_whole}).count('class="ptev"') == 1)
    _entry_no_full = {"own": None, "rollup": []}
    _entry_full_none = {"own": None, "rollup": [], "fullRun": None}
    check("pm2 a phase with no fullRun key renders BYTE-IDENTICAL markup to one "
          "whose fullRun is explicitly None - the old plan and the new one "
          "that simply has not merged read as the same silence",
          M._tev_phase_marks(_entry_no_full)
          == M._tev_phase_marks(_entry_full_none) == "")

    # --- the stylesheet's half of the unreadable-ledger badge ------------------
    # A PROPERTY OF THE SOURCE, and labelled as one: whether the chip is amber on
    # a painted page belongs to the browser gates. What text can hold is that the
    # key sits in the SAME selector group as `dangling` and the other states a
    # person has to act on, once, and not in the grey silences.
    import _report_ui
    _rcss = _report_ui.CSS
    _amber_from = _rcss.find(':where(.chip,.tevn)[data-tev="gate-mutated"],')
    _amber_to = _rcss.find("{--st:var(--st-prog);--st-ink:var(--st-prog-ink)}",
                           max(_amber_from, 0))
    _amber = _rcss[_amber_from:_amber_to] if 0 <= _amber_from < _amber_to else ""
    check("css1 CONSTRUCT: the report paints `ledger-unreadable` in the amber "
          "group beside `dangling`, and names it exactly once in the "
          "stylesheet: %r" % (_amber,),
          '[data-tev="ledger-unreadable"]' in _amber
          and '[data-tev="dangling"]' in _amber
          and _rcss.count('[data-tev="ledger-unreadable"]') == 1)
    check("css-ur CONSTRUCT: a subject whose own run record cannot be read is TINTED "
          "- `unreadable` sits in the same amber group, and is named exactly "
          "once in the stylesheet - not left to the `.chip` default grey, "
          "which is the colour of an absence: %r" % (_amber,),
          '[data-tev="unreadable"]' in _amber
          and _rcss.count('[data-tev="unreadable"]') == 1
          # ...and the sentence's own rule is in the sheet, or the note is bare text
          and ".tevnote{" in _rcss)
    # A `.ptev` mark that is bare text is a sentence of any length, and on one
    # unbreakable line it sets the phase cell's narrowest width to that length,
    # so a narrow viewport scrolls sideways. The rule that lets it wrap is pinned
    # here as text, and so is the fact that BOTH sentence marks the renderer
    # emits are bare text - the full-run line and an accepted commit's reason.
    # The bare-text rule reaches them by having no child element, so a child
    # added to either would silently put it back on one line. That the page no
    # longer scrolls is tools/check-report-interactive.mjs's to say, in a real
    # browser.
    def _bare_mark(markup, opener):
        """The text of the `.ptev` span whose opening tag holds `opener`, up to
        its first closing tag - so a child element shows up as a `<` inside."""
        rest = markup[markup.index(opener):]
        rest = rest[rest.index(">") + 1:]
        return rest[:rest.index("</span>")]
    _pm_full = M._tev_phase_marks({"own": None, "rollup": [], "fullRun": _fr_whole})
    _pm_full_span = _bare_mark(_pm_full, "data-fullrun=")
    _pm_acc = M._tev_phase_marks({"rollup": [], "fullRun": None, "own": {
        "key": "passed", "label": "Passed",
        "acceptedCommits": [{"commit": "0123456789abcdef",
                             "reason": "orchestrator bookkeeping, no task's work"}]}})
    _pm_acc_span = _bare_mark(_pm_acc, "title=\"a commit on the group")
    _pm_rollup = M._tev_phase_marks({"own": None, "fullRun": None,
                                     "rollup": [("passed", "Passed", 2)]})
    check("css2 CONSTRUCT: a `.ptev` mark that is bare text may wrap, and one "
          "built from pills or counts keeps nowrap - the full-run mark and the "
          "accepted-commit mark are bare text, the tasks rollup is built from "
          "counts: %r / %r / %r"
          % (_pm_full_span[:60], _pm_acc_span[:60], _pm_rollup[:80]),
          ".ptev{margin-left:var(--sp-2);font-size:.76rem;color:var(--muted);"
          "white-space:nowrap}" in _rcss
          and _rcss.count(".ptev:not(:has(*)){white-space:normal}") == 1
          and ".tevn{" in _rcss and "white-space:nowrap}" in
          _rcss[_rcss.index(".tevn{"):_rcss.index("}", _rcss.index(".tevn{")) + 1]
          and "<" not in _pm_full_span and _pm_full_span.strip() != ""
          and "<" not in _pm_acc_span
          and _pm_acc_span.startswith("accepted 0123456789ab: orchestrator")
          and '<span class="tevn"' in _pm_rollup)
    # The full-run mark is the one sentence mark with an attribute of its own,
    # so it keeps a rule that needs no `:has()`: a browser that drops the
    # bare-text rule still wraps the longest sentence the renderer writes. An
    # accepted commit's mark carries no such hook, which the stylesheet says
    # beside the rule.
    check("css3 CONSTRUCT: the full-run mark wraps without `:has()` - its own "
          "attribute rule is present exactly once",
          _rcss.count(".ptev[data-fullrun]{white-space:normal}") == 1)

    # --- _tev_step_rows(): why a could-not-run step has no verdict -------------
    # A step that measured cleanly stays exactly as it was - no basis was ever
    # recorded for it and none is owed.
    _passed_steps = M._tev_step_rows({"steps": [
        {"name": "lint", "exit": 0, "outcome": "measured",
         "outcomeBasis": "never read for a passed step", "derivedGap": True}]})
    check("sr1 a step that is not could-not-run renders no basis line and no "
          "derivedGap marker, even when the row carries both fields - only "
          "the outcome decides, never their bare presence: %r" % (_passed_steps,),
          "basis:" not in _passed_steps and "derivedGap:" not in _passed_steps)
    _gap_steps = M._tev_step_rows({"steps": [
        {"name": "test", "exit": None, "outcome": "could-not-run",
         "outcomeBasis": "npm test printed no verdict signature",
         "derivedGap": True}]})
    check("sr2 a could-not-run step renders the basis it was recorded with, "
          "and the derivedGap marker separately from it, in the wording "
          "audit-lookup.py already renders for the same two fields: %r"
          % (_gap_steps,),
          "basis: npm test printed no verdict signature" in _gap_steps
          and "derivedGap: this step answered a narrower question than the "
              "phase's derived gate declared" in _gap_steps)
    _nogap_steps = M._tev_step_rows({"steps": [
        {"name": "test", "exit": None, "outcome": "could-not-run",
         "outcomeBasis": "the interpreter was not on PATH"}]})
    check("sr3 a could-not-run step with no derivedGap renders the basis "
          "alone - the marker is never invented for a step that did not "
          "earn it: %r" % (_nogap_steps,),
          "basis: the interpreter was not on PATH" in _nogap_steps
          and "derivedGap:" not in _nogap_steps)

    # --- a subject whose own run record cannot be read -------------------------
    _ur_entry = {"scope": "task", "id": "T1", "file": "docs/audit/phases/P9.json",
                 "field": "runs[0].at", "rule": "shape"}
    _ur_view = _evidence_view._unreadable_view(
        M.tev_view({"runId": "R"}, None, True), _ur_entry)
    _ur_sentence = _evidence_io.unreadable_records_sentence([_ur_entry])
    _ur_cell = M._tev_cell(_ur_view)
    # The page's own text, with every tag AND every attribute value removed: a
    # sentence that is only in a `title` is on the page for a pointer, not for a
    # reader, and that is the claim these cases refuse.
    _ur_text = _visible_text(_ur_cell)
    check("uv1 the evidence cell of a subject whose run record cannot be read "
          "carries the read's own sentence as visible text - once, outside any "
          "attribute - beside a badge whose word is the table's, not the "
          "humaniser's: %r" % (_ur_cell[:300],),
          bool(_ur_sentence) and _ur_text.count(_ur_sentence) == 1
          and _ur_cell.count('data-tev="unreadable"') == 1
          and _ur_cell.count(">Run record unreadable<") == 1
          and M.TEV_LABELS.get("unreadable") == "Run record unreadable"
          and _theme.label("unreadable") == "Run record unreadable")
    check("uv2 ...and the sentence is still the badge's tooltip, so a reader "
          "who hovers finds what a reader who reads already has",
          M.e(_ur_sentence) in _ur_cell.split('title="', 1)[1].split('"', 1)[0])
    check("uv4 ALLOW: a readable run renders the cell it always rendered - no "
          "sentence, no note - and a subject with no run at all renders none "
          "either; this is what fails if the note starts firing on every badge",
          "tevnote" not in M._tev_cell(M.tev_view(_ptr, _row(), True))
          and "tevnote" not in M._tev_cell(M.tev_view(None, None, True))
          and "tevnote" in _ur_cell)
    check("uv5 the word `unreadable` is spelled here as the status facts spell "
          "it, because the two files are layer-mates and cannot import each "
          "other, and it is ranked among the words that are not a verdict: "
          "%r vs %r" % (M.TEV_UNREADABLE, _status_facts.UNREADABLE_EVIDENCE),
          M.TEV_UNREADABLE == _status_facts.UNREADABLE_EVIDENCE
          and M.TEV_UNREADABLE in M.TEV_ORDER
          and M.TEV_ORDER.index("empty-gate") < M.TEV_ORDER.index(M.TEV_UNREADABLE)
          < M.TEV_ORDER.index("ledger-unreadable"))
    # The sentence carries what the record's own file said, which a person may
    # have edited: it reaches the page escaped, and as TEXT, once.
    _ur_evil = dict(_ur_entry, why="<script>alert(1)</script> & \"quoted\"")
    _ur_evil_cell = M._tev_cell(_evidence_view._unreadable_view(
        M.tev_view({"runId": "R"}, None, True), _ur_evil))
    check("uv8 a record whose reason holds markup reaches the page as escaped "
          "text, in the note and in the tooltip alike - no raw tag, and the "
          "words still readable once: %r" % (_ur_evil_cell[:200],),
          "<script>" not in _ur_evil_cell
          and "&lt;script&gt;alert(1)&lt;/script&gt;" in _ur_evil_cell
          and "<script>alert(1)</script>" in _visible_text(_ur_evil_cell)
          and _visible_text(_ur_evil_cell).count("<script>alert(1)</script>") == 1)
    _ur_bug = M._tev_bug_cell({"taskId": "T1"}, {"T1": _ur_view})
    check("uv6 a bug whose fixing task's record cannot be read shows the same "
          "word and the same visible sentence, and still says which task it "
          "borrowed it from",
          _ur_bug.count('data-tev="unreadable"') == 1
          and _visible_text(_ur_bug).count(_ur_sentence) == 1
          and "via T1" in _ur_bug)
    _ur_phase = M._tev_phase_marks({"own": _ur_view})
    check("uv7 a phase's own sign-off mark carries the sentence too, so a phase "
          "row does not say `unreadable` with its reason one click away",
          _ur_phase.count('data-tev="unreadable"') == 1
          and _ur_phase.count("tevnote") >= 1)


def _worked_by_cases(check):
    """`worked by`, read end to end: the git author of a task's commit with a
    git basis, and the ledger's metered authors - with the ledger basis - for
    a task no commit of which is reachable."""
    import subprocess
    import _usage_load
    tmp = _harness.fixture_root("qg-worked-by-")
    try:
        def git(*args):
            return subprocess.run(["git", "-C", tmp] + list(args),
                                  stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL).stdout.decode()
        subprocess.run(["git", "init", "-q", tmp], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        git("config", "user.email", "git@person.example")
        git("config", "user.name", "Git Person")
        with open(os.path.join(tmp, "work.txt"), "w", encoding="utf-8") as fh:
            fh.write("w")
        git("add", "work.txt")
        git("commit", "-qm", "the work")
        sha = git("rev-parse", "HEAD").strip()
        manifest = {"meta": {"version": 2, "repo": "x"}, "phases": [{
            "id": "P0", "title": "P", "status": "in_progress", "tasks": [
                {"id": "P0.1", "title": "T", "status": "done", "commit": sha},
                {"id": "P0.2", "title": "U", "status": "in_progress"}]}]}
        mdir = os.path.join(tmp, "docs", "audit")
        ldir = os.path.join(tmp, ".claude", "usage")
        os.makedirs(mdir)
        os.makedirs(ldir)
        mpath = os.path.join(mdir, "audit-plan.json")
        with open(mpath, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(manifest))
        with open(os.path.join(ldir, "2026-07.jsonl"), "w", encoding="utf-8",
                  newline="\n") as fh:
            for tid in ("P0.1", "P0.2"):
                fh.write(json.dumps({
                    "ts": "2026-07-01T03", "model": "opus", "msgs": 1,
                    "author": "meter@x.example", "phaseId": "P0",
                    "taskId": tid, "in": 100, "out": 0,
                    "costUSD": 0.01}) + "\n")
        workers = (_usage_load.load_usage(manifest, mpath, tmp) or {}).get(
            "taskAuthors") or {}
        phase = manifest["phases"][0]
        cell = [_visible_text(M._detail_row(t, phase, {}, 6, "active", "P0",
                                            workers))
                for t in phase["tasks"]]
        check("wb1 worked by names the git author of the task's commit, with "
              "the git basis and the commit it was read off, and not the "
              "metered author: %r" % (cell[0][:400],),
              "git@person.example" in cell[0]
              and "meter@x.example" not in cell[0]
              and "git author of its commit %s" % (sha[:12],) in cell[0]
              and 'data-basis="git"' in M._detail_row(
                  phase["tasks"][0], phase, {}, 6, "active", "P0", workers))
        check("wb2 ...and a task with no reachable commit names the ledger's "
              "metered authors, with the ledger basis and why git gave none: "
              "%r" % (workers.get("P0.2"),),
              "meter@x.example" in cell[1]
              and "metered on this machine on this task" in cell[1]
              and "no commit of it is reachable" in cell[1]
              and "git@person.example" not in cell[1])
    finally:
        _harness.remove_tree(tmp)


def _selftest():
    def body(check):
        _cases(check)
        _worked_by_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__report_html.py --selftest\n")
    raise SystemExit(2)
