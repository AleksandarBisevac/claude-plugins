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
not open now, that a caller marked for a human (`HUMAN_KEY`), whose paths are
not all on the widen allowlist (`widen_class`), or that the drive already
answered `AUTO_ANSWER_BOUND` times for the same subject.
Everything else is the drive's, when `executor.autonomy` is on.

WHAT A WRITER MAY TOUCH IS NEVER WIDENED ON A GUESS. The drive answers a
decision itself only where the answer cannot widen what a writer may touch
beyond what the task already owns, or where the widening is to a file on a
POSITIVE allowlist - a class no agent reads as its instructions and no guard
reads (`widen_class`): the task's own changelog fragment, a document under
`docs/`, and a test that is the task's own suite or a file the task created.
Every path not provably on that list goes to a human, and so does one another
task holds - running, picked into the wave, or holding a tree (`owned`). The
list is an allowlist on purpose: a denylist answers every class nobody thought
of, and the classes nobody thought of are where a guard or a brief lives. A
decision a caller already marked "so a human decides" (`HUMAN_KEY`) is read as
that mark and never re-derived here, so autonomy cannot override it. The
readers a start refusal owes are declared through this same list and the same
ownership (`unwidened`), since a declared reader is a writable file.

ONE CLASS IS WIDENED INSIDE THE WRITER'S SESSION, BY THE SAME PRINCIPLE. A
writer that needed a file outside its task used to end its session to ask,
and the resume that followed re-read the whole session's context on every
turn. The plan gate now runs `audit-task.py scope --in-session` at the
refused edit, and that verb, under the manifest's lock, asks `session_widen`
here: a SOURCE file in the directory of a source file the task already
declares (`sibling_of`), under no never-widened segment and named no
never-widened name, no module a hook runs or imports (`guards`, derived by
`_session_widen.guard_paths` from the plugin's own source), held by no other
live task (`held_by_others`, the ownership a decision's widen reads too), and
at most `SESSION_WIDEN_BOUND` times per task. It is positive in the same way:
the class is defined by what the file is beside, and the never list and the
guard set take out what a sibling's name could still reach - a guard, a hook,
the policy itself, a workflow or an agent's instructions. Anything else is
refused at the edit and asked for as before.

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
import _manifest_io as _mio  # noqa: E402
import _task_outputs  # noqa: E402

# --- who answers each decision ----------------------------------------------------
# The decisions the drive answers itself, each with the answer it takes and why
# that answer is the deterministic one. `scope-gap`, `undeclared-change`,
# `triage` and `phase-tree` are taken only on the facts `verdict` reads for
# them; `phase-tree`'s `here`, which cuts the branch in the checkout the drive
# runs in, is never the drive's.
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
    "scope-gap": ("widen", "every file the writer asked for is on the "
                  "allowlist the drive declares itself"),
    "undeclared-change": ("widen", "every path changed outside the task's "
                          "files is on the allowlist the drive declares "
                          "itself"),
    "triage": ("sign-off", "the phase review's verdict is clean, no finding "
               "is open, no reviewer answer waits on a human and no fix task "
               "is unreviewed"),
    "phase-tree": ("make-tree", "the branch it cuts is the phase's standard "
                   "one from its parent branch, and no tree holds it or sits "
                   "where the tree would be made"),
}
# Every other decision, with the answer it recommends when it has one and why a
# human gives it. `tests/test__autonomy.py` holds the two tables to cover
# `_decide.DECISIONS` exactly, so a decision added there is placed here.
HUMAN_ANSWERS = {
    "gate-red": ("retry", "the gate is red with no writer round left; a retry "
                 "spends an attempt"),
    "gate-red-base": (None, "the gate is red at the task's base: no session "
                      "can fix it, and going on over it is the owner's act, "
                      "with a reason"),
    "gate-cancelled": ("rerun", "the gate's runs came back with no verdict "
                       "twice in a row - a cause outside the work"),
    "phase-gate-cancelled": ("rerun", "the phase gate reached no verdict twice "
                             "in a row"),
    "gate-unmeasured": ("rerun", "the drive measured the gate again and "
                        "still cannot charge it: the decision names what the "
                        "task's runs and the base recorded, and either the "
                        "change or the machine can make that record - going "
                        "on over it is the owner's act, with a reason"),
    "proof-lost": ("rerun", "the red-first proof's children kept ending with "
                   "no outcome at one writer round and HEAD - a cause "
                   "outside the work"),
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
    "clauses-uncovered": ("retry", "the writer left clauses uncovered and no "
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
}

# How many times the drive answers one decision about one subject before it
# asks instead: the same answer given that often has not moved the work, and a
# fourth is a loop nobody chose.
AUTO_ANSWER_BOUND = 3

# --- the paths the drive widens itself ---------------------------------------------
# A pending decision a caller marked with this key, its value the reason, is a
# human's whatever this module would answer: the mark is the caller's, read and
# never re-derived (a reuse candidate under a directory the drive never widens
# into, `drive-phase.py` `REUSE_WIDEN_NEVER`).
HUMAN_KEY = "forHuman"
# Inside the allowlist, a path under one of these segments or named one of these
# names is still never widened by the drive: a guard, a hook, a workflow, the
# checkout's own settings, or a file an agent reads as its instructions.
WIDEN_NEVER_SEGMENTS = (".claude", ".github", "hooks", "commands", "agents",
                        "skills", "reference")
WIDEN_NEVER_NAMES = ("CLAUDE.md", "AGENTS.md", "SECURITY.md")
# The documents the drive widens by: Markdown under this top directory.
DOC_DIR = "docs"
DOC_EXTENSION = ".md"
# What `unwidened` says of a path on no allowlist row.
NOT_ALLOWED = ("not the task's own changelog fragment, a document under "
               "docs/, or a test that is the task's own suite or a file it "
               "created")


def _parts(path):
    return [p for p in str(path or "").replace("\\", "/").split("/")
            if p not in ("", ".")]


def _never(parts):
    """Whether the path `parts` spell lies under a `WIDEN_NEVER_SEGMENTS`
    directory or is named one of `WIDEN_NEVER_NAMES`: never widened by the
    drive, on any row."""
    return any(p in WIDEN_NEVER_SEGMENTS for p in parts[:-1]) \
        or parts[-1] in WIDEN_NEVER_NAMES


def own_facts(task_id, declared=(), created=()):
    """What `widen_class` reads of the task being widened: its id, its
    declared `files`, and the paths it created (absent at its base, present in
    its tree)."""
    return {"task": task_id, "files": list(declared or ()),
            "created": list(created or ())}


def widen_class(path, own):
    """The allowlist row `path` is on for the task `own` describes
    (`own_facts`) - `changelog fragment` (the task's own), `document` (a `.md`
    under `docs/`), `own suite` (a test named for a non-test file the task
    declares, `_filed_returns.named_for`) or `created test` (a test the task
    created) - else None. A path under `WIDEN_NEVER_SEGMENTS`, or named one of
    `WIDEN_NEVER_NAMES`, is None whatever else it is, and so is another task's
    changelog fragment and every path on no row."""
    parts = _parts(path)
    task_id = own.get("task")
    if not parts or ".." in parts:
        return None
    if _task_outputs.is_own_fragment(path, task_id):
        return "changelog fragment"
    if _never(parts) or parts[0] == _task_outputs.FRAGMENT_DIR:
        return None
    bare = "/".join(parts)
    if _fr.is_test_path(bare):
        if bare in set("/".join(_parts(c)) for c in own.get("created") or ()):
            return "created test"
        sources = [f for f in own.get("files") or ()
                   if isinstance(f, str) and not _fr.is_test_path(f)]
        if any(_fr.named_for(bare, src) for src in sources):
            return "own suite"
        return None
    if parts[0] == DOC_DIR and len(parts) > 1 \
            and parts[-1].lower().endswith(DOC_EXTENSION):
        return "document"
    return None


def unwidened(paths, own, owned):
    """`[(path, why)]` for each of `paths` the drive does not widen itself: on
    no allowlist row `widen_class` reads, or held by another task (`owned`,
    path -> that task's id), whose tree may be editing it too."""
    out = []
    for path in paths:
        if owned.get(path):
            out.append((path, "held by %s" % (owned[path],)))
        elif widen_class(path, own) is None:
            out.append((path, NOT_ALLOWED))
    return out


def live_others(task_id, wave_tasks, statuses, tree_keys):
    """The ids of the tasks other than `task_id` whose tree may edit a path
    though their status is not `in_progress`: a member of the wave in flight
    (`wave_tasks`) not yet terminal by `statuses` (id -> status), and any task
    a tree is marked for (`tree_keys`). Sorted; the running tasks are counted
    by the reader of the plan itself."""
    also = set(t for t in wave_tasks or ()
               if statuses.get(t) not in _mio.TERMINAL)
    also.update(tree_keys or ())
    also.discard(task_id)
    return sorted(also)


def held_by_others(paths, task_id, files_map, outputs):
    """`{path: task id}` for each of `paths` another task holds: an entry of
    `files_map` (`_config.declared_task_map` - entry -> `[{"taskId"}]`) that
    covers it (`_task_outputs.covers`), or a pattern of `outputs`
    (`_config.declared_outputs` - `[(pattern, task id)]`) that does
    (`_task_outputs.output_covers`). The first holder in entry order names
    the path; the task's own entries hold nothing."""
    held = [(entry, row.get("taskId"), _task_outputs.covers)
            for entry, rows in sorted(files_map.items()) for row in rows] \
        + [(pattern, tid, _task_outputs.output_covers)
           for pattern, tid in outputs]
    owned = {}
    for path in paths:
        for entry, tid, matches in held:
            if tid != task_id and path not in owned and matches(entry, path):
                owned[path] = tid
    return owned


# --- the widen a writer's own session takes ----------------------------------------
# How many files one task is widened by inside its writer's sessions, over all
# its starts. Each is a file the owner never looked at before it was edited; a
# task that needs more than this many neighbours has outgrown its declaration,
# and the rest go to a human as every other request does.
SESSION_WIDEN_BOUND = 3
# The class `session_widen` names when it widens, carried on the journal rows.
SESSION_WIDEN_CLASS = "sibling source"
NOT_SIBLING = ("not a source file in the directory of a source file the task "
               "declares, or under a directory or named a file the drive "
               "never widens by")


def sibling_of(path, own):
    """The source file the task `own` describes (`own_facts`) declares in
    the directory `path` sits in, when `path` is itself a source file
    (`_filed_returns.is_source_path`) off the never list (`_never`) - else
    None. A directory entry, a test and a document are no declared source, so
    a task holding only those widens by nothing here."""
    parts = _parts(path)
    if not parts or ".." in parts or _never(parts) \
            or not _fr.is_source_path("/".join(parts)):
        return None
    for entry in own.get("files") or ():
        if not isinstance(entry, str):
            continue
        have = _parts(_task_outputs.strip_line_suffix(entry))
        if have and have != parts and have[:-1] == parts[:-1] \
                and _fr.is_source_path("/".join(have)):
            return "/".join(have)
    return None


GUARDED = ("a module a hook runs or imports - a guard, or the policy that "
           "decides this widen - which is never widened in session")


def guarded(path, guards):
    """Whether `path` is one of `guards` (plugin-relative paths, as
    `_session_widen.guard_paths` derives them) wherever the plugin sits in
    the project: its trailing components are a guard's whole path."""
    parts = _parts(path)
    for guard in guards or ():
        have = _parts(guard)
        if have and parts[-len(have):] == have:
            return True
    return False


def session_widen(path, facts):
    """`{"widen", "beside", "reason"}` - whether the writer's session widens
    its task by `path` there and then, the declared source it sits beside,
    and why. `facts`: `enabled` (executor.autonomy), `spent` (how many the
    task has taken, off the plan), `owned` (path -> the other task holding
    it), `guards` (`guarded`), and `task`, `declared` (`own_facts`). Every
    condition refuses with its own reason: the setting off, the bound
    reached, a path another task holds, a guard, a path outside the class."""
    def no(why):
        return {"widen": False, "beside": None, "reason": why}
    if not facts.get("enabled"):
        return no("executor.autonomy is false")
    spent = facts.get("spent") or 0
    if spent >= SESSION_WIDEN_BOUND:
        return no("the task was already widened in session by %d files, "
                  "its bound (SESSION_WIDEN_BOUND)" % (spent,))
    holder = (facts.get("owned") or {}).get(path)
    if holder:
        return no("held by %s" % (holder,))
    if guarded(path, facts.get("guards")):
        return no(GUARDED)
    beside = sibling_of(path, own_facts(facts.get("task"),
                                        facts.get("declared")))
    if beside is None:
        return no(NOT_SIBLING)
    return {"widen": True, "beside": beside, "reason": (
        "%s: in the directory of %s, which the task declares; widen %d of %d"
        % (SESSION_WIDEN_CLASS, beside, spent + 1, SESSION_WIDEN_BOUND))}


# --- the verdict -------------------------------------------------------------------
def widen_paths(pending):
    """The paths a widen of `pending` declares: a writer's request's files, or
    the paths an undeclared change named."""
    if pending.get("decision") == "scope-gap":
        return list((pending.get("request") or {}).get("files") or [])
    return list(pending.get("paths") or [])


# The verdict a phase review files when it found nothing (`_filed_returns`
# `REVIEW_VERDICTS`): the one a sign-off of the drive's own is taken over -
# beside `NOT_DUE`, a triage's `reviewVerdict` when the config owes the phase
# no review at all, so there is no verdict the sign-off could pass over.
CLEAN_VERDICT = "clean"
NOT_DUE = "not due"


def _triage_answer(pending, facts):
    """`(answer, why)` the drive takes at a triage, or `(None, why)`.

    A sign-off of its own is taken only over a review whose verdict is clean
    with nothing open (or a phase the config owes no review, `NOT_DUE`) - or
    once the only findings the review left are lows already carried - and
    never while a finding is set aside from the offered list in a way that
    hides its severity: noted, left, or held by a live task."""
    if pending.get("answers"):
        return None, "a reviewer answer waits on a human"
    if pending.get("fixesAfter"):
        return None, ("a fix task closed after the review's head, its diff "
                      "unreviewed")
    for key, said in (("noted", "noted by the sort"), ("left", "left open"),
                      ("handed", "held by a live task")):
        if pending.get(key):
            return None, "a finding %s is still open" % (said,)
    severity = facts.get("carrySeverity") or "low"
    found = pending.get("findings") or []
    if not found:
        carried = pending.get("carried") or []
        verdict = pending.get("reviewVerdict")
        if verdict in (CLEAN_VERDICT, NOT_DUE) and not carried:
            return "sign-off", DRIVE_ANSWERS["triage"][1]
        if carried and all(c.get("severity") == severity for c in carried):
            return "sign-off", ("the only findings the review left are %s, "
                                "carried" % (severity,))
        return None, ("the phase review returned %s, not %s, and no "
                      "carried %s accounts for it" % (
                          verdict or "no verdict", CLEAN_VERDICT, severity))
    if any(f.get("severity") != severity for f in found):
        return None, "a finding above %s is open" % (severity,)
    target = facts.get("carryTo")
    if not target:
        return None, ("only %s findings are open, and review.carryLowsTo names "
                      "no task or bug to carry them to" % (severity,))
    return "carry", ("only %s findings are open, carried to %s as "
                     "review.carryLowsTo names" % (severity, target))


def _phase_tree_held(options, facts):
    """Why the drive leaves a `phase-tree` decision offering `options` to a
    human, or None when `make-tree` is its own: the pair offered is
    go-there|block - another worktree holds the branch, and whether to go
    there is a judgement - or a tree may already be there (`treeExists`, its
    words in `treeWhy`: a worktree, a path taken, or a reading that failed),
    or the branch it would cut is not the standard one from the phase's
    parent (`standardBranch`)."""
    if "make-tree" not in options:
        return ("another worktree holds the phase's branch: going there or "
                "blocking is a human's choice")
    if facts.get("treeExists"):
        return "a tree may already be there: %s" % (
            facts.get("treeWhy") or "no words recorded",)
    if not facts.get("standardBranch"):
        return ("the branch it would cut is not the phase's standard one from "
                "its parent branch")
    return None


def _would_file(pending):
    """How many tasks a `fix` answer to `pending` files: one per finding it
    holds that names no fix task yet - a finding held by its id alone counts."""
    return len([f for f in pending.get("findings") or []
                if isinstance(f, str) or (isinstance(f, dict)
                                          and not f.get("fixTask"))])


def verdict(pending, options, facts):
    """`{"default", "human", "reason"}` for `pending` offering `options` now:
    the answer the drive takes or recommends (None when it recommends none, or
    the one it would take is not open), whether a human gives it, and why.

    `facts`: `enabled` (executor.autonomy), `count` (how many times the drive
    answered this decision about this subject already), `owned` (path -> the
    other task holding it: running, a wave member, or holding a tree),
    `declared` and `created` (the subject task's declared files and the paths
    it created, `own_facts`), `carryTo` (review.carryLowsTo) and
    `carrySeverity` (the severity a carry hands on); for a `phase-tree`,
    `standardBranch`, `treeExists` and `treeWhy` (`_phase_tree_held`)."""
    decision = pending.get("decision")
    if decision not in DRIVE_ANSWERS and decision not in HUMAN_ANSWERS:
        raise ValueError("no autonomy row for decision %r" % (decision,))
    options = tuple(options)
    if decision in HUMAN_ANSWERS:
        answer, why = HUMAN_ANSWERS[decision]
        return {"default": answer if answer in options else None,
                "human": True, "reason": why}
    answer, why = DRIVE_ANSWERS[decision]
    if pending.get(HUMAN_KEY):
        return {"default": answer if answer in options else None,
                "human": True, "reason": str(pending[HUMAN_KEY])}
    if decision == "triage":
        answer, why = _triage_answer(pending, facts)
        if answer is None:
            return {"default": None, "human": True, "reason": why}
    if decision == "reviewer-return-refused" and answer not in options:
        answer = "resume"
    if decision == "phase-tree":
        held = _phase_tree_held(options, facts)
        if held:
            return {"default": None, "human": True, "reason": held}
    if decision in ("scope-gap", "undeclared-change"):
        paths = widen_paths(pending)
        if decision == "scope-gap" and not pending.get("request"):
            return {"default": None, "human": True, "reason": (
                "the runner config a widen declares changes which tests run")}
        if not paths:
            return {"default": None, "human": True,
                    "reason": "no path is named to widen by"}
        own = own_facts(pending.get("task"), facts.get("declared"),
                        facts.get("created"))
        left = unwidened(paths, own, facts.get("owned") or {})
        if left:
            return {"default": None, "human": True, "reason": "; ".join(
                "%s: %s" % pair for pair in left)}
        why = "%s (%s)" % (why, ", ".join(sorted(set(
            widen_class(p, own) for p in paths))))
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
