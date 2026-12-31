#!/usr/bin/env python3
"""
Which decisions the drive answers itself, and every decision as data.

WHY A MODULE OF ITS OWN. A decision the drive prints used to carry its default
answer only in prose - a `recommended:` rule line, an `answer:` line - so a
caller that wanted to act on it had to parse the words, and a loop outside the
plugin did exactly that with a page of regular expressions. Most of those
answers were always the same: a red gate with a writer round left is sent back
to its session, a member's tree behind the phase head is recut, a request for a
test file the task's own suite needs is declared. This module states, once,
for every decision `_decide.DECISIONS` names, the answer the drive takes by
default and whether a human must give it instead, and builds the record a
caller reads in place of the prose (`record`).

THE DRIVE TAKES ITS DEFAULT ONLY WHERE NO JUDGEMENT IS LEFT. `verdict` answers
`human` for every decision in `HUMAN_ANSWERS` - a review whose intent diverges,
a gate red at its base, a red-first proof that did not hold with no round left,
a high risk, a landing - and for a decision of `DRIVE_ANSWERS` whose answer is
not open now, whose paths are not all of a class the drive widens
(`widen_class`), whose fix would file more than `FILE_BOUND` tasks at once, or
that the drive already answered `AUTO_ANSWER_BOUND` times for the same subject.
Everything else is the drive's, when `executor.autonomy` is on.

PURE. Every fact arrives in `facts`; nothing here opens a file or starts a
process, so each row is a case in `tests/test__autonomy.py` with no fixture.

Stdlib only, Python 3.8 compatible.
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

import _decide  # noqa: E402
import _filed_returns as _fr  # noqa: E402
import _task_outputs  # noqa: E402

# --- who answers each decision ----------------------------------------------------
# The decisions the drive answers itself, each with the answer it takes and why
# that answer is the deterministic one. `scope-gap`, `undeclared-change` and
# `triage` are taken only on the facts `verdict` reads for them.
DRIVE_ANSWERS = {
    "gate-red-writer": ("resume", "the failing lines go back to the writer "
                        "session, a round under the cap; no attempt is spent"),
    "clauses-uncovered-writer": ("resume", "the uncovered clauses go back to "
                                 "the writer session, a round under the cap"),
    "red-refused-writer": ("resume", "the red-first helper's words go back to "
                           "the writer session, a round under the cap"),
    "claim-unbound-writer": ("resume", "the writer session answers again over "
                             "the tree as it stands, a round under the cap"),
    "gate-red-base-unknown": ("measure-base", "the base is measured again, so "
                              "whether the task introduced the red is known; "
                              "nothing is spent"),
    "tree-behind": ("redo", "the tree is recut at the phase head with the "
                    "work in it; no attempt is spent"),
    "tests-moved": ("retry", "a test file changed after the filed proof, so "
                    "the task starts again over the bytes that will be "
                    "committed"),
    "reviewer-return-refused": ("re-review", "the reviewer's reply was refused "
                                "for its shape: a session answers again, so "
                                "the review is read"),
    "scope-gap": ("widen", "every file the writer asked for is of a class the "
                  "drive declares itself"),
    "undeclared-change": ("widen", "every path changed outside the task's "
                          "files is of a class the drive declares itself"),
    "triage": ("sign-off", "the phase review left no finding open, no "
               "reviewer answer waits on a human and no fix task is "
               "unreviewed"),
    "deferred-red": ("fix", "a deferred suite is red at the head, and a fix "
                     "task per finding is the way on"),
}
# Every other decision, with the answer it recommends when it has one and why a
# human gives it. `tests/test__autonomy.py` holds the two tables to cover
# `_decide.DECISIONS` exactly, so a decision added there is placed here.
HUMAN_ANSWERS = {
    "gate-red": ("retry", "the gate is red with no writer round left; a retry "
                 "spends an attempt"),
    "gate-red-base": (None, "the gate is red at the task's base: no session "
                      "can fix it, and committing over it is the owner's act"),
    "gate-cancelled": ("rerun", "the gate's runs came back with no verdict "
                       "twice in a row - a cause outside the work"),
    "deferred-inconclusive": ("rerun", "the deferred run was killed twice with "
                              "every suite green alone"),
    "phase-gate-cancelled": ("rerun", "the phase gate reached no verdict twice "
                             "in a row"),
    "no-executor-return": ("resume", "no return is filed, and whether the work "
                           "is finished is not known"),
    "no-writer-result": ("retry", "the writer session left no result; a retry "
                         "spends an attempt"),
    "writer-committed": (None, "the writer session committed on its own, and "
                         "only a human takes the commit out"),
    "head-moved": (None, "HEAD moved past the dispatch by commits that are not "
                   "the session's"),
    "head-unknown": ("file", "git named no HEAD to check the session's commits "
                     "against"),
    "red-refused": (None, "the red-first proof did not hold and no writer "
                    "round is left"),
    "clauses-uncovered": ("retry", "the writer left clauses unanswered and no "
                          "round is left"),
    "claim-unbound": ("retry", "the writer's claim is bound to no tree and no "
                      "round is left"),
    "commit-refused": (None, "the task commit was refused; what changes its "
                       "input is a judgement"),
    "no-reviewer-return": (None, "the reviewer left no return, and whether to "
                           "close without a review is a judgement"),
    "reviewer-return-unread": ("resume", "the reviewer's return could not be "
                               "read twice"),
    "scope-changed": (None, "the filing was made under another file list"),
    "review-high": (None, "the review holds a high finding or a regression"),
    "high-risk": (None, "the task is high risk, so a human confirms the "
                  "commit"),
    "no-change": (None, "the writer changed nothing, and whether that is the "
                  "answer is a judgement"),
    "integration-refused": ("redo", "the integration was refused by name"),
    "tree-not-moved": (None, "the mover declined for a cause a recut does not "
                       "remedy"),
    "review-answer": (None, "the reviewer's intent diverges from the task, or "
                      "cannot tell"),
    "stalled": (None, "no task is ready, and only the plan can change that"),
    "round-cap": (None, "the review rounds are spent with a round still "
                  "wanted"),
    "no-phase-review-return": ("redispatch", "the phase reviewer left no "
                               "return"),
    "phase-return-unread": ("resume", "the phase reviewer's return could not "
                            "be read twice"),
    "invariant-breach": (None, "a phase invariant is breached"),
    "gate-coverage": (None, "the phase gate printed a coverage gap"),
    "runtime-boot": (None, "only a human can say whether the runtime booted"),
    "not-fast-forward": (None, "the parent moved, so the landing is a merge"),
    "phase-tree": (None, "the checkout does not hold the phase's branch"),
}

# How many times the drive answers one decision about one subject before it
# asks instead: the same answer given that often has not moved the work, and a
# fourth is a loop nobody chose.
AUTO_ANSWER_BOUND = 3
# The most tasks one answer may file before a human gives it: a step that adds
# more at once is a judgement on every one of them.
FILE_BOUND = 3

# --- the paths the drive widens itself ---------------------------------------------
# A path under one of these segments is never widened by the drive: a guard, a
# hook, a workflow, the checkout's own settings, or a file an agent reads as
# its instructions. The edit may still be right; a human says so.
WIDEN_NEVER_SEGMENTS = (".claude", ".github", "hooks", "commands", "agents",
                        "skills")
WIDEN_NEVER_NAMES = ("CLAUDE.md", "AGENTS.md", "SECURITY.md")
DOC_EXTENSIONS = (".md", ".rst", ".txt", ".adoc")
ARTIFACT_EXTENSIONS = (".html", ".png", ".svg", ".jpg", ".jpeg", ".gif",
                       ".webp")
# A lint's table - an exemption list, a layer table - lives in a module under a
# directory of this name.
LINT_SEGMENTS = ("lints",)


def _parts(path):
    return [p for p in str(path or "").replace("\\", "/").split("/")
            if p not in ("", ".")]


def widen_class(path, task_id):
    """The class of `path` the drive widens a task by itself - `changelog
    fragment` (the task's own), `test`, `document`, `rendered artifact` or
    `lint table` - else None. A path under `WIDEN_NEVER_SEGMENTS`, or named
    one of `WIDEN_NEVER_NAMES`, is None whatever else it is, and so is
    another task's changelog fragment."""
    parts = _parts(path)
    if not parts or ".." in parts:
        return None
    if _task_outputs.is_own_fragment(path, task_id):
        return "changelog fragment"
    if any(p in WIDEN_NEVER_SEGMENTS for p in parts[:-1]) \
            or parts[-1] in WIDEN_NEVER_NAMES \
            or parts[0] == _task_outputs.FRAGMENT_DIR:
        return None
    name = parts[-1].lower()
    if _fr.is_test_path("/".join(parts)):
        return "test"
    if any(p in LINT_SEGMENTS for p in parts[:-1]):
        return "lint table"
    if name.endswith(DOC_EXTENSIONS):
        return "document"
    if name.endswith(ARTIFACT_EXTENSIONS):
        return "rendered artifact"
    return None


def unwidened(paths, task_id, owned):
    """`[(path, why)]` for each of `paths` the drive does not widen itself: of
    no class `widen_class` names, or declared by another task in progress
    (`owned`, path -> that task's id), whose tree may be editing it too."""
    out = []
    for path in paths:
        if owned.get(path):
            out.append((path, "declared by %s, in progress" % (owned[path],)))
        elif widen_class(path, task_id) is None:
            out.append((path, "not a test, a document, a lint table, a "
                              "rendered artifact or the task's own changelog "
                              "fragment"))
    return out


# --- the verdict -------------------------------------------------------------------
def widen_paths(pending):
    """The paths a widen of `pending` declares: a writer's request's files, or
    the paths an undeclared change named."""
    if pending.get("decision") == "scope-gap":
        return list((pending.get("request") or {}).get("files") or [])
    return list(pending.get("paths") or [])


def _triage_answer(pending, facts):
    """`(answer, why)` the drive takes at a triage, or `(None, why)`."""
    if pending.get("answers"):
        return None, "a reviewer answer waits on a human"
    if pending.get("fixesAfter"):
        return None, ("a fix task closed after the review's head, its diff "
                      "unreviewed")
    found = pending.get("findings") or []
    if not found:
        return "sign-off", DRIVE_ANSWERS["triage"][1]
    severity = facts.get("carrySeverity") or "low"
    if any(f.get("severity") != severity for f in found):
        return None, "a finding above %s is open" % (severity,)
    target = facts.get("carryTo")
    if not target:
        return None, ("only %s findings are open, and review.carryLowsTo names "
                      "no task or bug to carry them to" % (severity,))
    return "carry", ("only %s findings are open, carried to %s as "
                     "review.carryLowsTo names" % (severity, target))


def _would_file(pending):
    """How many tasks a `fix` answer to `pending` files: one per finding it
    holds that names no fix task yet - a finding held by its id alone counts -
    or, with none filed yet, one per failing suite it names."""
    found = [f for f in pending.get("findings") or []
             if isinstance(f, str) or (isinstance(f, dict)
                                       and not f.get("fixTask"))]
    return len(found) if pending.get("findings") else len(
        pending.get("suites") or [])


def verdict(pending, options, facts):
    """`{"default", "human", "reason"}` for `pending` offering `options` now:
    the answer the drive takes or recommends (None when it recommends none, or
    the one it would take is not open), whether a human gives it, and why.

    `facts`: `enabled` (executor.autonomy), `count` (how many times the drive
    answered this decision about this subject already), `owned` (path -> the
    in-progress task declaring it, the subject's own excluded), `carryTo`
    (review.carryLowsTo) and `carrySeverity` (the severity a carry hands on)."""
    decision = pending.get("decision")
    if decision not in DRIVE_ANSWERS and decision not in HUMAN_ANSWERS:
        raise ValueError("no autonomy row for decision %r" % (decision,))
    options = tuple(options)
    if decision in HUMAN_ANSWERS:
        answer, why = HUMAN_ANSWERS[decision]
        return {"default": answer if answer in options else None,
                "human": True, "reason": why}
    answer, why = DRIVE_ANSWERS[decision]
    if decision == "triage":
        answer, why = _triage_answer(pending, facts)
        if answer is None:
            return {"default": None, "human": True, "reason": why}
    if decision == "reviewer-return-refused" and answer not in options:
        answer = "resume"
    if decision == "deferred-red":
        filing = _would_file(pending)
        if not filing or filing > FILE_BOUND:
            return {"default": None, "human": True, "reason": (
                "fix would file %d tasks at once, past the bound of %d; a "
                "suite red only when every suite runs together is not one "
                "task's red" % (filing, FILE_BOUND) if filing else
                "no finding or suite is named to file a fix task for")}
        why = "%s (%d to file)" % (why, filing)
    if decision in ("scope-gap", "undeclared-change"):
        paths = widen_paths(pending)
        if decision == "scope-gap" and not pending.get("request"):
            return {"default": None, "human": True, "reason": (
                "the runner config a widen declares changes which tests run")}
        if not paths:
            return {"default": None, "human": True,
                    "reason": "no path is named to widen by"}
        left = unwidened(paths, pending.get("task"), facts.get("owned") or {})
        if left:
            return {"default": None, "human": True, "reason": "; ".join(
                "%s: %s" % pair for pair in left)}
        why = "%s (%s)" % (why, ", ".join(sorted(set(
            widen_class(p, pending.get("task")) for p in paths))))
    if answer not in options:
        return {"default": None, "human": True, "reason": (
            "%s is not open here (offered: %s)" % (
                answer, "|".join(options) or "nothing"))}
    if not facts.get("enabled"):
        return {"default": answer, "human": True,
                "reason": "executor.autonomy is false; %s" % (why,)}
    if (facts.get("count") or 0) >= AUTO_ANSWER_BOUND:
        return {"default": answer, "human": True, "reason": (
            "the drive answered %s on this subject %d times already; %s" % (
                decision, AUTO_ANSWER_BOUND, why))}
    return {"default": answer, "human": False, "reason": why}


def record(pending, options, needs, subject, facts, command):
    """The decision as data: its `kind`, `subject`, the `options` open now and
    those of them that need `--reason` (`needsReason`), the `default` answer,
    whether a `human` gives it, the `reason`, and the `answer` command - what
    `next --signal --json` prints and `--explain` shows, so no caller parses
    the prose. A decision whose `fix` files tasks says how many
    (`wouldFile`)."""
    said = verdict(pending, options, facts)
    out = {"kind": pending.get("decision"), "subject": subject,
           "options": list(options),
           "needsReason": [n for n in needs if n in options],
           "default": said["default"], "human": said["human"],
           "reason": said["reason"], "answer": command}
    if "fix" in options and pending.get("findings"):
        out["wouldFile"] = _would_file(pending)
    return out


def counted_key(pending, phase_id):
    """The key the drive counts its own answers of `pending` under: the
    decision and its subject - every start of a task alike, so a retry does
    not reset the count."""
    return "%s %s" % (pending.get("decision"), pending.get("task") or phase_id)


def covered_gaps():
    """Each decision `_decide.DECISIONS` names that neither table places, and
    each table row naming no decision. Empty is the one answer that holds."""
    known = set(_decide.DECISIONS)
    placed = set(DRIVE_ANSWERS) | set(HUMAN_ANSWERS)
    both = set(DRIVE_ANSWERS) & set(HUMAN_ANSWERS)
    return (["%s: in no table" % (d,) for d in sorted(known - placed)]
            + ["%s: no such decision" % (d,) for d in sorted(placed - known)]
            + ["%s: in both tables" % (d,) for d in sorted(both)])
