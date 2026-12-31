#!/usr/bin/env python3
"""
The audit report's Markdown twin — the same plan as a data table.

Moved out of render-report.py (P13.3) alongside `_report_page.py`, and it could
not stay behind when `render_html` left: the HTML report embeds this output
base64-encoded as its "Download .md" payload, so `_report_page` CALLS this
module. That single edge is the whole reason the split is two files rather than
one — `_report_page -> _report_md -> _report_html/_usage_markdown`, one way, no
cycle.

Two audiences, one difference. `render_html` is the hardened artifact: every
manifest string is escaped, and it is what to hand a reader when the source is
untrusted and no sanitising renderer sits in front. This one escapes only the
MARKDOWN metacharacters that would break the table (pipes, newlines) and passes
raw HTML through to whatever renders it — which is why its table also keeps the
manifest's own machine vocabulary (`in_progress`, not "In progress") and the
manifest's own phase ORDER. It is read by GitHub and by diff tools, and
reordering rows or prettying values for a human would change every diff against
an earlier render for a purely presentational reason.

Imports go one way only: `_report_html` (fragment helpers) and `_usage_markdown`
(the Usage block's own twin) are below this file; it must never import
`_report_page` or render-report.

It reads `_usage_md` from `_usage_markdown` rather than through
`_report_usage`, and that is a layer fact rather than a preference: when the
Usage section was cut into five, its assembly moved to this module's own layer
— beside this file, not below it — so reaching the twin through the assembly would be a
sideways edge. Going to the twin directly is both legal and the shorter
sentence: the report's Markdown renderer calls the Usage section's Markdown
renderer.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test__report_md.py`, byte-identical labels and all - see
`tests/_harness.py`.
"""
import os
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

import _fmt          # noqa: E402  (wall_duration: a window figure as /audit:status prints it)
import _report_html   # noqa: E402  (the shared lookups: dates, task index, bug view)
import _usage_markdown  # noqa: E402  (the Usage section's own Markdown twin)


# --- shared lookups -------------------------------------------------------------
# Aliased rather than reached through the module at every call site, the same
# convention _usage_viz uses for `e`: these names are what the code moved from
# render-report.py already spelled.
_short_date = _report_html._short_date
_tasks_by_id = _report_html._tasks_by_id
_bug_view = _report_html._bug_view
_usage_md = _usage_markdown._usage_md


# --- render_md ------------------------------------------------------------------
def render_md(manifest, summary, usage=None, evidence=None, own=None):
    """Markdown twin of render_html. Only Markdown metacharacters (pipes,
    newlines) are escaped here — raw HTML inside manifest strings is passed
    through and relies on the Markdown renderer (e.g. GitHub) to sanitise it.
    render_html is the hardened, self-contained output; prefer it when the
    source is untrusted and no sanitising renderer sits in front.

    THE TWIN DOES NOT MIRROR THE HTML AND MUST NOT START. It is a data table read
    by machines and diffed against earlier renders, so the whole evidence feature
    reaches it as ONE column carrying ONE machine value - the same `data-tev` key
    the HTML filters by, so the two surfaces speak one vocabulary. The badge
    words, the observation markers, the steps and the history stay where a person
    reads them. The column appears only where the plan points at a recorded run,
    which is what keeps an older plan's twin byte-identical.

    A PHASE READ FROM ANOTHER COPY SAYS SO under its heading, off the rollup
    entry's `copy`, and what could not be asked about those copies is said
    under the overall line, after the rollup's `copyHeadline` when the counts
    hold another copy's work. Ready now lists the rollup's `readyCopies`
    under its ids: the copy of each phase the ready list was decided from. The twin is embedded in the HTML and travels with
    it, so it carries the note wherever the overlaid phase goes. `own` is this
    checkout's plan when `manifest` has a live copy laid over it; the bug
    table is read from it, as the bug counts in `summary` are."""
    meta = manifest.get("meta") or {}
    now = _report_html.stamp_time()
    tviews = (evidence or {}).get("tasks")

    def cell(v):
        return str(v if v is not None else "—").replace("|", "\\|").replace(
            "\n", " ")

    out = ["# %s" % cell(meta.get("title") or "Audit report"), "",
           "repo: %s · generated %s" % (cell(meta.get("repo") or "?"), now), ""]
    rsum = meta.get("reportSummary")
    if isinstance(rsum, str) and rsum.strip():
        out += ["> " + cell(rsum.strip()), ""]
    if not summary["valid"]:
        out += ["**INVALID MANIFEST: %d validator finding(s).**" % summary["findings"], ""]
    tdone = sum(p["done"] for p in summary["phases"])
    phdone = sum(1 for p in summary["phases"] if p["status"] == "done")
    out += ["**Overall:** %d/%d tasks done · %d/%d phases signed off · %d open bug(s) · %d ready now"
            % (tdone, summary["tasks"]["total"], phdone, len(summary["phases"]),
               summary["bugs"]["open"], len(summary["ready"])), ""]
    # The counts above and the Ready now list below can hold another copy's
    # work; said once, beside the counts, off the rollup key the HTML hero
    # reads, so a forwarded twin does not pass them off as this checkout's.
    headline = summary.get("copyHeadline")
    if headline:
        out += ["**Copies:** %s" % cell(headline), ""]
    if summary.get("liveCopyError"):
        out += ["**Live copies:** %s" % cell(summary["liveCopyError"]), ""]
    # THE ONE SENTENCE THE COLUMN CANNOT CARRY. The HTML badge holds the read
    # error as its detail; this table has no title to put it in, so it is said
    # once here, above every phase, and only when the read failed - a readable
    # ledger renders the twin it always did.
    read_error = (evidence or {}).get("readError")
    if isinstance(read_error, dict) and read_error.get("basis"):
        out += ["**Test evidence:** %s - so a task whose tests cell reads "
                "`ledger-unreadable` names a run nobody could look up."
                % cell(read_error["basis"]), ""]
    for ph, psum in zip(
            [p for p in (manifest.get("phases") or []) if isinstance(p, dict)],
            summary["phases"]):
        out.append("## %s — %s (%s, %d/%d)%s"
                   % (cell(psum["id"]), cell(psum["title"]),
                      cell(psum["status"]), psum["done"], psum["total"],
                      " · sign-off due" if psum.get("signoffDue") else ""))
        copy = psum.get("copy")
        if isinstance(copy, dict) and copy.get("basis"):
            out.append("_copy: %s_" % cell(copy["basis"]))
        if ph.get("desiredOutcome"):
            out.append("_%s_" % cell(ph["desiredOutcome"]))
        # THE SAME WORDS THE HTML CARRIES, off the SAME data - never recomputed:
        # `evidence` is the one dict both renderers read, and a phase this plan
        # names no third place for (or that has not merged) carries no `fullRun`
        # key at all, so this line is absent exactly where the HTML's is.
        phase_ev = ((evidence or {}).get("phases") or {}).get(str(psum["id"]))
        verified = (_report_html._verified_line((phase_ev or {}).get("fullRun"))
                   if phase_ev else "")
        if verified:
            out.append("_%s_" % cell(verified))
        out += ["", "| id | title | status | model | risk | commit | done |%s ADO |"
                % (" tests |" if tviews else ""),
                "|---|---|---|---|---|---|---|%s---|" % ("---|" if tviews else "")]
        for t in ph.get("tasks") or []:
            if not isinstance(t, dict):
                continue
            ado = t.get("ado") if isinstance(t.get("ado"), dict) else None
            ado_txt = "#%s" % ado["id"] if ado and ado.get("id") is not None else "—"
            done_txt = _short_date(t.get("completedAt")) or (
                "started " + _short_date(t.get("startedAt")) if t.get("startedAt") else "—")
            tev = ""
            if tviews:
                view = tviews.get(str(t.get("id")))
                tev = " %s |" % cell(view["key"] if view else None)
            out.append("| %s | %s | %s | %s | %s | %s | %s |%s %s |" % (
                cell(t.get("id")), cell(t.get("title")), cell(t.get("status")),
                cell(t.get("model") or "—"), cell(t.get("risk") or "—"),
                cell((t.get("commit") or "—")[:9]), cell(done_txt), tev,
                cell(ado_txt)))
        out.append("")
    certified = own if own is not None else manifest
    bugs = [b for b in (certified.get("bugs") or []) if isinstance(b, dict)]
    if bugs:
        task_by_id = _tasks_by_id(certified)
        out += ["## Bugs", "",
                "| id | title | status | severity | task | fixedIn |",
                "|---|---|---|---|---|---|"]
        for b in bugs:
            bstatus, bfixed = _bug_view(b, task_by_id)
            out.append("| %s | %s | %s | %s | %s | %s |" % (
                cell(b.get("id")), cell(b.get("title")), cell(bstatus),
                cell(b.get("severity") or "—"), cell(b.get("taskId") or "—"),
                cell(bfixed[:9])))
        out.append("")
    # Parked proposals. The twin carries them for the same reason the HTML
    # does: an all-parked plan renders zero phases, and a document that shows
    # nothing does not read as "the proposals are elsewhere". A dropped one keeps
    # its reason, because that is what archiving instead of deleting is for.
    props = [p for p in (manifest.get("proposals") or []) if isinstance(p, dict)]
    if props:
        out += ["## Proposals", "",
                "| id | name | status | tasks | note |",
                "|---|---|---|---|---|"]
        for prop in props:
            payload = prop.get("payload")
            phase = payload.get("phase") if isinstance(payload, dict) else None
            tasks = [t for t in ((phase or {}).get("tasks") or [])
                     if isinstance(t, dict)]
            status = prop.get("status") or "proposed"
            note = (prop.get("notes") if status == "dropped"
                    else prop.get("materializedAs") if status == "materialized"
                    else prop.get("benefit"))
            out.append("| %s | %s | %s | %s | %s |" % (
                cell(prop.get("id")), cell(prop.get("name")), cell(status),
                cell(len(tasks)), cell(note or "—")))
        out.append("")
    # The pin that could not be honoured, from the same `summary` key the CLI,
    # the HTML report and the panel read. It prints with an EMPTY ready list too,
    # under a heading of its own: "nothing is ready" and "the phase you pinned is
    # blocked" are different news, and folding the second into the silence of the
    # first is what this note exists to stop.
    pnote = summary.get("priorityNote")
    if summary["ready"]:
        out += ["## Ready now", ""]
        if pnote:
            out += ["> %s" % cell(pnote), ""]
        out += [", ".join(cell(r) for r in summary["ready"]), ""]
        # The copy of every phase this list was decided from, in
        # `/audit:status`'s words - the ready ids are what a reader runs, and
        # one read from another worktree's copy must say so where it is read.
        notes = [n for n in summary.get("readyCopies") or []
                 if isinstance(n, dict) and n.get("line")]
        if notes:
            out += ["- %s" % cell(n["line"]) for n in notes] + [""]
    elif pnote:
        out += ["## Ready now", "", "> %s" % cell(pnote), ""]
    for block in _report_html.time_by_step_view(manifest, summary):
        steps = block["steps"]
        out += ["## Time by step — %s" % cell(block["id"]), "",
                "%d finished task(s), window median %s / mean %s" % (
                    steps["tasks"], _fmt.wall_duration(
                        steps["medianWindowMs"]),
                    _fmt.wall_duration(steps["meanWindowMs"])), "",
                "| step | tasks | median | mean | share |",
                "|---|---|---|---|---|"]
        out += ["| %s |" % " | ".join(cell(c) for c in row)
                for row in _report_html.step_rows(steps)]
        out += ["", cell(_report_html.overhead_text(steps)), "",
                "| task | window | by step |", "|---|---|---|"]
        out += ["| %s | %s | %s |" % (
            cell(tid), cell(_fmt.wall_duration(line["windowMs"])),
            cell(_report_html.task_step_text(line)))
            for tid, line in block["tasks"]]
        out.append("")
    usage_md = _usage_md(usage)
    if usage_md:
        out.append(usage_md)
    return "\n".join(out)


# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    sys.exit(0)
