#!/usr/bin/env python3
"""
The cases for `render-report.py`, moved out of it - an entry point.

`render-report.py` is hyphenated, so it comes through `_loader.load_script` and the
test file substitutes underscores (`test_render_report.py`); see
`test_migrate_manifest.py` for both halves of that rule. `M` is the module under
test - with a `load_script` module object there is nothing else to spell.

THIS IS THE SUITE THAT READS THE ASSEMBLED PAGE. Roughly 70 of these cases are exact
substring pins on a document `M.main()` writes into a temp directory - the single
inline `<style>`, the single inline `<script>`, the markup between them. They are
pins on OUTPUT, so they moved without a single byte changing: nothing here depends on
where the suite's own file sits. The proof that the page did not move with them is
CI's own drift gate, which re-renders the committed example and compares it.

`_loader`, `_manifest_io`, `_report_html` and `_report_ui` are imported the way
`render-report.py` imports them, because cases compare against those modules' own
objects. `M._CSS` and `M._SCRIPT` are reached off `M`, which is where the aliases
live.

ONE CASE FORCED A REAL CHANGE, AND IT IS `bn6`. Its second clause said
`"_time_best" not in globals()` - "render-report holds no second copy of best-of-N".
`globals()` was that module inline; here it is this test file, which was never going
to define the name, so the clause would be true forever and the DRY claim it exists
to make would have quietly stopped being asked. It is `not hasattr(M, "_time_best")`
now, and was proven red by defining `_time_best` on `render-report.py`.

`import re` and `import time` came WITH the cases: every use of either in that file
was inside this suite, so they are imports here and gone from there.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import re
import sys
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
import _ui_theme_lints  # noqa: E402  (the stylesheet lints, development code)
from _output import safe_stdio                     # noqa: E402
import _output                                     # noqa: E402  (REPO_ROOT)
import _loader                                     # noqa: E402
import _manifest_io as _mio                        # noqa: E402  (as render-report imports it)
import _report_html                                # noqa: E402
import _report_ui                                  # noqa: E402
import _ui_theme as _theme                         # noqa: E402  (the token defaults)

M = _loader.load_script("render-report.py", modname="render_report")


# --- the table frame -----------------------------------------------------------
def _top_level_rules(css):
    """Every `selector{declarations}` pair of `css` that sits outside any
    at-rule block, in source order. A rule inside `@media` holds at some widths
    only, which is the property the caller is asking about, so those blocks are
    skipped whole rather than read."""
    text = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules, i = [], 0
    while True:
        brace = text.find("{", i)
        if brace < 0:
            return rules
        prelude = text[i:brace].strip()
        depth, j = 1, brace + 1
        while depth and j < len(text):
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        if not prelude.startswith("@"):
            rules.append((prelude, text[brace + 1:j - 1]))
        i = j


def _media_rules(css, prefix):
    """`(query, selector, declarations)` for every rule inside a top-level
    `@media` block whose selector starts with `prefix`, in source order, with
    the query's spaces removed and each declaration list stripped of its
    trailing `;`. A rule the caller expects under one query and finds under
    another, or at the top level, therefore reads as a different list."""
    text = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = []
    for m in re.finditer(r"@media\s*([^{]+)\{", text):
        depth, j = 1, m.end()
        while depth and j < len(text):
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        query = re.sub(r"\s+", "", m.group(1))
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text[m.end():j - 1]):
            if sel.strip().startswith(prefix):
                out.append((query, sel.strip(), body.strip().rstrip(";")))
    return out


def _css_blocks(text):
    """`(prelude, inner)` for each brace block at the top of `text`, in source
    order, with `inner` the text between the block's own braces. A statement
    at-rule (`@layer a, b;`, `@import ...;`, `@charset ...;`) is an `@` up to the
    next `;` with no `{` before it; it is dropped from a prelude, so it is not
    glued onto the rule that follows it and that rule's prelude is its own."""
    blocks, i = [], 0
    while True:
        brace = text.find("{", i)
        if brace < 0:
            return blocks
        depth, j = 1, brace + 1
        while depth and j < len(text):
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        prelude = re.sub(r"@[^;{}]*;", "", text[i:brace])
        blocks.append((prelude.strip(), text[brace + 1:j - 1]))
        i = j


def _sticky_fit_headers_outside(css, wide):
    """`(where, selector)` for every rule that sets `position:sticky` on a header
    cell selector (`th` or `thead`) naming `data-fits`, anywhere but inside the
    `wide` query. It reads the top-level rules and the rules directly under a
    top-level `@media`: a hit at the top level is `"top level"`, a hit under
    another query is that query with its spaces removed. Any other at-rule block
    (`@supports`, `@layer`, `@container`, a nested `@media`) is NOT read as a
    rule list, so one holding such a rule is reported under
    `"unread " + the at-rule's prelude, spaces removed` rather than passed; a
    block with no such rule (`@keyframes`, `@page`) reports nothing. A pinned
    header is only right where the fit rule released the frame, so one found
    elsewhere sticks to a box that scrolls sideways."""
    sticky = re.compile(r"(?<![\w-])position\s*:\s*sticky")
    header = re.compile(r"(?<![\w-])(?:th|thead)(?![\w-])")

    def hits(where, rules):
        return [(where, sel.strip())
                for prelude, body in rules if sticky.search(body)
                for sel in prelude.split(",")
                if "data-fits" in sel and header.search(sel)]

    def leaves(inner):
        return re.findall(r"([^{}]+)\{([^{}]*)\}", inner)

    def unread(prelude, inner):
        return hits("unread " + re.sub(r"\s+", "", prelude), leaves(inner))

    text = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    found = []
    for prelude, inner in _css_blocks(text):
        if not prelude.startswith("@"):
            found += hits("top level", [(prelude, inner)])
        elif not re.match(r"@media(?![\w-])", prelude):
            found += unread(prelude, inner)
        else:
            query = re.sub(r"\s+", "", prelude[len("@media"):])
            for p2, i2 in _css_blocks(inner):
                if p2.startswith("@"):
                    found += unread(prelude + p2, i2)
                elif query != wide:
                    found += hits(query, [(p2, i2)])
    return found


def _scroll_framed_classes(css):
    """The classes whose LAST top-level `overflow-x` (or `overflow`) says the
    element scrolls its own content, read off rules whose selector list names
    that class alone."""
    last = {}
    for prelude, body in _top_level_rules(css):
        for sel in prelude.split(","):
            m = re.match(r"^\.([\w-]+)$", sel.strip())
            if not m:
                continue
            for val in re.findall(r"(?<![\w-])overflow(?:-x)?\s*:\s*([^;]+)", body):
                last[m.group(1)] = val.strip().split()[0]
    return {c for c, v in last.items() if v in ("auto", "scroll")}


def _tables_and_wrappers(markup):
    """`(label, wrapper classes)` for every `<table>` in `markup`: the classes
    of the element that opens immediately before it, or `[]` when the table's
    parent is not an element this markup opens right there."""
    out = []
    for n, m in enumerate(re.finditer(r'<table\b([^>]*)>', markup)):
        cls = re.search(r'class="([^"]*)"', m.group(1))
        first = cls.group(1).split()[0] if cls and cls.group(1).split() else ""
        before = re.search(r'<div\b[^>]*\bclass="([^"]*)"[^>]*>\s*$',
                           markup[max(0, m.start() - 400):m.start()])
        out.append(("table.%s #%d" % (first, n),
                    before.group(1).split() if before else []))
    return out


# --- the filter-axis registry -------------------------------------------------
# Chips the script wires that are NOT a filter, each with why. Read in both
# directions: an attribute here that nothing wires any more is a stale row.
NOT_A_FILTER = {
    "data-g": "the heatmap's granularity picks the grain one chart is drawn "
              "at; it hides no row, no phase and no view, so Clear owes it "
              "nothing",
}
# The vocabulary a registry entry's `scope` is drawn from - what the axis
# narrows, which is what refresh() reads to decide what it counts.
AXIS_SCOPES = ("text", "phases", "tasks", "drill", "usage")
AXIS_BEHAVIOURS = ("on", "reset", "paint", "encode", "decode")


def _registry_text(script):
    """The `FILTER_AXES` array literal of `script`, or '' when there is none."""
    start = script.find("const FILTER_AXES = [")
    if start < 0:
        return ""
    # The literal closes at its own indent, whatever follows the bracket: the
    # registry maps its entries through the link check on the same line.
    end = script.find("\n  ]", start)
    return script[start:end] if end > 0 else ""


def _filter_axes(script):
    """One dict per registry entry, read off the array literal's own text:
    `id`, `attrs`, `keys`, `unkept` (the first literal of the reason, or ''),
    `scope`, `counts`, the behaviours it declares, and the state names its
    `reset` assigns. Parsed rather than evaluated, because the claim being
    tested is about what the SOURCE declares in one place."""
    text = _registry_text(script)
    starts = [m for m in re.finditer(r"\bid: '([a-z-]+)'", text)]
    axes = []
    for n, m in enumerate(starts):
        body = text[m.start():starts[n + 1].start() if n + 1 < len(starts)
                    else len(text)]
        lists = dict((k, re.findall(r"'([^']*)'", v)) for k, v in
                     re.findall(r"\b(attrs|keys): \[([^\]]*)\]", body))
        unkept = re.search(r"\bunkept: '([^']*)'", body)
        scope = re.search(r"\bscope: '([a-z]+)'", body)
        counts = re.search(r"\bcounts: (true|false)\b", body)
        reset = re.search(r"\breset: \(\) => \{(.*?)\},\n", body, re.S)
        axes.append({
            "id": m.group(1),
            "attrs": lists.get("attrs"),
            "keys": lists.get("keys"),
            "unkept": unkept.group(1) if unkept else "",
            "scope": scope.group(1) if scope else None,
            "counts": counts.group(1) if counts else None,
            "behaviours": [b for b in AXIS_BEHAVIOURS
                           if re.search(r"\b%s: \(" % b, body)],
            "state": sorted(set(re.findall(r"([A-Za-z_]\w*(?:\.value)?) = ",
                                           reset.group(1)))) if reset else [],
        })
    return axes


def _axis_body(registry, axis_id):
    """The text of one registry entry, from its `id:` to the next entry's."""
    i = registry.find("id: '%s'" % axis_id)
    if i < 0:
        return ""
    j = registry.find("\n    {\n", i)
    return registry[i:j] if j > 0 else registry[i:]


def _names_in(text, names):
    """The names of `names` that `text` spells as a whole identifier."""
    return sorted(n for n in names
                  if re.search(r"(?<![\w.])%s(?!\w)" % re.escape(n), text))


def _function_body(text, signature):
    """`signature` through the first line closing a two-space-indented block
    after it - the span of a top-level function in a report part - or ''."""
    i = text.find(signature)
    if i < 0:
        return ""
    j = text.find("\n  }\n", i)
    return text[i:j] if j > 0 else ""


def _filter_axis_cases(check):
    """rx: every filter axis is declared ONCE, and the four places that used to
    list the axes by hand - Clear, the link writer, the restore and refresh()'s
    counters - iterate the declaration instead."""
    script = M._SCRIPT
    axes = _filter_axes(script)
    page_state = _theme.read_asset("report/page-state.js")
    check("rx1 the registry is declared once, in the part that owns the "
          "filter state, and declares axes",
          script.count("const FILTER_AXES = [") == 1
          and page_state.count("const FILTER_AXES = [") == 1
          and len(axes) > 0, repr([a["id"] for a in axes]))
    # Derived from the script: every chip attribute a `wireChips` call binds is
    # an axis or a row of NOT_A_FILTER. A chip row added without a registry
    # entry fails here BY NAME, which is the whole point of the registry.
    wired = set(re.findall(r"wireChips\([^,()]+, '(data-[a-z]+)'", script))
    registered = [x for a in axes for x in (a["attrs"] or [])]
    missing = sorted(wired - set(registered) - set(NOT_A_FILTER))
    named = ("data-ps", "data-m", "data-tev", "data-tevf", "data-a", "data-au",
             "data-days", "data-ts")
    check("rx2 every chip attribute the page wires is a registered axis "
          "(or a named non-filter), and so is every axis the page renders",
          bool(wired) and not missing
          and not sorted(set(named) - set(registered)),
          "wired %r, registered %r, unregistered %r"
          % (sorted(wired), sorted(registered), missing))
    check("rx2b ...and NOT_A_FILTER names only attributes the script still "
          "wires, so an exemption cannot outlive its chip",
          set(NOT_A_FILTER) <= wired, repr(sorted(set(NOT_A_FILTER) - wired)))
    dup_attrs = sorted(set(x for x in registered if registered.count(x) > 1))
    check("rx3 each chip attribute belongs to exactly one axis",
          bool(registered) and not dup_attrs, repr(dup_attrs))
    bad = [a["id"] for a in axes
           if a["behaviours"] != list(AXIS_BEHAVIOURS)
           or a["scope"] not in AXIS_SCOPES or a["counts"] is None
           or a["attrs"] is None or a["keys"] is None or not a["state"]]
    check("rx4 every axis declares how it is on, reset, painted, encoded and "
          "decoded, what it narrows, whether the panel counts it, and the "
          "state its reset clears",
          bool(axes) and not bad, repr(bad))
    keys = [k for a in axes for k in (a["keys"] or [])]
    unexplained = [a["id"] for a in axes
                   if bool(a["keys"]) == bool(a["unkept"].strip())]
    check("rx5 an axis is kept across a reload under its own link keys, or "
          "says in one line why it is not - never both, never neither - and "
          "no two axes share a key",
          bool(keys) and not unexplained
          and len(keys) == len(set(keys))
          and set(("q", "from", "to")) <= set(keys),
          "keys %r, neither-or-both %r" % (keys, unexplained))
    # The consumers. The forbidden names are DERIVED from the registry - the
    # state each axis's reset assigns - so a new axis's variable is forbidden
    # in a hand list the moment the axis is declared.
    state = sorted(set(s for a in axes for s in a["state"]))
    date_range = _theme.read_asset("report/date-range.js")
    filters = _theme.read_asset("report/filters.js")
    exports = _theme.read_asset("report/exports.js")
    clear = _function_body(date_range, "function clearAll()")
    sync = _function_body(filters, "function syncHash()")
    restore = exports[exports.find("// Restore what the link asked"):]
    refresh = _function_body(filters, "function refresh()")
    counters = re.findall(
        r"const (?:live|narrows|anyFilter|nHidden) = [^;]*;"
        r"|clearBtns\.forEach\([^;]*;", refresh)
    sites = (("clearAll", clear, (".reset()", ".paint()")),
             ("syncHash", sync, (".encode()",)),
             ("the restore block", restore, (".decode(HASH)", ".paint()")),
             ("refresh's counters", "\n".join(counters), (".on()",)))
    for name, body, calls in sites:
        check("rx6 %s iterates the registry and names no axis's state by hand"
              % name,
              bool(state) and "FILTER_AXES" in body
              and all(c in body for c in calls)
              and not _names_in(body, state),
              "state %r named %r, body %d chars"
              % (state, _names_in(body, state), len(body)))
    check("rx7 refresh's counters are exactly the statements the registry "
          "feeds - the live set, the narrowing test, the filter test, the "
          "panel count and the Clear offer",
          len(counters) == 5 and "const live = FILTER_AXES.filter(" in refresh,
          repr(counters))
    hash_reads = sorted(set(k for k in keys
                            if re.search(r"HASH\.%s\b" % re.escape(k), script)))
    check("rx8 no part reads a registered key off the link by hand - the "
          "registry's decode is the one reader",
          bool(keys) and not hash_reads, repr(hash_reads))
    ts = [a for a in axes if "data-ts" in (a["attrs"] or [])]
    # The badge on More filters counts what is folded away inside that panel;
    # these chips sit in the table rows. The behaviour - a count exactly while
    # a control inside the panel is on - is cl10 in the browser gate, which
    # derives the panel's controls off the page; this is the declaration it
    # rests on.
    check("rx9 the per-phase task-status chips are not counted on More "
          "filters, which does not hold them, and still offer Clear (a table "
          "scope, not the Usage-only one)",
          len(ts) == 1 and ts[0]["counts"] == "false"
          and ts[0]["scope"] not in ("usage",), repr(ts))
    # A construct pin: that a link naming a value no control offers restores
    # nothing, on every key the page publishes, is hr1's in the browser gate.
    # What this holds is WHERE the check sits - once, on the registry, wrapping
    # every entry's decode as the array is built - so no entry re-implements
    # it and an entry declared with no hook is held to it. A `takes` hook is
    # the declared exception, for values that are not whole chip values.
    reg = _registry_text(script)
    wrap = ("].map((axis) => ({ ...axis, decode: (h) => "
            "axis.decode(keptFromLink(axis, h)) }));")
    hooked = sorted(a["id"] for a in axes
                    if re.search(r"(?m)^      takes: ", _axis_body(reg, a["id"])))
    check("rx10 the registry applies the link check to every axis as it is "
          "built, no entry's decode reads the controls itself, and only the "
          "axes whose values are not whole chip values declare a `takes` hook "
          "(%s)" % ", ".join(hooked),
          bool(reg) and page_state.count(wrap) == 1
          and page_state.index(wrap) > page_state.index("const FILTER_AXES = [")
          and "offeredBy(" not in reg and ".includes(h." not in reg
          and "const takes = axis.takes || takesOffered;" in page_state
          and hooked == ["area", "dates", "search"],
          repr(hooked))


# --- cases --------------------------------------------------------------------
def _cases(check):


    # Substring pins about MARKUP must not read the embedded scripts.
    # report.js and the payload blobs are embedded whole in every rendered
    # document, so a literal like `<th>` in script SOURCE counted as a table
    # column -- v0.36 D even shipped a `'<' + 'th>'` string-split in report.js
    # to dodge the cols: pin. The check was blind, not the product wrong.
    # Markup pins below read the document through this helper; pins that are
    # deliberately ABOUT script or the whole document (the x* escaping cases,
    # the _SCRIPT source pins, uh's JS-source counts) keep the full text.
    def _markup(doc):
        return re.sub(r"(?is)<script\b.*?</script\s*>", "", doc)

    evil_title = "<script>alert(1)</script>"
    manifest = {
        "meta": {"version": 2, "title": evil_title, "repo": "r",
                 "reportSummary": "closed all criticals & shipped v0.5.0"},
        "phases": [
            {"id": "P1", "title": "Phase & <b>bold</b>", "status": "in_progress",
             "desiredOutcome": "Outcome with <img src=x onerror=alert(1)>",
             "branch": "audit/p1-x", "mergedAt": "2026-07-09T00:00:00Z",
             "tasks": [
                 {"id": "P1.1", "title": "done task", "status": "done",
                  "commit": "abcdef1234567", "files": ["src/a.ts"], "risk": "high",
                  "model": "sonnet",
                  "startedAt": "2026-07-09T08:00:00Z",
                  "completedAt": "2026-07-09T09:30:00Z",
                  "outcome": {"descriptive": "did the thing cleanly"},
                  "ado": {"id": 42, "url": "https://dev.azure.com/o/p/_workitems/edit/42"}},
                 # A SECOND model, so the filter has something to choose between:
                 # one model renders one chip, and a set of one cannot tell a
                 # working filter from a filter that always matches.
                 {"id": "P1.2", "title": "evil url", "status": "pending",
                  "model": "opus",
                  "ado": {"id": 7, "url": "javascript:alert(1)"}},
             ]},
        ],
        "fileIndex": {"src/a.ts": ["P1.1"]},
        "bugs": [{"id": "BUG-1", "title": "a|bug", "status": "open",
                  "severity": "high"}],
    }

    tmp = _harness.fixture_root("render-report-selftest-")
    mp = os.path.join(tmp, "m.json")
    with open(mp, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh)

    rc = M.main([mp, "--out-dir", tmp])
    check("c1 CLI exits 0", rc == 0)

    with open(os.path.join(tmp, "audit-report.html"), encoding="utf-8") as fh:
        _no_full_html = fh.read()
    # A PLAN NAMING NO `meta.fullGate` RENDERS THE SAME BYTES AS BEFORE THIS
    # FEATURE EXISTED - the repro this case is: a build that always rendered
    # the third place's own line, whether or not a phase's `fullRun` carries
    # one, goes red here (mutate `_verified_line` to return a non-empty string
    # unconditionally and this fails).
    check("vl-r1 no meta.fullGate means no rendered claim about the third "
          "place at all - not a bare word, not an empty chip, nothing",
          "data-fullrun=" not in _no_full_html
          and "whole at" not in _no_full_html
          and "record a full run at" not in _no_full_html)

    # A plan that DOES name a third place, with one merged phase and no
    # full-scope run recorded at all - the PROVISIONAL answer, reachable
    # without asking git anything (see gen-demo-manifest.py's own comment on
    # why a WHOLE answer cannot be proven this way in an automated suite
    # either: `full_status` asks a REAL git process, and a temp directory
    # carries no repository for it to answer about).
    _fg_root = _harness.fixture_root("render-report-fullgate-")
    _fg_manifest = {
        "meta": {"version": 2, "title": "third place", "repo": "r",
                 "buildCommands": {"build": "yarn build"},
                 "fullGate": ["build"]},
        "phases": [
            {"id": "P1", "title": "merged phase", "status": "done",
             "mergedAt": "2026-07-09T00:00:00Z",
             "mergedHead": "deadbeef00cafe1234",
             "testGate": ["build"],
             "testEvidence": {"runId": "R-1", "status": "passed",
                              "at": "2026-07-09T10:00:00Z"},
             "tasks": [{"id": "P1.1", "title": "t", "status": "done"}]}],
        "fileIndex": {},
    }
    _fg_mp = os.path.join(_fg_root, "m.json")
    with open(_fg_mp, "w", encoding="utf-8") as fh:
        json.dump(_fg_manifest, fh)
    os.makedirs(os.path.join(_fg_root, "evidence"), exist_ok=True)
    with open(os.path.join(_fg_root, "evidence", "2026-07.t.jsonl"), "w",
              encoding="utf-8") as fh:
        fh.write(json.dumps({
            "v": 1, "runId": "R-1", "ts": "2026-07-09T10:00:00Z",
            "scope": "phase", "phaseId": "P1", "status": "passed",
            "steps": [], "failed": [], "testedState": {}, "observations": {},
        }, sort_keys=True) + "\n")
    _prev_proj = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = _fg_root
    try:
        _fg_rc = M.main([_fg_mp, "--out-dir", _fg_root, "--format", "both"])
    finally:
        if _prev_proj is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = _prev_proj
    check("vl-r2 CLI exits 0 over a plan naming a third place", _fg_rc == 0)
    with open(os.path.join(_fg_root, "audit-report.html"), encoding="utf-8") as fh:
        _fg_html = fh.read()
    check("vl-r3 a merged phase with no full-scope run recorded reads the "
          "repair, naming its own mergedHead: %r"
          % (_fg_html[_fg_html.find("data-fullrun"):][:160],),
          "record a full run at deadbeef0" in _fg_html
          and "/audit:review P1 --full" in _fg_html)
    with open(os.path.join(_fg_root, "audit-report.md"), encoding="utf-8") as fh:
        _fg_md = fh.read()
    check("vl-r4 the Markdown twin carries the same words",
          "record a full run at deadbeef0" in _fg_md)

    # th: a report is a FILE — mailed, published, opened months later —
    # so the theme is COMPILED INTO it rather than referenced. Rendered with a
    # project theme on disk, the stylesheet must carry that value and still be a
    # whole stylesheet (the token block alone loses every rule in report.css,
    # which is what the first version of this shipped).
    _thproj = os.path.join(tmp, "themed")
    os.makedirs(os.path.join(_thproj, ".claude"), exist_ok=True)
    with open(os.path.join(_thproj, ".claude", "audit.theme.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"tokens": {"--accent": {"$value": "#b5179e",
                                           "$dark": "#f72585"}}}, fh)
    _thm = os.path.join(_thproj, "m.json")
    with open(_thm, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh)
    _prev = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = _thproj
    try:
        M.main([_thm, "--out-dir", _thproj])
    finally:
        if _prev is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = _prev
    with open(os.path.join(_thproj, "audit-report.html"), encoding="utf-8") as fh:
        _thhtml = fh.read()
    check("th-r1 the report wears the project's theme, compiled in",
          "--accent:#b5179e" in _thhtml and "--accent:#f72585" in _thhtml
          # The default, read from the theme module. Spelled as a literal it went
          # on passing after the AA work moved --accent off #0d9488 — by then the
          # clause proved only that a hex nothing uses is absent.
          and ("--accent:%s" % _theme.DEFAULT_THEME["--accent"]["$value"])
          not in _thhtml)
    check("th-r2 ...and it is still the WHOLE stylesheet, not the token block "
          "alone - every rule report.css contributes must survive theming",
          "table.phases" in _thhtml and "prefers-reduced-motion" in _thhtml
          and 'id="audit-theme"' in _thhtml)
    # The project a default-layout plan is rendered for, with no session behind
    # the render: <T>, never the manifest's own docs/audit - and not a stray
    # .claude/ a hand-run gate left there either. The theme is the observable,
    # because it is read off the same `_proj` the evidence and the panel config
    # are read off.
    _dl = os.path.join(tmp, "default-layout")
    os.makedirs(os.path.join(_dl, ".git"), exist_ok=True)
    os.makedirs(os.path.join(_dl, ".claude"), exist_ok=True)
    os.makedirs(os.path.join(_dl, "docs", "audit", ".claude"), exist_ok=True)
    with open(os.path.join(_dl, ".claude", "audit.theme.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"tokens": {"--accent": {"$value": "#7a1fa2",
                                           "$dark": "#e040fb"}}}, fh)
    _dlm = os.path.join(_dl, "docs", "audit", "audit-plan.json")
    with open(_dlm, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh)
    _prev = os.environ.pop("CLAUDE_PROJECT_DIR", None)
    try:
        M.main([_dlm, "--out-dir", _dl])
    finally:
        if _prev is not None:
            os.environ["CLAUDE_PROJECT_DIR"] = _prev
    with open(os.path.join(_dl, "audit-report.html"), encoding="utf-8") as fh:
        _dlhtml = fh.read()
    check("rp1 RED-FIRST: a default-layout plan rendered with CLAUDE_PROJECT_DIR "
          "unset reads <T>'s project files - its theme is compiled in - not the "
          "manifest's own docs/audit, stray .claude/ there or not (mutation: "
          "the project is the manifest's directory -> red)",
          "--accent:#7a1fa2" in _dlhtml)
    check("th-r3 an untheme'd project renders exactly what it always did",
          ("--accent:%s" % _theme.DEFAULT_THEME["--accent"]["$value"])
          in _report_ui.CSS
          and _report_ui.css_with_tokens(None) == _report_ui.CSS)
    hp, dp = os.path.join(tmp, "audit-report.html"), os.path.join(tmp, "audit-report.md")
    check("c2 both artifacts exist and are non-empty",
          os.path.getsize(hp) > 0 and os.path.getsize(dp) > 0)

    html_out = open(hp, encoding="utf-8").read()
    md_out = open(dp, encoding="utf-8").read()

    check("x1 script tag escaped", "<script>alert" not in html_out
          and "&lt;script&gt;" in html_out)
    check("x2 attribute injection escaped", "onerror=alert" not in html_out
          or "&lt;img" in html_out)
    check("x3 javascript: url NOT a link",
          'href="javascript:' not in html_out)
    check("x4 https ado url IS a link",
          'href="https://dev.azure.com/o/p/_workitems/edit/42"' in html_out)
    # exclude the ADO link and the opaque embedded-markdown blob (data, not a fetch)
    _marker = 'window.AUDIT_MD_B64="'
    _s = html_out
    if _marker in _s:
        _i = _s.index(_marker)
        _j = _s.index('"', _i + len(_marker))
        _s = _s[:_i] + _s[_j:]
    _s = _s.replace('href="https://dev.azure.com/o/p/_workitems/edit/42"', "")
    check("x5 zero external fetches (ado link + embedded md blob excluded)",
          "http" not in _s)
    # --- usage section ---------------------------------------------------------
    check("u1 no ledger -> no Usage section at all (back-compat)",
          'id="usage"' not in html_out and "## Usage" not in md_out)
    _u = {
        "totals": {"tokens": 1_500_000, "in": 1000, "out": 200_000,
                   "cacheW5m": 100_000, "cacheW1h": 0, "cacheR": 1_199_000,
                   "msgs": 42, "costUSD": 12.3456, "sessions": 3, "authors": 2,
                   "models": 2, "tasks": 4, "phases": 2, "cacheHitPct": 79.9},
        "byPhase": {"P1": {"tokens": 1_000_000, "costUSD": 8.0, "msgs": 30},
                    "--": {"tokens": 500_000, "costUSD": 4.3456, "msgs": 12}},
        "byModel": {"claude-opus-5": {"tokens": 900_000, "costUSD": 9.0, "msgs": 20},
                    "claude-haiku-4-5": {"tokens": 600_000, "costUSD": 3.3, "msgs": 22}},
        "byAuthor": {"a@x.io": {"tokens": 1_000_000, "costUSD": 8.0, "msgs": 30},
                     "b@x.io": {"tokens": 500_000, "costUSD": 4.3, "msgs": 12}},
        "byAgent": {}, "phaseTitles": {"P1": "Alpha"},
        "phaseModel": {"P1": {"claude-opus-5": 900_000, "claude-haiku-4-5": 100_000},
                       "--": {"claude-haiku-4-5": 500_000}},
        "daily": {"2026-08-01": 900_000, "2026-08-02": 600_000},
        "heatmap": [[0] * 24 for _ in range(7)],
        "showCost": True, "pricingAsOf": "2026-08-06",
        "counts": {"phases": 2, "people": 2, "models": 2, "sessions": 3,
                   "days": 2, "from": "2026-08-01", "to": "2026-08-02"},
    }
    _u["heatmap"][2][14] = 900_000
    _u["heatmap"][4][9] = 600_000
    _lib = M._load_status_lib()
    _sum = _lib.rollup(manifest, [], [])
    uh = M.render_html(manifest, _sum, "audit-report", _u)
    um = M.render_md(manifest, _sum, _u)
    check("u2 Usage section renders when a ledger exists", 'id="usage"' in uh)
    # This case read `"2026-08-06" in uh` for four releases and asserted nothing:
    # render_html stamps `generated <today>`, so on the day it was written the
    # report's own timestamp satisfied it. It failed for the first time when the
    # clock rolled to the 7th — and what it uncovered was real. HTML surfaced
    # pricingAsOf ONLY through the >90-day stale notice, so the ordinary report
    # showed dollars with no way to see what priced them, while the Markdown twin
    # printed it every time. The phrase itself is asserted in _report_usage's
    # u4/u4b, off the section directly; what stays here is the half that needs a
    # whole document, because only a document carries the generation stamp.
    check("u4c and the date is not merely today's generation stamp "
          "(the trap this case sat in)",
          "rates as of %s" % time.strftime("%Y-%m-%d", time.gmtime()) not in uh)
    check("u10 heatmap headers are declared static, so they stay in flow",
          ".hm thead th{position:static" in uh)
    # A closed <details> clips its children in print media regardless of CSS, so
    # the PDF silently loses the detail block without this. Verified in-browser.
    check("u10b the disclosure is force-opened for printing, not just CSS-hinted",
          "beforeprint" in uh and "afterprint" in uh)
    check("u12 md twin carries the usage table (the contrast relief)",
          "## Usage" in um and "### By phase" in um and "### By model" in um)
    # Check the rendered ARTIFACT, not just the stylesheet: inline styles emitted
    # from Python land only in the output, and that is exactly where an undeclared
    # token hides.
    _missing = _ui_theme_lints.undeclared_css_vars(M._CSS + uh)
    check("u14b every fallback-less var(--token) is declared "
          "(an undeclared one paints transparent and logs nothing)",
          _missing == [], repr(_missing))
    _asym = _ui_theme_lints.theme_asymmetric_vars(M._CSS)
    check("u14c no colour token exists in only one theme (either direction)",
          _asym == [], repr(_asym))
    # Tokens paint our boxes; the UA paints the checkboxes, selects, spinners,
    # date picker and scrollbars from `color-scheme` alone. A theme that does not
    # restate it leaves those wearing the OS's theme while everything around them
    # follows the toggle — invisible in the stylesheet, obvious on screen.
    _nocs = _ui_theme_lints.themes_missing_color_scheme(M._CSS)
    check("u14i every explicit data-theme restates color-scheme, so the toggle "
          "moves the native controls with it", _nocs == [], repr(_nocs))
    # This stylesheet lives in a non-raw Python string, so every CSS escape has to
    # be written twice over. `content:"\2713\a0"` compiled to `¹3<BEL>0` and drew
    # exactly that on the one chip whose whole job was to state its own state
    # without colour — for as long as that chip has existed, with the suite green.
    _esc = _ui_theme_lints.mangled_css_escapes(M._CSS)
    check("u14j no CSS escape was eaten by Python before the browser saw it",
          _esc == [], repr(_esc))
    check("u14k the content column itself carries overflow-wrap:anywhere, so every text "
          "surface inside it inherits the wrap",
          re.search(r"\.content\{overflow-wrap:anywhere\}", M._CSS) is not None
          and ":where(p,li,dd,summary,blockquote)" not in M._CSS
          and ".content :where(table){overflow-wrap:break-word}" in M._CSS)
    check("u14kt the bugs table's test-gate cell lets its pills wrap at their spaces, so the "
          "column's narrowest width is not its widest pill (that width, plus a long title's "
          "<wbr> chunk, widened the document just above the scroll breakpoint)",
          M._CSS.count("table.bugs td.tevcell,table.bugs td.tevcell *{white-space:normal}") == 1
          and ".tablewrap{overflow-x:clip}" not in M._CSS)
    # u14kt was one column named by hand; this is the rule it was standing in
    # for. `overflow-wrap:anywhere` (not `break-word`) is what actually shrinks
    # a cell's min-content width, so every run of text a table carries outside
    # a title gets it - the evidence count, the observation, a mark that may be
    # a sentence - regardless of whether it happens to have a hyphen to break at.
    # The ancestor is deliberately not wrapped in `:where()`: each run also
    # carries its own component rule elsewhere (e.g. `.ptev{white-space:nowrap}`
    # in badges.css), declared at the same zero-added specificity a
    # `:where()`-wrapped ancestor would leave this at - so whichever file
    # happened to load later decided the column's floor by source order
    # alone, in a real engine, regardless of what either rule said. A real
    # `table.phases`/`table.data` ancestor outranks that base rule on its own
    # terms, by construction, at any load order.
    # A pill and an id were in this list and are not: broken anywhere, a bugs
    # table drew "Fixe" over "d" and "BUG-" over "10". They are kept whole by
    # one rule over the column instead. Both clauses are construct pins - that
    # no pill or id is drawn split, in every table and list at every size, is
    # the browser gate's lm5.
    check("u14ktw every run of text a table carries outside a title may wrap and "
          "break anywhere, so no single run's length alone can set its column's "
          "floor - and every pill and id in the column is kept whole instead",
          "table.phases :is(.tevn,.tevf,.ptev),\ntable.data :is(.tevn,.tevf,"
          ".ptev){\n  white-space:normal;overflow-wrap:anywhere}" in M._CSS
          and M._CSS.count(".content :is(.chip,.rchip,.bandpill,.dl,.heldby,"
                           ".area-tag,.mono){white-space:nowrap}") == 1)
    # A missing `;` after a custom property annexes the comment and declarations
    # that follow it. Silent, and it killed every animation in this stylesheet once.
    _unterm = _ui_theme_lints.unterminated_css_decls(M._CSS)
    check("u14d no custom-property declaration runs past its line without a ';' "
          "(it would annex whatever follows)", _unterm == [], repr(_unterm))
    check("u14e the annexing case is detected",
          _ui_theme_lints.unterminated_css_decls(
              ":root{\n  --ease:linear\n  /* c */\n  --sp-0:.25rem;\n}") != [])
    check("u14f the last declaration in a block may legally omit its ';'",
          _ui_theme_lints.unterminated_css_decls(":root{\n  --a:1px;\n  --b:2px\n}") == [])
    check("u14g --ease resolves to a single value (its shorthand users depend on it)",
          re.search(r"--ease:\s*cubic-bezier\([^)]*\);", M._CSS) is not None)
    check("u14h --sp-0 survives as its own declaration",
          re.search(r"--sp-0:\s*\.25rem", M._CSS) is not None)
    # The progress fill is a <span>. Inline boxes ignore width and height, so without
    # an explicit display the bar paints as an empty track at every percentage —
    # which is what shipped from the redesign until it was caught by a capture.
    check("u14l the progress fill declares a non-inline display "
          "(a <span> would otherwise ignore its width)",
          re.search(r"\.fill\{[^}]*display:\s*block", M._CSS) is not None)
    # A reveal animation with only a `from` keyframe leaves its end state to be
    # synthesised, and `fill-mode:both` can then hold the element at the from-state.
    # The keyframe name goes in the LABEL'S FIRST TOKEN and not after it: the
    # id is what `prove-gates.py` credits a mutation to, and it refuses one that two
    # cases printed - so `u14k` said which animation only to a human reader.
    for _kf in ("fillIn", "fadeUp"):
        _body = re.search(r"@keyframes %s\{([^}]*\}[^}]*)\}" % _kf, M._CSS)
        check("u14k-%s declares both endpoints (from AND to)" % _kf,
              _body is not None and "to{" in _body.group(1), _kf)

    # --- accessibility of the interactive layer --------------------------------
    # Each of these shipped broken: the report is the product's most public artifact
    # and its controls were mouse-and-sighted-only.
    check("a1 the document declares a language "
          "(without it a screen reader guesses, and may read the whole report "
          "in the wrong voice)",
          '<html lang="en">' in html_out)
    check("a2 the document element is closed", html_out.rstrip().endswith("</html>"))

    # --- the gate rail (signature) --------------------------------------------
    # A phase row's class stays exactly `phase` whatever the gate is doing. The
    # first version carried held-ness in the class (`class="phase held"`), which
    # silently broke CI's `grep -c 'tr class="phase"'` on the scale demo — 37 of 40
    # phases counted, because three were held. Gate state is derived state and
    # belongs with `data-status`, not in the identity of the row.
    check("rail: a phase row is class=phase whatever its gate state, so counting "
          "phase rows cannot depend on the plan's shape",
          _markup(html_out).count('<tr class="phase"') == len(_sum["phases"]))
    # A purpose-built chain rather than the main fixture: A done, B blocked by A
    # (satisfied), C blocked by B (not). That is the whole point of the rail in
    # three phases — one gate that opened, one that has not.
    _rm = {"meta": {"title": "rail"}, "bugs": [], "phases": [
        {"id": "A", "title": "First", "status": "done",
         "tasks": [{"id": "A.1", "title": "t", "status": "done",
                    "commit": "abc1234def"}]},
        {"id": "B", "title": "Second", "status": "pending", "blockedBy": ["A"],
         "tasks": [{"id": "B.1", "title": "t", "status": "pending"}]},
        {"id": "C", "title": "Third", "status": "pending", "blockedBy": ["B"],
         "tasks": [{"id": "C.1", "title": "t", "status": "pending"}]}]}
    _rh = M.render_html(_rm, M._load_status_lib().rollup(_rm, [], []), "r", None)
    check("rail: a held phase is marked with data-held, beside data-status",
          _markup(_rh).count('data-held="1"') == 2)   # phase C and its one task
    check("rail: it names what holds it, and links there - a closed gate with no "
          "sign on it is just a locked door",
          'class="heldby" href="#phase-B"' in _rh)
    check("rail: a gate whose blocker is DONE is drawn open - B is blocked by A "
          "and A is signed off, so nothing holds B",
          'id="phase-B"' in _rh and 'href="#phase-A"' not in _rh)
    check("rail: a phase blocked by a phase that IS done is not held - the gate "
          "draws dependency, not a restatement of status",
          M._held_by({"blockedBy": ["P1"]}, {"P1"}) == []
          and M._held_by({"blockedBy": ["P1", "P2"]}, {"P1"}) == ["P2"])
    check("rail: the line is one colour and the gates carry the state, so the "
          "spine is structure rather than a second copy of the status chip",
          "--rail:" in M._CSS and "border-left:2px solid var(--st" not in M._CSS)
    check("rail: a signed-off phase is stamped with a commit it actually has, "
          "short-formed, and labelled as the last commit rather than as a "
          "signature the manifest does not record",
          'class="stamp"' in _rh and ">abc1234<" in _rh
          and "Last commit recorded in this phase" in _rh)
    check("rail: an unsigned phase carries no stamp",
          _markup(_rh).count('class="stamp"') == 1)
    # The verdict is the gate's, not the report's.
    check("verdict: the hero states the same verdict --gate would, with the "
          "conditions that produced it named",
          'data-gate=' in html_out and "vd-word" in html_out
          and "Spend is deliberately not one of them" in html_out)
    check("verdict: the conditions are in the reader's words, with the flag "
          "names kept in the title for whoever will type them",
          "manifest validity" in html_out and "--fail-on" in html_out)
    check("verdict: the ready task is promoted into the hero and is copyable",
          'class="vd-run"' in html_out and "btn-copy" in html_out)
    # copy: `.btn-copy` is shared by the run command above and the commit sha
    # cell rendered elsewhere in the page, and only the run command's payload
    # carried the class the fallback searched for. A selector scoped to one
    # caller's class name is a fallback that silently does nothing for every
    # other caller - the button stays on "Copy" with nothing selected and
    # nothing said, which is exactly the failure the surrounding comment in
    # the source warns against.
    check("copy: the clipboard fallback selects ANY sibling payload beside the "
          "button, not one class name - so a second caller with a different "
          "payload wrapper still gets a working fallback",
          "btn.parentNode.querySelector('code')" in M._SCRIPT
          and "btn.parentNode.querySelector('.vd-run')" not in M._SCRIPT)

    # --- app shell -------------------------------------------------------------
    check("shell: navigation at the side, document actions on top",
          'class="topbar"' in html_out and 'class="snav"' in html_out
          and 'class="shell"' in html_out)
    # The nav and the anchors come from ONE list, so a section cannot be linked
    # without existing or exist without being linked.
    _anchors = set(re.findall(r'<(?:section|div|h2|h3)[^>]*id="([a-z0-9-]+)"', html_out))
    _links = set(re.findall(r'class="snav"[\s\S]*?</nav>', html_out)
                 and re.findall(r'<a href="#([a-z0-9-]+)"',
                                html_out[html_out.index('class="snav"'):
                                         html_out.index("</nav>")]))
    check("shell: every nav link points at a section that exists: %r"
          % sorted(_links - _anchors), _links and _links <= _anchors)
    check("shell: the nav is rendered server-side, so a report read with JS off - "
          "or printed - still has its contents list",
          "<nav class=\"snav\"" in html_out and 'href="#gate"' in html_out)
    check("shell: scroll-spy only ADDS position; it does not supply the links",
          "markSpy" in M._SCRIPT and "aria-current" in M._SCRIPT)
    # The observer this replaced watched each target inside a 15%-30% band of the
    # viewport. Most targets are <h2> elements a line and a half tall, so usually
    # NONE was in the band and the nav marked nothing at all. Order, not
    # visibility: whichever heading last passed under the bar is where you are.
    # The line is the one a jump lands on - each target's own scroll-margin,
    # read back resolved - so a nav click lights the section it opened; the
    # browser gate's sn1 clicks every entry at every layout size to hold that.
    check("shell: the marker is decided by which heading last reached the line a "
          "jump lands on, so one link is always marked - a band-based observer "
          "marked none",
          "new IntersectionObserver" not in M._SCRIPT
          and "if (best < 0) best = 0;" in M._SCRIPT
          and "getBoundingClientRect().top <= landingLine(el)" in M._SCRIPT
          and "getComputedStyle(el).scrollMarginTop" in M._SCRIPT)
    # A construct pin: that every entry is lit by its own jump at every size is
    # sn1's, in the browser gate. What this holds is that the marker has ONE
    # rule - the line - and no end-of-document rule lighting the last entry
    # for a jump the document ended before, and that the room after the
    # content that makes the line reachable is the script's measurement - none
    # with no script - rather than a screen's height whatever the page needs.
    # That the room is enough is sn1's; that it is no more than the furthest
    # target lacks is sn3's.
    _spy_at = M._SCRIPT.find("const markSpy = () => {")
    _spy = (M._SCRIPT[_spy_at:M._SCRIPT.find("\n  };\n", _spy_at)]
            if _spy_at >= 0 else "")
    check("sn0 the scroll-spy keeps no end-of-document rule, and the room after "
          "the content that replaces it is the script's measured --end-room, "
          "nothing without it, on screen only",
          bool(_spy) and "scrollHeight" not in _spy
          and "findLastIndex" not in _spy
          and ":root{--sticky-anchor:calc(var(--sticky-2) + var(--sp-2))}" in M._CSS
          and "[id]{scroll-margin-top:var(--sticky-anchor)}" in M._CSS
          and "@media screen{.snav ~ .content::after{content:\"\";display:block;\n"
              "  height:var(--end-room,0px)}}" in M._CSS
          and "100vh - var(--sticky-anchor)" not in M._CSS
          and M._SCRIPT.count("root.style.setProperty('--end-room'") == 1
          and M._SCRIPT.count("root.style.removeProperty('--end-room')") == 1,
          "markSpy %d chars" % len(_spy))

    # --- the sticky stack ------------------------------------------------------
    # Four hand-tuned offsets (4.1rem nav, 3.6rem filter bar, 3.5rem headers,
    # 6.6rem below 72rem) were four guesses at ONE number. The bar measures 70px:
    # the filter bar pinned 12px under it and the column headers pinned ABOVE the
    # filter bar and were painted out entirely.
    check("sticky: one measured offset, and every pinned layer derives from it",
          "--topbar-h:" in M._CSS and "--sticky-2:calc(var(--sticky-1)" in M._CSS
          and "--sticky-3:calc(var(--sticky-2)" in M._CSS
          and "top:var(--sticky-2)" in M._CSS and "top:var(--sticky-3)" in M._CSS)
    # Checked against declarations only: the prose above these rules still names
    # the old constants, and it should - it is the record of what went wrong.
    _css_decl = re.sub(r"/\*.*?\*/", "", M._CSS, flags=re.S)
    check("sticky: no layer keeps a hand-tuned offset the bar can outgrow",
          not re.search(r"top:\s*(3\.4|3\.5|3\.6|4\.1|6\.6)rem", _css_decl))
    # The column headers are the third pinned layer, but only around a table the
    # script has measured to fit its frame. A header sticks to its nearest
    # scrolling ancestor, and an unmarked frame scrolls sideways - so a header
    # pinned there would be pushed down over its own rows by the page's offset.
    # Hence no BARE `thead th` rule may make a header sticky: only the fit
    # attribute's rule, which releases the frame in the same breath.
    check("sticky: the column headers pin BELOW the bar that filters them and paint "
          "under it, and only where their table was measured to fit its frame",
          "--z-sectools:15" in M._CSS and "--z-thead:10" in M._CSS
          and "z-index:var(--z-thead)" in M._CSS
          and "z-index:var(--z-sectools)" in M._CSS
          and not re.search(r"(?:^|[},])\s*thead th\{[^}]*position:sticky", _css_decl)
          and ".tablewrap[data-fits] thead th{position:sticky;top:var(--sticky-2);"
              "z-index:var(--z-thead)}" in _css_decl)
    # The fourth layer pins below the filter bar only where one is above it. The
    # default is the offset that clears the bar and the strip; --sticky-3 adds the
    # filter bar's height and belongs to a frame that follows a .sectools.
    check("sticky: a fitting table's header pins at --sticky-2, and at --sticky-3 only "
          "behind a .sectools sibling",
          ".sectools ~ .tablewrap[data-fits] thead th{top:var(--sticky-3)}" in _css_decl
          and _css_decl.count("thead th{position:sticky;top:var(--sticky-3)") == 0)
    # Judged over measureStack()'s own body, not the whole script: the name, the
    # property names and ResizeObserver all appear outside it (the declaration,
    # the listeners, the scroll-spy), so a script-wide presence check stayed
    # green over a function emptied to a no-op. Each layer's setProperty is
    # counted inside the body, and the body is what the observer and the resize
    # listener are handed.
    _ms_head = "const measureStack = () => {\n"
    _ms_at = M._SCRIPT.find(_ms_head)
    _ms_body = (M._SCRIPT[_ms_at + len(_ms_head):
                          M._SCRIPT.index("\n  };\n", _ms_at)]
                if _ms_at >= 0 else "")
    _ms_sets = re.findall(r"root\.style\.setProperty\('(--[\w-]+)'", _ms_body)
    # A constructed observer that observes nothing never fires, so the loop
    # handing it each layer is read too: one loop, straight after the
    # constructor, calling ro.observe on every pinned layer and nothing else.
    _ms_loops = re.findall(
        r"const ro = new ResizeObserver\(measureStack\);\n\s*"
        r"for \(const el of \[([^\]]*)\]\) \{\n\s*if \(el\) ro\.observe\(el\);\n\s*\}",
        M._SCRIPT)
    _ms_observed = [[x.strip() for x in loop.split(",")] for loop in _ms_loops]
    check("st5 the stack is restated at runtime, because its height depends "
          "on the title, the width and the reader's font size - measureStack() "
          "itself publishes the bar, the strip and the section tools' heights, "
          "and runs on load, on every resize and on every observed layer: %s, "
          "observing %s" % (_ms_sets, _ms_observed),
          M._SCRIPT.count(_ms_head) == 1
          and _ms_observed == [["toolbar", "snav",
                                "document.querySelector('.sectools')"]]
          and sorted(_ms_sets) == ["--sectools-h", "--strip-h", "--topbar-h"]
          and "root.style.setProperty('--topbar-h', pinnedPx(toolbar) + 'px');"
              in _ms_body
          and "px(st) + 'px');" in _ms_body
          and "  };\n  measureStack();\n" in M._SCRIPT
          and M._SCRIPT.count("new ResizeObserver(measureStack)") == 1
          and M._SCRIPT.count(
              "window.addEventListener('resize', measureStack, { passive: true });")
              == 1)
    # Anchors are how this report is navigated; every one of them landed under the
    # bar, which reads as "the link goes somewhere slightly below the heading".
    check("sticky: every anchor clears the stack instead of landing beneath it",
          "[id]{scroll-margin-top:var(--sticky-anchor)}" in M._CSS
          and "--sticky-anchor:calc(var(--sticky-2)" in M._CSS)
    check("sticky: the scrollbar's width is reserved, so a short page and a long "
          "one do not centre the shell at two different offsets",
          "scrollbar-gutter:stable" in M._CSS)

    # --- one missing element must not take the page down -----------------------
    check("guards: no early return above the print/download/copy/tooltip wiring - "
          "they have nothing to do with the phases table",
          "if (!grouped) return;" not in M._SCRIPT
          and "grouped ? Array.from(grouped" in M._SCRIPT)
    check("guards: a link inside a phase row is followed, not swallowed by the "
          "row's own expand/collapse",
          "closest('a,button,input,select,summary,label')" in M._SCRIPT)
    check("guards: a chip's other classes survive being toggled",
          "classList.toggle('on', on)" in M._SCRIPT
          and "x.className.split(' ')[0]" not in M._SCRIPT)
    # A report outlives its tree: it gets mailed, archived, opened next week. When
    # someone reports a control that does not work, which renderer wrote the page
    # is the first thing worth knowing.
    check("stamp: the page names the plugin version that rendered it",
          'class="stampv"' in html_out and "audit " in html_out)

    # --- one badge grammar, and words instead of keys --------------------------
    check("badges: a status reads as English, with the machine value kept in the "
          "attribute so filtering and theming still compare keys",
          'data-status="in_progress"' in html_out
          and ">In progress<" in html_out
          and ">in_progress<" not in html_out)
    check("badges: one tinted grammar drives every status, so the amber "
          "special case is gone with the solid fill that required it",
          "--st-ink" in M._CSS and "color-mix(in srgb,var(--st" in M._CSS
          and "--chip-ink" not in M._CSS)
    check("badges: the hue is carried by a dot, not only by the text colour",
          ".chip::before{" in M._CSS)
    # The GLYPH, not just the selector. The selector-only version of this check was
    # green for the entire life of a chip that drew `¹30` where the tick belonged.
    check("filters: an active chip says so without relying on hue - and the tick "
          "reaches the browser as an escape, not as the octal wreckage of one",
          ".fchip.on::before" in M._CSS
          and _ui_theme_lints.mangled_css_escapes(
              M._CSS[M._CSS.index(".fchip.on::before"):][:120]) == [])
    # The markdown twin is a data table read by machines and by GitHub; it keeps
    # the machine spelling on purpose.
    check("badges: the markdown twin still speaks the manifest's own vocabulary",
          "| done |" in md_out or "| in_progress |" in md_out)
    # Built in JS, the whole filter bar was missing from any context that does not
    # run scripts - the one case where "gone" and "broken" look the same.
    check("filters: the chips are in the document, not created by the script",
          'class="fchip" data-ps=' in html_out
          and 'class="tf-chip" data-ts=' in html_out
          and 'aria-pressed="false"' in html_out
          and "createElement('button')" not in M._SCRIPT)
    check("filters: the script attaches behaviour rather than building the UI",
          "function wireChips" in M._SCRIPT and "buildChips" not in M._SCRIPT)

    # --- c5: model + date filters, no auto-expand, match counts, hash state ----
    # These pin the SHAPE. Whether any of it works is settled in a browser by
    # tools/check-report-interactive.mjs, because a report whose script dies on
    # line one still contains every string below.
    check("c5: a task row carries what the filters compare, rather than making "
          "them read it back out of the rendered prose",
          'data-model="' in html_out and 'data-completed="' in html_out)
    check("c5: dates are cut to their date part, so a range test is a string "
          "comparison and an <input type=date> value can be one end of it",
          re.search(r'data-completed="\d{4}-\d{2}-\d{2}"', html_out) is not None
          and 'data-completed="20' in html_out
          and not re.search(r'data-(completed|started)="[^"]*T', html_out))
    check("c5: the model and date controls are in the document inside a native "
          "<details> - built in JS they would be missing from every no-script "
          "reader and every printed page, the same trap the status chips fell in",
          'class="fdetails"' in html_out
          and 'class="filterpanel"' in html_out
          and '<summary' in html_out
          and 'class="fchip" data-m=' in html_out
          and '<input type="date" id="audit-from"' in html_out)
    check("c5: a model chip is spelled the way the table spells it - a model name "
          "is an identifier, not a word this product chose",
          '<button type="button" class="fchip" data-m="opus" aria-pressed="false">'
          "opus</button>" in html_out)
    check("c5: the date picker opens on the months the plan actually covers",
          re.search(r'id="audit-from"[^>]*min="\d{4}-\d{2}-\d{2}"[^>]*'
                    r'max="\d{4}-\d{2}-\d{2}"', html_out) is not None)
    # A construct pin: that the panel lands on the screen at every size and
    # wherever its control wraps to is lm6's, in the browser gate.
    check("c5: the panel is out of flow, so opening it cannot move the sticky "
          "stack every anchor and column header is pinned against - and hung "
          "from the bar rather than from its own control, which is not "
          "positioned",
          ".filterpanel{position:absolute" in M._CSS
          and ".fdetails{scroll-margin-top:" in M._CSS
          and ".fdetails{position:" not in M._CSS)
    # The panel is a popover, so it answers to the two things every popover
    # answers to. A <details> does neither on its own — it closes only through its
    # own summary — and this one is absolutely positioned, so left open it covers
    # rows it has nothing to do with.
    check("filters: an outside click closes the More-filters panel",
          "details.fdetails[open]" in M._SCRIPT and "!d.contains(ev.target)" in M._SCRIPT)
    check("filters: Escape closes it and returns focus to the control that opened it",
          "if (ev.key !== 'Escape') return;" in M._SCRIPT and "sum.focus()" in M._SCRIPT)
    # Escape already means "clear the search" in the search box. One key doing two
    # things at once is worse than either.
    check("filters: Escape in the search box keeps its own meaning",
          "if (q && ev.target === q) return;" in M._SCRIPT)
    # Room to read, not just room to fit: 27rem cleared the wrapping floor but left
    # four control rows crowded inside .75rem of padding.
    check("filters: the panel has room for its four rows",
          "min-width:32rem" in M._CSS and "padding:1rem 1.1rem" in M._CSS)
    check("filters: and still cannot outgrow a narrow viewport",
          "max-width:calc(100vw - 2rem)" in M._CSS)
    # A PROPERTY OF THE SOURCE, and labelled as one. Every row in the panel is a
    # chip per value the manifest happens to carry, so its content height belongs
    # to somebody else's plan: two filter axes were added and the bar carrying the
    # panel grew past half a phone screen, over the table it filters. What this
    # can check is that the declaration is there and that the cap is stated
    # against the VIEWPORT rather than against a chip count — a number in `rem`
    # would go stale the same way. Whether the panel actually gives the table the
    # screen back is a painted fact, and only a browser can have it:
    # tools/check-report-interactive.mjs opens the panel at 390x780, scrolls, and
    # measures how much of the screen the bar still owns.
    check("filters: ...nor a viewport of any height, which is what stops the "
          "panel's height being a property of how many chips the plan produced",
          "max-height:45vh;overflow-y:auto" in M._CSS)
    # Baseline LIMITED as of the 2026-07-08 snapshot. The panel is a scroll
    # container now, so the temptation to stop its scroll chaining at the ends is
    # real and the answer is no: this sheet ships inside a file somebody opens
    # from a CI artifact in whatever browser they have.
    # The clause is the DECLARATION, not the word. Written as the word it went red
    # on the comment above the rule, which says why the property is not used - a
    # negative pin that cannot tell an emitted declaration from prose about it
    # fails on the documentation of its own subject.
    check("filters: ...and this stylesheet declares no overscroll-behavior to do "
          "it with, a feature Baseline still calls limited",
          "overscroll-behavior:" not in M._CSS)
    # A relative span measured against the wall clock answers a different question
    # every morning — and would make the committed example a file that cannot stay
    # byte-equal to itself, which is precisely what ci.yml compares.
    check("c5: the presets measure back from the plan's own last recorded day, "
          "never from today",
          "let DMAX" in M._SCRIPT
          and "Date.now()" not in M._SCRIPT
          and "new Date()" not in M._SCRIPT
          and "DMAX + 'T00:00:00Z'" in M._SCRIPT)
    # --- C3: author chips scope the usage section, and only it -----------------
    # The chip markup itself is pinned in _report_usage's ua cases; what needs a
    # whole document is the WIRING - that report.js drives the chips, restores
    # the top-8 default, writes the summary line off the chip's own data
    # attributes, and carries the state in the hash as au=.
    check("c3: the author chips are in the document and report.js wires them "
          "rather than building them",
          'id="audit-authors"' in uh
          and "wireChips(authorBar, 'data-au'" in M._SCRIPT)
    check("c3: releasing the chip restores the top-8 default by re-applying "
          "hidden from data-top, never by re-rendering",
          "c.getAttribute('data-author') !== auFilter" in M._SCRIPT
          and ": !c.hasAttribute('data-top')" in M._SCRIPT)
    check("c3: the summary line is assembled from the chip's own data "
          "attributes, not recomputed by a second implementation",
          "chip.getAttribute('data-tokens')" in M._SCRIPT
          and "chip.getAttribute('data-share')" in M._SCRIPT
          and "of all spend" in M._SCRIPT)
    # The author's link key, its restore and its Clear are no longer written
    # per axis: the filter-axis registry carries them, and the rx cases pin
    # that the registry holds the author and that every consumer iterates it.
    check("c3: hidden actually hides a rank row and a hidden smcell - the "
          "author-facing rules a UA default cannot win against",
          ".rank[hidden]{display:none}" in M._CSS
          and ".smcell[hidden]{display:none}" in M._CSS)
    check("c3: the task table is untouched by the author filter - no task or "
          "phase row carries an author, and refresh() never reads the state",
          re.search(r'<tr class="(?:task|phase)[^>]*data-author', uh) is None
          and "auFilter" not in M._SCRIPT.split("function refresh()")[1]
              .split("function natCmp")[0])

    # --- D1: area chips finally read the data-area the renderer always emitted -
    # The phase-row emitter above has stamped space-joined tags into `data-area`
    # since areas landed; until D1 no script read it back. The chip markup is
    # pinned in _report_html's own selftest; what needs a whole document is the
    # WIRING - report.js reads the attribute, gates PHASES on it (multi-select,
    # any tag admits, no tags hides while a selection is active), and carries
    # the selection in the hash as a= - a key distinct from the author's au=.
    _ma = json.loads(json.dumps(manifest))
    _ma["phases"][0]["area"] = ["api", "web"]
    _mah = M.render_html(_ma, _lib.rollup(_ma, [], []), "audit-report", None)
    check("d1: a tagged plan renders the Area chip row and an untagged plan "
          "omits it (markup pinned in _report_html; this pins the document)",
          'id="audit-areas"' in _mah and 'data-a="api"' in _mah
          and 'id="audit-areas"' not in html_out)
    check("d1: report.js reads data-area off the phase row, splitting the "
          "space-joined tags the emitter writes",
          "getAttribute('data-area')" in M._SCRIPT
          and "const areaOk = " in M._SCRIPT
          and "areaOk(pr)" in M._SCRIPT)
    check("d1: the gate is multi-select and any selected tag admits a phase; "
          "with none selected it admits everything",
          "areaFilter.includes(tag)" in M._SCRIPT
          and "if (!areaFilter.length) return true;" in M._SCRIPT)
    # The area's link key (a=, apart from the author's au=), its restore, its
    # Clear and its place in the panel count are the registry's now; the rx
    # cases pin the registry entry and the consumers that iterate it.
    check("d1: the chips are wired, not built - report.js attaches behaviour "
          "to the server-rendered row",
          "wireChips(areaBar, 'data-a'" in M._SCRIPT
          and "function paintAreas()" in M._SCRIPT)

    # --- g: the header filter row (C1/C2) — document-level composition. --------
    # The row's own markup is pinned in _report_html's selftest; what needs a
    # whole document is what render_html feeds it and where it lands.
    check("g1 the top bar carries the header filter row when there is "
          "anything to filter by, with both authors as options",
          'class="gfilters"' in uh
          and uh.index('class="gfilters"') < uh.index('<div class="shell">')
          and 'value="a@x.io"' in uh and 'value="b@x.io"' in uh)
    check("g2 the date bounds are the union of task dates AND ledger days - "
          "one range scopes both surfaces, so it must span both",
          _markup(uh).count('min="2026-07-09" max="2026-08-02"') == 2)
    check("g3 without a ledger the row still offers the task-date range, and "
          "no author select (nothing records an author)",
          'id="audit-gfrom"' in html_out
          and 'id="audit-au-select"' not in html_out)
    check("g4 a tagged plan earns the area select",
          'id="audit-area-select"' in _mah
          and 'id="audit-area-select"' not in html_out)
    _bare = {"meta": {"version": 2, "title": "b", "repo": "r"},
             "phases": [{"id": "P1", "title": "p", "status": "pending",
                         "tasks": [{"id": "P1.1", "title": "t",
                                    "status": "pending"}]}]}
    check("g5 nothing to filter by, no row at all",
          'class="gfilters"' not in M.render_html(
              _bare, _lib.rollup(_bare, [], []), "audit-report", None))
    check("g6 report.js wires the row over the SAME state as the panel and "
          "chips - one range entry point, both date pairs painted",
          "audit-au-select" in M._SCRIPT and "audit-area-select" in M._SCRIPT
          and "function setRange(" in M._SCRIPT
          and "gFrom.value = dFrom" in M._SCRIPT
          and "applyUsageRange();" in M._SCRIPT.split("function refresh()")[1]
                                            .split("function natCmp")[0])
    check("g7 the row is a flex row OF the sticky bar (print drops it with the "
          "bar - the pinned .topbar print rule - and the range prints instead "
          "as the named line report.js writes into #audit-urange)",
          ".gfilters{flex-basis:100%" in M._CSS
          and "audit-urange" in M._SCRIPT)
    # A focus ring drawn only as box-shadow is erased by forced-colours mode,
    # which drops every shadow; an outline is repainted in a system colour
    # instead. Transparent, so the ring a sighted reader sees is unchanged.
    _css_rules = re.sub(r"(?s)/\*.*?\*/", "", M._CSS)
    _field_focus = re.findall(r"([^{}]*:focus)\{outline:2px solid transparent;"
                              r"outline-offset:2px;border-color:var\(--accent\);"
                              r"box-shadow:0 0 0 3px var\(--ring\)\}", _css_rules)
    check("fo1 every text field and select in the report's filter controls has "
          "ONE focus rule, and it carries an outline forced-colours repaints: %r"
          % (_field_focus,),
          [s.strip() for s in _field_focus]
          == ["#audit-q:focus,.frow input[type=date]:focus,.gfilters select:focus,"
              ".gfilters input[type=date]:focus"])
    check("fo2 SECOND-DIRECTION CASE: no rule in the report's stylesheet removes "
          "the outline any more - one left anywhere is a control with no focus "
          "indicator under forced colours",
          M._CSS.count("outline:none") == 0)
    # The phone stack. The bar carries the title, the document actions and the
    # header's filter row, and on a phone those wrap onto lines that pinned
    # more than half the screen over the table - held upright or sideways. On a
    # narrow or a short screen the bar scrolls with the page, and the measured
    # offset says so. lm1 in the browser gate measures the stack at every size
    # it reads, both of these among them; this pins the query they rest on, and
    # that it is the only home of the rule.
    _below = M._CSS[M._CSS.index("@media (max-width:52rem),(max-height:32rem){\n"):]
    _below = _below[:_below.index("\n}\n")]
    check("st1 below 52rem wide or 32rem tall the top bar scrolls with the page, "
          "and with no script the offset the strip pins under is zero to match",
          ".topbar{position:static}" in _below
          and ":root{--topbar-h:0px}" in _below
          and M._CSS.count(".topbar{position:static}") == 1)
    # The scroll-spy keeps no line of its own any more: it reads the
    # scroll-margin the stylesheet derives from --topbar-h, which is this
    # measurement, so the bar is counted in one place for both.
    check("st2 measureStack() counts the bar's height only while the bar is "
          "actually sticky, and the scroll-spy reads that measure back through "
          "the stylesheet rather than keeping a fold of its own - one helper "
          "read off the layout, not a second copy of the breakpoint",
          "const pinnedPx = (el) => (el && getComputedStyle(el).position === "
          "'sticky' ? px(el) : 0);" in M._SCRIPT
          and "root.style.setProperty('--topbar-h', pinnedPx(toolbar) + 'px');"
          in M._SCRIPT
          and "const fold" not in M._SCRIPT
          and "px(toolbar)" not in M._SCRIPT.replace("pinnedPx(toolbar)", "")
          and "matchMedia('(max-width:52rem)')" not in M._SCRIPT)
    check("st3 opening More filters brings the panel into view - on a phone the "
          "open bar leaves the sticky stack, so a panel opened while it was stuck "
          "would otherwise open above the top of the screen",
          "scrollIntoView({ block: 'nearest' })" in M._SCRIPT
          and ".fdetails{scroll-margin-top:" in M._CSS)
    # The reason the bar stops pinning is written twice - in the row's docstring
    # and in the rule's own comment - and it is the measurement: the pinned stack
    # held MORE than half the screen. "Nearly half" argues against the rule it
    # explains. The stylesheet's figure is lm1's to print, so the comment names
    # lm1 rather than carrying a before-figure of its own. Whitespace is folded
    # because both texts wrap mid-phrase.
    _phone_reason = [" ".join(t.split()) for t in
                     (_report_html._global_filter_row.__doc__, _below)]
    check("st4 the docstring and the stylesheet give one reason the top bar "
          "scrolls on a narrow or a short screen - the stack held more than half "
          "the screen - and the stylesheet points at lm1 for the measured share: %r"
          % ([(t.count("more than half"), t.count("nearly half"))
              for t in _phone_reason],),
          [(t.count("more than half"), t.count("nearly half"))
           for t in _phone_reason] == [(1, 0), (1, 0)]
          and "lm1" in _below)

    # --- rd: Ready now as a definition list (C4) --------------------------------
    check("rd1 Ready now is a definition list naming the ready task, and the "
          "old comma-joined mono line is gone",
          '<dl class="ready">' in html_out
          and ">P1.2</code>" in html_out
          and "Ready now</h2><p class=mono>" not in html_out)
    check("rd2 a ready task in a tagged phase wears the area chips inside the "
          "list (same .area-tag style as everywhere else)",
          '<dl class="ready">' in _mah
          and '<span class="area-tag">api</span>'
              in _mah[_mah.index('<dl class="ready">'):])
    check("rd3 the list is styled as a quiet queue, not cards",
          "dl.ready dt" in M._CSS and "dl.ready dd" in M._CSS)

    check("c5: filtering no longer forces its matches open - it offers a reason "
          "to open a row instead",
          "const open = showP && !!expanded[pid];" in M._SCRIPT
          and "(term !== '' || tf !== '')" not in M._SCRIPT)
    check("c5: and that reason is rendered - the match badge is in the row, "
          "hidden until there is something to say",
          'class="pmatch" hidden' in html_out
          and "' of ' + tasks.length + ' match'" in M._SCRIPT)
    check("c5: the badge's `hidden` is honoured (a class with a display would "
          "otherwise beat it and pin '10 of 10 match' to every row at rest)",
          ".pmatch[hidden]{display:none}" in M._CSS)
    check("c5: the count reports tasks as well as phases, now that a filter can "
          "narrow a phase from the inside without changing the phase count",
          "' of ' + plural(totT, 'task')" in M._SCRIPT)
    # The counter's basis, pinned as the construct each half of it rests on. A
    # count of "165 phases" over a table showing five was the defect: the view
    # was a gate on the rows and on nothing the counter said.
    # A construct pin: the wording's behaviour - the count matches the rows
    # drawn, names the selected option's short name, and keeps its drawn text
    # inside its bar at every size and in every state, free to wrap onto a row
    # of its own or across its own words - is the browser gate's ("at rest the
    # count names the view the View select sets", lm3).
    check("c5b: the phase count names the view it counts in, at rest as well as "
          "filtered - by the option's bracket-free short name, said in the live "
          "region and drawn to nobody (the View select beside it shows it), never "
          "a bare total beside a narrowed table, and never the View select's "
          "wording in brackets beside it",
          M._SCRIPT.count(
              "count.textContent = visP + ' of ' + plural(phaseRows.length, 'phase');") == 1
          and M._SCRIPT.count("countView.textContent = ' · ' + viewShort();") == 1
          and "countView.className = 'vh';" in M._SCRIPT
          and M._SCRIPT.count("count.appendChild(countView);") == 1
          and re.search(r"(?m)^\.vh\{position:absolute;width:1px;height:1px;", M._CSS)
              is not None
          and "opt.getAttribute('data-short')" in M._SCRIPT
          and "' (' + viewName() + ')'" not in M._SCRIPT
          and "(phaseRows.length + ' phases')" not in M._SCRIPT)

    check("c5c: the task denominator is the header's - cancelled work counted on "
          "neither side of the fraction, exactly as the header's task total "
          "leaves it out",
          M._SCRIPT.count("t.getAttribute('data-status') !== 'cancelled'") == 1
          and "if (counted) totT++;" in M._SCRIPT
          and "if (counted) nCounted++;" in M._SCRIPT
          and "visT += nCounted;" in M._SCRIPT
          and "totT += tasks.length;" not in M._SCRIPT)
    # The browser gate holds the clause's number to the cancelled rows a search
    # draws, in both directions; this is the construct it rests on.
    check("c5d: what that basis leaves out of the drawn phases - cancelled "
          "tasks that match - is counted apart and named in the count as left "
          "out, which is true whichever filter drew them, not called matches",
          "else nLeftOut++;" in M._SCRIPT
          and "visX += nLeftOut;" in M._SCRIPT
          and "visX + ' cancelled not counted'" in M._SCRIPT
          and "cancelled match" not in M._SCRIPT)
    # Same trap as tr.taskfilter: with no script running every row is shown, so an
    # empty state that rendered by default would be a statement contradicted by
    # the table directly beneath it.
    check("c5: the empty state is hidden by default and revealed explicitly",
          "tr.norows{display:none}" in M._CSS
          and 'class="norows"' in html_out
          and "'table-row' : 'none'" in M._SCRIPT)
    check("c5: the way back out of an empty table does not live only INSIDE the "
          "empty table - the filter panel is drawn over that row",
          _markup(html_out).count('<button type="button" class="btn" data-clear')
          == 2
          and html_out.index("data-clear") < html_out.index('class="phases"'))
    check("c5: the view is a link, written with replaceState so it neither piles "
          "up history per keystroke nor throws on a file:// document",
          "history.replaceState(null, '', '#!'" in M._SCRIPT
          and "try {" in M._SCRIPT and "catch (e) {}" in M._SCRIPT)
    check("c5: `#!` distinguishes filter state from the nav's plain fragments, "
          "and clearing filters strips only ours",
          "h.indexOf('#!') !== 0" in M._SCRIPT
          and "(location.hash || '').indexOf('#!') === 0" in M._SCRIPT)
    check("c5: the theme travels in the link only where this report owns the "
          "toggle - embedded, the host stamps data-theme on the same root",
          "if (themeBtn && parts.length) put('th'" in M._SCRIPT)
    # The panel is emitted from the manifest, so a plan that records neither must
    # not ship an empty disclosure promising filters it cannot offer.
    _plain = {"meta": {}, "bugs": [], "phases": [
        {"id": "P1", "title": "x", "status": "pending",
         "tasks": [{"id": "P1.1", "title": "t", "status": "pending"}]}]}
    check("c5: a plan that records no models and no dates gets no panel at all",
          M._filter_panel(_plain) == ""
          and 'class="fdetails"' not in M.render_html(
              _plain, M._load_status_lib().rollup(_plain, [], []), "r", None))
    check("filters: a no-script reader is told why nothing filters",
          "<noscript>" in html_out)
    # Controls sit with what they act on.
    check("shell: document-level actions are in the top bar",
          html_out.index('id="audit-print"') < html_out.index('class="shell"'))
    check("shell: the phases filter sits on the phases table, not in the top bar - "
          "it does nothing while you are reading the usage charts",
          html_out.index('id="audit-q"') > html_out.index('class="shell"')
          and html_out.index('id="audit-q"') < html_out.index('class="phases"'))
    check("shell: prose pairs with the verdict on a wide screen instead of being "
          "set 130 characters wide",
          'class="topgrid"' in html_out and ".topgrid{" in M._CSS
          and "min-width:78rem" in M._CSS)
    check("shell: paper gets the document back - no bars, no nav, no section "
          "tools, and no disclosure arrow on a row already printed open",
          ".topbar,.snav,.toolbar,tr.taskfilter,.nojs,.tri{display:none!important}"
          in M._CSS)
    # The no-script banner is screen-only: on paper there is no script to run and
    # no browser to open the file in, so it would be advice about nothing.
    check("shell: the no-script banner never reaches paper",
          ".nojs" in M._CSS[M._CSS.index("@media print"):])

    # ---- c6: the page belongs to the reader ------------------------------
    # Everything below is a string pin, and a string pin cannot tell whether a
    # print rule ever fires. The orientation itself is checked where it can be
    # measured - tools/check-report-interactive.mjs renders the report to PDF in
    # both orientations and reads the page box back out.
    _print = M._CSS[M._CSS.index("@page"):]
    check("c6: the stylesheet asks for a margin and does not dictate the sheet - "
          "`size` greys the print dialog's orientation control out",
          "@page{margin:1.4cm}" in M._CSS and "size:" not in _print[:_print.index("}")])
    # The one place the reader was ever told a sheet size: the tooltip on the
    # control that opens the dialog. Scoped to that attribute rather than to the
    # whole document, which also carries the CSS comment explaining the removal
    # and a base64 blob in which "A4" turns up by chance.
    _ptitle = re.search(r'id="audit-print"[^>]*title="([^"]*)"', html_out)
    check("c6: the button no longer promises a sheet it does not choose - it "
          "says where the choice lives instead",
          bool(_ptitle) and "A4" not in _ptitle.group(1)
          and "orientation" in _ptitle.group(1))
    check("c6: a table spanning pages carries its column headers onto each one",
          "thead{display:table-header-group}" in _print)
    check("c6: no line stranded alone by a page break",
          "orphans:3;widows:3" in _print)
    check("c6: and no heading printed at the foot of a page, introducing nothing",
          "h1,h2,h3,h4,.sub{break-after:avoid;break-inside:avoid}" in _print)
    # Portrait inside a 1.4cm margin is ~688px == 43rem, so it MATCHES the 52rem
    # tablet rules while landscape (~1016px) does not. Allowing both orientations
    # is what made that divergence reachable.
    check("c6: portrait paper falls inside the tablet breakpoint, so the print "
          "sheet takes the small-screen scroll frame back off",
          ".tablewrap{overflow:visible" in _print
          and "table.phases,table.data{min-width:0" in _print
          and ".pmeta{position:static" in _print)
    # Paper prints the plan whole. Everything the screen's filter says about a
    # narrowed view is false on that page, and every one of those statements is
    # an inline style, so every one of them needs !important to take back.
    check("c6: paper prints every phase and every task, not the filtered "
          "leftovers - task rows under headings the filter hid",
          "tr.phase,tr.task,tr.taskdetail{display:table-row!important" in _print)
    check("c6: ...so the match badge and the empty state never reach it - "
          "'3 of 12 match' beside all twelve, 'no phase matched' above every one",
          ".pmatch,tr.norows{display:none!important}" in _print)
    check("c6: the pills that carry meaning in their fill print it - one tinted "
          "grammar now covers status, risk, holder, cost band and delta",
          ".chip,.fill,.rchip,.heldby,.bandpill,.dl,tr.phase>td::before,"
          in M._CSS and ".rank .track i,.bud .track i{"
          "-webkit-print-color-adjust:exact;print-color-adjust:exact}" in M._CSS)

    # ---- c7: the polish, and the one control that was unreachable ---------
    # The headline here is not polish. `.filterpanel` is hung out of flow at
    # `min-width:32rem`, and MIN-WIDTH BEATS MAX-WIDTH - so the `max-width:calc(
    # 100vw - 2rem)` written to cap it to the viewport never capped anything.
    # Measured on a 390px viewport before the fix: a 512px panel spanning x=-353
    # to x=159, both date inputs at -225..-100, i.e. entirely off the left of the
    # screen, with document.scrollWidth still 390 - so not even scrollable to.
    # The whole date-range filter was unreachable on a phone.
    #
    # These are string pins and they cannot see any of that: every one of them was
    # green while the panel was off-screen. The check with teeth is in
    # tools/check-report-interactive.mjs, which opens the panel at 390x780 and
    # asserts every control's box lies inside the viewport.
    _tablet = M._CSS[M._CSS.index("@media (max-width:52rem)"):]
    _tablet = _tablet[:_tablet.index("@media (max-width:40rem)")]
    check("c7: the filter panel comes back into the flow on a small screen, "
          "where out of flow it hung its date inputs off the side of the page",
          ".filterpanel{position:static;min-width:0;max-width:none" in _tablet)
    # In flow the panel's height is the BAR's height, and a sticky bar 62% of the
    # viewport tall is a control that covers the content it filters.
    check("c7: ...and the bar stops being sticky while it carries it, rather "
          "than pinning 62% of a phone screen over the table",
          ".sectools:has(.fdetails[open]){position:static}" in _tablet)
    _mobile = M._CSS[M._CSS.index("@media (max-width:40rem)"):]
    check("c7: a date field takes the row rather than being squeezed until the "
          "UA elides its year",
          ".frow input[type=date]{flex:1 1 100%" in _mobile)

    # Elevation that says "this is stuck", the same statement the top bar makes.
    # There is no selector for it, so the class is toggled from the ONE scroll
    # listener that already runs - and the condition is read out of the CSS rather
    # than recomputed, so where this bar sits has one definition.
    check("c7: the filter bar reads as a layer once it is stuck, not before",
          ".sectools.stuck{box-shadow:var(--shadow-sm)}" in M._CSS
          and "transition:box-shadow var(--dur) var(--ease)" in M._CSS)
    check("c7: ...decided from the bar's own resolved sticky offset, not from a "
          "scrollY threshold that goes wrong the moment anything above it moves",
          "getComputedStyle(sectools)" in M._SCRIPT
          and "classList.toggle('stuck'" in M._SCRIPT)
    # Two states this bar really reaches and a naive `top <= stickAt` gets wrong:
    # not sticky at all (narrow + panel open, above), and scrolled past with its
    # section, where the top is far ABOVE the stick line.
    check("c7: ...and it is not 'stuck' when it is not sticky, nor when the "
          "table has scrolled away and taken it with it",
          "cs.position === 'sticky'" in M._SCRIPT and "sr.bottom > stickAt" in M._SCRIPT)

    # A table row cannot be height-animated, so the reveal is opacity alone, and
    # it is a STARTING STYLE rather than a keyframe animation on purpose: an
    # unsupported at-rule is dropped with its block and the rows simply appear.
    # This sheet has already pinned two blocks at opacity 0 forever by animating a
    # reveal (`fadeUp`, when its easing token stopped resolving), which is why
    # check-report-interactive.mjs asserts every revealed row settles at 1.
    check("c7: an expanded task row fades in, so the reader can see which rows "
          "are the new ones",
          "@starting-style{tr.task{opacity:0}}" in M._CSS
          and "tr.task{transition:opacity var(--dur) var(--ease)}" in M._CSS)
    check("c7: ...on screen only - a transition caught mid-run would put a "
          "half-faded row on paper",
          "@media screen and (prefers-reduced-motion:no-preference){" in M._CSS)

    # 168 heatmap cells and 11 rank rows, every one of them carrying a tooltip
    # the mark itself never advertised.
    check("c7: a heatmap cell says it is hoverable - and with an OUTLINE, which "
          "takes no space, so hovering one cell cannot nudge the other 167",
          ".hm i:hover{outline:2px solid var(--text);outline-offset:1px}" in M._CSS
          and "cursor:help" in M._CSS)
    check("c7: a rank row's bar brightens under the pointer, on the mark the "
          "tooltip is about",
          ".rank:hover .track i{filter:brightness(1.15)}" in M._CSS)

    # The banner exists because a report is a file people SEND each other, and a
    # common way of opening one - an IDE preview pane - sandboxes inline <script>.
    # The page then renders completely, looks finished, and every interaction
    # silently does nothing. Reported as "the report is broken"; it took two
    # browsers, two origins, five viewports and real mouse input to establish that
    # the report was fine and the viewer was not. Now it says so itself.
    check("nojs: the banner is in the HTML, so it shows without any script",
          'id="audit-nojs"' in html_out)
    check("nojs: it names the likely cause and the one-step fix",
          "IDE preview" in html_out and "browser" in html_out)
    check("nojs: it says which features are affected, not just 'interactive'",
          all(w in html_out for w in ("Filtering", "search", "expanding")))
    # NOT inside the <noscript>. The report already had one ("Filtering and
    # collapsing need JavaScript"), and it was the right intent with a mechanism
    # that could not fire: <noscript> renders only when SCRIPTING IS DISABLED. An
    # IDE preview pane leaves scripting on and strips the inline <script>, so the
    # page ran no code and still showed no warning. That existing note stays - it
    # is correct for the disabled case and adds "every row is shown" - but it
    # cannot be the only signal.
    _banner = html_out[html_out.index('id="audit-nojs"'):]
    check("nojs: the banner renders unconditionally, not only when scripting is off",
          "<noscript" not in html_out[:html_out.index('id="audit-nojs"')]
          or html_out.index("</noscript>") > html_out.index('id="audit-nojs"'))
    check("nojs: and the older <noscript> note is still there for the disabled case",
          "<noscript>" in html_out)
    # Removal is the script's FIRST act, ahead of anything that can throw. If a
    # later line fails, the banner staying up is then true and useful.
    _first = M._SCRIPT[:M._SCRIPT.index("const count = document.getElementById")]
    check("nojs: the script removes it before any statement that could throw",
          "audit-nojs" in _first and "removeChild" in _first)
    check("nojs: removal is guarded, so a report rendered without it cannot throw",
          "if (_nojs && _nojs.parentNode)" in M._SCRIPT)

    # --- table density follows the data ---------------------------------------
    _fresh = {"meta": {}, "bugs": [], "phases": [
        {"id": "P1", "title": "x", "status": "pending",
         "tasks": [{"id": "P1.1", "title": "t", "status": "pending"}]}]}
    check("cols: a plan with nothing done renders id/title/status and no more - "
          "six columns of em dashes describe the schema, not the work",
          M._present_columns(_fresh) == [])
    _ado = json.loads(json.dumps(_fresh))
    _ado["phases"][0]["tasks"][0]["ado"] = {"id": 7}
    check("cols: ADO appears only for a repo that actually syncs to Azure DevOps",
          M._present_columns(_ado) == ["ADO"])
    _done = json.loads(json.dumps(_fresh))
    _done["phases"][0]["tasks"][0].update(
        {"status": "done", "commit": "abc1234", "completedAt": "2026-01-02T00:00:00Z"})
    check("cols: a column appears as soon as ONE task fills it",
          M._present_columns(_done) == ["commit", "done"])
    check("cols: a malformed task never silently removes a column",
          M._present_columns({"phases": [{"tasks": [{"ado": "not-an-object"}]}]}) is not None)
    # The header, the cells and both colspans have to agree, or the table skews.
    # Counted over _markup(): report.js legitimately builds `<th>` rows for the
    # usage heatmap, and counting the whole document read its SOURCE as a
    # phantom column -- the v0.36 `'<' + 'th>'` split in report.js
    # existed only to dodge this pin, and is gone now.
    _fh = M.render_html(_fresh, M._load_status_lib().rollup(_fresh, [], []), "r", None)
    _fhm = _markup(_fh)
    check("cols: header, colspan and cells agree on the count",
          _fhm.count("<th>") == 3 and 'colspan="3"' in _fhm
          and "<th>ADO</th>" not in _fhm)
    # Scoped to the phases table: the bugs table has its own headers, and counting
    # <th> across the document measured both.
    _phead = html_out[html_out.index('<table class="phases"'):]
    _phead = _phead[:_phead.index("</thead>")]
    check("cols: the compact row carries the PRIMARY columns this plan has data "
          "for, and the rest of them live in the detail row rather than being "
          "dropped from the page",
          _phead.count("<th>") + _phead.count("<th data-col=")
          == 3 + len([c for c in M._present_columns(manifest) if c in M.PRIMARY_COLS])
          and set(M.PRIMARY_COLS) < set(dict(M._OPTIONAL_COLS)))
    check("cols: what the compact row leaves out, the detail row shows - a "
          "column moved off screen and nowhere else is a column deleted",
          all(k in _report_html._detail_row(
              {"id": "T", "model": "m", "outcome": {"descriptive": "d"},
               "ado": {"id": 7}},
              {"id": "P", "branch": "b"}, {}, 6, "active", "P")
              for k in (">model<", ">outcome<", ">work item<")))

    # --- sg: phase segmentation (D1, v0.36) -----------------------------------
    # On a large plan the Phases table is one long run. Segmentation groups the
    # rows into three blocks — active (in_progress/blocked), pending, done — so
    # the work in motion reads first, and the done run collapses into an
    # archive the reader can expand. The markup is pinned here; whether the
    # collapse and the toggle actually behave is asserted in a browser by
    # tools/check-report-interactive.mjs, because every string below survives a
    # dead script.
    _sgm = {"meta": {"title": "seg"}, "bugs": [], "phases": [
        {"id": "S1", "title": "first done", "status": "done",
         "tasks": [{"id": "S1.1", "title": "t", "status": "done",
                    "commit": "abc1234"}]},
        {"id": "S2", "title": "working", "status": "in_progress",
         "tasks": [{"id": "S2.1", "title": "t", "status": "in_progress"}]},
        {"id": "S3", "title": "queued", "status": "pending",
         "tasks": [{"id": "S3.1", "title": "t", "status": "pending"}]},
        {"id": "S4", "title": "stuck", "status": "blocked",
         "tasks": [{"id": "S4.1", "title": "t", "status": "blocked"}]}]}
    _sgh = M.render_html(_sgm, _lib.rollup(_sgm, [], []), "r", None)
    _sghm = _markup(_sgh)
    check("sg1 a mixed plan renders one seghead per non-empty segment, in "
          "active, pending, archived order",
          _sghm.count('<tr class="seghead"') == 3
          and _sgh.index('data-seg="active"') < _sgh.index('data-seg="pending"')
          < _sgh.index('data-seg="archived"'))
    check("sg2 phases are grouped under their segments - active rows first, "
          "then pending, then archived - whatever the manifest order",
          _sgh.index('id="phase-S2"') < _sgh.index('id="phase-S4"')
          < _sgh.index('id="phase-S3"') < _sgh.index('id="phase-S1"'))
    check("sg3 phase, taskfilter and task rows all carry data-seg, so the "
          "view gate and the print isolation can select whole segments",
          re.search(r'<tr class="phase" id="phase-S1"[^>]*data-seg="archived"',
                    _sgh) is not None
          and re.search(r'<tr class="taskfilter" data-phase="S1"[^>]*'
                        r'data-seg="archived"', _sgh) is not None
          and re.search(r'<tr class="task" data-phase="S1"[^>]*'
                        r'data-seg="archived"', _sgh) is not None)
    # vw: the archive toggle is gone. Which phases are on screen is a
    # NAMED view — active (the default) / archived / all — because "done rows
    # are hidden until you find the toggle" is a rule a reader has to discover,
    # and the one they discovered it through was an empty-looking plan. The
    # select is server-rendered (the chips rule) and starts on active.
    _blm = {"meta": {"title": "b"}, "bugs": [], "phases": [
        {"id": "B1", "title": "moving", "status": "in_progress", "tasks": [
            {"id": "B1.1", "title": "t", "status": "blocked"},
            {"id": "B1.2", "title": "t", "status": "cancelled"},
            {"id": "B1.3", "title": "t", "status": "done"}]}]}
    _blh = M.render_html(_blm, _lib.rollup(_blm, [], []), "r", None)
    # NUMBERED, PREFIX KEPT. Three hand-written cases printing one `bl` are
    # three authored assertions with one id between them, so no mutation table row
    # can name any of them; the family still reads down as a family.
    check("bl1 a phase in progress says how many of its tasks are STUCK - the "
          "chip answers for the phase, and nothing answered for its contents",
          '<span class="pblocked"' in _blh and ">1 blocked<" in _blh)
    check("bl2 ...and how many were dropped, because a 1/3 bar on a phase whose "
          "other tasks were cancelled cannot say that by itself",
          '<span class="pcancelled"' in _blh and ">1 cancelled<" in _blh)
    check("bl3 a blocked PHASE does not repeat the word - its own chip carries it",
          '<span class="pblocked"' not in M.render_html(
              {"meta": {"title": "b"}, "bugs": [], "phases": [
                  {"id": "B2", "title": "stuck", "status": "blocked", "tasks": [
                      {"id": "B2.1", "title": "t", "status": "blocked"}]}]},
              _lib.rollup({"phases": [{"id": "B2", "status": "blocked", "tasks": [
                  {"id": "B2.1", "status": "blocked"}]}]}, [], []), "r", None))
    check("so the table says which column it is already sorted by, at load - "
          "the marker used to appear only on the first click, so a reader met "
          "an ordered table wearing no order at all",
          "if (initial && idx === 0)" in M._SCRIPT
          and "th.setAttribute('aria-sort', 'ascending');" in M._SCRIPT
          and "wireSort(grouped, true, true);" in M._SCRIPT)
    check("vw1 the phases table carries a view select - active, archived, all - "
          "and no archive toggle survives anywhere",
          re.search(r'<select[^>]*id="audit-view"', _sgh) is not None
          and '<option value="active"' in _sgh
          and '<option value="archived"' in _sgh
          and '<option value="all"' in _sgh
          and "audit-arch" not in _sgh)
    # Every option, counted: a view the count would fall back to the long,
    # bracketed wording for shows up here as a missing row, not as a pass.
    _vshort = re.findall(r'<option value="([a-z]+)" data-short="([^"]*)"', _sgh)
    check("vw1b every View option carries the short name the phase count names it "
          "by, and none holds a bracket (%r)" % (_vshort,),
          [v for v, _ in _vshort] == ["active", "archived", "all"]
          and all(sh and "(" not in sh and ")" not in sh for _, sh in _vshort))
    check("vw2 the archive segment holds BOTH terminal states - a cancelled "
          "phase is finished, and filing it under pending would leave dropped "
          "work looking like work still to come",
          _report_html._seg_of("done") == "archived"
          and _report_html._seg_of("cancelled") == "archived"
          and _report_html._seg_of("blocked") == "active"
          and _report_html._seg_of("nonsense") == "pending")
    _sgd = {"meta": {"title": "alldone"}, "bugs": [], "phases": [
        {"id": "D1", "title": "a", "status": "done",
         "tasks": [{"id": "D1.1", "title": "t", "status": "done"}]},
        {"id": "D2", "title": "b", "status": "done",
         "tasks": [{"id": "D2.1", "title": "t", "status": "done"}]}]}
    _sgdh = M.render_html(_sgd, _lib.rollup(_sgd, [], []), "r", None)
    check("vw3 a plan with nothing active opens on ALL - the default view is "
          "'active', and a finished plan that greeted its reader with an empty "
          "table would be the archive toggle's own failure wearing a select",
          'data-defaultview="all"' in _sgdh
          and 'data-defaultview="active"' in _sgh
          and _markup(_sgdh).count('<tr class="seghead"') == 1
          and 'data-seg="archived"' in _sgdh)
    check("sg6 a single-segment plan still gets its one seghead - the home of "
          "the export controls",
          _fhm.count('<tr class="seghead"') == 1)
    check("vw4 report.js gates on the view, and a search that matches rows the "
          "view hides is reachable through the View select itself, which offers "
          "\"All phases\" - the old rule silently lifted the gate during a "
          "search, and the notice row that replaced it was removed on request "
          "because the select already says this",
          "viewMode" in M._SCRIPT
          and "audit-view" in M._SCRIPT
          and "archOpen" not in M._SCRIPT)
    # The decided rule, after the standing row was removed: the matches a view
    # hides are named ONLY by the empty state, and only when it is showing.
    check("vw4b the matches a view hides are said only when nothing is drawn: "
          "the slot is revealed by the same condition that reveals the empty "
          "state, and counted from the verdict refresh() already reached - "
          "never a second filter pass",
          "if (matchAll && !showP)" in M._SCRIPT
          and "const empty = anyFilter && visP === 0;" in M._SCRIPT
          and "norowOutside.hidden = !(empty && outP > 0);" in M._SCRIPT
          and "norowSays.hidden = empty && outP > 0;" in M._SCRIPT
          and _markup(html_out).count("<span data-outside hidden>") == 1)
    check("vw4d the Area controls offer every area in every view: nothing in the "
          "script prunes them by view any more, because a select left holding "
          "only All areas is a control every use of which is a no-op - an area "
          "the view hides is answered by the empty state instead",
          "syncAreaOptions" not in M._SCRIPT
          and "areaInView" not in M._SCRIPT)
    check("vw4c Show all phases takes the View control's own path - it sets the "
          "select and dispatches its change, so the stored view and the link "
          "cannot disagree with the select",
          "viewSel.value = 'all';" in M._SCRIPT
          and "viewSel.dispatchEvent(new Event('change'));" in M._SCRIPT)
    check("vw5 the view survives a reload - in the shareable fragment first, "
          "and in localStorage when History is refused (a report opened over "
          "file:// is the common case, and that is where filters vanished)",
          "put('v', viewMode" in M._SCRIPT
          and "localStorage" in M._SCRIPT and "audit-view-" in M._SCRIPT)
    check("sg8 print: a page break lands before every segment header except "
          "the first, and the header itself always prints",
          "tr.seghead{break-before:page;display:table-row!important}" in _print
          and "#phases tbody tr.seghead:first-child{break-before:auto}"
          in _print)
    check("sg9 the archive prints EXPANDED - the pinned whole-plan rule "
          "already forces every row onto paper, and the stylesheet argues the "
          "choice where the rules live",
          "tr.phase,tr.task,tr.taskdetail{display:table-row!important" in _print
          and "archive prints expanded" in M._CSS.lower())

    # --- pr: the sort option the panel had and this page did not --------------
    # dd60a11 gave `phase.priority` a badge here and a `sort: priority` option in
    # the panel's Overview, and named the gap it left: this page's sort control
    # never gained the option. The design constraint is that the ORDER has one
    # expression - `_priority.sort_key` - so the server stamps a rank per row and
    # the client sorts by a number it was handed. There is no comparator in the
    # script to disagree with Python.
    _prm = {"meta": {"title": "pin"}, "bugs": [], "phases": [
        {"id": "Q1", "title": "unpinned first", "status": "pending",
         "tasks": [{"id": "Q1.1", "title": "t", "status": "pending"}]},
        {"id": "Q2", "title": "tier three", "status": "pending", "priority": 3,
         "tasks": [{"id": "Q2.1", "title": "t", "status": "pending"}]},
        {"id": "Q3", "title": "unpinned second", "status": "pending",
         "tasks": [{"id": "Q3.1", "title": "t", "status": "pending"}]},
        {"id": "Q4", "title": "tier one", "status": "pending", "priority": 1,
         "tasks": [{"id": "Q4.1", "title": "t", "status": "pending"}]}]}
    _prs = _lib.rollup(_prm, [], [])
    _prh = M.render_html(_prm, _prs, "r", None)
    _prhm = _markup(_prh)
    _prranks = [(int(_o), _pid) for _pid, _o
                in re.findall(r'id="phase-(\w+)"[^>]*data-porder="(\d+)"', _prhm)]
    _prorder = [_pid for _, _pid in sorted(_prranks)]
    check("pr1 the phases table offers the sort control, spelled the way the "
          "panel's Overview spells it - value and label both `priority`, against "
          "`plan order`. One vocabulary across the two surfaces or a reader "
          "learns the words twice",
          re.search(r'<select[^>]*id="audit-sort"', _prhm) is not None
          and '<option value="plan">plan order</option>' in _prhm
          and '<option value="priority">priority</option>' in _prhm,
          repr(_prhm[_prhm.index('class="sortpick"'):][:220])
          if 'class="sortpick"' in _prhm else "no sortpick in the markup")
    check("pr2 every phase row carries its execution rank, once - the number the "
          "control sorts by. Counted, not probed: a rank emitted twice is two "
          "answers to one question and `in` cannot see it",
          _prhm.count("data-porder=") == len(_prm["phases"])
          and len(_prranks) == len(_prm["phases"])
          and sorted(_o for _o, _ in _prranks) == list(range(len(_prranks))),
          repr(_prranks))
    # THE AGREEMENT PIN, and it is deliberately not a comparison against
    # `_priority.ranks`. That would be the value compared with itself: the page
    # is built from `ranks`, and `order()` now reads `ranks` too. The ready list
    # comes through `rank_ready` - a DIFFERENT function over the same `sort_key` -
    # so this compares what the page will DISPLAY against what the orchestrator
    # will RUN, computed by another path.
    check("pr3 the ranks the page stamps order the phases exactly as the "
          "orchestrator's own ready list walks them. Two functions, one "
          "comparator; if the report ever grew a second opinion about order, "
          "this is the case that would say so",
          _prorder == [_r.split(".")[0] for _r in _prs["ready"]],
          "page=%r  ready=%r" % (_prorder, _prs["ready"]))
    check("pr3b ...and the fixture can tell the two apart: the priority order is "
          "NOT the manifest order, so pr3 cannot pass by the ranks simply being "
          "the positions they were written in",
          _prorder != [_p["id"] for _p in _prm["phases"]]
          and _prorder == ["Q4", "Q2", "Q1", "Q3"],
          repr(_prorder))
    check("pr4 the table still ARRIVES in manifest order inside its segment - "
          "the written plan is the plan, and priority is an overlay the reader "
          "turns on. The rank is a number on the row, never a re-sort by the "
          "renderer",
          _prhm.index('id="phase-Q1"') < _prhm.index('id="phase-Q2"')
          < _prhm.index('id="phase-Q3"') < _prhm.index('id="phase-Q4"'))
    check("pr5 SECOND-DIRECTION CASE: a plan with no priority anywhere renders "
          "NO control and NO rank - byte-for-byte the page it was before the "
          "option existed. Reads vacuous, passes by construction on the code "
          "before this change, and is what goes red if an absent tier ever "
          "becomes tier 0 (every plan would grow a select) or if the control "
          "were emitted unconditionally (a dropdown reordering nothing)",
          "data-porder" not in _sghm and "audit-sort" not in _sghm
          and _report_html.phase_ranks(_sgm) == [])
    # A source-property pin, not a behaviour one, and the label says so: what it
    # holds is that the client's whole knowledge of order is one attribute read.
    # The behaviour - that the numbers really do order the rows - is
    # tools/ui-tests/phase-order.test.mjs, which runs the assembled script.
    _ords = M._SCRIPT[M._SCRIPT.index("const ORDERS = {"):]
    _ords = _ords[:_ords.index("};")]
    check("pr6 SOURCE PROPERTY: the report's script carries no comparator. Two "
          "arrow functions, one attribute read, and no mention of a tier or a "
          "null - the panel re-expressed `sort_key` in JavaScript and this "
          "deliberately does not, because two places deciding one order are two "
          "orders",
          _ords.count("=>") == 2
          and "getAttribute('data-porder')" in _ords
          and "null" not in _ords and "tier" not in _ords,
          repr(_ords))
    check("pr7 the choice rides the shareable fragment and the local fallback, "
          "like the View select beside it - a toolbar select is part of the view "
          "somebody sends as a link, unlike a column-header poke",
          "put('so', phaseOrder" in M._SCRIPT
          and "HASH.so" in M._SCRIPT
          and "audit-sort" in M._SCRIPT)
    check("pr8 the sort select is styled by the SAME rule as the view select, "
          "not a copy of it - two labelled selects in one toolbar that disagreed "
          "about padding would read as two kinds of control",
          ".viewpick,.sortpick{display:inline-flex" in M._CSS
          and ".viewpick select,.sortpick select{" in M._CSS
          # Counted rather than probed for absence, because the shared selector
          # ITSELF ends in `.sortpick{` - the first spelling of this clause
          # asserted that substring was absent and went red on the very rule it
          # was written to protect. Two occurrences are the two shared rules; a
          # third is a copy that has started drifting.
          and M._CSS.count(".sortpick") == 2
          and M._CSS.count(".viewpick") == 2)

    # --- ex: per-segment export (D2, v0.36) -----------------------------------
    # CSV of the data, PNG of the charts (redrawn from the embedded data onto a
    # canvas - never DOM-to-canvas), and a print mode that isolates one
    # segment. All markup pinned here; the downloads themselves are driven in
    # tools/check-report-interactive.mjs, where the file that leaves the
    # browser is read back and checked.
    check("ex1 every seghead carries its CSV and Print controls, named by "
          "segment",
          _sghm.count("data-segcsv=") == 3 and _sghm.count("data-segprint=") == 3
          and 'data-segcsv="archived"' in _sghm
          and 'data-segprint="active"' in _sghm)
    check("ex2 the bugs table earns a CSV control beside its heading; a "
          "bugless plan renders none",
          'data-csv="bugs"' in _markup(html_out)
          and 'data-csv="bugs"' not in _sghm)
    check("ex3 the CSV leaves as RFC 4180 with Excel's BOM, through the same "
          "blob-anchor download the .md button uses",
          "replace(/\"/g, '\"\"')" in M._SCRIPT and "\\ufeff" in M._SCRIPT
          and "text/csv;charset=utf-8" in M._SCRIPT)
    check("ex4 the chart exports redraw from data onto a canvas and leave as "
          "PNG",
          "toDataURL('image/png')" in M._SCRIPT
          and 'data-png="trend"' in uh and 'data-png="heatmap"' in uh)
    check("ex5 print-to-PDF per segment: the button stamps body[data-printseg], "
          "print CSS isolates that segment, and afterprint restores the page",
          "data-printseg" in M._SCRIPT
          and "body[data-printseg] .content>*:not(#phases){display:none"
              "!important}" in _print
          and 'body[data-printseg="active"]' in _print
          and 'body[data-printseg="pending"]' in _print
          and 'body[data-printseg="archived"]' in _print
          and "removeAttribute('data-printseg')" in M._SCRIPT)
    check("ex6 the export controls never reach paper",
          ".segx,.secx{display:none!important}" in _print)

    # --- pp: on paper, one table per phase ------------------------------------
    # Construct pins, not behaviour pins: whether the cut happens, whether every
    # row comes back in order, whether the parts line up and whether a plan past
    # the size that crashed the printer prints at all is measured in a browser by
    # tools/check-report-interactive.mjs. These hold the source shapes that check
    # depends on, so a refactor that drops one is named here first.
    check("pp1 the phases table is cut into per-phase parts on beforeprint and "
          "joined back on afterprint, and the print sheet sizes the parts and "
          "hides the emptied original",
          M._SCRIPT.count("window.addEventListener('beforeprint', cutForPaper);") == 1
          and M._SCRIPT.count("window.addEventListener('afterprint', joinAfterPaper);") == 1
          and "table[data-paperpart]{table-layout:fixed}" in _print
          and "table.phases[data-papercut]{display:none!important}" in _print)
    # Counted per segment rather than found: the row rules above carry the same
    # `body[data-printseg="..."]` prefix, so a presence test passes with the
    # table rules deleted.
    check("pp2 printing one segment hides the other segments' PARTS as well as "
          "their rows, or each prints its column headers over nothing",
          all(_print.count('body[data-printseg="%s"] #phases table[data-seg]'
                           ':not([data-seg="%s"])' % (_s, _s)) == 1
              for _s in ("active", "pending", "archived")))
    check("pp3 each segment still starts its own sheet, the break now on the part "
          "the segment opens, and the first part prints no blank page ahead of it",
          "#phases table[data-segstart]{break-before:page}" in _print
          and "#phases table[data-papercut]+table[data-segstart]"
              "{break-before:auto}" in _print)

    # --- ow: advisory area owner chips (D4, v0.36) ----------------------------
    # meta.areas[tag].owner (v0.34, advisory) surfaces wherever the report
    # shows a tag: a small suffix on the tag chip, and a title on the filter
    # chip and the global select option - the same `owner: <who>` wording the
    # panel's area select already uses. Advisory only; an area with no owner
    # (or an explicit null) shows exactly what it always did.
    _mo = json.loads(json.dumps(manifest))
    _mo["phases"][0]["area"] = ["api", "web"]
    _mo["meta"]["areas"] = {"api": {"owner": "ana@x.io"},
                            "web": {"owner": None},
                            "infra": {"description": "unused"}}
    _moh = M.render_html(_mo, _lib.rollup(_mo, [], []), "audit-report", None)
    check("ow1 a registered owner rides the tag as a small advisory suffix on "
          "the phase row, with the panel's exact title wording",
          '<span class="area-tag" title="owner: ana@x.io">api'
          '<span class="aown">' in _moh)
    check("ow2 the filter chip and the global select option say the same "
          "through their titles",
          'data-a="api" title="owner: ana@x.io"' in _moh
          and '<option value="api" title="owner: ana@x.io">api</option>' in _moh)
    check("ow3 an area with no owner - or an explicit null - shows exactly "
          "what it always did",
          '<span class="area-tag">web</span>' in _moh
          and 'title="owner:' not in _mah)
    check("ow4 the Ready-now list wears the same suffix on its tags",
          '<dl class="ready">' in _moh
          and 'title="owner: ana@x.io"'
              in _moh[_moh.index('<dl class="ready">'):])
    _mx = json.loads(json.dumps(_mo))
    _mx["meta"]["areas"] = {"api": {"owner": '<script>alert(1)</script>'}}
    check("ow5 a hostile owner is escaped before it reaches an attribute",
          "<script>alert" not in M.render_html(
              _mx, _lib.rollup(_mx, [], []), "r", None).replace(M._SCRIPT, ""))

    # --- scale: the filter must not re-query the DOM per phase ----------------
    # Measured on a 200-phase / 4000-task report: one keystroke took 145ms and a
    # five-character burst blocked the main thread for 508ms, because refresh()
    # called querySelectorAll ONCE PER PHASE inside its own loop over phases.
    _body = M._SCRIPT[M._SCRIPT.index("function refresh()"):]
    _body = _body[:_body.index("\n  function ", 10)] if "\n  function " in _body[10:] else _body
    check("scale: refresh() runs no DOM query per phase - that loop is O(phases x "
          "rows) and it ran on every keystroke",
          "querySelectorAll" not in _body and "querySelector(" not in _body)
    # Prototype-free, because both are keyed by a manifest phase id and the
    # schema puts no `pattern` on an id: `TASKS['constructor']` answered with a
    # function and `.push` on it threw while the page was still loading.
    check("scale: the phase->tasks index is built once, up front",
          "const TASKS = Object.create(null);" in M._SCRIPT
          and "const TFROW = Object.create(null);" in M._SCRIPT)
    check("scale: row text is lowercased once and kept, not re-derived per keystroke",
          "r.__auditText" in M._SCRIPT)
    check("scale: sorting copies the index before ordering it, so the index is "
          "never left permuted behind the table",
          "tasksOf(pid).slice().sort(cmp)" in M._SCRIPT)
    check("scale: typing is debounced - five characters is one pass, not five",
          "setTimeout(() => { qTimer = null; refresh(); }, 90)" in M._SCRIPT)
    check("scale: Enter and Escape bypass the debounce, because they are decisions "
          "rather than typing",
          "ev.key !== 'Enter' && ev.key !== 'Escape'" in M._SCRIPT)

    # --- fragment mode (publishable as a Claude Code Artifact) --------------
    # The host wraps what it is given in its own doctype/head/body, so every one
    # of these tags would nest a second document inside the first.
    _frc = M.main([mp, "--out-dir", tmp, "--format", "artifact"])
    _fp = os.path.join(tmp, "audit-report.artifact.html")
    check("artifact: --format artifact exits 0 and writes its own file",
          _frc == 0 and os.path.getsize(_fp) > 0)
    check("artifact: it never overwrites the standalone .html "
          "(that file is what CI diffs the live demo against)",
          os.path.getsize(hp) > 0 and open(hp, encoding="utf-8").read() == html_out)
    frag = open(_fp, encoding="utf-8").read()
    for tag in ("<!doctype", "<html", "</html>", "<meta charset",
                "<meta name=\"viewport\""):
        check("artifact: fragment carries no %s" % tag, tag not in frag.lower())
    check("artifact: fragment keeps the title (the host reads it to name the page)",
          "<title>" in frag)
    check("artifact: fragment keeps the whole stylesheet inline "
          "(a CSP blocks every external host, so a linked one would not load)",
          "<style>" in frag and ":root{" in frag)
    # Tags, not the substring " src=": this fixture's desiredOutcome deliberately
    # contains `<img src=x onerror=...>`, which the report ESCAPES. A naive
    # substring test fails on the very input that proves the escaping works.
    check("artifact: fragment loads nothing over the network "
          "(a CSP blocks every external host, so a resource tag is a blank space)",
          not any(t in frag.lower() for t in
                  ("<script src", "<img ", "<link ", "<iframe", "url(http")))
    check("artifact: and the hostile fixture is still escaped, not stripped",
          "&lt;img src=x" in frag)
    check("artifact: fragment drops the theme toggle, since the host owns the "
          "theme and stamps the same data-theme attribute",
          'id="audit-theme"' not in frag)
    check("artifact: the standalone report KEEPS its toggle "
          "(the fragment is the exception, not a rewrite)",
          'id="audit-theme"' in html_out)
    check("artifact: the persisted theme is reinstated only where the toggle "
          "exists, so an embedded report cannot override its host",
          "if (themeBtn) {" in M._SCRIPT)
    check("artifact: the report body itself is unchanged - same phases table, "
          "same usage section, same markdown twin",
          '<table class="phases"' in frag
          and ("AUDIT_MD_B64" in frag) == ("AUDIT_MD_B64" in html_out))
    check("artifact: wide tables scroll inside their own box, not the page",
          ".tablewrap{" in frag and "overflow-x:auto" in frag)
    check("artifact: the fragment answers to the host's theme in BOTH directions",
          'data-theme="dark"' in frag and 'data-theme="light"' in frag)
    check("a3 sortable headers are focusable and announce their state",
          "aria-sort" in M._SCRIPT and "'tabindex', '0'" in M._SCRIPT
          and "'role', 'button'" in M._SCRIPT)
    check("a4 sorting is operable from the keyboard, not click-only",
          "keydown" in M._SCRIPT and "'Enter'" in M._SCRIPT)
    check("a5 aria-sort is reset on the other columns, not left stale",
          M._SCRIPT.count("aria-sort") >= 3)
    check("a6 filter chips expose their pressed state rather than colour alone",
          "aria-pressed" in M._SCRIPT)
    check("a7 the per-phase task filter is revealed with an explicit display "
          "(clearing it would hand the row back to `tr.taskfilter{display:none}`)",
          "'table-row'" in M._SCRIPT)
    check("a8 the rule that made it invisible is still the one being overridden",
          "tr.taskfilter{display:none}" in M._CSS)
    check("a9 only headers that sort are styled as controls "
          "(three tables showed a pointer on headers that did nothing)",
          'thead th[role="button"]{cursor:pointer' in M._CSS
          and "border-bottom:1px solid var(--border)}" in M._CSS)
    check("a10 a bare thead th no longer claims to be clickable",
          not re.search(r"thead th\{[^}]*cursor:pointer", M._CSS))
    check("a11 keyboard focus on a sortable header is visible",
          'thead th[role="button"]:focus-visible' in M._CSS)

    check("u24 the hover layer re-renders the mark's own title — never a second "
          "copy of the numbers — so JS-off keeps the native tooltip",
          "__tip" in uh and "removeAttribute('title')" in uh
          and uh.count("split('\\t')") == 1)
    # u24d-f: the attribute is BORROWED for the duration of a hover, not taken.
    # It used to be stripped at claim time, which read as harmless because JS-off
    # still had it — but `title` is the accessibility tree's description, so with
    # JS live a screen reader got nothing and the text was reachable by pointer
    # alone. Measured on the shipped report at 1153px: 0 of 15 `.rank` rows
    # carried a title after load, all 11 `.rank .nm` clipped to 49-78%, no
    # `tabindex`, and `mouseover`/`mousemove` the only listeners.
    check("u24d claiming a mark does NOT strip its title — the old compound that "
          "took it permanently is gone",
          "s.removeAttribute('title')" not in uh
          and "n.removeAttribute('title')" not in uh)
    check("u24e ...it is suppressed only for the element under the pointer, and "
          "given back by name",
          "function muteNative" in uh and "function restoreNative" in uh
          and "node.setAttribute('title', node.__tip)" in uh)
    # Was 2 — the hover transition and an inline copy in beforeprint. A later fix added a
    # focus transition and funnelled every CLOSE (Escape, focusout, beforeprint)
    # through one `hide()`. So the count is 3 and its shape changed: two mark-to-
    # mark transitions that legitimately swap `current`, plus one funnel. Raised
    # deliberately, not to go green — the property being held is still "no path
    # drops `current` without giving the title back", and there is now one fewer
    # place to get it wrong.
    check("u24f every path that drops the current mark restores its title — two "
          "transitions that swap marks, and one hide() every close goes through",
          uh.count("restoreNative(current)") == 3
          and "window.addEventListener('beforeprint', hide);" in uh
          and uh.count("function hide()") == 1)
    check("u24b hover is delegated, not one listener per mark",
          uh.count("addEventListener('mouseover'") == 1
          and "mouseenter" not in uh)

    # --- SC 1.4.11 for the sortable header: a pass, not an exemption ------------
    # A measurement reports thead th[role=button] at 1.05:1, and the honest read of
    # that number is that it measured the header's FILL, not the information
    # that identifies the control. So this is recorded as met by other visual
    # information — and the three carriers are pinned, because the moment one of
    # them goes the verdict becomes false and nothing else would notice.
    check("ntc-r1 the sort control's state is carried by a glyph, not by the fill",
          'th.sorted::after{content:"\\25B2"' in M._CSS
          and 'th.sorted[data-sort="desc"]::after{content:"\\25BC"}' in M._CSS)
    check("ntc-r2 ...its focus by a 2px ring at --accent",
          'thead th[role="button"]:focus-visible{outline:2px solid var(--accent)'
          in M._CSS)
    # And the write-up itself: this one deliberately does NOT claim a normative
    # exception name, so the case pins that it does not — reaching for `decoration`
    # to describe a fill that is not what fails is how a register becomes a place
    # to put things.
    _ntcr = M._CSS[M._CSS.index("non-text-contrast: thead th"):]
    _ntcr = _ntcr[:_ntcr.index("*/")]
    check("ntc-r3 the verdict is written as NOT an exception, and claims none of "
          "the five names",
          "NOT an exception" in _ntcr
          and not any(("exception=" + n) in _ntcr for n in
                      ("inactive", "decoration", "invisible", "user-agent",
                       "essential")))

    # --- the tooltip is reachable without a pointer (WCAG 2.2 SC 1.4.13) ----------
    # u24d restored the CARRIER — `title` is back in the accessibility tree, so a
    # screen-reader user and a JS-off reader are served. What that did not fix is
    # the SIGHTED KEYBOARD reader: browsers do not surface a native `title` on
    # focus, this layer listened only on mouseover/mousemove, and `.rank` rows
    # carried no tabindex, so the clipped name (49-78% shown at 1153px) had no
    # keyboard path at all. Focus is the second trigger, not a second tooltip.
    check("f17a focus opens the same layer hover does — one box, two triggers",
          uh.count("addEventListener('focusin'") == 1
          and uh.count("addEventListener('focusout'") == 1
          and uh.count("function fill(") == 1)
    # place() read ev.clientX/clientY, which a focus event does not have. Placing
    # from the ELEMENT's box is what makes the same box serve both triggers.
    check("f17b a focused mark is placed from its own rect, not from pointer "
          "coordinates a focus event never carries",
          "function placeAt(node)" in uh
          and "node.getBoundingClientRect()" in uh)
    # 1.4.13 has three parts and Dismissible is the one a focus tooltip forgets:
    # without Escape the box can cover content the reader cannot then get out of.
    check("f17c Escape dismisses it without moving the caret — Dismissible, and "
          "the focus stays where the reader put it",
          "if (ev.key !== 'Escape')" in uh and "hide()" in uh)
    # Persistent (SC 1.4.13): it must not vanish on a timer. SCOPED to the hover
    # layer — `"setTimeout" not in uh` was the first thing written here and it
    # asserted nothing at all, because `uh` is the whole rendered page and the
    # report uses setTimeout elsewhere. A negative over the wrong region is the
    # exact same class of defect, so the region is cut out and named.
    _tiplayer = uh[uh.index("// Hover layer for the Usage charts."):
                   uh.index("// --- the date range over the usage views")]
    check("f17d-scope the slice really is the hover layer and not the whole page "
          "(%d chars, %d of the page)" % (len(_tiplayer), len(uh)),
          0 < len(_tiplayer) < len(uh) // 4
          and "addEventListener('focusin'" in _tiplayer)
    check("f17d the box never closes on a timer — Persistent means it waits for "
          "the reader, not for the clock",
          "setTimeout" not in _tiplayer)
    check("f17e the rank rows are actually focusable — the layer is unreachable "
          "otherwise, which is the whole point here",
          'class="rank" tabindex="0"' in uh)
    check("u24c the floating tooltip is suppressed for print",
          "@media print{.rtip{display:none!important}" in uh)
    check("m1 md contains phase heading and escaped pipe",
          "## P1" in md_out and "a\\|bug" in md_out)
    check("m2 md table row for the done task",
          "| P1.1 | done task | done |" in md_out and "#42" in md_out)
    check("h1 progress bar rendered", 'class="bar"' in html_out
          and "1/2" in html_out)
    check("h2 overall header present (html + md)",
          'class="overall"' in html_out and "**Overall:**" in md_out
          and "phases signed off" in html_out)
    check("h3 task outcome shown + escaped", "did the thing cleanly" in html_out)
    check("h4 phase branch/mergedAt meta shown",
          "branch audit/p1-x" in html_out and "merged 2026-07-09" in html_out)
    check("h5 html has doctype + charset + title (standalone render, tab name)",
          html_out.lstrip().lower().startswith("<!doctype html>")
          and 'charset="utf-8"' in html_out and "<title>" in html_out)
    check("h6 collapsible grouped table + separate phase/task filters + script",
          'class="phases"' in html_out and 'tr class="phase"' in html_out
          and 'tr class="task"' in html_out and 'tr class="taskfilter"' in html_out
          and "aria-expanded" in html_out and 'id="audit-q"' in html_out
          and 'id="audit-phase-status"' in html_out and 'id="audit-expand"' in html_out
          and "<script>" in html_out and "addEventListener" in html_out)
    check("h7 phase + task rows carry data-phase/data-status (grouping + filter)",
          'data-phase="P1"' in html_out and 'data-status="done"' in html_out
          and 'data-status="pending"' in html_out and 'data-status="open"' in html_out)
    check("h8 AI summary box rendered + escaped (from meta.reportSummary)",
          '<div class="summary">' in html_out
          and "closed all criticals &amp; shipped" in html_out)
    check("h9 PDF (print) + Download .md buttons + embedded md + print CSS",
          'id="audit-print"' in html_out and 'id="audit-dl-md"' in html_out
          and 'window.AUDIT_MD_B64="' in html_out and "@page" in html_out
          and "@media print" in html_out)
    check("h10 done column: completion stamp to the MINUTE, its zone named once "
          "in the header, and both full timestamps still on hover",
          '<th data-col="done">done <span class="muted">UTC</span></th>' in html_out
          and "2026-07-09 09:30" in html_out
          and 'title="started 2026-07-09T08:00:00Z · completed '
          '2026-07-09T09:30:00Z"' in html_out)
    check("h11 risk chip (data-risk) + status token drives rail/chip",
          'class="rchip" data-risk="high"' in html_out and ">high</span>" in html_out
          and 'class="chip" data-status="done"' in html_out
          and '[data-status="blocked"]' in html_out and "--st-blocked" in html_out)
    check("h12 theme toggle + design tokens + dark + reduced-motion present",
          'id="audit-theme"' in html_out and ":root{" in html_out
          and "--accent" in html_out and "prefers-color-scheme:dark" in html_out
          and "prefers-reduced-motion" in html_out)
    # Counts the CLASS, not one exact tag: the phases wrapper gained an id when it
    # became a nav anchor, and an assertion that breaks on an added attribute was
    # testing the markup rather than the guarantee (both wide tables scroll in
    # their own box).
    check("h13 responsive: wide tables wrapped + mobile breakpoint",
          _markup(html_out).count('class="tablewrap"') == 2
          and ".tablewrap{overflow-x:auto" in html_out
          and "@media (max-width:40rem)" in html_out)
    # Every table, in the markup a renderer really emits: this fixture's phases
    # and bugs tables, and the committed demo's usage tables and heatmap, which
    # this fixture carries no ledger to produce. The frame has to be declared
    # OUTSIDE every @media block, because a frame that exists only below a
    # breakpoint leaves every wider screen to the column algorithm - and the
    # column algorithm's floor is whatever the plan's longest token is.
    _demo_html = os.path.join(_output.REPO_ROOT, "examples", "acme-store",
                              "acme-store-audit.html")
    with open(_demo_html, encoding="utf-8") as fh:
        _demo_markup = _markup(fh.read())
    _framed = _scroll_framed_classes(M._CSS)
    _tables = (_tables_and_wrappers(_markup(html_out))
               + _tables_and_wrappers(_demo_markup))
    _unframed = [t for t, w in _tables if not (set(w) & _framed)]
    check("every report table sits in a contained overflow fallback, so no table can "
          "widen the page at any width (%d table(s) read, wrapped by %s; unframed: %r)"
          % (len(_tables), sorted({c for _t, w in _tables for c in w} & _framed),
             _unframed),
          bool(_tables) and not _unframed
          and {"table.phases", "table.data", "table.hm"}
          <= {t.split(" ")[0] for t, _w in _tables})
    # The other half of the hybrid. The frame above is contained with no script;
    # the script marks a frame whose table fits, and this is the rule that
    # answers the mark: the frame released and its headers pinned again, at the
    # widths that pinned them before the frame existed (above the 52rem block,
    # where the tablet rules keep every frame contained). A fit rule written at
    # the top level would also outrank the tablet block's static header, so the
    # media query is part of what is asserted.
    _fit = (_media_rules(M._CSS, ".tablewrap[data-fits]")
            + _media_rules(M._CSS, ".sectools ~ .tablewrap[data-fits]"))
    check("every report table sits in a contained overflow fallback, so no table can "
          "widen the page at any width (and only a frame marked to fit is released, "
          "with its sticky headers restored above 52rem, at --sticky-2 and at "
          "--sticky-3 only behind a .sectools: %r)" % (_fit,),
          _fit == [("(width>52rem)", ".tablewrap[data-fits]", "overflow:visible"),
                   ("(width>52rem)", ".tablewrap[data-fits] thead th",
                    "position:sticky;top:var(--sticky-2);z-index:var(--z-thead)"),
                   ("(width>52rem)", ".sectools ~ .tablewrap[data-fits] thead th",
                    "top:var(--sticky-3)")]
          and "data-fits" not in "".join(p + b for p, b in _top_level_rules(M._CSS)))
    # A .sectools that is not pinned is the other half of the same class: a header
    # left at --sticky-3 under a bar that is not there. The one rule that makes
    # .sectools static sits inside (max-width:52rem), and every rule that pins a
    # fitting header sits inside (width>52rem); the two queries cannot both match,
    # so no header is ever sticky behind a static .sectools and no rule restating
    # its offset has anything to act on. This pins the premise: a static rule
    # moved or widened into the sticky range turns it red.
    _static_bar = _media_rules(M._CSS, ".sectools:has(")
    check("a .sectools is made static only where no fitting header is sticky "
          "(%r)" % (_static_bar,),
          _static_bar == [("(max-width:52rem)", ".sectools:has(.fdetails[open])",
                           "position:static")]
          and all(q == "(width>52rem)" for q, _s, _b in _fit))
    # The check above reads only the rules whose selector STARTS with a fitting
    # frame or the static bar, so a sticky fitting header written under another
    # prefix, at the top level or inside the narrow query would pass it. This one
    # reads every rule: none outside the wide query may pin a header cell that
    # names data-fits. The second case proves the reader fires: the same sheet
    # with such a rule added inside the narrow query must report it.
    _wide_q = "(width>52rem)"
    _stray = _sticky_fit_headers_outside(M._CSS, _wide_q)
    _planted = _sticky_fit_headers_outside(
        M._CSS + "@media (max-width:52rem){.tablewrap[data-fits] thead th"
        "{position:sticky;top:0}}", _wide_q)
    check("no rule outside the wide query sets position:sticky on a header cell "
          "that names data-fits (stray: %r; with one planted in the narrow query: %r)"
          % (_stray, _planted),
          _stray == []
          and _planted == [("(max-width:52rem)", ".tablewrap[data-fits] thead th")]
          and _sticky_fit_headers_outside(
              M._CSS + ".tablewrap[data-fits] th{position:sticky}", _wide_q)
          == [("top level", ".tablewrap[data-fits] th")]
          # A block this reader does not read as a rule list is reported, not
          # passed: each at-rule below carries the same sticky fitting header.
          and _sticky_fit_headers_outside(
              "@supports (x:y){ table[data-fits] th{position:sticky} }", _wide_q)
          == [("unread @supports(x:y)", "table[data-fits] th")]
          and _sticky_fit_headers_outside(
              "@layer a{.tablewrap[data-fits] th{position:sticky}}", _wide_q)
          == [("unread @layera", ".tablewrap[data-fits] th")]
          and _sticky_fit_headers_outside(
              "@container (width>9rem){table[data-fits] thead{position:sticky}}",
              _wide_q) == [("unread @container(width>9rem)", "table[data-fits] thead")]
          and _sticky_fit_headers_outside(
              "@media (width>52rem){@media (hover:hover){table[data-fits] th"
              "{position:sticky}}}", _wide_q)
          == [("unread @media(width>52rem)@media(hover:hover)",
               "table[data-fits] th")]
          and _sticky_fit_headers_outside(
              "@keyframes k{from{opacity:0}}@page{margin:0}"
              "@media (width>52rem){table[data-fits] th{position:sticky}}", _wide_q)
          == [])
    # A statement at-rule before a rule is not part of that rule's prelude: a
    # plain sticky fitting header after `@layer a, b;` is still a top-level hit,
    # and a block at-rule after one is still read as the at-rule it is.
    _after_stmt = _sticky_fit_headers_outside(
        "@charset \"utf-8\";@layer a, b;\n.tablewrap[data-fits] th{position:sticky}"
        "@import url(x.css);@media (max-width:52rem){table[data-fits] th"
        "{position:sticky}}", _wide_q)
    check("a sticky fitting header after a statement at-rule is reported as top "
          "level, and a media block after one is read as a media block (%r)"
          % (_after_stmt,),
          _after_stmt == [("top level", ".tablewrap[data-fits] th"),
                          ("(max-width:52rem)", "table[data-fits] th")])
    # Interaction-state parity for .dtoggle, .shacopy and tr is a browser claim, and
    # tools/check-report-interactive.mjs is where it is measured: it hovers each
    # control for real and compares the control's OWN computed style with its rest
    # state and with the token the sheet names. This suite never starts a browser,
    # so what it can check here is only that each probe is still present under its
    # name - a deleted or renamed probe fails here instead of leaving the claim
    # unmeasured. Whether the hover rules WORK is the report browser gate's verdict
    # alone, and a pass of the name check below says nothing about it.
    with open(os.path.join(_output.REPO_ROOT, "tools", "check-report-interactive.mjs"),
              encoding="utf-8") as _fh:
        _probe_src = _fh.read()
    for _ctl in (".dtoggle", ".shacopy", "tr"):
        _label = "expect('%s interaction-state parity - a clipped snapshot" % _ctl
        check("%s hover probe is still present in the report browser gate under its "
              "name (a name binding only; this suite runs no browser) (%d call(s))"
              % (_ctl, _probe_src.count(_label)),
              _probe_src.count(_label) == 1)
    # The panel's composition table sits in an overflow-x frame that never
    # scrolls vertically, so a sticky header there stuck to a box that does not
    # move. The declaration was removed; the rest of the header rule stays.
    _comp_css = re.sub(r"/\*.*?\*/", "", _theme.read_asset("panel-css/composition.css"),
                       flags=re.S)
    # The panel's `.filt` pill is hovered for real by `assertFiltHoverBox` in
    # tools/ui-checks/stage-tabs.mjs, which reads its OWN computed border colour at
    # rest and hovered against the two tokens its rules name. This suite starts no
    # browser, so the three checks below are the part it can make: the source says
    # what the probe expects (rest and hover tokens), no other panel rule names
    # `.filt` beyond the four accounted for, and the probe is still wired into the
    # panel capture under its name. Whether the hover rule WINS is that probe's
    # verdict alone - a rule beaten by an inline style or by a sheet outside
    # panel-css is invisible here.
    _filt = {}
    for _sel_f, _body_f in _top_level_rules(_comp_css):
        for _one in [s.strip() for s in _sel_f.split(",")]:
            if _one in (".filt", ".filt:hover"):
                _filt[_one] = _body_f
    _filt_sels = sorted(
        _one for _name in _theme.PANEL_CSS_PARTS
        for _sel_f, _body_f in _top_level_rules(re.sub(
            r"/\*.*?\*/", "", _theme.read_asset(_name), flags=re.S))
        for _one in [s.strip() for s in _sel_f.split(",")]
        if re.search(r"\.filt(?![\w-])", _one))
    check(".filt hover rule, source only (the browser probe is separate): its own border is "
          "--field-border at rest and --field-border-hover when hovered (%r)" % (_filt,),
          "border:1px solid var(--field-border)" in _filt.get(".filt", "")
          and _filt.get(".filt:hover", "").strip().rstrip(";")
          == "border-color:var(--field-border-hover)")
    check(".filt is named by exactly four rules across the panel sheets, so no later "
          "rule can beat its hover - a deliberate new .filt rule extends this list in "
          "the same change, and whether hover still wins is the browser probe's "
          "verdict, not this comparison's (%r)" % (_filt_sels,),
          _filt_sels == [".filt", ".filt.on", ".filt.on::before", ".filt:hover"])
    with open(os.path.join(_output.REPO_ROOT, "tools", "ui-checks", "stage-tabs.mjs"),
              encoding="utf-8") as _fh:
        _stage_src = _fh.read()
    with open(os.path.join(_output.REPO_ROOT, "tools", "capture-screenshots.mjs"),
              encoding="utf-8") as _fh:
        _cap_src = _fh.read()
    check(".filt hover probe is defined once and called once in the panel capture "
          "(a name binding only; this suite runs no browser) (%d defined, %d called)"
          % (_stage_src.count("export async function assertFiltHoverBox("),
             _cap_src.count("await assertFiltHoverBox(")),
          _stage_src.count("export async function assertFiltHoverBox(") == 1
          and _cap_src.count("await assertFiltHoverBox(") == 1)
    _comp_th = re.findall(r"table\.comp thead th\{([^}]*)\}", _comp_css)
    check("the panel's table.comp header declares no position:sticky (%r)" % (_comp_th,),
          len(_comp_th) == 1 and "sticky" not in _comp_th[0]
          and "z-index" not in _comp_th[0]
          and "background:var(--surface-2)" in _comp_th[0]
          and "text-transform:uppercase" in _comp_th[0])
    check("m4 markdown twin has the done column with the completion date",
          "| done | ADO |" in md_out and "2026-07-09" in md_out)
    check("r1 ready list rendered", "P1.2" in md_out)

    rc = M.main([mp, "--format", "nope"])
    check("c3 bad format is usage error (exit 2)", rc == 2)
    rc = M.main([os.path.join(tmp, "missing.json")])
    check("c4 unreadable manifest (exit 2)", rc == 2)
    arr = os.path.join(tmp, "arr.json")
    with open(arr, "w", encoding="utf-8") as fh:
        json.dump(["not", "an", "object"], fh)
    check("c5 non-object JSON root is a usage error (exit 2)", M.main([arr]) == 2)
    # --summary-file injects the summary WITHOUT a reportSummary in the manifest
    sf = os.path.join(tmp, "sum.txt")
    with open(sf, "w", encoding="utf-8") as fh:
        fh.write("Injected via CLI summary file.")
    m2 = json.loads(json.dumps(manifest))
    m2["meta"].pop("reportSummary", None)
    mp2 = os.path.join(tmp, "m2.json")
    with open(mp2, "w", encoding="utf-8") as fh:
        json.dump(m2, fh)
    M.main([mp2, "--out-dir", tmp, "--format", "html", "--summary-file", sf])
    inj = open(os.path.join(tmp, "audit-report.html"), encoding="utf-8").read()
    check("c6 --summary-file injects the Summary box (manifest untouched)",
          '<div class="summary">' in inj and "Injected via CLI summary file." in inj)

    # --basename controls the output filenames AND the Download-.md name
    bdir = os.path.join(tmp, "bn")
    M.main([mp, "--out-dir", bdir, "--basename", "q3-audit"])
    bn_html = os.path.join(bdir, "q3-audit.html")
    check("c7 --basename writes q3-audit.html/.md + sets download name",
          os.path.exists(bn_html) and os.path.exists(os.path.join(bdir, "q3-audit.md"))
          and 'window.AUDIT_MD_NAME="q3-audit.md"'
          in open(bn_html, encoding="utf-8").read())
    # meta.reportBasename is honored, and a path-y value is sanitized to a bare
    # name INSIDE out_dir (the leading ../../ is dropped, not traversed).
    mb = json.loads(json.dumps(manifest))
    mb["meta"]["reportBasename"] = "../../etc/passwd"
    mpb = os.path.join(tmp, "mb.json")
    with open(mpb, "w", encoding="utf-8") as fh:
        json.dump(mb, fh)
    bdir2 = os.path.join(tmp, "bn2")
    M.main([mpb, "--out-dir", bdir2, "--format", "html"])
    check("c8 meta.reportBasename sanitized to a bare name (no path escape)",
          os.path.exists(os.path.join(bdir2, "passwd.html"))
          and not os.path.exists(os.path.join(bdir2, "audit-report.html"))
          and not os.path.exists(os.path.join(tmp, "etc", "passwd.html")))

    # --- eb: the boundary the ENTRY POINT fetches and hands to both halves -----
    # THE ONE CLAIM NO OTHER SUITE CAN MAKE. `test__evidence_view.py` proves the
    # badge changes when a boundary is passed in, and `test__status_facts.py`
    # proves the gate buckets by the same rule - neither can say this file
    # actually hands one over. It survived a mutation that dropped the argument,
    # because every case either side of `main()` was testing a function rather
    # than the door.
    _ebd = os.path.join(tmp, "midflight")
    os.makedirs(os.path.join(_ebd, ".claude", "audit", "evidence"), exist_ok=True)
    _ebm = os.path.join(_ebd, ".claude", "audit", "audit-plan.json")
    with open(_ebm, "w", encoding="utf-8") as fh:
        json.dump({"meta": {"version": 2, "repo": "x",
                            "reportBasename": "midflight"},
                   "phases": [{"id": "Q1", "title": "before", "status": "done",
                               "testGate": ["make test"],
                               "mergedAt": "2026-06-01T09:00:00Z",
                               "tasks": [
                                   {"id": "Q1.1", "title": "a", "status": "done",
                                    "completedAt": "2026-05-30T12:00:00Z",
                                    "tests": {"gate": ["pytest"]}},
                                   {"id": "Q1.2", "title": "b", "status": "done",
                                    "completedAt": "2026-08-05T12:00:00Z",
                                    "tests": {"gate": ["pytest"]}},
                                   {"id": "Q1.3", "title": "c", "status": "done",
                                    "completedAt": "2026-08-02T12:00:00Z",
                                    "tests": {"gate": ["pytest"]},
                                    "testEvidence": {
                                        "runId": "BR1", "status": "passed",
                                        "at": "2026-08-01T00:00:00Z"}}]}]}, fh)
    with open(os.path.join(_ebd, ".claude", "audit", "evidence",
                           "2026-08.t.jsonl"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"v": 1, "runId": "BR1",
                             "ts": "2026-08-01T00:00:00Z", "scope": "task",
                             "taskId": "Q1.3", "phaseId": "Q1",
                             "status": "passed", "failed": [],
                             "steps": [], "observations": {}}) + "\n")
    M.main([_ebm, "--out-dir", _ebd, "--format", "html"])
    with open(os.path.join(_ebd, "midflight.html"), encoding="utf-8") as fh:
        _ebhtml = fh.read()
    check("eb1 a plan adopted mid-flight renders `Before recording` for the work "
          "that finished before it could record anything, and `No evidence` for "
          "the work that did not - which means main() fetched a boundary and "
          "handed it to the badge, not only to the gate's rollup",
          'data-tev="before-recording"' in _ebhtml
          and ">Before recording<" in _ebhtml
          and 'data-tev="no-evidence"' in _ebhtml
          and ">No evidence<" in _ebhtml)
    check("eb2 ...and the excuse wears the boundary's own basis, so the claim is "
          "checkable on the page rather than only in the gate's log",
          "the boundary is the earliest recorded run, 2026-08-01T00:00:00Z"
          in _ebhtml)

    # --- tv: the test gate reaches the page, and stays out of a plan without it
    # THE NEGATIVE HALF FIRST, because it is what keeps every committed artifact
    # equal to a fresh render. This suite's fixture points at no recorded run, so
    # the whole feature must be absent from its markup - and the STYLE block has
    # to come out before asking, because `data-tev` and `dt3` are written in the
    # stylesheet, which ships inline in every document. A negative over the wrong
    # region is the same defect, and this one would have been asserting that the
    # CSS exists.
    _nostyle = re.sub(r"(?is)<style\b.*?</style\s*>", "", _markup(html_out))
    check("tv-r1 a plan that points at no recorded run renders none of the test "
          "gate: no attribute, no column, no chip row, no third drawer group",
          0 < len(_nostyle) < len(html_out)
          and "data-tev" not in _nostyle and "audit-tev" not in _nostyle
          and "test evidence" not in _nostyle and "dt3" not in _nostyle
          and "| tests |" not in md_out)
    # The filter. TWO AXES, and the point of these is that they are two - a gate
    # can fail AND rewrite the tree, so a reader hunting rewrites cannot get
    # there through the status axis at all.
    _rbody = M._SCRIPT[M._SCRIPT.index("function refresh()"):]
    _rbody = _rbody[:_rbody.index("\n  function ", 10)] \
        if "\n  function " in _rbody[10:] else _rbody
    check("tv-r2 the one filter pass gates on the status axis and on the "
          "observation axis SEPARATELY, over two attributes",
          "t.getAttribute('data-tev') === tevFilter" in _rbody
          and "tevFlagOk(t)" in _rbody
          and "data-tev-flags" not in _rbody)
    check("tv-r2b ...and it adds no DOM query doing it - this body runs over "
          "every task in the plan on every keystroke",
          "querySelectorAll" not in _rbody and "querySelector(" not in _rbody)
    check("tv-r3 the two axes are two independent state variables, so neither "
          "control can clear the other",
          "let tevFilter = ''" in M._SCRIPT and "let tevFlag = ''" in M._SCRIPT
          and "tevFilter = (tevFilter === val) ? '' : val;" in M._SCRIPT
          and "tevFlag = (tevFlag === val) ? '' : val;" in M._SCRIPT)
    check("tv-r4 an observation is matched as a whole word in the space-joined "
          "list, not as a substring of a longer marker name",
          "(' ' + (t.getAttribute('data-tev-flags') || '') + ' ')" in M._SCRIPT
          and ".indexOf(' ' + tevFlag + ' ')" in M._SCRIPT)
    # Both axes travel in the link under distinct keys, come back, count on the
    # folded panel and are lifted by Clear - through their registry entries,
    # which the rx cases pin by attribute and by key.
    # The stylesheet. The badge is a `.chip` and the observation deliberately is
    # not: two pills side by side read as two verdicts.
    check("tv-r7 the verdict reuses the one pill grammar this sheet already "
          "has, and only the hue is new",
          ':where(.chip,.tevn)[data-tev="passed"]{--st:var(--st-done);'
          "--st-ink:var(--st-done-ink)}" in M._CSS
          and ':where(.chip,.tevn)[data-tev="failed"]{--st:var(--st-blocked);'
          "--st-ink:var(--st-blocked-ink)}" in M._CSS)
    check("tv-r8 the four states that are NOT a verdict share the amber the "
          "in-progress status already uses - nothing ran, killed, never "
          "started, and a pointer at a run this checkout does not hold",
          all(('[data-tev="%s"]' % k) in M._CSS
              for k in ("no-checks", "timed-out", "could-not-run", "dangling")))
    check("tv-r9 ...and the three ways there is NO run are left to the pending "
          "default. Absence of evidence is not a colour, and tinting it would "
          "be the report taking a position the plan does not support",
          not any(('[data-tev="%s"]' % k) in M._CSS
                  for k in ("no-evidence", "no-gate", "empty-gate")))
    check("tv-r10 an observation is not a pill: it has its own class, its own "
          "ink, and no fill to compete with the verdict beside it",
          ".tevf{display:inline-block" in M._CSS
          and '.tevf[data-tevf="tree-mutated"],' in M._CSS
          and ".tevf{" in M._CSS and "background:" not in
          M._CSS[M._CSS.index(".tevf{"):M._CSS.index(".tevf{") + 200])
    check("tv-r11 the drawer's third group gets a third grid track at the same "
          "specificity as the base rule, so the narrow-screen rule below still "
          "collapses it to one column by source order alone",
          ".dtwrap:where(.dt3){grid-template-columns:" in M._CSS
          and M._CSS.index(".dtwrap:where(.dt3)")
          < M._CSS.index("@media (max-width:52rem){.dtwrap{"))


def _in_project(project, argv):
    """(code, stderr) of `M.main(argv)` with CLAUDE_PROJECT_DIR naming `project`,
    restored afterwards."""
    import contextlib
    import io
    saved = os.environ.get("CLAUDE_PROJECT_DIR")
    out, err = io.StringIO(), io.StringIO()
    try:
        os.environ["CLAUDE_PROJECT_DIR"] = project
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = M.main(argv)
    finally:
        if saved is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = saved
    return code, err.getvalue()


def _read(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def _resolve_cases(check):
    """`/audit:report` hands its script no manifest path; the script finds it."""
    import shutil
    import tempfile
    root = tempfile.mkdtemp(prefix="render-report-resolve-")
    try:
        proj = os.path.join(root, "proj")
        default_abs = os.path.join(proj, "docs", "audit", "audit-plan.json")
        os.makedirs(proj)

        c0, e0 = _in_project(proj, ["--out-dir", os.path.join(root, "none")])
        check("rr-m1 with no manifest anywhere, no argument is a refusal (exit 2) "
              "naming the default path it looked at, and nothing is written",
              c0 == 2 and default_abs in e0
              and not os.path.exists(os.path.join(root, "none")),
              "code=%r stderr=%r" % (c0, e0))

        os.makedirs(os.path.dirname(default_abs))
        with open(default_abs, "w", encoding="utf-8") as fh:
            json.dump({"meta": {"version": 2, "title": "Resolved plan"},
                       "phases": [{"id": "P1", "title": "Only phase",
                                   "status": "pending", "tasks": [
                                       {"id": "P1.1", "title": "t",
                                        "status": "pending"}]}]}, fh)
        bare, named = os.path.join(root, "bare"), os.path.join(root, "named")
        c1, e1 = _in_project(proj, ["--out-dir", bare])
        c2, _e2 = _in_project(proj, [default_abs, "--out-dir", named])
        md_bare = _read(os.path.join(bare, "audit-report.md"))
        md_named = _read(os.path.join(named, "audit-report.md"))
        html_bare = _read(os.path.join(bare, "audit-report.html"))
        html_named = _read(os.path.join(named, "audit-report.html"))
        check("rr-m2 no argument renders the report the resolved path renders - "
              "the Markdown and the HTML byte for byte",
              c1 == 0 and c2 == 0 and md_bare is not None
              and md_bare == md_named and html_bare == html_named
              and "Only phase" in md_bare,
              "codes=%r/%r stderr=%r" % (c1, c2, e1))

        c3, _e3 = _in_project(proj, [])
        check("rr-m3 with no --out-dir either, the report lands beside the "
              "manifest it resolved",
              c3 == 0 and os.path.isfile(os.path.join(
                  os.path.dirname(default_abs), "audit-report.html")),
              "code=%r" % (c3,))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _md_ready(md):
    """The ids the Markdown twin lists under `## Ready now`, in its order."""
    lines = (md or "").splitlines()
    if "## Ready now" not in lines:
        return []
    for ln in lines[lines.index("## Ready now") + 1:]:
        if ln.strip() and not ln.startswith(">"):
            return [x.strip() for x in ln.split(",")]
    return []


def _md_section(md, pid):
    """The Markdown twin's lines from phase `pid`'s heading to the next one."""
    lines = (md or "").splitlines()
    at = [i for i, ln in enumerate(lines) if ln.startswith("## %s " % (pid,))]
    if not at:
        return []
    nxt = [i for i, ln in enumerate(lines) if i > at[0] and ln.startswith("## ")]
    return lines[at[0]:(nxt[0] if nxt else len(lines))]


def _html_phase_row(html, pid):
    """The `<tr class="phase">` row for `pid`, or ''."""
    m = re.search(r'<tr class="phase" id="phase-%s".*?</tr>' % re.escape(pid),
                  html or "", re.S)
    return m.group(0) if m else ""


def _embedded_md(html):
    import base64
    m = re.search(r'window\.AUDIT_MD_B64="([^"]*)"', html or "")
    return base64.b64decode(m.group(1)).decode("utf-8") if m else ""


def _live_copy_cases(check):
    """A report rendered while a phase is finished in a linked worktree shows
    that phase as the worktree holds it and names the copy beside it - in the
    HTML, in the Markdown twin and in the twin embedded in the HTML, which is
    the file people forward. The bug counts and the bug table stay this
    checkout's. The last case asks `/audit:status --json`, the panel payload
    and this report for the ready list over one repository and expects one
    answer."""
    import shutil
    import test__live_copy as LC
    labels = ("rl1", "rl2", "rl3", "rl4", "rl5", "rl6", "rl7", "rl8", "rl9")
    if not shutil.which("git"):
        for lbl in labels:
            _harness.skip(check, lbl, "git is not on PATH, and the worktree "
                          "and the branch live in git", True)
        return
    root = _harness.fixture_root("render-report-live-copy-")
    try:
        fx = LC.worktree_fixture(os.path.join(root, "linked"), True)
        out = os.path.join(root, "out-linked")
        code, err = _in_project(fx["repo"], [fx["manifest"], "--out-dir", out])
        md = _read(os.path.join(out, "audit-report.md")) or ""
        html = _read(os.path.join(out, "audit-report.html")) or ""
        p1 = _md_section(md, "P1")
        copy_md = [ln for ln in p1 if "copy:" in ln]
        check("rl1 the Markdown twin lists the worktree's ready work and names, "
              "under P1's heading, the worktree file P1 was read from",
              code == 0 and _md_ready(md) == ["P1.2", "P2.1"]
              and len(copy_md) == 1 and "p1-tree" in copy_md[0]
              and any(ln.startswith("| P1.1 | first | done |") for ln in p1),
              "code=%r err=%r ready=%r P1=%r" % (code, err, _md_ready(md), p1))
        row = _html_phase_row(html, "P1")
        check("rl2 the HTML's P1 row carries the same copy note, marked live",
              'data-copynote="live"' in row and "p1-tree" in row,
              "row=%r" % (row[:600],))
        embedded = _embedded_md(html)
        check("rl3 the twin embedded in the HTML - what a forwarded report "
              "carries - holds the copy note beside the overlaid phase too",
              _md_section(embedded, "P1") == p1
              and len([ln for ln in _md_section(embedded, "P1")
                                      if "copy:" in ln and "p1-tree" in ln]) == 1,
              "embedded P1=%r" % (_md_section(embedded, "P1"),))
        bug_rows = [ln for ln in md.splitlines() if ln.startswith("| BUG-1 |")]
        check("rl4 the bug fixed only in the worktree stays open in the report - "
              "the bug counts and the bug table read this checkout",
              "1 open bug(s)" in md and len(bug_rows) == 1
              and "| open |" in bug_rows[0],
              "bugs=%r" % (bug_rows,))
        fx2 = LC.worktree_fixture(os.path.join(root, "alone"), False)
        out2 = os.path.join(root, "out-alone")
        code2, err2 = _in_project(fx2["repo"],
                                  [fx2["manifest"], "--out-dir", out2])
        md2 = _read(os.path.join(out2, "audit-report.md")) or ""
        html2 = _read(os.path.join(out2, "audit-report.html")) or ""
        check("rl5 ...and their twin: with no worktree the report lists this "
              "checkout's ready work and names no copy anywhere",
              code2 == 0 and _md_ready(md2) == ["P1.1", "P2.1"]
              and "copy:" not in md2 and "data-copynote=" not in html2
              and "data-note=\"live-copy\"" not in html2,
              "code=%r err=%r ready=%r" % (code2, err2, _md_ready(md2)))
        # The parity case. Each surface is asked the way its user asks it:
        # the command's own `main`, the panel through the reader its server
        # hands it, the report off disk.
        status = _loader.load_script("audit-status.py", modname="audit_status_rl")
        import contextlib
        import io
        buf = io.StringIO()
        saved = os.environ.get("CLAUDE_PROJECT_DIR")
        try:
            os.environ["CLAUDE_PROJECT_DIR"] = fx["repo"]
            with contextlib.redirect_stdout(buf), \
                    contextlib.redirect_stderr(io.StringIO()):
                scode = status.main([fx["manifest"], "--json"])
        finally:
            if saved is None:
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
            else:
                os.environ["CLAUDE_PROJECT_DIR"] = saved
        sready = json.loads(buf.getvalue()).get("ready") if scode == 0 else None
        import _panel_state
        reader, why = LC._reader()
        ok, st = _harness.attempt(_panel_state.build_state, fx["repo"],
                                  live=getattr(reader, "flight_for", None))
        pready = ((st or {}).get("rollup") or {}).get("ready") if ok else None
        own_ready = _status_facts_ready(fx["manifest"])
        check("rl6 /audit:status --json, the panel payload and the rendered "
              "report agree on the ready list for a phase done in a linked "
              "worktree - and it is not this checkout's own list",
              sready == pready == _md_ready(md) == ["P1.2", "P2.1"]
              and own_ready != sready,
              "status=%r panel=%r report=%r own=%r why=%r"
              % (sready, pready if ok else st, _md_ready(md), own_ready, why))
        # The gate certifies this checkout. A task the worktree marked blocked
        # - uncommitted, which the worktree's file is read with - shows on the
        # overlaid row, and must not reach the verdict at the top.
        LC._write_shard(fx["tree"], "P1", "fixer", "in_progress",
                        [dict(t, status="blocked") if t["id"] == "P1.2" else t
                         for t in LC._p1_tasks("done")])
        out3 = os.path.join(root, "out-blocked")
        code3, err3 = _in_project(fx["repo"], [fx["manifest"], "--out-dir", out3])
        html3 = _read(os.path.join(out3, "audit-report.html")) or ""
        hero = re.search(r'<p class="vd-why">(.*?)</p>', html3)
        why3 = hero.group(1) if hero else None
        check("rl7 a task blocked only in the worktree shows on the overlaid "
              "row but stays out of the gate verdict, which reads this "
              "checkout: the high bug is the one reason given",
              code3 == 0 and 'class="pblocked"' in _html_phase_row(html3, "P1")
              and why3 == "1 high-severity bug still open",
              "code=%r err=%r why=%r" % (code3, err3, why3))
        # A task of ANOTHER phase made ready by the worktree's work: P2.1
        # depends on P1.1, which only the worktree finished. Every number a
        # reader acts on - Next, the done count, the ready list - came from
        # that copy, so the hero and Ready now name it in both surfaces.
        got = _ready_copy_surfaces(
            LC.worktree_fixture(os.path.join(root, "cross"), True, cross=True),
            os.path.join(root, "out-cross"))
        check("rl8 a cross-phase dependency made ready only in a linked "
              "worktree names that copy once in the HTML hero, once in its "
              "Ready now, once in the Markdown twin's Ready now and once "
              "under its Overall line",
              got["code"] == 0 and got["ready"] == ["P1.2", "P2.1"]
              and len(got["hero"]) == 1
              and "read from another copy" in got["hero"][0]
              and len(got["htmlReady"]) == 1 and "p1-tree" in got["htmlReady"][0]
              and len(got["mdReady"]) == 1
              and got["mdReady"][0].startswith("- phase P1 read from ")
              and "p1-tree" in got["mdReady"][0]
              and len(got["mdOverall"]) == 1,
              "got=%r" % (got,))
        alone = _ready_copy_surfaces(
            LC.worktree_fixture(os.path.join(root, "cross-alone"), False,
                                cross=True),
            os.path.join(root, "out-cross-alone"))
        check("rl9 ...and its twin: the same dependency with no worktree names "
              "no copy in the hero, in Ready now or under the Overall line",
              alone["code"] == 0 and alone["ready"] == ["P1.1"]
              and alone["hero"] == [] and alone["htmlReady"] == []
              and alone["mdReady"] == [] and alone["mdOverall"] == [],
              "got=%r" % (alone,))
    finally:
        _harness.remove_tree(root)


def _ready_copy_surfaces(fx, out):
    """What the rendered report says about copies where a reader acts: the
    hero's copy lines, Ready now's copy notes in the HTML, and the Markdown
    twin's Ready now notes and Overall copy line - each a list, so a second
    copy of a note counts rather than hides."""
    code, err = _in_project(fx["repo"], [fx["manifest"], "--out-dir", out])
    md = _read(os.path.join(out, "audit-report.md")) or ""
    html = _read(os.path.join(out, "audit-report.html")) or ""
    hero = re.search(r'<section class="overall".*?</section>', html, re.S)
    ready = re.search(r'>Ready now</h2>(.*?)(?:<h2|</main>)', html, re.S)
    lines = md.splitlines()
    at = lines.index("## Ready now") if "## Ready now" in lines else len(lines)
    tail = lines[at + 1:]
    nxt = [i for i, ln in enumerate(tail) if ln.startswith("## ")]
    return {"code": code, "err": err, "ready": _md_ready(md),
            "hero": re.findall(r'data-copynote="hero"[^>]*>([^<]*)<',
                               hero.group(0) if hero else ""),
            "htmlReady": re.findall(r'data-note="ready-copy"[^>]*>([^<]*)<',
                                    ready.group(1) if ready else ""),
            "mdReady": [ln for ln in tail[:nxt[0] if nxt else len(tail)]
                        if ln.startswith("- phase ")],
            "mdOverall": [ln for ln in lines if ln.startswith("**Copies:**")]}


def _status_facts_ready(manifest_path):
    import _status_facts
    return _status_facts.rollup(_mio.load_manifest(manifest_path), [], [])["ready"]


def _newline_cases(check):
    """The rendered HTML and its Markdown twin are committed and compared byte
    for byte, so a platform whose text default is CRLF must not write CRLF."""
    import shutil
    import tempfile
    import test__journal_io as JIO
    root = tempfile.mkdtemp(prefix="render-report-newline-")
    try:
        proj = os.path.join(root, "proj")
        mp = os.path.join(proj, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(mp))
        with open(mp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"meta": {"version": 2, "title": "Newline plan"},
                       "phases": [{"id": "P1", "title": "Only phase",
                                   "status": "pending", "tasks": [
                                       {"id": "P1.1", "title": "t",
                                        "status": "pending"}]}]}, fh)
        out = os.path.join(root, "out")
        code, err = JIO._under_crlf_default(
            lambda: _in_project(proj, [mp, "--out-dir", out,
                                       "--format", "both"]))
        raw = {}
        for ext in (".html", ".md"):
            with open(os.path.join(out, "audit-report" + ext), "rb") as fh:
                raw[ext] = fh.read()
        check("rl10 under a CRLF-default text mode the rendered HTML and "
              "Markdown are written with LF bytes: html CR=%d md CR=%d"
              % (raw[".html"].count(b"\r"), raw[".md"].count(b"\r")),
              code == 0 and b"Only phase" in raw[".md"]
              and b"\n" in raw[".html"] and b"\r" not in raw[".html"]
              and b"\r" not in raw[".md"], "code=%r err=%r" % (code, err))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _tev_words(html):
    """The `data-tev` word of each task row of the report's tables, in the
    order the rows are written, read off the markup with the page's style and
    script blocks cut away (a class name in the stylesheet is not a row)."""
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", html or "",
                  flags=re.S)
    return re.findall(r'<tr class="task"[^>]*\bdata-tev="([^"]*)"', body)


def _unreadable_cases(check):
    """A subject whose own run record cannot be read gets no passing word in the
    report: its evidence cell (HTML) and its tests column (Markdown) carry the
    read's word, and the cell's note names the record."""
    import shutil
    import tempfile
    import test__panel_state as fixture
    root = tempfile.mkdtemp(prefix="render-report-unreadable-")
    try:
        def render(name, shape, subject):
            proj = os.path.join(root, name)
            mpath = fixture.ur_project(proj, shape, subject)
            out = os.path.join(root, name + "-out")
            code, err = _in_project(proj, [mpath, "--out-dir", out])
            return (code, err, _read(os.path.join(out, "audit-report.html")),
                    _read(os.path.join(out, "audit-report.md")))

        code, err, html, md = render("ok", None, "task")
        md_cells = [ln for ln in (md or "").splitlines()
                    if ln.startswith(("| P1.1 ", "| P1.2 "))]
        check("ur-r1 ALLOW: a plan whose every run record reads green renders "
              "`passed` in both task rows and both Markdown rows and writes no "
              "unreadable word anywhere - what fails if the word starts firing "
              "on a readable record",
              code == 0 and _tev_words(html) == ["passed", "passed"]
              and len(md_cells) == 2
              and all(" passed |" in ln for ln in md_cells)
              and "unreadable" not in (md or "").replace(
                  "ledger-unreadable", ""),
              "code=%r words=%r md=%r err=%r"
              % (code, _tev_words(html), md_cells, err))

        built = {}
        for shape, field in fixture.UR_SHAPES:
            built[shape] = (field,) + render("t-" + shape, shape, "task")
        bad = []
        for shape, (field, code, err, html, md) in sorted(built.items()):
            cells = [ln for ln in (md or "").splitlines()
                     if ln.startswith(("| P1.1 ", "| P1.2 "))]
            body = re.sub(r"<script.*?</script>|<style.*?</style>", "",
                          html or "", flags=re.S)
            note = re.findall(r'<span class="chip tev" data-tev="unreadable" '
                              r'title="([^"]*)"', body)
            ok = (code == 0 and _tev_words(html) == ["unreadable", "passed"]
                  and len(cells) == 2 and " unreadable |" in cells[0]
                  and " passed |" in cells[1]
                  and note and all(fixture.UR_FILE in n and field in n
                                   for n in note))
            if not ok:
                bad.append((shape, _tev_words(html), cells, note[:1]))
        check("ur-r2 RED-FIRST: the report, each shape in `UR_SHAPES` on a task: "
              "the subject's row carries `unreadable` in the page's table and "
              "in the Markdown twin - never the pointer's `passed` - the "
              "readable task beside it keeps `passed`, and every unreadable "
              "badge's note names the record's file and field: %d plan(s), "
              "wrong %r" % (len(built), bad[:2]),
              len(built) == len(fixture.UR_SHAPES) and bad == [])

        # A phase's own record: the phase's own badge is not a task row, so the
        # page's phase block is read for the word instead.
        _c, _e, phtml, pmd = render("p-moment", "moment", "phase")
        pbody = re.sub(r"<script.*?</script>|<style.*?</style>", "",
                       phtml or "", flags=re.S)
        block = _html_phase_row(pbody, "P1")
        phase_words = re.findall(r'<span class="chip tev" data-tev="([^"]*)"',
                                 block)
        check("ur-r3 RED-FIRST: the report, a phase whose own record cannot be "
              "read: the phase row's evidence badge is `unreadable`, not "
              "`passed`, and the readable tasks under it keep `passed`",
              phase_words[:1] == ["unreadable"]
              and _tev_words(phtml) == ["passed", "passed"],
              "phase=%r tasks=%r" % (phase_words, _tev_words(phtml)))
        # The evidence load's handoff, counted. (The rollups' is held for every
        # caller in the tree by `test__status_facts.py`'s `rd` cases.) A load
        # handed none reads the ledger read's own answer, so dropping the
        # argument shows in no plan this file can build; the page and the
        # verdicts resting on ONE read is what this call keeps.
        import ast
        calls = [n for n in ast.walk(ast.parse(_harness.module_source(M)))
                 if isinstance(n, ast.Call)
                 and getattr(n.func, "attr", getattr(n.func, "id", None))
                 == "load_evidence"]
        dropped = [n.lineno for n in calls
                   if not any(k.arg == "unreadable" for k in n.keywords)]
        check("ur-r4 every `load_evidence(` call `render-report.py` makes names "
              "the read's answer (`unreadable=`), so the evidence cell and the "
              "rollups rest on one read: %d call(s), without it at lines %r"
              % (len(calls), dropped), len(calls) == 1 and dropped == [])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _rl_stage(check):
    _live_copy_cases(check)
    _newline_cases(check)
    _unreadable_cases(check)


def _selftest():
    def body(check):
        _cases(check)
        _filter_axis_cases(check)
        _resolve_cases(check)
        _harness.stage(check, "rl", _rl_stage)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_render_report.py --selftest\n")
    raise SystemExit(2)
