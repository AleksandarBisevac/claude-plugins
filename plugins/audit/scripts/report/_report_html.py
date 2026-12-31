#!/usr/bin/env python3
"""
HTML fragment builders for the audit report: escaping, chips/badges, table
cells and the filter panel — stdlib only.

Moved out of render-report.py (P13.1). This is pure markup generation over
already-computed values: given a task, a bug, a phase or a manifest, each
function returns an HTML string. None of it decides layout, none of it reads
usage data, none of it renders the whole document — that stays in
render-report's `render_html` / `render_md`, which call these dozens of times
each and glue the fragments into the page.

Every manifest value that reaches these functions is untrusted input (the
manifest is user-authored JSON) and is escaped through `e()` before it
reaches the page; `_safe_url` is the one gate a URL passes through before it
is allowed to become an `href`.

render-report.py keeps thin module-level aliases (`e = _report_html.e`,
`_chip = _report_html._chip`, etc.) so render_html/render_md and the
selftest's many direct references keep working unchanged.

This module must never import render-report or _report_usage: nothing that
imports THIS module (render-report does) can form a cycle through it. It may
use the floor below it — `_ui_theme` for status/label vocabulary (same as the panel),
`_areas` for tag derivation, and `_manifest_io` for reading a manifest's
shape, which is where the id -> task index and the derived bug status live so
this file and the entry-point commands cannot drift apart.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test__report_html.py`, byte-identical labels and all - see
`tests/_harness.py`.
"""
import html
import os
import time
import sys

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

import _ui_theme as _theme  # noqa: E402  (tokens + labels shared with the panel)
import _areas  # noqa: E402  (one home for tag derivation; stdlib-only, no cycle)
import _manifest_io  # noqa: E402  (one home for reading a manifest's shape)
import _manifest_vocab as _vocab  # noqa: E402  (the words, and the segment fold over them)
import _priority  # noqa: E402  (what a valid tier is - one answer, shared with the CLI)
import _fmt  # noqa: E402  (human_duration: the same spelling the gate runner's terminal
#                           prints a recorded durationMs in)


# Chip and pipeline-rail colors live in the report's CSS theme tokens (see
# render-report's _CSS), keyed off the `data-status` / `data-risk` attributes
# the markup carries — so a single token set themes every status/risk
# consistently in both light and dark. Risk chips render only for these
# levels:
_RISK_LEVELS = ("low", "med", "high")


# --- escaping + basename ----------------------------------------------------
def stamp_time():
    """The generation stamp, honouring SOURCE_DATE_EPOCH.

    Lives HERE because both renderers stamp, and both import this module.
    The first version of this put it in `_report_page` and fixed the HTML
    only -- the Markdown twin went on stamping wall-clock, so the freshness
    check that motivated the whole change stayed red on the `.md`. Fixing
    one of two call sites is the instance-not-class mistake this repo keeps
    paying for; one definition is what stops the third copy appearing.

    Without this the report stamps wall-clock and is UNREPRODUCIBLE BY
    CONSTRUCTION, which is not a cosmetic problem: it is why nothing could ever
    compare a COMMITTED artifact against a fresh render. `examples/acme-store`
    drifted for exactly that reason -- it kept stale `aria-label`s, the
    ones a speech user cannot reach, long after the source was fixed, and CI
    rendered its own copy to a temp directory and grepped that instead.

    SOURCE_DATE_EPOCH is the reproducible-builds convention rather than a local
    invention, so anything that already sets it gets a deterministic report for
    free. A value that is not an integer is IGNORED rather than fatal: this is
    an advisory path (a stamp), and a malformed environment variable must not
    stop a user rendering their report. It is the freshness check's job to fail
    loudly, and it sets the variable itself.
    """
    raw = os.environ.get("SOURCE_DATE_EPOCH")
    if raw:
        try:
            return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(raw)))
        except (TypeError, ValueError, OSError, OverflowError):
            pass
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())


def e(value):
    """Escape ANY manifest value for HTML context."""
    return html.escape(str(value if value is not None else ""), quote=True)


_WBR_RUN = 32     # an unbroken run longer than this gets break opportunities
_WBR_EVERY = 16   # ...one every this many characters


def e_title(value):
    """Escape title text for a table cell, with `<wbr>` inside any unbroken run
    longer than `_WBR_RUN`. The stylesheet cannot break such a token without
    letting every cell break anywhere, so the markup offers the break points.
    Each chunk is escaped on its own, so an entity is never cut in half. HTML
    only: the Markdown twin carries the title unchanged."""
    text = str(value if value is not None else "")
    parts = []
    for tok in text.split(" "):
        if len(tok) > _WBR_RUN:
            tok = "<wbr>".join(e(tok[i:i + _WBR_EVERY])
                               for i in range(0, len(tok), _WBR_EVERY))
        else:
            tok = e(tok)
        parts.append(tok)
    return " ".join(parts)


def _safe_url(url):
    """Return the url only when it is plain http(s) — else None (render as text)."""
    u = str(url or "")
    return u if u.startswith(("https://", "http://")) else None


def _report_basename(meta, cli_value):
    """Resolve the report file basename: --basename › meta.reportBasename ›
    'audit-report'. Sanitized to a bare filename ([A-Za-z0-9-_], no path
    separators / extension) so it can't escape --out-dir or break the download."""
    raw = cli_value if cli_value else (
        meta.get("reportBasename") if isinstance(meta, dict) else None)
    name = os.path.basename(str(raw or "").strip())          # drop any dir parts
    for ext in (".html", ".md"):                             # tolerate a given ext
        if name.lower().endswith(ext):
            name = name[: -len(ext)]
    name = "".join(c for c in name if c.isalnum() or c in "-_")
    return name or "audit-report"


# --- lookups ----------------------------------------------------------------
# The id -> task index. One implementation, in `_manifest_io`, the same one
# audit-status and the panel reach for. The local copy this alias replaced agreed
# with it on every manifest a validator would accept — same falsy-id filter, same
# LAST-wins duplicate rule, same tolerance of a non-dict phase or task — and
# disagreed on exactly one input: a JSON document whose ROOT is not an object
# survives `load_manifest` unchanged, and the copy raised AttributeError on it
# where the shared one returns {}. render-report would have crashed rather than
# rendered an empty report; a lookup is not the right place to discover that, and
# `validate-manifest` is the reader that names it.
_tasks_by_id = _manifest_io.tasks_by_id


# A phase's `area` -> its tags. One implementation, in `_areas`, the same one the
# panel and audit-status alias. This file carried a COPY that predated the trim and
# the de-duplication, so `"area": ["api","api"]` drew two chips in the HTML report
# and one on every other surface — the report was the last reader of the pre-fix
# six lines. A copy is not shared code; the alias is.
_areas_of = _areas.areas_of


# --- advisory area owners (D4, v0.36) ----------------------------------------
def _owner_map(manifest):
    """{tag: owner} for every registered area declaring a non-null string owner.

    The same filter _panel_state.usage_state ships to the panel: an explicit
    `owner: null` ("nobody owns this") and an undeclared owner read the same to
    a surface that only displays, and a non-string owner is the validator's
    finding, not this map's problem. Fail-soft to {} — the report renders from
    manifests the validator has only warned about."""
    try:
        out = {}
        for tag, entry in _areas.registry(manifest).items():
            o = entry.get("owner")
            if isinstance(o, str) and o.strip():
                out[tag] = o.strip()
        return out
    except Exception:
        return {}


def _area_tag_span(tag, owners):
    """One area tag chip, wearing its advisory owner when one is registered.

    The suffix is display, not assignment — the same claim the manifest makes,
    no more — and the title spells it the way the panel's area select already
    does (`owner: <who>`), so the two surfaces teach one habit. A tag with no
    owner emits EXACTLY the bytes it always did; the bare shape is pinned by
    name in the rd2/ready selftests and must not grow an empty suffix."""
    own = (owners or {}).get(tag)
    if not own:
        return '<span class="area-tag">%s</span>' % e(tag)
    return ('<span class="area-tag" title="owner: %s">%s'
            '<span class="aown"> — %s</span></span>'
            % (e(own), e(tag), e(own)))


# --- segments (D1, v0.36) -----------------------------------------------------
# THE FOLD MOVED DOWN A LAYER AND THESE ARE BINDINGS, not copies. It was defined
# here — and `/audit:status`'s facts module is this module's layer-mate, so it
# could not import this (same layer is not downward) and would have had to paste a
# second copy to render `--view`. It now lives beside the `STATUS` tuple it folds,
# in `_manifest_vocab` at the floor, where every surface can reach one answer.
#
# The local names stay because this module's emitter and both of its suites read
# them, and because `SEG_ORDER` says something here that `SEGMENTS` does not: it is
# the ORDER the segments render in — work in motion first, then the queue, then the
# archive. `test__report_html.py` pins these with `is`, which fails on a pasted-back
# literal and passes on an alias, exactly as `_manifest_rules`' re-exports are pinned.
SEG_ORDER = _vocab.SEGMENTS
VIEW_SEGS = _vocab.VIEW_SEGS
_seg_of = _vocab.segment_of
# The label is the one part that is genuinely this surface's: a heading in a page,
# in this page's register. Nothing else renders these words.
SEG_LABEL = {"active": "Active", "pending": "Pending", "archived": "Archived"}


# --- fragment builders ------------------------------------------------------
def _bug_view(b, task_by_id):
    """(status, fixedIn) for a bug row — the PRESENTATION half of the bug status.

    The rule itself is not decided here any more: `_manifest_io.effective_bug_status`
    owns it, and this is the wrapper that adds the `fixedIn` cell. That split is the
    point — the derivation had three homes (audit-status, the panel, this file, whose
    docstring said it "mirrored" audit-status) and a module this low cannot import an entry
    point, so the copy was structural. The em dash stays HERE, deliberately: a
    placeholder is what a table draws when a cell is empty, and the floor below has
    no table.

    Adopting the shared rule also picks up its falsy-`taskId` guard, which this file
    did not have: given an index built WITHOUT the truthy-id filter (audit-status's
    ready-list index is one), a bug carrying no `taskId` used to look up the `None`
    key, find a task, and read 'fixed'. Pinned by the cases below.
    """
    status = _manifest_io.effective_bug_status(b, task_by_id)
    # DECIDED, and it is the `x or default` shape the house rules single out, so it
    # is written down rather than left to the reader: an empty-string `fixedIn` means
    # "nothing recorded", NOT "recorded as empty". The field holds a commit-ish
    # reference and "" is not one — it is the shape a form or a hand edit leaves
    # behind, carrying no claim about where the fix landed. So it falls through to
    # the linked task's commit exactly as a missing key does; treating it as a
    # recorded value would print the placeholder beside a bug whose fix has a known
    # commit, which is less true, not more careful.
    recorded = b.get("fixedIn")
    if recorded:
        return status, recorded
    if status == "fixed":
        # The inner `done` check is not redundant with `status == "fixed"`: a bug can
        # carry a STORED 'fixed' while its linked task is still running, and that
        # task's commit is not the fix. The commit is borrowed only where the
        # derivation itself fired.
        tid = b.get("taskId")
        task = task_by_id.get(tid) if tid else None
        if isinstance(task, dict) and task.get("status") == "done":
            return status, (task.get("commit") or "—")
    return status, "—"


def _chip_buttons(statuses, attr, cls, humanize=True, titles=None, mapping=None):
    """Toggle buttons for a set of values — machine value in `attr`, words shown.

    `aria-pressed` is what makes a toggle's state readable; without it "which
    filter is on" is carried by colour alone.

    `humanize` is off for values that are IDENTIFIERS rather than vocabulary. A
    status is a word this product chose and should read as English; a model name
    is a string someone types into a manifest and reads back out of a bill, and
    running it through label() gave a chip reading "Opus" beside a table cell
    reading `opus` — two spellings of one value, in one table.

    `titles` (D4) maps a value to a native-tooltip string — the area chips use
    it to carry the advisory owner. A value without an entry emits EXACTLY the
    bytes it always did: the untitled shape is pinned by name in more than one
    selftest, and an empty title attribute would be a different chip.

    `mapping` is `_ui_theme.label`'s own second argument, forwarded rather than
    re-expressed: the test-evidence chips are humanised out of a vocabulary that
    is not the manifest's status set, and `label()` already takes the table to
    read. Omitted it is `None`, which is what `label()` gets today — so every
    existing caller emits the same bytes it always has.
    """
    return "".join(
        '<button type="button" class="%s" %s="%s"%s aria-pressed="false">%s</button>'
        % (cls, attr, e(s),
           (' title="%s"' % e((titles or {}).get(s))) if (titles or {}).get(s)
           else "",
           e(_theme.label(s, mapping) if humanize else s))
        for s in statuses)


def _chip(status):
    """A status badge: machine value in the attribute, words in the text.

    `in_progress` is a key — it sorts, compares and survives serialization — and
    it was being shown to people as-is, in the one place they look to find out how
    the work is going. The attribute keeps the key (the CSS themes off it and the
    filters compare it), the text says what it means.
    """
    return '<span class="chip" data-status="%s">%s</span>' % (
        e(status), e(_theme.label(status)))


def _ado_cell(item):
    ado = item.get("ado") if isinstance(item.get("ado"), dict) else None
    if not ado or ado.get("id") is None:
        return '<span class="muted">—</span>'
    label = "#%s" % e(ado.get("id"))
    url = _safe_url(ado.get("url"))
    if url:
        return '<a href="%s">%s</a>' % (e(url), label)
    return label


def _outcome_text(task):
    """One-line outcome (descriptive, else technical), truncated — for the table."""
    o = task.get("outcome") if isinstance(task.get("outcome"), dict) else {}
    txt = str(o.get("descriptive") or o.get("technical") or "").strip()
    return (txt[:70].rstrip() + "…") if len(txt) > 70 else txt


def _short_date(iso):
    """ISO timestamp -> its date part ('2026-06-28T10:00:00Z' -> '2026-06-28')."""
    s = str(iso or "")
    return s.split("T", 1)[0] if "T" in s else s


def _stamp(iso):
    """ISO timestamp -> 'YYYY-MM-DD HH:MM', the date part when there is no time.

    tm: the table showed the DATE a task finished and kept the clock in
    a tooltip. "Which of these two finished first" is the question this column
    is asked on a busy day, and the answer was a hover away - on paper, not
    available at all. The value is the manifest's own string, cut rather than
    parsed: these are UTC stamps written by the orchestrator, and re-formatting
    them through a local timezone here would silently move a completion across
    midnight in a file that is also read offline. The zone is named in the
    column header once, not repeated per row."""
    s = str(iso or "")
    if "T" not in s:
        return s
    day, rest = s.split("T", 1)
    return "%s %s" % (day, rest[:5]) if len(rest) >= 5 else day


def _timing_cell(task):
    """Compact completion date for the table, with the full started/completed
    timestamps on hover. Done -> completed date; started-but-not-done -> the
    started date (muted); neither -> em dash."""
    started, completed = task.get("startedAt"), task.get("completedAt")
    tip = e("started %s · completed %s" % (started or "—", completed or "—"))
    if completed:
        return '<span title="%s">%s</span>' % (tip, e(_stamp(completed)))
    if started:
        return ('<span class="muted" title="%s">started %s</span>'
                % (tip, e(_stamp(started))))
    return '<span class="muted">—</span>'


# --- time by step ------------------------------------------------------------
# The report's half of `/audit:status --timeline`: the rollup's `timing` block,
# read as both renderers read it - the per-step summary of each phase that has
# finished tasks with a window (`_task_timing.phase_steps`), and each of those
# tasks' timeline (`_task_timing.timeline`). A plan whose phases sum no window
# has no section, so an older plan's report is byte for byte what it was.
UNATTRIBUTED_STEP = "unattributed"


def time_by_step_view(manifest, summary):
    """`[{"id", "steps", "tasks"}]` - per phase with a per-step summary, in plan
    order: the summary, then `(task id, timeline)` for each of its tasks the
    summary counted, in plan order. [] when no phase has one."""
    timing = (summary or {}).get("timing") or {}
    steps, lines = timing.get("phaseSteps") or {}, timing.get("timelines") or {}
    out = []
    for phase in (manifest.get("phases") or []):
        if not isinstance(phase, dict) or not steps.get(str(phase.get("id"))):
            continue
        tasks = [(str(t.get("id")), lines[str(t.get("id"))])
                 for t in phase.get("tasks") or []
                 if isinstance(t, dict) and str(t.get("id")) in lines
                 and t.get("status") == "done"
                 and lines[str(t.get("id"))].get("windowMs") is not None]
        out.append({"id": str(phase.get("id")), "steps": steps[str(phase.get("id"))],
                    "tasks": tasks})
    return out


def step_rows(steps):
    """`(step, tasks, median, mean, share)` text for each step of a phase
    summary, then the unattributed row - the one never left out."""
    rows = list(steps["steps"].items()) + [
        (UNATTRIBUTED_STEP, steps[UNATTRIBUTED_STEP])]
    return [(kind, str(row["tasks"]), _fmt.wall_duration(row["medianMs"]),
             _fmt.wall_duration(row["meanMs"]),
             "-" if row["share"] is None else "%.1f%%" % (100.0 * row["share"]))
            for kind, row in rows]


def overhead_text(steps):
    """The overhead ratio over the writer, with its basis."""
    ratio = steps.get("overheadRatio")
    return "overhead (wall - writer) / writer: %s - %s" % (
        "-" if ratio is None else "%.2f" % (ratio,), steps["overheadBasis"])


def task_step_text(line):
    """`step held` per step of one task's timeline, then the unattributed rest."""
    parts = ["%s %s" % (kind, _fmt.wall_duration(ms))
             for kind, ms in line["byKind"].items()]
    parts.append("%s %s" % (UNATTRIBUTED_STEP,
                            _fmt.wall_duration(line["unattributedMs"])))
    return ", ".join(parts)


def _commit_cell(task):
    """The commit, with one press that copies the WHOLE sha.

    The column shows nine characters because a table cannot carry forty, and
    nine is not what `git cherry-pick` wants - so a reader who needed the sha
    was retyping it off a screenshot or opening the manifest. The button carries
    the full value in `data-copy`; report.js already owns the copy behaviour and
    its file:// fallback (clipboard.writeText is refused there, and that is
    where this report is most often opened), so this is the same control the run
    command uses, one cell down."""
    sha = str(task.get("commit") or "").strip()
    if not sha:
        return '<span class="muted">\u2014</span>'
    return ('<span class="shacell"><code>%s</code>'
            '<button type="button" class="btn-copy shacopy" data-copy="%s" '
            'title="Copy the full commit sha (%s)" '
            'aria-label="Copy the full commit sha">Copy</button></span>'
            % (e(sha[:9]), e(sha), e(sha)))


# --- test evidence: the status, and the observations BESIDE it ----------------
# A BADGE IS THE STATUS AND NOTHING ELSE. `run-test-gate.render` states the rule
# in its own comments and this is the reading half of it: a gate can fail AND
# rewrite the tree, and a single word cannot carry both - the reader who fixes
# the failure would meet the rewrite afterwards, in a commit. So the badge below
# says what the run ANSWERED, and every observation the run made is a separate
# mark rendered next to it. Two facts, two marks, never one.
#
# The key is the manifest's, spelled here rather than imported: `_evidence_io`
# owns the WRITING of it and is a layer-mate of this file, which may not be
# imported sideways. The schema is what both sides read.
POINTER_KEY = "testEvidence"

# The words a recorded run may answer with - the `testEvidence.status` enum the
# plan schema declares, spelled out rather than read: this file walks no schema,
# and `_manifest_vocab`'s own case counts the files that do. Held as a tuple as
# well as in the label table because the table also holds the three NO-RUN states
# below, and "is this a status a run reached" is a different question from "is
# this a word we can render".
TEV_RUN_STATUSES = ("passed", "failed", "gate-mutated", "no-checks",
                    "timed-out", "cancelled", "could-not-run", "empty-gate")

# ...and the ways a subject has no run to show. ONE SENTENCE EACH, NEVER ONE
# GREY BLOB: "nothing here can be measured" (no gate is declared at either
# level), "it can be and never was" (a gate is declared and no run is recorded),
# "it finished before this plan could record anything", "we cannot tell when it
# finished", "the plan points at a run this checkout does not hold" and "the
# plan points at a run and the ledger could not be read to look for it" are
# different states with different repairs, and rendering them alike would tell
# a reader to go looking in the wrong place almost every time.
#
# THE LAST TWO ARRIVED WITH THE EVIDENCE BOUNDARY, and they are the reason it is
# visible at all. A plan adopted mid-flight carries hundreds of subjects the gate
# EXCUSES - work finished before the recorder existed - and until they had a word
# of their own the surface said `No evidence` on every one of them while the gate
# reported green. Excused and neglected are not one fact.
#
# `unreadable` IS NOT A RUN'S STATUS. It is the word of a subject whose own run
# record the plan holds and cannot read, so no run answers for it and the
# pointer's cached `passed` is an older run's. The key is `_status_facts`'s,
# spelled here because the two files are layer-mates and `tests/test__report_html.py`
# holds the spellings equal; its words come from `_ui_theme.EVIDENCE_WORD`, the
# one table the panel's `label()` reads too.
TEV_UNREADABLE = "unreadable"

TEV_LABELS = {
    "passed": "Passed",
    "failed": "Failed",
    # THE WORDS SAY WHAT HAPPENED AND NOT WHAT IT COST. A reader shown
    # `Failed` here would go looking for a red test and find none; a reader shown
    # `Passed` - which is what this surface said before the enum had the word -
    # would sign off a run whose exit code refused it. Spelled the same in the
    # panel's `EVWORD`, and `test__panel_page.py` holds the two tables' words
    # equal so one language cannot rename a badge the other keeps.
    "gate-mutated": "Gate mutated the tree",
    "no-checks": "No checks ran",
    "timed-out": "Timed out",
    "cancelled": "Cancelled",
    "could-not-run": "Could not run",
    "empty-gate": "Empty gate",
    "no-evidence": "No evidence",
    "before-recording": "Before recording",
    "undated": "Completion undated",
    "no-gate": "No gate configured",
    "dangling": "Pointer without evidence",
    # NOT `dangling`, and the difference is the word a reader sees. The plan
    # points at a run and the read that would have looked it up FAILED, so
    # whether the ledger holds that run is unknown - "without evidence" would be
    # a claim about a ledger nobody managed to read.
    "ledger-unreadable": "Ledger unreadable",
    TEV_UNREADABLE: _theme.EVIDENCE_WORD[TEV_UNREADABLE],
}

# Which badge key each of `_status_facts.evidence_gap`'s classes renders as.
#
# ONE TABLE, TOTAL OVER `GAP_CLASSES`, AND SPELLED RATHER THAN IMPORTED.
# `_status_facts` is this file's LAYER-MATE, so the import graph refuses the
# edge - the same reason `POINTER_KEY` and `TEV_RUN_STATUSES` are spelled here
# rather than read off the modules that own them. What keeps the two honest is
# not this paragraph: `tests/test__report_html.py` holds these keys equal to
# `GAP_CLASSES` and fails when a class gains a spelling in one and not the other.
#
# THE KEYS ARE THE GATE'S WORDS AND THE VALUES ARE THIS REPORT'S. They are
# deliberately different vocabularies: `beforeBoundary` is the class a verdict is
# bucketed under, `before-recording` is the hyphen-lowercase spelling every other
# no-run key on this surface already uses and the one `data-tev` filters by.
TEV_GAP_KEYS = {
    "beforeBoundary": "before-recording",
    "sinceBoundary": "no-evidence",
    "undated": "undated",
}

# The observations, which are NOT statuses. Each one is a thing the run noticed
# about itself; a badge answers "what did it say", these answer "and what else is
# true about the run that said it".
TEV_FLAG_LABELS = {
    "tree-mutated": "tree mutated",
    "tree-unknown": "tree unknown",
    "no-overlap": "no overlap",
    "coverage-unknown": "coverage unknown",
    "checks-unknown": "checks unknown",
}

# The order a phase's task rollup counts in: the two verdicts and the
# qualification of one of them, then the ways a run answered nothing, then the
# ways there is no run. A dict cannot order itself and sorting alphabetically
# would put "cancelled" above "passed", which reads as a ranking nobody chose.
#
# `gate-mutated` SITS WITH THE VERDICTS AND NOT IN THE TAIL, which is a claim
# about what it is rather than about how urgent it is: a run reached it, having
# executed every command. Left where an unrecognised word goes - appended,
# sorted, after `no-gate` - it read as the least urgent thing on the page, and it
# is a verdict that refuses the commit step.
#
# THE NO-RUN TAIL READS AS A GRADIENT, and the two boundary states take their
# places in it rather than being appended: the record itself is wrong
# (`dangling`), then it cannot be placed (`undated`), then nothing was recorded
# (`no-evidence`), then nothing COULD have been recorded yet (`before-recording`),
# then nothing can ever be (`no-gate`). Each step down is one less thing a reader
# has to do about it.
#
# `ledger-unreadable` HEADS THE TAIL, ahead of `dangling`: the read failing is
# what a reader has to repair before any pointer below it can be judged at all.
# `unreadable` stands ahead of it: one subject's own record being unreadable is
# the same kind of repair, narrower, and a record nobody can read signs nothing
# off (`_status_facts.test_evidence_summary` lists it in `failing`).
TEV_ORDER = ("passed", "failed", "gate-mutated", "no-checks", "timed-out",
             "cancelled", "could-not-run", "empty-gate", TEV_UNREADABLE,
             "ledger-unreadable", "dangling", "undated", "no-evidence",
             "before-recording", "no-gate")

_TEV_WHY = {
    "no-gate": "this task declares no tests.gate and its phase declares no "
               "testGate, so no gate would run for it",
    "no-evidence": "a gate is configured for this task and no run has been "
                   "recorded against it - absent evidence is not a failure",
    "dangling": "the plan points at a run this checkout's evidence ledger does "
                "not carry",
}

# ...and the sentence for a subject an evidence boundary DID place, keyed by the
# class rather than by the badge key. TWO CLASSES SHARE ONE WORD AND NOT ONE
# SENTENCE: `sinceBoundary` renders `No evidence`, which is also what a subject
# nobody classified renders, and the difference between them is exactly the fact
# a reader of a mid-flight plan is looking for - "why was my NEIGHBOUR excused
# and this one not". A table keyed by the badge key could not hold both.
#
# Total over `_status_facts.GAP_CLASSES`, checked in `tests/test__report_html.py`
# for `TEV_GAP_KEYS`' reason and by the same comparison.
_TEV_GAP_WHY = {
    "beforeBoundary": "this finished before the moment this plan could first "
                      "have recorded a run, so no gate result could exist for "
                      "it - excused, not missing",
    "sinceBoundary": "a gate is configured for this subject, recording had "
                     "already begun when it finished, and no run was recorded "
                     "against it - absent evidence is not a failure",
    "undated": "this is done and records no run, and the plan carries no "
               "completion stamp to place it against the moment recording "
               "began - the repair is the stamp, not a gate run",
}

# Every classified subject's sentence carries the boundary's own basis, because
# `_TEV_GAP_WHY` says what the CLASS means and only the basis says which moment
# produced it and where that moment came from. Absence is said out loud rather
# than papered over: a subject excused by a boundary nobody can name is the shape
# of claim this whole mechanism exists to refuse.
_TEV_NO_BASIS = ("no basis for the boundary reached this render, so the moment "
                 "it was placed against cannot be shown here")


def ledger_read_basis(error):
    """`_manifest_vocab.LEDGER_READ_FAILED`, filled with `error`.

    The words are the vocabulary's, not this module's: the panel and both
    full-run blocks fill the same template, so a reader who meets the failure on
    more than one surface meets one sentence. This is only the report's spelling
    of the call.
    """
    return _vocab.LEDGER_READ_FAILED % (error,)


def tev_read_error(error):
    """`{error, basis}` - the payload shape a failed ledger read travels in.

    The report's builder of it. The panel builds the same two keys itself, since
    the layer graph does not let it import this module, and
    `test__panel_composition` holds the two shapes equal.
    """
    return {"error": "%s" % (error,), "basis": ledger_read_basis(error)}


def tev_pointer(holder):
    """The `testEvidence` block a task or a phase carries, or None.

    ABSENT MEANS 'NO RUN WAS RECORDED', NEVER 'FAILED'. The schema says so at
    length and every surface owes the reader the same reading: a manifest written
    before the field existed, a task nobody has run, and a block somebody deleted
    are one state.

    A block with no `runId` points at nothing, so it is read as no block at all -
    the same reading `_doctor_completions.check_evidence_pointers` takes of the
    same field, rather than a second opinion about what half a pointer means.
    A `runId` that is not a non-empty STRING points at nothing too: the schema
    types it as a string, and the panel's `evState` and
    `_doctor_completions.check_evidence_pointers` read it by the same rule, so a
    number or a boolean cannot be a pointer on one surface and none on another.
    """
    block = holder.get(POINTER_KEY) if isinstance(holder, dict) else None
    return (block if isinstance(block, dict) and isinstance(block.get("runId"), str)
            and block.get("runId") else None)


def tev_configured(task, phase):
    """Whether ANY gate would run for this task - its own, or its phase's.

    `_manifest_io.gate_entries` is the rule - the one `run-test-gate` runs by -
    and this asks it rather than re-reading the two declarations, so "declares no
    gate" cannot mean one thing to the runner and another to the report: absent,
    empty and all-blank are one answer in both.
    """
    entries, _source = _manifest_io.gate_entries(
        phase if isinstance(phase, dict) else {},
        task if isinstance(task, dict) else None)
    return bool(entries)


def tev_flags(row):
    """The observation markers a recorded run earns: [(key, words), ...].

    THREE-VALUED, EVERY FIELD, AND COMPARED AGAINST `None` FIRST. A truthy test
    merges "nobody could look" into "nothing was found" - `None` into `[]` - and
    that merge is the defect `run-test-gate` refuses in its own renderer. Written
    as an explicit `is None` arm ahead of the empty arm so the two cannot collapse
    into one branch later by accident.

    `observations` is where the runner puts them and the top-level `treeMutated`
    is the copy `_evidence_io` keeps for a reader that never opens it; the block
    WINS when it carries the key, including when it carries it as `None`.
    """
    row = row if isinstance(row, dict) else {}
    obs = row.get("observations") if isinstance(row.get("observations"), dict) else {}
    out = []
    mutated = obs.get("treeMutated", row.get("treeMutated"))
    if mutated is None:
        out.append("tree-unknown")
    elif mutated:
        out.append("tree-mutated")
    coverage = obs.get("coverage")
    if coverage is None:
        out.append("coverage-unknown")
    elif not coverage:
        out.append("no-overlap")
    # A POSITIVE ZERO IS NOT A NULL. `ranTotal is None` means this runner does not
    # report a count; `0` means it reported that nothing ran, which is the status
    # `no-checks` and not a marker. Printing "0 checks" for a null is the reading
    # this arm exists to make impossible.
    if obs.get("ranTotal") is None:
        out.append("checks-unknown")
    return [(k, TEV_FLAG_LABELS[k]) for k in out]


def _tev_gap_view(gap, basis):
    """The no-run view for a subject an evidence boundary has something to say about.

    `gap` is `_status_facts.evidence_gap`'s answer - None when it had nothing to
    say, one of `TEV_GAP_KEYS` otherwise. THE CLASS IS NEVER RE-DERIVED HERE: the
    gate buckets its verdict with that same function, and a badge that compared
    timestamps on its own would be a second opinion free to disagree with the exit
    code a reader is looking at.

    None IS NOT `sinceBoundary`, even though both render `No evidence`. None means
    nobody computed a boundary, which is every caller that predates the feature;
    `sinceBoundary` means one WAS computed and this subject sits on the far side
    of it. One word, because the repair is the same one - run the gate - and two
    sentences, because "why was my neighbour excused and this one not" is the
    question a reader of a mid-flight plan actually arrives with.

    A CLASS THIS BUILD DOES NOT KNOW IS NAMED, for `tev_view`'s reason one arm
    over: folding it into `no-evidence` would be this file quietly deciding that
    an unrecognised excuse is no excuse, which is a verdict it has no basis for.
    """
    if gap is None:
        return {"key": "no-evidence", "label": TEV_LABELS["no-evidence"],
                "known": True, "why": _TEV_WHY["no-evidence"]}
    key = TEV_GAP_KEYS.get(gap)
    if key is None:
        word = str(gap)
        return {"key": word, "label": _theme.label(word) or "Unrecognised gap",
                "known": False,
                "why": "this build does not recognise the evidence-gap class "
                       "%r, so it is shown as written rather than read as an "
                       "excuse" % (word,)}
    sentence = basis.strip() if isinstance(basis, str) and basis.strip() else None
    return {"key": key, "label": TEV_LABELS[key], "known": True,
            "why": "%s - %s" % (_TEV_GAP_WHY[gap],
                                sentence if sentence is not None
                                else _TEV_NO_BASIS)}


def tev_view(pointer, row, configured, gap=None, basis=None, read_error=None):
    """What one subject's test evidence says: one status, and the marks beside it.

    `pointer` is the manifest's cached block or None, `row` the ledger row that
    the pointer's `runId` names or None, `configured` whether any gate would run.

    `gap` is `_status_facts.evidence_gap`'s class for this subject and `basis` the
    sentence the boundary carries about itself. BOTH DEFAULT TO None, and that is
    the pre-feature reading rather than a convenience: a caller that computed no
    boundary renders exactly the words it rendered before this parameter existed,
    which is what keeps a report of an old plan byte-identical.

    THE LEDGER IS THE SOURCE OF TRUTH AND THE POINTER IS A CACHE, so the word
    rendered is the ROW's. The pointer's own `status` is never read for the badge:
    a cache that disagreed with the record it names would otherwise decide what
    the report says, and the schema is explicit that the block is disposable.

    `read_error` IS THE CALLER'S FAILED LEDGER READ, or None when the read
    succeeded. It decides only the pointer whose row is missing: with no read,
    "the ledger does not carry this run" is a claim nobody could check, so that
    subject is `ledger-unreadable` rather than `dangling`. A row in hand wins -
    it was read - and a subject with no pointer is a fact about the plan.

    AN UNRECOGNISED WORD IS NAMED, NOT FOLDED INTO `failed`. The schema promises
    the enum may gain members and deliberately does not promise the list is
    closed, so a reader of an older build must be told which word it did not
    know rather than shown the worst reading of it.
    """
    if pointer is None:
        # A SUBJECT NOTHING GRADES IS ANSWERED BEFORE THE BOUNDARY IS CONSULTED.
        # `no-gate` is a fact about the PLAN - no gate is declared at either
        # level, so nothing could have been recorded before recording began OR
        # after it - and the boundary changes neither the sentence nor the
        # repair. `evidence_gap` classifies a done subject whether or not it
        # declares a gate, which is right for a GATE CONDITION and wrong for a
        # badge: telling a reader their untested task is "excused" would imply
        # that running something would have helped.
        if not configured:
            return {"key": "no-gate", "label": TEV_LABELS["no-gate"],
                    "known": True, "flags": [], "pointer": None, "row": None,
                    "history": [], "why": _TEV_WHY["no-gate"]}
        found = _tev_gap_view(gap, basis)
        return {"key": found["key"], "label": found["label"],
                "known": found["known"], "flags": [], "pointer": None,
                "row": None, "history": [], "why": found["why"]}
    if row is None and read_error is not None:
        return {"key": "ledger-unreadable",
                "label": TEV_LABELS["ledger-unreadable"], "known": True,
                "flags": [], "pointer": pointer, "row": None, "history": [],
                "why": "%s - the plan names run %s, and whether the ledger "
                       "holds it is unknown" % (ledger_read_basis(read_error),
                                                pointer.get("runId"))}
    if row is None:
        return {"key": "dangling", "label": TEV_LABELS["dangling"], "known": True,
                "flags": [], "pointer": pointer, "row": None, "history": [],
                "why": "%s - the plan names run %s"
                       % (_TEV_WHY["dangling"], pointer.get("runId"))}
    word = str(row.get("status") or "").strip()
    if word not in TEV_RUN_STATUSES:
        return {"key": word or "unrecognised",
                "label": _theme.label(word) or "Unrecognised status",
                "known": False, "flags": tev_flags(row), "pointer": pointer,
                "row": row, "history": [],
                "why": "this build does not recognise the status %r, so it is "
                       "shown as written rather than read as a verdict" % (word,)}
    return {"key": word, "label": TEV_LABELS[word], "known": True,
            "flags": tev_flags(row), "pointer": pointer, "row": row,
            "history": [],
            "why": "run %s recorded %s" % (row.get("runId"), row.get("ts"))}


def _tev_badge(view):
    """The status badge: the run's one word, wearing the basis that produced it.

    IT IS A `.chip`, not a new component. A tinted pill reporting a value is the
    grammar this report already has for exactly that, and giving the test gate a
    second one would put two kinds of "here is a value" on one row. `data-tev`
    supplies the hue the way `data-status` already does; the extra `tev` class is
    the hook the stylesheet reaches it by, so the vocabulary the colour comes from
    is explicit rather than implied by an attribute name.
    """
    return ('<span class="chip tev" data-tev="%s" title="%s">%s</span>'
            % (e(view["key"]), e(view.get("why") or ""), e(view["label"])))


def _tev_mark_spans(flags):
    """The observation markers as markup. One definition, two callers - the badge
    beside a task and the same run listed under Earlier runs - because a second
    spelling of a mark is a second mark the CSS and the filter would have to
    learn."""
    return "".join('<span class="tevf" data-tevf="%s">%s</span>' % (e(k), e(w))
                   for k, w in flags or [])


def _tev_marks(view):
    """The observation markers, as separate marks beside the badge."""
    return _tev_mark_spans(view.get("flags"))


def _tev_note(view):
    """The read's own sentence for a subject whose run record cannot be read, as
    text on the page - or "" for every other view.

    THE BADGE'S TITLE HOLDS THE SAME SENTENCE AND IT IS NOT ENOUGH. A tooltip is
    reached by a pointer, never by a printed copy or a reader who does not hover,
    and the sentence is the only thing on the row that says which file to open and
    which step gets out. Every other view says nothing here, so a plan whose
    records all read renders byte for byte as before."""
    if not isinstance(view, dict) or view.get("key") != TEV_UNREADABLE:
        return ""
    return ('<span class="tevnote">%s</span>' % e(view.get("why") or ""))


def _tev_cell(view):
    """The compact row's cell: the badge, then whatever the run also noticed."""
    if not view:
        return '<span class="muted">—</span>'
    return _tev_badge(view) + _tev_marks(view) + _tev_note(view)


def tev_bug_view(bug, tasks):
    """`(view, why)` - a bug's evidence, DERIVED, never invented.

    A bug carries no gate of its own and never will: what proves a bug fixed is
    the run over the TASK that fixed it. So the answer here is the linked task's
    view plus the provenance that makes it readable as borrowed, and `why` is the
    sentence for the case where there is nothing to borrow.

    THREE OUTCOMES, NOT TWO. A bug with no `taskId` has no fix task yet; a bug
    naming a task this plan does not carry is a dangling reference the validator
    already reports; and neither is the same as a fix task whose gate said
    nothing. Collapsing them would send a reader to look at a task that is not
    there.
    """
    tid = bug.get("taskId") if isinstance(bug, dict) else None
    if not tid:
        return None, "no fix task yet"
    view = (tasks or {}).get(str(tid))
    if not view:
        return None, "fix task %s is not in this plan" % (tid,)
    return view, str(tid)


def _tev_bug_cell(bug, tasks):
    """A bug's evidence cell: the fixing task's badge, wearing where it came from.

    `Failed · via P3.2` is two facts and both are load-bearing - drop the second
    and a reader believes the BUG was measured, which nothing in this plugin ever
    does."""
    view, why = tev_bug_view(bug, tasks)
    if view is None:
        return '<span class="muted">%s</span>' % e(why)
    return ('%s%s <span class="muted">via %s</span>%s'
            % (_tev_badge(view), _tev_marks(view), e(why), _tev_note(view)))


def _tev_checks_text(row):
    """What the run says about how much ran - three answers, never two.

    `None` is "not knowable from this runner" and MUST NOT print as a count.
    Zero is a number the run really reported, and it is the one that cannot sign
    anything off."""
    obs = row.get("observations") if isinstance(row.get("observations"), dict) else {}
    ran = obs.get("ranTotal")
    basis = obs.get("countsBasis")
    if ran is None:
        return "not knowable from this runner"
    if ran == 0:
        return "none ran%s" % ((" · %s" % basis) if basis else "")
    return "%d ran%s" % (ran, (" · %s" % basis) if basis else "")


def _tev_paths_text(values, unknown_word, empty_word, basis, dropped):
    """A three-valued path list as one sentence, with its own basis.

    Shared by the tree and coverage rows because they ARE the same shape: a list
    of repo-relative paths, an empty list that means something definite, and a
    `None` that means the question could not be asked. Two copies of this would be
    two chances to let the third case collapse into the second."""
    if values is None:
        return '<span class="muted">%s</span>' % e(
            unknown_word + ((" — " + basis) if basis else ""))
    if not values:
        return e(empty_word + ((" — " + basis) if basis else ""))
    text = ", ".join(str(v) for v in values)
    return e("%s%s" % (text, (" (+%d more)" % dropped) if dropped else ""))


def _tev_gate_text(row):
    """Which declaration the run's `steps` came from, in words.

    EMPTY FOR A ROW THAT DOES NOT SAY, and then the cell is dropped rather than
    filled from `scope`. `scope` is the POINTER SUBJECT, so on a run that
    fell back it reads `phase` beside a `taskId` and both opposite readings fit
    that shape - rendering it here as provenance is the exact mistake `gateSource`
    exists to stop, and a row recorded before the field existed has no answer.

    AND THE LAST ARM NAMES THE WORD IT DID NOT RECOGNISE rather than folding it
    into one of the two it knows, which is the rule the schema states for every
    vocabulary it declines to close.
    """
    source = str(row.get("gateSource") or "")
    if not source:
        return ""
    if source == "task":
        return "this task's own tests.gate"
    if source == "phase":
        return ("the phase's testGate — this task declares none"
                if row.get("taskId") else "the phase's testGate")
    return source


def _tev_step_rows(row):
    """One line per step: what ran, what it exited, how much it checked, and what
    it cost.

    The COMMAND is shown only where the row carries one - `_evidence_io` stores a
    command verbatim only when the manifest already publishes it, and hands back a
    digest plus a program name for anything else. Printing the digest as if it
    were the command would be a claim this file cannot make, so each is labelled
    as what it is.

    THE DURATION IS THE FIELD THE SHARED DOCUMENT WAS DROPPING. The gate runner's
    terminal prints it per step and so does the control panel; this page, which is
    the surface an audience is asked to trust the result on, showed the run's
    total and nothing per step - so a gate running one suite twice looked exactly
    like a gate running two, precisely where nobody can go and re-measure. The
    value is on the row already, which makes this rendering rather than
    measurement, and the spelling is `_fmt.human_duration` so the two surfaces
    cannot come to disagree about what a number of milliseconds reads as.

    A STEP WITH NO RECORDED DURATION RENDERS THE ABSENCE. `human_duration`
    answers None for a row that never carried one, and the words go in where the
    number would have been: a zero in a shared document is a claim about a
    measurement nobody made, and it is the one reading that would make a step
    look free."""
    steps = [s for s in (row.get("steps") or []) if isinstance(s, dict)]
    if not steps:
        return ""
    out = []
    for st in steps:
        ran = st.get("ran")
        ran_txt = ("check count not knowable" if ran is None
                   else "%d check(s)" % ran)
        took = _fmt.human_duration(st.get("durationMs"))
        what = st.get("command")
        if what:
            what = "<code>%s</code>" % e(str(what))
        elif st.get("program"):
            what = e("%s · sha256 %s" % (st.get("program"),
                                              str(st.get("commandSha256") or "")[:12]))
        else:
            what = '<span class="muted">command not recorded</span>'
        outcome = st.get("outcome")
        # An exit code that was never recorded prints as a question mark rather
        # than as an empty space after the word "exit": a blank there reads as
        # zero to anyone scanning the column.
        out.append('<div class="dt-r"><span class="dt-k">%s</span>'
                   '<span class="dt-v">exit %s · %s · %s%s<br>%s</span></div>'
                   % (e(st.get("name")),
                      "?" if st.get("exit") is None else e(st["exit"]),
                      e(ran_txt),
                      e(took) if took
                      else '<span class="muted">not timed</span>',
                      (" · " + e(outcome)) if outcome else "", what))
        # WHY, WHEN THE STEP HAS NO VERDICT - printed only for `could-not-run`,
        # the one outcome whose whole point is that nothing else on the row says
        # why. A passed step's markup stays exactly what it was above: no basis
        # was ever recorded for it and none is owed. `derivedGap` is a MARKER,
        # never folded into the basis sentence - `audit-lookup.py`'s `run`
        # rendering already draws this same line apart for the same reason, and
        # a second wording here would be a second opinion about what the marker
        # means.
        if outcome == "could-not-run":
            if st.get("outcomeBasis"):
                out.append('<div class="dt-r"><span class="dt-k"></span>'
                           '<span class="dt-v muted">basis: %s</span></div>'
                           % e(st["outcomeBasis"]))
            if st.get("derivedGap"):
                out.append(
                    '<div class="dt-r"><span class="dt-k"></span>'
                    '<span class="dt-v muted">derivedGap: this step answered a '
                    "narrower question than the phase's derived gate declared"
                    "</span></div>")
    dropped = row.get("stepsDropped")
    if dropped:
        out.append('<div class="dt-r"><span class="dt-k"></span>'
                   '<span class="dt-v muted">%s further step(s) were not '
                   "recorded</span></div>" % e(dropped))
    return "".join(out)


def _tev_history(view):
    """The runs before this one, folded away.

    `<details class="more">` and not a scripted panel: disclosure is something the
    platform already does, the print sheet already forces every `details.more`
    open, so the PDF carries the whole record without a line of script."""
    older = view.get("history") or []
    if not older:
        return ""
    rows = []
    for row in older:
        marks = _tev_mark_spans(tev_flags(row))
        word = str(row.get("status") or "").strip()
        rows.append('<div class="dt-r"><span class="dt-k">%s</span>'
                    '<span class="dt-v"><span class="chip tev" data-tev="%s">%s'
                    "</span>%s <code>%s</code></span></div>"
                    % (e(_stamp(row.get("ts"))), e(word),
                       e(TEV_LABELS.get(word) or _theme.label(word)),
                       marks, e(row.get("runId"))))
    return ('<details class="more tevmore"><summary>Earlier runs (%d)</summary>'
            "%s</details>" % (len(older), "".join(rows)))


def _tev_detail_col(view):
    """The drawer's third group: the whole record behind the badge.

    A third `.dtcol` in the row that already exists rather than a second
    disclosure mechanism - the drawer is where this report already answers "what
    happened", and a task's test run is that question with a different subject.
    """
    if not view:
        return ""
    rows = [('<div class="dt-r"><span class="dt-k">verdict</span>'
             '<span class="dt-v">%s%s</span></div>'
             % (_tev_badge(view), _tev_marks(view)))]
    row = view.get("row")
    if row is None:
        rows.append('<div class="dt-r"><span class="dt-v muted">%s</span></div>'
                    % e(view.get("why") or ""))
        pointer = view.get("pointer")
        if pointer:
            rows.append('<div class="dt-r"><span class="dt-k">run</span>'
                        '<span class="dt-v"><code>%s</code></span></div>'
                        % e(pointer.get("runId")))
        return ('<div class="dtcol"><h4>test evidence</h4>%s</div>'
                % "".join(rows))
    obs = row.get("observations") if isinstance(row.get("observations"), dict) else {}
    pairs = [("run", "<code>%s</code>" % e(row.get("runId"))),
             ("at", e(row.get("ts"))),
             ("scope", e(row.get("scope"))),
             ("gate", e(_tev_gate_text(row))),
             ("attempt", e(row.get("attempt")) if row.get("attempt") is not None else ""),
             # THE RUN'S OWN COST, in the same spelling its steps are rendered
             # in one group down. A raw millisecond count beside a step reading
             # `41.9 s` is two units in one drawer, and the comparison a reader
             # makes here is the run against the steps that make it up.
             ("took", e(_fmt.human_duration(row.get("durationMs")) or "")),
             ("checks", e(_tev_checks_text(row))),
             ("tree", _tev_paths_text(
                 obs.get("treeMutated", row.get("treeMutated")),
                 "unknown", "unchanged", obs.get("treeBasis"),
                 row.get("treeMutatedDropped"))),
             ("coverage", _tev_paths_text(
                 obs.get("coverage"), "unknown",
                 "no declared file was named by the run", obs.get("coverageBasis"),
                 row.get("coverageDropped"))),
             ("failed", e(", ".join(str(f) for f in (row.get("failed") or []))))]
    for key, value in pairs:
        if not value:
            continue
        rows.append('<div class="dt-r"><span class="dt-k">%s</span>'
                    '<span class="dt-v">%s</span></div>' % (e(key), value))
    rows.append(_tev_step_rows(row))
    state = row.get("testedState") if isinstance(row.get("testedState"), dict) else {}
    if state.get("head"):
        rows.append('<div class="dt-r"><span class="dt-k">tested at</span>'
                    '<span class="dt-v"><code>%s</code> %s</span></div>'
                    % (e(str(state["head"])[:9]), e(state.get("headBasis") or "")))
    rows.append(_tev_history(view))
    return '<div class="dtcol"><h4>test evidence</h4>%s</div>' % "".join(rows)


def tev_rollup(views):
    """[(key, label, count), ...] over a phase's task views, in TEV_ORDER.

    An AGGREGATE, and it is rendered beside the phase's OWN sign-off run rather
    than merged with it. The two answer different questions - "did the gate this
    phase signs off with pass" and "what do the runs inside it say" - and one
    number carrying both would be a measurement nobody made.
    """
    counts = {}
    for view in views or []:
        counts[view["key"]] = counts.get(view["key"], 0) + 1
    ordered = [k for k in TEV_ORDER if k in counts]
    ordered += sorted(k for k in counts if k not in TEV_ORDER)
    return [(k, TEV_LABELS.get(k) or _theme.label(k), counts[k]) for k in ordered]


def _verified_line(fr):
    """The one line `_manifest_vocab.VERIFIED` speaks for a merged phase - the
    phase's own sign-off gate (`VERIFIED[1]`, "sign-off") carried alongside the
    third place's own answer (`VERIFIED[2]`, "whole") - or "" when there is
    nothing recorded to say.

    `fr` IS `entry.get("fullRun")`, ALREADY RESOLVED DATA, never a ledger row or
    a git question: render-report.py computed `answer`/`basis`/`runId`/
    `head`/`mergedHead`/`phaseId`/`testGateBasis`, and `_evidence_view`
    added the sign-off counts beside it. This module may not touch git
    or the ledger, so every word below is read off `fr` and nothing else.

    `fr is None` FOR EVERY PHASE WHENEVER THIS PLAN NAMES NO `meta.fullGate` AT
    ALL, OR THIS PHASE NEVER MERGED - which is what keeps a report of a plan
    naming no third place byte-identical to one rendered before this existed.

    THE THREE ANSWERS THIS PLUGIN CAN MAKE, and never a fourth invented here:
      WHOLE       "sign-off: <derived|wide>, <listed> of <full> suites, <status>
                  <ts>; whole at <sha>" - the phase's own sign-off counts, and
                  <sha> is that full run's OWN head (`head`): the commit the
                  green, measured, clean, verbatim run tested, whose ancestry
                  was found to contain this phase's `mergedHead`. The count
                  clause is DROPPED when neither count was recorded, which is
                  every sign-off without a `meta.phaseGate` - two question marks
                  would be a placeholder where a claim goes. A half-recorded
                  pair keeps its "?", because that one is an anomaly.
      PROVISIONAL "whole: pending - record a full run at <mergedHead> (pre-push,
                  CI, or /audit:review <P> --full)" - the repair, not just the gap.
      UNKNOWN     "unknown - <basis>" - `full_status`'s own sentence, verbatim,
                  because a second opinion about why ancestry could not be asked
                  would be free to disagree with the one that actually asked it.
    A `not_declared` answer (or any word this build does not recognise) renders
    nothing: `NOT_DECLARED` is the ABSENT-means-inert reading this plugin
    promises everywhere else, so a phase merged before `meta.fullGate` existed
    gets the same silence a plan with no third place at all gets.
    """
    if not isinstance(fr, dict):
        return ""
    answer = fr.get("answer")
    if answer == _vocab.FULL_STATUS_WHOLE:
        sha = str(fr.get("head") or "")[:9] or "?"
        mode = "derived" if fr.get("testGateBasis") == "derived" else "wide"
        listed = fr.get("listed")
        full_n = fr.get("full")
        status = fr.get("signOffStatus") or "?"
        ts = fr.get("signOffTs") or "?"
        counts = ("" if listed is None and full_n is None
                  else ", %s of %s suites"
                  % (listed if listed is not None else "?",
                     full_n if full_n is not None else "?"))
        return ("sign-off: %s%s, %s %s; whole at %s"
                % (mode, counts, status, ts, sha))
    if answer == _vocab.FULL_STATUS_PROVISIONAL:
        merged_head = str(fr.get("mergedHead") or "")[:9] or "?"
        return ("whole: pending - record a full run at %s (pre-push, CI, or "
                "/audit:review %s --full)" % (merged_head, fr.get("phaseId")))
    if answer == _vocab.FULL_STATUS_UNKNOWN:
        return "unknown - %s" % (fr.get("basis") or "?")
    return ""


def _tev_phase_marks(entry):
    """A phase row's two evidence marks, LABELLED APART.

    The phase's own sign-off run and the rollup over its tasks are two
    measurements, and a row that showed one number would be claiming the other.

    A THIRD MARK, when `entry` carries a `fullRun` - the same `.ptev` chip class,
    because this is one more measurement in the same family and not a new kind
    of thing the stylesheet has to learn."""
    if not entry:
        return ""
    out = ""
    own = entry.get("own")
    if own and own.get("gradedBy"):
        # Another phase's run, and the label says whose before the badge does.
        out += ('<span class="ptev" title="the run of the group gate %s carried, '
                'which graded this phase too">sign-off (graded by %s\'s run) '
                '%s%s%s</span>' % (e(own["gradedBy"]), e(own["gradedBy"]),
                                   _tev_badge(own), _tev_marks(own),
                                   _tev_note(own)))
    elif own:
        out += ('<span class="ptev" title="the run the gate this phase signs '
                'off with last recorded">sign-off %s%s%s</span>'
                % (_tev_badge(own), _tev_marks(own), _tev_note(own)))
    for item in (own or {}).get("acceptedCommits") or []:
        out += ('<span class="ptev" title="a commit on the group\'s branch no task '
                'records, taken into its review at sign-off">accepted %s: %s</span>'
                % (e(str(item.get("commit"))[:12]), e(str(item.get("reason") or ""))))
    line = _verified_line(entry.get("fullRun"))
    if line:
        fr = entry.get("fullRun") or {}
        out += ('<span class="ptev" data-fullrun="%s" title="the third place\'s '
                'own verdict for this phase\'s merge">%s</span>'
                % (e(fr.get("answer") or ""), e(line)))
    rollup = entry.get("rollup") or []
    if rollup:
        out += ('<span class="ptev" title="the tasks in this phase, by what '
                'their own last recorded run said">tasks %s</span>'
                % "".join('<span class="tevn" data-tev="%s">%d %s</span>'
                          % (e(k), n, e(lab)) for k, lab, n in rollup))
    return out


def _skills_cell(skills, portability):
    """The `skills` detail cell, with a mark on any name a CLONE would not load.

    `portability` is `{name: basis}` for the stranded ones, computed by
    `render-report.py` from the REPOSITORY alone — never from a home directory, or
    the same manifest would render two different documents on two machines and the
    committed artifact could not be compared against a fresh render.

    A `None` map is not "everything travels": it is "nobody asked", and it renders
    exactly what this cell rendered before the question existed. That is what keeps
    the shipped artifacts byte-identical when the feature is off.
    """
    marks = portability if isinstance(portability, dict) else {}
    out = []
    for name in (skills or []):
        if not isinstance(name, str):
            continue
        if name in marks:
            out.append('%s <span class="muted" title="%s">(stays here)</span>'
                       % (e(name), e(marks[name])))
        else:
            out.append(e(name))
    return ", ".join(out)


def _detail_row(task, phase, owners, ncol, seg, pid, workers=None, view=None,
                portability=None):
    """The row under a task row: everything the compact row had to leave out.

    ex. The table is read at a glance and acted on in detail, and those
    are different densities. The compact row answers "where is this" — id,
    title, status, risk, when, commit — and the detail row answers "what
    happened and who do I ask", in two labelled groups because the questions
    come in two kinds:

      meta    — who owns this area, when it started and finished (to the
                second, not the minute the cell shows), the whole sha, the
                phase's branch and its work item
      details — the FULL outcome (both voices, untruncated: the table's 70-char
                cut is what made this row necessary), the model, the skills,
                what it waits on, and how it was tested

    "Who" is answered twice, by two different kinds of evidence, and neither is
    an assignee - the manifest has no such field and inventing one here would be
    a claim the file does not make:

      owner      - the AREA's advisory owner, from the plan
      worked by  - the git author of the task's commit, else who the usage
                   ledger (or, failing that, the shared journal) metered on
                   the task, strongest spend first - each with the basis it
                   was read off (`_usage_load.task_authors`). Absent when none
                   of them names anyone, which is the honest answer rather
                   than a guess.

    Both are labelled as what they are.

    `view` (when the plan points at any recorded run) adds a THIRD group, `test
    evidence` — the whole record behind the badge the compact row shows: the run,
    its steps, what it observed about the tree and the coverage, and every
    earlier run folded into a `<details>`. A third column in the drawer that
    already exists rather than a second disclosure mechanism: the drawer is where
    this report answers "what happened", and a test run is that question with a
    different subject.
    """
    def clamped(html):
        """Long prose, trimmed to a few lines, with the rest one press away.

        `technical` is the longest thing in the report - the worked example runs
        past twenty lines - and at full height it pushed `model`, `skills` and
        `tests` off the reader's screen entirely. The control ships HIDDEN and the
        client reveals it only when the text really is cut off: whether five lines
        is a trim at all depends on the width it is read at, which is a question
        the server cannot answer.
        """
        if not html:
            return ""
        return ('<span class="clampbox" data-clamp>%s</span>'
                '<button type="button" class="btn tiny dtmore" data-clampmore '
                'aria-expanded="false" hidden>Show more</button>' % (html,))

    def rows(pairs):
        out = []
        for k, v in pairs:
            if not v:
                continue
            out.append('<div class="dt-r"><span class="dt-k">%s</span>'
                       '<span class="dt-v">%s</span></div>' % (e(k), v))
        return "".join(out)

    areas = [a for a in (phase.get("area") if isinstance(phase.get("area"), list)
                         else [phase.get("area")]) if isinstance(a, str) and a]
    owner_bits = []
    for a in areas:
        own = (owners or {}).get(a)
        if own:
            owner_bits.append("%s <span class=\"muted\">(area %s)</span>"
                              % (e(own), e(a)))
    o = task.get("outcome") if isinstance(task.get("outcome"), dict) else {}
    waits = [w for w in list(task.get("blockedBy") or [])
             + list(task.get("dependsOn") or []) if isinstance(w, str)]
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    skills = task.get("skills")
    # From git or the meter, not from the plan - so it carries its basis.
    who = (workers or {}).get(task.get("id"))
    who = who if isinstance(who, dict) else {}
    worked = [w for w in (who.get("authors") or []) if isinstance(w, str) and w]
    meta = rows([
        ("owner", " · ".join(owner_bits)),
        ("worked by", ("%s <span class=\"muted\" data-basis=\"%s\">(%s)</span>"
                       % (e(", ".join(worked)), e(who.get("basis") or ""),
                          e(who.get("says") or "basis not recorded")))
         if worked else ""),
        ("started", e(task.get("startedAt") or "")),
        ("completed", e(task.get("completedAt") or "")),
        ("commit", _commit_cell(task) if task.get("commit") else ""),
        ("branch", e(phase.get("branch") or "")),
        ("work item", _ado_cell(task) if isinstance(task.get("ado"), dict)
         and task["ado"].get("id") is not None else ""),
    ])
    details = rows([
        # Both voices, in the order a person reads them: what changed, then how.
        ("outcome", e(str(o.get("descriptive") or "").strip())),
        ("technical", clamped(e(str(o.get("technical") or "").strip()))),
        ("model", e(task.get("model") or "")),
        ("skills", _skills_cell(skills, portability)
         if isinstance(skills, list) and skills
         else ('<span class="muted">none \u2014 opted out</span>'
               if skills is None and "skills" in task else "")),
        ("waits on", e(", ".join(waits))),
        ("tests", e(str(tests.get("mode") or ""))),
    ])
    tev = _tev_detail_col(view)
    if not meta and not details and not tev:
        details = ('<div class="dt-r"><span class="dt-v muted">Nothing recorded '
                   "for this task yet.</span></div>")
    return ('<tr class="taskdetail" data-phase="%s" data-seg="%s" '
            'data-detail="%s" hidden><td colspan="%d"><div class="dtwrap%s">'
            '<div class="dtcol"><h4>meta</h4>%s</div>'
            '<div class="dtcol"><h4>task details</h4>%s</div>%s'
            "</div></td></tr>"
            % (e(pid), e(seg), e(task.get("id") or ""), ncol,
               " dt3" if tev else "", meta, details, tev))


def _filter_attrs(task, view=None):
    """The data a task row is filtered BY, in attributes rather than in its text.

    Model and dates are filtered on, and the text search already reads the row's
    rendered text — but neither of those is reliable to read back out of it. The
    model may not be a rendered column at all (`_present_columns` drops it when no
    task has one), and the `done` cell shows a date that is sometimes prefixed
    with the word "started". A filter reading its own attributes compares the
    manifest's values, not the table's prose.

    Dates are cut to their date part on purpose: ISO-8601 dates compare correctly
    as STRINGS while they are the same length and shape, so the whole range test
    in the script is `d >= from && d <= to` with no Date parsing per row. Whole
    timestamps would break that against a bare `<input type=date>` value.

    Emitted only when present — an absent value is an absent attribute, so the
    script's `getAttribute(...) || ''` sees the same thing either way and the
    markup does not carry a row of empty strings for a plan that tracks neither.

    `view` is this task's test-evidence view, or None on a plan that points at no
    run. It carries TWO axes and they are INDEPENDENT: `data-tev` is what the run
    said, `data-tev-flags` is what else was true about it. A gate can fail and
    rewrite the tree, so folding the observations into the status would make one
    of those two facts unfilterable — which is the same collapse the badge itself
    refuses one function up.
    """
    out = []
    if task.get("model"):
        out.append(' data-model="%s"' % e(task["model"]))
    for attr, key in (("data-started", "startedAt"), ("data-completed", "completedAt")):
        if task.get(key):
            out.append(' %s="%s"' % (attr, e(_short_date(task[key]))))
    if view:
        out.append(' data-tev="%s"' % e(view["key"]))
        # Space-joined, mirroring `data-area`: one separator rule for every
        # attribute on this row that carries a list.
        flags = " ".join(k for k, _ in view.get("flags") or [])
        if flags:
            out.append(' data-tev-flags="%s"' % e(flags))
    return "".join(out)


# --- filter panel -----------------------------------------------------------
def _chip_row(label, span_id, chips):
    """One labelled row of chips: the visible label and the group's accessible
    name are the same string, so a chip is announced with the question it
    answers and the two cannot be reworded apart."""
    return ('<div class="frow"><span class="tbl">%s:</span>'
            '<span id="%s" role="group" aria-label="%s">%s</span></div>'
            % (e(label), e(span_id), e(label), chips))


def _filter_panel(manifest, evidence=None):
    """The area, model, gate and date controls, server-rendered, or "" with none.

    Everything here is emitted from the manifest rather than built by the script,
    which is the rule the status chips already follow: built in JS, a filter UI is
    missing from every printed page and every reader that runs no script, and
    "the filters are gone" is indistinguishable from "the filters are broken".

    The date inputs carry the plan's own range as `min`/`max`, so the picker opens
    on the months the work actually happened in rather than on this century.
    """
    models, dates = set(), []
    for _, t in _manifest_io.iter_tasks(manifest):
        if t.get("model"):
            models.add(str(t["model"]))
        for key in ("startedAt", "completedAt"):
            if t.get(key):
                dates.append(_short_date(t[key]))
    tags = _areas.used_tags(manifest)
    # TWO INDEPENDENT AXES, TWO ROWS. The status a run reached and the
    # observations it made are not one vocabulary: a reader looking for "which
    # gates rewrote the tree" is asking a question the status column cannot
    # answer, whatever it says. Both come from the loaded evidence rather than
    # from the manifest, because only the ledger knows what a run observed.
    tev_keys = list((evidence or {}).get("keys") or [])
    tev_flags = list((evidence or {}).get("flags") or [])
    if not models and not dates and not tags and not tev_keys and not tev_flags:
        return ""

    rows = []
    # Area first: it gates PHASES, where model and dates narrow the tasks inside
    # them — the panel reads top-down from the coarser filter to the finer ones.
    # First-seen order, not sorted: tags are read in the order the plan
    # introduces them, same as the phase list below the panel. humanize=False
    # because a tag is an identifier someone typed into the manifest, exactly
    # like a model name (see _chip_buttons).
    if tags:
        # The advisory owner rides each chip as a native tooltip (D4) — the
        # same `owner: <who>` the panel's area select options carry. Tags with
        # no registered owner keep the pinned untitled shape.
        _owners = _owner_map(manifest)
        rows.append(_chip_row("Area", "audit-areas",
                              _chip_buttons(tags, "data-a", "fchip", humanize=False,
                                            titles={t: "owner: %s" % _owners[t]
                                                    for t in tags if t in _owners})))
    if models:
        rows.append(_chip_row("Model", "audit-model",
                              _chip_buttons(sorted(models), "data-m", "fchip",
                                            humanize=False)))
    if tev_keys:
        rows.append(_chip_row("Test gate", "audit-tev",
                              _chip_buttons(tev_keys, "data-tev", "fchip",
                                            mapping=TEV_LABELS)))
    if tev_flags:
        rows.append(_chip_row("Observed", "audit-tevf",
                              _chip_buttons(tev_flags, "data-tevf", "fchip",
                                            mapping=TEV_FLAG_LABELS)))
    if dates:
        span = ' min="%s" max="%s"' % (e(min(dates)), e(max(dates)))
        # The presets are relative to the LAST DAY IN THE DATA, not to today.
        # "Last 30 days" measured against the wall clock answers a different
        # question every morning, and would make the committed example — which CI
        # byte-compares against docs/index.html — a file that cannot stay equal to
        # itself. The script derives the dates from the rows; these carry only the
        # span, so the arithmetic has one home.
        # Worded as the header's pair words it: the two pairs write ONE range, and
        # two wordings read as two filters that might disagree.
        rows.append(
            '<div class="frow"><span class="tbl">Worked from:</span>'
            '<input type="date" id="audit-from" aria-label="Worked from: show '
            'tasks worked on or after this date"%s>'
            '<span class="tbl">to</span>'
            '<input type="date" id="audit-to" aria-label="to: show tasks worked on '
            'or before this date"%s></div>' % (span, span))
        rows.append(_chip_row(
            "Last", "audit-presets",
            '<button type="button" class="fchip" data-days="7" aria-pressed="false">'
            '7 days</button>'
            '<button type="button" class="fchip" data-days="30" aria-pressed="false">'
            '30 days</button>'
            '<button type="button" class="fchip" data-days="all" aria-pressed="false">'
            'All</button>'))
        # Says which "last 30 days" this is. Without it a reader compares the
        # dates against their own calendar, finds them stale, and concludes the
        # report is out of date rather than that it is measuring the work.
        rows.append('<p class="fnote">Counted back from %s, the last day this '
                    "plan recorded work — not from today.</p>" % e(max(dates)))
    # No aria-label on the summary: one would REPLACE its text as the accessible
    # name, and the active count the script writes into it would never be heard.
    return ('<details class="fdetails"><summary>'
            'More filters<span class="fcount" id="audit-fcount"></span></summary>'
            '<div class="filterpanel">%s</div></details>' % "".join(rows))


# --- header filter row (C1/C2) ----------------------------------------------
def _global_filter_row(authors, tags, dmin, dmax, owners=None, basis=None):
    """The compact header filter row — author, area, date range — or "".

    DESIGN DECISION (C2, delegated): this row is a second line INSIDE the
    existing `.topbar` (sticky unless the screen is narrow or short), not a
    separate floating/anchored bar. Three
    reasons, in the order they decided it:

      * The report is long and its sticky stack is already measured geometry —
        `--topbar-h` (written by measureStack() in report.js) is what the side
        nav, the strip, the phases filter bar and every anchor offset hang off.
        Growing the bar the stack already measures keeps ONE sticky stack; a
        new independently-stuck row would be a fourth layer needing its own
        z-index token, its own offset in --sticky-*, and its own stuck-state
        handling for zero extra reachability.
      * Print must never show floating chrome mid-page: `.topbar` is already
        `display:none!important` in the print sheet (a pinned rule), so the row
        can never reach paper — the active range prints instead as the named
        line in the Usage section (#audit-urange).
      * Mobile width exists: inside the topbar the row wraps under the title
        with `flex-wrap` and compact controls. Below 52rem wide or 32rem tall
        the whole bar stops being sticky (report-css/forced-colors.css) -
        wrapped, its title, actions and this row pinned more than half a phone
        screen over the table, upright or held sideways -
        and measureStack() publishes a zero offset while it is not, so there is
        still no breakpoint arithmetic and no second bar to place.

    SCOPE IS PART OF EACH LABEL. These controls do not narrow the same thing:
    Author scopes the Usage section, Area the phases table, and the date range
    both - and the phases table's own View further decides which phases are
    drawn at all. So no label calls the row global, and each visible label says
    which section it narrows, in the words the side nav names them with; each
    control's accessible name starts with that same visible label.

    Server-rendered like every other filter control (the chips rule): built in
    JS it would be missing wherever scripts do not run, and "the filters are
    gone" is indistinguishable from "the filters are broken". The controls are
    selects and date inputs rather than chip rows on purpose — one compact
    control per filter keeps the row short, where a chip row would add one
    control per value. Where the row still does not fit the bar's width it
    wraps onto rows with a gap (report-css/shell.css, .gfilters), the date
    range as one item; how many rows depends on the font the machine draws in,
    so what is held is the pinned stack's height, to a budget per viewport
    class (tools/check-report-interactive.mjs, lm4), not a line count. The full
    multi-select vocabulary lives where it always did (area chips in More
    filters, author chips in Usage), and report.js keeps the two presentations
    of each filter in sync over one state.

    `authors` arrives ordered (by spend, matching the Usage chips); `tags` in
    first-seen order (matching the panel chips). An author set smaller than two
    renders no select — one author has nothing to filter.

    `basis` is `_usage_load.author_basis`' map: each author's option titles
    where its figure came from - this machine's ledger, the shared journal, or
    how much from each - because the list holds people this machine never
    metered."""
    bits = []

    def says(author):
        said = ((basis or {}).get(author) or {}).get("says")
        return ' title="%s"' % e(said) if said else ""
    if len(authors or []) >= 2:
        opts = '<option value="">All authors</option>' + "".join(
            '<option value="%s"%s>%s</option>' % (e(a), says(a), e(a))
            for a in authors)
        bits.append('<label class="gf"><span class="tbl">Author %s</span>'
                    '<select id="audit-au-select" aria-label="Author (usage): '
                    'scope the Usage section&#39;s per-author views to one '
                    'author">%s</select></label>' % (_scope("usage"), opts))
    elif authors:
        # ONE author: the question "who worked on this" still deserves an answer
        # in the header, and a one-option dropdown is not it -- a control whose
        # every use is a no-op is the same defect as a status chip the view can
        # never satisfy. So the bar STATES the author instead of offering to
        # filter by them, and the reader learns the fact without being handed a
        # dead control. Asked for by a reader who wanted Author beside Area/From/
        # To and, on a solo project, found nothing there at all.
        bits.append('<span class="gf gfone"><span class="tbl">Author</span>'
                    '<span class="gfval" id="audit-au-only" '
                    'title="the only author in this ledger - nothing to filter '
                    'between">%s</span></span>' % e(authors[0]))
    if tags:
        # Each option titles its advisory owner (D4) — exactly the panel's
        # area-select behaviour, so a habit learned there reads here too.
        opts = '<option value="">All areas</option>' + "".join(
            '<option value="%s"%s>%s</option>'
            % (e(t),
               (' title="owner: %s"' % e((owners or {}).get(t)))
               if (owners or {}).get(t) else "",
               e(t))
            for t in tags)
        bits.append('<label class="gf"><span class="tbl">Area %s</span>'
                    '<select id="audit-area-select" aria-label="Area (phases): '
                    'show only phases tagged with this area">%s</select></label>'
                    % (_scope("phases"), opts))
    if dmin and dmax:
        span = ' min="%s" max="%s"' % (e(dmin), e(dmax))
        # Worded as the More-filters pair is: one range, one wording. The scope
        # follows the pair rather than either half, because it is the range's.
        # One item of the row, so the pair, its scope and the button that
        # clears it wrap to a new row together (shell.css, .gfrange).
        bits.append(
            '<span class="gfrange">'
            '<label class="gf"><span class="tbl">Worked from</span>'
            '<input type="date" id="audit-gfrom" aria-label="Worked from (phases '
            '&amp; usage): start of the date range scoping the phases table and '
            'the usage charts"%s></label>'
            '<label class="gf"><span class="tbl">to</span>'
            '<input type="date" id="audit-gto" aria-label="to (phases &amp; '
            'usage): end of the date range scoping the phases table and the usage '
            'charts"%s></label>%s'
            '<button type="button" class="btn" id="audit-gclear" hidden '
            'title="Clear the date range - back to all time">All time</button>'
            '</span>'
            % (span, span, _scope("phases &amp; usage")))
    if not bits:
        return ""
    return ('<div class="gfilters" role="group" aria-label="Report filters, '
            'each naming the section it narrows">%s</div>' % "".join(bits))


def _scope(words):
    """The visible scope beside a header control: which section it narrows.
    `words` is markup, already escaped by the caller."""
    return '<span class="gfscope">(%s)</span>' % words


# --- ready now (C4) ----------------------------------------------------------
def _ready_now_dl(manifest, ready_ids):
    """The Ready-now section as a definition list: each ready task is a term
    (id, title, its phase's area tags in the same chip style areas wear
    everywhere else), and the definition says WHY it is ready — the blockers
    that have cleared, or that nothing ever blocked it.

    The old rendering was a comma-joined id list in monospace: correct, and
    unreadable past five entries — a reader had to look every id up by hand to
    learn what any of them was. This carries the lookup with the id.

    Renders "" for an empty list; the caller already omits the section then
    (the hero's "Nothing ready / nothing left to run" line is the empty state,
    and a heading over an empty list would say less than that line does)."""
    if not ready_ids:
        return ""
    owners = _owner_map(manifest)   # tags here wear their advisory owner too
    # One pass, not two: `phase_of` wants the phase BODY (its `area` and its
    # `blockedBy` are read below), which `_manifest_io.phase_of_task` deliberately
    # does not carry — it answers with an id. `iter_tasks` yields the pair, which
    # is the case its docstring names, and both dicts keep the shared truthy-id
    # filter and LAST-wins rule for free.
    task_of, phase_of = {}, {}
    for ph, t in _manifest_io.iter_tasks(manifest):
        if t.get("id"):
            task_of[t["id"]] = t
            phase_of[t["id"]] = ph
    items = []
    for rid in ready_ids:
        t = task_of.get(rid) or {}
        ph = phase_of.get(rid) or {}
        tags = "".join(" " + _area_tag_span(a, owners)
                       for a in _areas_of(ph.get("area")))
        title = (' <strong>%s</strong>' % e(t["title"])) if t.get("title") else ""
        cleared = []
        for word, refs in (("depends on", t.get("dependsOn")),
                           ("blocked by", t.get("blockedBy")),
                           ("phase blocked by", ph.get("blockedBy"))):
            names = [r for r in (refs or []) if isinstance(r, str) and r]
            if names:
                cleared.append("%s %s (done)"
                               % (word, ", ".join(e(r) for r in names)))
        # A ready task's blockers are all satisfied by definition (that is what
        # ready MEANS), so listing them with "(done)" states the evidence
        # rather than re-deriving it.
        why = ("Cleared: " + " · ".join(cleared)) if cleared \
            else "Nothing blocked it — ready from the start."
        where = ""
        if ph.get("id"):
            where = 'In <span class="mono">%s</span>%s. ' % (
                e(ph["id"]),
                (" — %s" % e(ph["title"])) if ph.get("title") else "")
        items.append('<dt><code class="mono">%s</code>%s%s</dt><dd>%s%s</dd>'
                     % (e(rid), title, tags, where, why))
    return '<dl class="ready">%s</dl>' % "".join(items)


# --- risk + progress fragments ----------------------------------------------
def _risk_chip(risk):
    """Tinted risk chip (low/med/high); em dash for null/unknown. Colored by the
    CSS theme token selected via data-risk (see render-report's _CSS)."""
    r = str(risk or "").lower()
    if r not in _RISK_LEVELS:
        return '<span class="muted">—</span>'
    return '<span class="rchip" data-risk="%s">%s</span>' % (r, e(r))


def _phase_meta_div(phase):
    """Muted sub-line for a phase group-row: the priority pin, desired outcome,
    branch, merge timestamp, and (once signed off) the summary — all escaped.

    The pin leads because it is the only bit that answers "when does this run"
    rather than "what is it". It reads the tier through `_priority.tier_of`, not
    off the raw field: a `priority` that is not a positive integer orders
    nothing, and a badge rendered from the raw value would advertise a pin the
    run does not honour. The table itself stays in MANIFEST order — the written
    plan is the plan, and priority only re-sorts which READY task goes first.
    """
    bits = []
    tier = _priority.tier_of(phase)
    if tier is not None:
        bits.append("priority %d" % tier)
    if phase.get("desiredOutcome"):
        bits.append("Desired: " + e(phase["desiredOutcome"]))
    if phase.get("branch"):
        bits.append("branch " + e(phase["branch"]))
    if phase.get("mergedAt"):
        bits.append("merged " + e(phase["mergedAt"]))
        # The chip beside this line renders `phase["status"]` verbatim, so a
        # merge that landed while the sign-off commit's status write never
        # reached this copy leaves the row calling itself "in progress" next
        # to its own merge timestamp — two facts a reader would otherwise have
        # to reconcile alone. Name the gap instead: `close-phase.py` stamps
        # `mergedAt` and never touches `status`, so the two can only stay
        # apart like this, never catch up on their own.
        # Off the DERIVED status: a phase signed off and merged is done even though
        # its stored status never moved, and naming a missing sign-off there
        # would accuse the one phase that has it.
        if _manifest_io.effective_phase_status(phase) not in _manifest_io.TERMINAL:
            bits.append("sign-off not recorded - status stayed %s"
                        % e(str(phase.get("status"))))
    # Every task terminal, no verdict recorded: finished work nobody has reviewed.
    # The chip still reads in progress, so the line says which of the two it is.
    if _manifest_io.signoff_due(phase):
        bits.append("sign-off due - every task is terminal and no sign-off is recorded")
    if phase.get("summary"):
        bits.append(e(phase["summary"]))
    return ('<div class="pmeta muted">%s</div>' % " · ".join(bits)) if bits else ""


def any_phase_pinned(manifest):
    """Whether any phase carries a tier the run will honour.

    THE ONE PREDICATE BOTH HALVES OF THE SORT OPTION READ. A sort control the
    page offers must be backed by a rank on every row, and a rank on every row
    with no control is dead weight; deciding each separately is how the two
    become a dropdown that reorders nothing. So the toolbar asks this before
    emitting the control and `phase_ranks` asks it before emitting the numbers.

    `_priority.tier_of`, not the raw field: `priority: "1"` orders nothing, so a
    plan carrying only invalid values has nothing to sort by and is not offered
    the choice. A plan with no `priority` at all therefore renders exactly as it
    did before this existed — which is this feature's two-direction case, and
    the reason the committed example artifacts did not move.
    """
    return any(_priority.tier_of(p) is not None
               for p in (manifest.get("phases") or []) if isinstance(p, dict))


def phase_ranks(manifest):
    """Where each phase sits in EXECUTION order, positionally against the same
    `[p for p in phases if isinstance(p, dict)]` list the rollup and the table
    rows are built from — or `[]` when no phase is pinned.

    The report's table arrives in MANIFEST order and stays that way; these are
    emitted as `data-porder` so the client's sort orders by a number it was
    GIVEN. `_priority.ranks` is the only thing that computes them, which is what
    keeps the report's sort and the orchestrator's own walk from becoming two
    orders — the client has no comparator to drift.
    """
    if not any_phase_pinned(manifest):
        return []
    return _priority.ranks([p for p in (manifest.get("phases") or [])
                            if isinstance(p, dict)])


def _bar(done, total):
    # Fill width is a CSS var so the stylesheet can animate 0 -> --w on load.
    pct = int(round(100.0 * done / total)) if total else 0
    return ('<span class="bar"><span class="fill" style="--w:%d%%"></span></span> '
            '<span class="muted">%d/%d</span>' % (pct, done, total))


# --- cli --------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
