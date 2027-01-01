#!/usr/bin/env python3
"""
Where an agent's filed return lives, what shape it must have, and how it is read;
and the one property a phase's landing asks of the plan under `review.perTask`.

An agent's return used to be prose the main loop read and retyped, so nothing
checked its shape and a close carried whatever the retyping kept. A return is now
handed to `audit-task.py file-return` - an agent reaches it through
`drive-phase.py submit`, which first takes an executor's stamp and, given a test
command, its red-first block - `audit-task.py done` and
`audit-lookup.py brief` read it, and `commit-task-work.py` reads its `claims`.
Those are entry points at one layer, which may not import each other, so the
facts they share live here, once.

THE WRITER'S RETURN IS A RECORD ON THE TASK (`WRITER_CLAIM_FIELD`), not a
file. A file was filed once per start, so a fix round inside one start could
not file again and the commit carried the first round's claims over a tree
that no longer existed. The record is REPLACED every round (`claim_record`),
keyed on the start it answers, and carries the declared-work digest of the
tree the drive stamped (`TREE_DIGEST_FIELD` in, `scopeDigest` out), which a
close holds to the digest the gate graded (`record_binding_problem`). An
executor return FILE filed under a start before the record existed is still
read as that start's return - the history half (`executor_return`) - and
nothing writes one now.

THE REVIEWER'S RETURN IS A RECORD TOO, written by `audit-task.py finding
--role reviewer` into the shard: on the task (`REVIEWER_RECORD_FIELD`), once
per writer round of a start, and on the phase (`PHASE_REVIEW_RECORDS_FIELD`),
once per head. A
file in the evidence directory was one more place a landing had to find, and
removing the directory removed the review with it while the plan still said
it had happened. A phase record is read under the name its file would have
had (`phase_record_returns`), so a signature, a read set and a settlement
written over a file still name the same answer. A reviewer file filed before
the record existed is still read - the history half, laid out as follows -
and nothing writes one now:

  * the path - `<evidence dir>/returns/<taskId>/<start>.<role>.json`, where
    `<start>` is the task's current `startedAt`. A re-start re-stamps it
    through `next_start_at`, which keeps a task's starts strictly increasing
    even inside one second, so a retry's return lands beside the earlier
    attempt's and never over it, and a return from an earlier start is never
    read as this one's;
  * the shape each role's agent definition declares, as a list of sentences
    naming what is missing - empty is the one answer that files;
  * the write: an exclusive create, so a second filing for one task, role and
    start is refused and the first stays byte-identical.

The evidence directory is the caller's to resolve and hand in: resolving it is
`_evidence_io`'s, one layer up, and keeping it out leaves this module at the
floor, importing beside `_output` only the layer under it (`_machine_paths`,
`_decide` for the key the drive's record sits under on a phase, and
`_task_outputs` for the `:<lines>` suffix a path entry may carry).

A PHASE-MODE REVIEW IS RECORDED TOO, under the phase id, keyed on the head
its brief was computed at (`phase_return_rel` names it), and it carries one `tasks` entry per task
owed an answer. The property a landing asks of the record (`landing_refusals`)
lives here because two entry points ask it, `audit-task.py signoff` and
`close-phase.py`, and a rule held twice is two rules. Which of a phase return's
answers only a human settles (`needs_human`) lives here for the same reason:
`drive-phase.py`'s triage and `audit-task.py signoff` both stop on them, and the
settlement both read is on the phase's sign-off record in the plan
(`phase_settlement`). A settlement binds the answer it settled - the content
signature of the return it sits in, written beside its key
(`settlement_after`) - and the checkouts whose plan copies `audit-task.py
signoff` and `close-phase.py` both honour are one helper's answer
(`settlement_checkouts`), so the two verbs read one set.

THE ANSWERS A SCRIPT GIVES are here for the same reason: the filing verb
fills them into a phase return (`complete_phase_return`) and the phase brief
tells the reviewer which they are, both from `phase_answers`.

WHAT A VERDICT READ is here for the same reason. `audit-task.py signoff`
records on the phase review the signature of every filed phase return it read
(`read_record`, under `READ_RETURNS_FIELD`), and `close-phase.py` compares every
return it can find against that set (`read_set`, `return_signature`): two
verbs, one definition of when two copies are the same answer. Reading a ref's
committed returns (`ref_phase_returns`, `tip_phase_returns`) asks git directly,
which is the one place this module runs a command.

WHAT NOTHING HERE CHECKS: the task id, the role and the head are the caller's
word.

This module carries no `--selftest` of its own; its cases live in
`tests/test__filed_returns.py` - see `tests/_harness.py`.

Stdlib only, Python 3.8 compatible.
"""
import ast
import calendar
import hashlib
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
import time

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

import _machine_paths  # noqa: E402  (what a committed file may not say, and its redaction)
import _decide  # noqa: E402  (DRIVE_KEY: where the drive's record sits on a phase)
import _task_outputs  # noqa: E402  (strip_line_suffix: a path entry's `:<lines>` suffix)


# --- the vocabulary ---------------------------------------------------------------
RETURN_ROLES = ("executor", "reviewer")
RETURNS_DIRNAME = "returns"

# The words a task-mode reviewer answers the intent question with; `not-asked`
# is the orchestrator's own word and no reviewer files it.
REVIEW_ANSWERS = ("matches", "diverges", "cannot-tell")
REVIEW_VERDICTS = ("clean", "findings")

# The executor's red-first words: the schema's `redFirst.status` enum, which is
# the one source. Written here because the plugin runs from an installed copy,
# where the schema is not where the repository's lint reads it;
# `fr7` in `tests/test__filed_returns.py` holds this tuple equal to
# the enum.
RED_FIRST_WORDS = ("proved", "could-not-prove", "not-attempted")

# A proof that left its fix leg to the task gate: `stamp-verification.py red
# --fix-by-gate` writes `FIX_LEG_FIELD: FIX_LEG_BY_GATE` on a `proved` block
# and makes no fix run, so whether the task's tests pass on the working tree's
# implementation is the green task gate's to show. The caller that files the
# block over that gate writes the gate run's id in `FIX_LEG_RUN_FIELD`; a block
# naming the gate with no run bound is refused at filing (`fix_leg_problem`,
# read by `_executor_problems`), because it claims a fix no run was seen
# passing. Additive: a block without the field made its own fix run.
FIX_LEG_FIELD = "fixLeg"
FIX_LEG_BY_GATE = "task-gate"
FIX_LEG_RUN_FIELD = "fixLegRunId"
# The key such a proof's helper payload states its task leg's counts under,
# and the drive's held proof keeps them under: what a gate run must show to
# stand for the fix leg - the task leg's collected count, each file a sweep
# graded red with its own count, and how many files the sweep swept. Spelled
# here, once, because the helper and the drive are entry points that cannot
# import each other.
FIX_LEG_OWES = "fixLegOwes"

# The executor's binding of each declared test to the case that carries it: a
# list parallel to `tests.add`, by index.
CASES_FIELD = "casesAdded"
# The drive's own reading of that binding, written into the filed return at
# `submit` beside the stamp: what the reviewer's brief prints as the gaps.
GAPS_FIELD = "testsAddGaps"
# The entries whose ids were never compared with a printed label because the
# submit's command did not run their suite (`case_binding_unchecked`): filed
# beside the gaps, so the reviewer's brief shows what no one graded and an id
# that was never compared does not read as one that passed.
UNCHECKED_FIELD = "testsAddUnchecked"

# The grade only a reviewer gives - `_refs.RED_FIRST_REVIEWER_ONLY`, held equal
# to it by `pk4` in the tests - and the words of the inherited-test question,
# held equal to the plan schema's `intentCheck.inheritedTests` enum the same way.
REVIEWER_ONLY_RED_FIRST = ("not-proved",)
INHERITED_WORDS = ("none-found", "flagged", "not-asked")


# --- the path ---------------------------------------------------------------------
def return_start_key(started_at):
    """`startedAt` as a file-name part: letters and digits only, so no colon a
    file name on Windows refuses."""
    return re.sub(r"[^0-9A-Za-z]", "", str(started_at or ""))


START_AT_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def _start_epoch(stamp):
    """`stamp` as epoch seconds, or None when it is not a `START_AT_FORMAT`
    stamp."""
    try:
        return calendar.timegm(time.strptime(str(stamp), START_AT_FORMAT))
    except (TypeError, ValueError):
        return None


def next_start_at(previous, now):
    """The `startedAt` a start of a task stamps, given the task's `previous`
    one and the clock's `now`, both `START_AT_FORMAT`.

    Every place that keys by start - the return path above, the driver's
    per-start marks, the brief file, the retry reason - reads
    `return_start_key(startedAt)`, and the stamp has one-second resolution, so a
    restart inside the second of the start it replaces would share that start's
    key and read its return, marks and brief as its own. The identity is made
    here instead, once, at the one place a start is stamped: a `now` at or
    before `previous` becomes the second after `previous`, so a task's starts
    are strictly increasing and no two share a key. The key's spelling is left
    as it was, which is what keeps every return already filed under it found
    for the start it answers. A `now` in a later second is returned as read,
    so `startedAt` is the wall clock except in that one case, where it runs
    ahead of it by the restarts that shared a second.

    A `previous` that is not a stamp of this format bounds nothing and `now`
    is returned; a hand-written `startedAt` the format does not read is the
    one start this cannot order."""
    last = _start_epoch(previous)
    read = _start_epoch(now)
    if last is None or read is None or read > last:
        return now
    return time.strftime(START_AT_FORMAT, time.gmtime(last + 1))


def return_rel(task_id, started_at, role):
    """The filed return's path below the evidence directory, `/`-separated."""
    return "%s/%s/%s.%s.json" % (RETURNS_DIRNAME, task_id,
                                 return_start_key(started_at), role)


def return_path(evidence_dir, task, role):
    """Absolute path of `task`'s `role` return for its CURRENT start, or None
    when the task records no start to file under."""
    if not (isinstance(task, dict) and task.get("startedAt")):
        return None
    rel = return_rel(str(task.get("id")), task["startedAt"], role)
    return os.path.join(evidence_dir, *rel.split("/"))


# --- the shape --------------------------------------------------------------------
def _text_field(body, key):
    return isinstance(body.get(key), str) and body.get(key).strip() != ""


# The floor below which an outcome's text reads as unwritten rather than
# reported, not merely terse: a bare word standing in for the real text
# ("placeholder" and "pending" among them) always falls under it, while a
# sentence stating what changed does not. Stated beside the check so the
# number and its reason travel together.
_OUTCOME_FLOOR = 12
# The words that stand in for unwritten text WHOLE - the entire trimmed
# outcome, folded to one case, is one of these, never a word met in passing.
# A real sentence is free to use any of them while describing what it did
# (this very check among the things worth describing as a "placeholder"), so
# the match is against the whole text, not a substring search.
_TEMPLATE_WORD = ("placeholder", "pending", "todo", "tbd")
# The shape a template leaves when nobody fills it in (`<what changed>`) -
# again read WHOLE: real prose naming a path (`<home>/...`) or an id
# (`<taskId>`) carries the same bracket shape as a substring without being
# one, so only a text that IS nothing but one such token is refused.
_TEMPLATE_ANGLE_WHOLE = re.compile(r"^<[^<>]{1,80}>$")


def _template_reason(text):
    """Why `text` reads as a template left unfilled rather than a written
    outcome, or None: the WHOLE trimmed text is one of the bare template
    words, or the whole text is a single unfilled `<...>` token - never a
    template word or an angle-bracket span merely present somewhere in a
    real sentence."""
    if text.lower() in _TEMPLATE_WORD:
        return "is the bare template word `%s` in place of the real text" % (text.lower(),)
    if _TEMPLATE_ANGLE_WHOLE.match(text):
        return "is an unfilled `<...>` placeholder, not the real text"
    return None


def _outcome_problems(outcome):
    """What `outcome.technical`/`outcome.descriptive` lack beyond being
    present and non-empty: either text under `_OUTCOME_FLOOR`, either carrying
    a template word or an unfilled `<...>`, or the two given identical - the
    shapes every outcome this check exists to catch took, so the same start
    can be resubmitted with the real text rather than the filing staying
    uncorrectable."""
    problems = []
    texts = {}
    for half in ("technical", "descriptive"):
        text = outcome.get(half)
        if not (isinstance(text, str) and text.strip()):
            continue
        stripped = text.strip()
        texts[half] = stripped
        if len(stripped) < _OUTCOME_FLOOR:
            problems.append(
                "`outcome.%s` is %d character(s), under the floor of %d "
                "characters beside this check - it reads as unwritten, not "
                "merely terse" % (half, len(stripped), _OUTCOME_FLOOR))
        reason = _template_reason(stripped)
        if reason:
            problems.append("`outcome.%s` %s" % (half, reason))
    if len(texts) == 2 and texts["technical"] == texts["descriptive"]:
        problems.append(
            "`outcome.technical` and `outcome.descriptive` are identical "
            "(%r) - say what changed and what it means for a reader "
            "separately" % (texts["technical"],))
    return problems


def _tests_add_empty_problem(added, task):
    """Why `added` (the return's `testsAdded`) is refused for `task`, or
    None: a tdd or regression task whose plan declares `tests.add` cases owes
    at least one filed title, so an empty list under those modes is the shape
    every return that filed no test at all took."""
    if not isinstance(task, dict) or added != []:
        return None
    tests = task.get("tests") or {}
    mode = tests.get("mode")
    declared = tests.get("add") or []
    if mode not in ("tdd", "regression") or not declared:
        return None
    return ("`testsAdded` is empty while the task's tests.add names %d "
            "case(s) and tests.mode is %s - name the filed titles"
            % (len(declared), mode))


def _cases_added_problems(cases):
    """Why the return's `casesAdded` cannot be read as a binding, as a list of
    sentences. The field is optional in the shape - an absent one is a gap per
    declared entry (`case_binding_gaps`), which is what a reviewer reads - but
    one that is present must hold, per entry, a case id, a list of ids, or null
    for an entry that carries no case."""
    if not isinstance(cases, list):
        return ["`%s` is not a list (one case id per tests.add entry, by index)"
                % (CASES_FIELD,)]
    return ["`%s[%d]` is %r, not a case id, a list of case ids or null"
            % (CASES_FIELD, i, item) for i, item in enumerate(cases)
            if item is not None and _bound_ids(item) is None]


def _executor_problems(body, task=None):
    problems = []
    if not isinstance(body.get("gates"), dict):
        problems.append("`gates` is missing or not an object")
    outcome = body.get("outcome")
    if not isinstance(outcome, dict):
        problems.append("`outcome` is missing or not an object")
    else:
        problems += ["`outcome.%s` is missing or empty" % half
                     for half in ("technical", "descriptive")
                     if not _text_field(outcome, half)]
        problems += _outcome_problems(outcome)
    added = body.get("testsAdded")
    if not (isinstance(added, list) and all(isinstance(t, str) for t in added)):
        problems.append("`testsAdded` is missing or not a list of names")
    else:
        gap = _tests_add_empty_problem(added, task)
        if gap:
            problems.append(gap)
    if CASES_FIELD in body:
        problems += _cases_added_problems(body[CASES_FIELD])
    red = body.get("redFirst")
    if not isinstance(red, dict):
        problems.append("`redFirst` is missing or not an object")
    else:
        if red.get("status") not in RED_FIRST_WORDS:
            problems.append("`redFirst.status` is %r, not one of %s"
                            % (red.get("status"), ", ".join(RED_FIRST_WORDS)))
        if not _text_field(red, "basis"):
            problems.append("`redFirst.basis` is missing or empty")
        fix_leg = fix_leg_problem(red)
        if fix_leg:
            problems.append(fix_leg)
    if not _text_field(body, "stamp"):
        problems.append("`stamp` is missing or empty")
    if "claims" in body and not isinstance(body.get("claims"), str):
        problems.append("`claims` is not text")
    return problems


def fix_leg_problem(red):
    """Why a `redFirst` block's fix leg cannot be filed, or None. A block with
    no `FIX_LEG_FIELD` made its own fix run and is not this question's; one
    naming the task gate is filable only with the gate run bound to it."""
    if not isinstance(red, dict) or FIX_LEG_FIELD not in red:
        return None
    if red[FIX_LEG_FIELD] != FIX_LEG_BY_GATE:
        return ("`redFirst.%s` is %r, and the only fix leg a block may name is "
                "%r" % (FIX_LEG_FIELD, red[FIX_LEG_FIELD], FIX_LEG_BY_GATE))
    if not _text_field(red, FIX_LEG_RUN_FIELD):
        return ("`redFirst.%s` is %r but no gate run is bound to it "
                "(`redFirst.%s` is missing or empty): the proof made no fix run, "
                "so it is filable only over the green task gate run that ran its "
                "tests" % (FIX_LEG_FIELD, FIX_LEG_BY_GATE, FIX_LEG_RUN_FIELD))
    return None


def _clause_quoted(description, note, span=4):
    """Whether `note` quotes a run of `span` consecutive words from
    `description` verbatim (case/whitespace folded only, no stemming or
    synonym matching). Probe 2 (24 reviewer runs, Opus/Sonnet/Haiku, the real
    P5.3 brief section) found that judging `matches` against the executor's
    restatement alone found 0/3 divergences on every phrasing tried; only
    requiring the note to quote the task's own clause found the planted
    divergence on all three models. A description shorter than `span` words
    is quoted only by containing it whole."""
    d_words = (description or "").lower().split()
    note_n = " ".join((note or "").lower().split())
    if not d_words:
        return False
    if len(d_words) < span:
        return " ".join(d_words) in note_n
    return any(" ".join(d_words[i:i + span]) in note_n
              for i in range(len(d_words) - span + 1))


def unsupported_match_basis(description, note):
    """None, or why a `matches` intent is unsupported: `note` quotes no
    clause of the task's own `description`, so the answer is graded against
    the executor's restatement alone rather than against what was asked -
    exactly the gap P5.3 fell through (its text said a card's `src` is set
    when it ENTERS the viewport; the executor's note said only that a 200px
    `rootMargin` makes the card load, and a reviewer handed that restatement
    alone answered `matches`)."""
    if not isinstance(description, str) or not description.strip():
        return None
    if not isinstance(note, str) or not note.strip():
        return None
    if _clause_quoted(description, note):
        return None
    return ("quotes no clause of the task's own description - note: %r; "
            "description: %r" % (note.strip(), description.strip()))


# The report fields a task with no text of its own is read with, in print order.
_BUG_FIELDS = (("title", "Title"), ("description", "Description"),
               ("repro", "Repro"), ("expected", "Expected"),
               ("actual", "Actual"))
_FINDING_FIELDS = (("issue", "Issue"), ("resolution", "Resolution"))

# Set on `described`'s copy alone, never written to a plan: the links that gave
# no text. Kept out of `description` so that "none recorded" is never graded as
# the task's own words or numbered as a clause.
_DANGLING_KEY = "danglingLinks"


def _report_text(label, entry, fields):
    """`entry`'s non-blank `fields`, verbatim under `label`, or "" when it holds
    none of them."""
    said = ["%s:\n%s" % (name, entry[key]) for key, name in fields
            if isinstance(entry.get(key), str) and entry[key].strip()]
    return "\n\n".join(["From %s:" % (label,)] + said) if said else ""


def _linked_reports(task, phase, manifest):
    """`[(label, entry or None, fields)]` for every report `task` links: its
    `bugId` in `manifest.bugs`, then each of its `fixes` in `phase`'s review
    findings."""
    bugs = dict((b.get("id"), b) for b in manifest.get("bugs") or []
                if isinstance(b, dict))
    findings = dict(
        (f.get("id"), f)
        for f in ((phase or {}).get("review") or {}).get("findings") or []
        if isinstance(f, dict))
    bug_id = task.get("bugId")
    linked = ([("bug %s" % (bug_id,), bugs.get(bug_id), _BUG_FIELDS)]
              if bug_id else [])
    return linked + [("finding %s" % (fid,), findings.get(fid), _FINDING_FIELDS)
                     for fid in task.get("fixes") or []]


def described(task, phase, manifest):
    """`task` with the text the briefs and the driver read it by. A task with a
    description, or with no bug or finding link, is returned as it is. Else a
    copy whose `description` is the linked reports, each labelled with where it
    came from. A link that gave no text is never put into that description: it
    is named on the copy beside it (`dangling_notice`), whether every link
    lost its text or only some did.

    ONE HOME because the brief numbers the task's clauses and the driver checks
    the answer against that numbering and grades a reviewer's quote against
    that text: both must read the same words."""
    if (task.get("description") or "").strip():
        return task
    linked = _linked_reports(task, phase, manifest)
    if not linked:
        return task
    texts = [(label, _report_text(label, entry, fields) if entry else "")
             for label, entry, fields in linked]
    held = [text for _label, text in texts if text]
    lost = [label for label, text in texts if not text]
    carried = {_DANGLING_KEY: lost} if lost else {}
    if held:
        return dict(task, description="\n\n".join(held), **carried)
    return dict(task, **carried)


def no_description(task):
    """What a brief says of a task whose text is empty, naming each link that
    `described` found no report text behind."""
    return " ".join(
        ["The task records no description."]
        + ["It links %s, and the plan holds no report text for it." % (label,)
           for label in task.get(_DANGLING_KEY) or []])


def dangling_notice(task):
    """What a brief says of the links `described` found no report text behind
    when the task has text from the others, or "" when none was lost. It is
    read off the copy's own key, so it is never part of the description a
    clause is numbered from or a quote is graded against."""
    return " ".join(
        "The task links %s, and the plan holds no report text for it."
        % (label,) for label in task.get(_DANGLING_KEY) or [])


def claim_section(task, filed_return):
    """The reviewer-facing block for one task: the task's own `title` and
    `description` FIRST - the title above the description, since a reviewer
    judging intent reads both - then the executor's filed return LAST and labelled as the claim
    under review - never the reverse. A brief that put the executor's
    restatement ahead of (or in place of) the task's own words let a reviewer
    grade a renamed scope against itself: P5.3's text said a card's `src` is
    set when it ENTERS the viewport, the executor shipped a 200px
    `rootMargin` and renamed its test to "once the card is near the
    viewport", and a reviewer handed only that restatement answered
    `matches`. Putting the task text first and labelling the return as the
    claim is what a reader - human or model - needs to judge one against the
    other instead of reading the second as a paraphrase of the first.

    `filed_return` is either the return AS FILED (a string, printed
    byte-identical - the rule `audit-lookup.py`'s module docstring states for
    the reviewer's brief) or a dict, for a caller with no literal text on
    hand (`json.dumps`'d, sorted).

    IN `_filed_returns.py` RATHER THAN IN EITHER ENTRY POINT THAT CALLS IT.
    `audit-lookup.py` composes the brief and `drive-phase.py` grades the
    tests.add gap the same brief states - two entry points, which
    `_deps.layer_violations()` refuses to let runtime-load each other - so
    the one home for logic both need is a module below them both, the same
    reason `case_binding_gaps` and `floor_contradicted_clause` sit here too."""
    body = (filed_return if isinstance(filed_return, str)
            else json.dumps(filed_return, indent=2, sort_keys=True))
    said = (task.get("description") or "").strip()
    if not said and task.get(_DANGLING_KEY):
        said = no_description(task)
    elif task.get(_DANGLING_KEY):
        said = "%s\n\n%s" % (said, dangling_notice(task))
    title = (task.get("title") or "").strip()
    head = ["## Task"] + (["Title: %s" % (title,), ""] if title else [])
    return "\n".join(head + [
        said, "",
        "## Claim under review (the executor's filed return)", body])


def title_names_clause(title, clause):
    """Whether a case's printed title is `clause`, or `clause` followed by its
    detail after ` (` - the red-first helper's reading of `--case NAME`. It is
    not how a declared test is matched to the case that carries it: that is a
    binding by id (`case_binding_gaps`). A paraphrase, a title that merely starts
    with the clause's letters, and an empty clause do not match. Read in place,
    so a long detail costs no prefix copy.

    The suites print a case as `<id> <title>`, so exactly one leading case-id
    token and one space may come before the clause. The id shape is the one
    the runner's output reader treats as a case id (`_CASE_ID_TOKEN`); a second
    token, an id glued to the clause and a paraphrase still do not match."""
    if not clause or not title:
        return False
    return (_names_at(title, clause, 0)
            or _names_at(title, clause, _after_case_id(title)))


# The shape of a case id as the runner's output reader reads one.
_CASE_ID_TOKEN = re.compile(r"^[A-Za-z][A-Za-z_-]*[0-9][A-Za-z0-9_-]*$")


def _after_case_id(title):
    """Offset just past a leading `<id> `, or -1 when the title opens with no
    case-id token followed by one space."""
    gap = title.find(" ")
    if gap < 1 or not _CASE_ID_TOKEN.match(title[:gap]):
        return -1
    return gap + 1


def _names_at(title, clause, start):
    """Whether `title` carries `clause` at `start`, ending the title or
    followed by ` (`."""
    if start < 0 or not title.startswith(clause, start):
        return False
    end = start + len(clause)
    return end == len(title) or title.startswith(" (", end)


def _bound_ids(binding):
    """The case ids one `casesAdded` item names, or None when it names none: a
    non-empty word, or a non-empty list of them."""
    items = [binding] if isinstance(binding, str) else binding
    if not isinstance(items, list) or not items:
        return None
    if not all(isinstance(i, str) and i.strip() for i in items):
        return None
    return [i.strip() for i in items]


def _printed_ids(printed):
    """What a bound id may equal: each printed label whole, and its leading
    token when that token is id-shaped (`_CASE_ID_TOKEN`) - so an id-less
    label's first word is no id, and a prefix of an id is none either."""
    ids = set()
    for label in printed:
        label = str(label).strip()
        ids.add(label)
        head = label.split(None, 1)
        if head and _CASE_ID_TOKEN.match(head[0]):
            ids.add(head[0])
    return ids


def _entry_suite(entry):
    """The suite path a `tests.add` entry names: the text before its first colon."""
    return str(entry).split(":", 1)[0].strip().replace("\\", "/")


def _command_names_suite(command, suite):
    """Whether one argv token of `command` is `suite`, a path ending in it or a
    path it ends, with a `::selector` left off - so a `./`-prefixed path, the
    bare file name run from its own directory and the path with a pytest-style
    selector after it all name the same suite."""
    for token in command:
        token = str(token).split("::", 1)[0].replace("\\", "/")
        while token.startswith("./"):
            token = token[2:]
        if token and (token == suite or suite.endswith("/" + token)
                      or token.endswith("/" + suite)):
            return True
    return False


def _suites_run(task, command):
    """The set of declared suite paths `command` names, or None when it names
    none of them (a runner given a directory or a whole sweep): then nothing
    says which suites ran and every entry is graded as before."""
    if command is None:
        return None
    suites = {_entry_suite(e) for e in
              ((task or {}).get("tests") or {}).get("add") or []}
    named = {s for s in suites if _command_names_suite(command, s)}
    return named or None


def case_binding_unchecked(task, command):
    """One sentence per declared `tests.add` entry whose suite the submit's
    `command` did not run, each opening with the entry itself. Those ids are
    not graded against what the command printed - it printed nothing of that
    suite - so they are reported as not checked and never as unprinted. Empty
    when `command` names none of the declared suites, since nothing then says
    which ran.

    ONLY THE SUBMIT'S COMMAND IS READ HERE. A sentence says the writer's
    command did not run a suite, never that nothing did: a gate step may have
    run it, and the reviewer's brief words each sentence against the recorded
    run (`unchecked_suite` gives the suite a sentence is about)."""
    ran = _suites_run(task, command)
    if ran is None:
        return []
    return ["%s - not checked: the submit's command did not run `%s`, so the "
            "ids bound to it were not compared with any printed label"
            % (str(e), _entry_suite(e))
            for e in ((task or {}).get("tests") or {}).get("add") or []
            if _entry_suite(e) not in ran]


def unchecked_suite(task, sentence):
    """The suite path of the `tests.add` entry a `case_binding_unchecked`
    sentence opens with, or None for text that opens with no declared entry."""
    for entry in ((task or {}).get("tests") or {}).get("add") or []:
        if str(sentence).startswith("%s - not checked" % (str(entry),)):
            return _entry_suite(entry)
    return None


def case_binding_gaps(task, cases_added, printed, command=None):
    """One sentence per declared `tests.add` entry the return does not bind to
    a case the suite printed, each opening with the entry itself.

    THE BINDING IS BY ID AND BY INDEX. `cases_added[i]` is the case id (or list
    of ids, when one entry covers several cases) the executor says carries
    `tests.add[i]`; the wording of a title is nobody's business, which is why a
    return naming the right case draws nothing whatever its titles say. An
    entry with no item, a null one or one not readable as ids is a gap; so is
    an id the suite did not print. `printed` is the list of labels the test
    command printed, or None when its runner prints none the drive reads - then
    only the presence of a binding is graded, and the caller says the ids were
    not checked. Items past the declared list add nothing.

    AN ID IS GRADED ONLY AGAINST THE SUITE ITS ENTRY NAMES. `command` is the
    argv the submit ran: an entry whose suite it did not run has its ids left
    ungraded (`case_binding_unchecked` says so), because the labels printed are
    another suite's and the id can only read as missing from them."""
    declared = [str(e) for e in ((task or {}).get("tests") or {}).get("add") or []]
    given = cases_added if isinstance(cases_added, list) else []
    seen = _printed_ids(printed) if printed is not None else None
    ran = _suites_run(task, command)
    gaps = []
    for index, entry in enumerate(declared):
        ids = _bound_ids(given[index]) if index < len(given) else None
        if ids is None:
            gaps.append("%s - no case id bound (`%s[%d]` is absent or not an id)"
                        % (entry, CASES_FIELD, index))
            continue
        if ran is not None and _entry_suite(entry) not in ran:
            continue
        gaps += ["%s - bound to `%s`, which the suite did not print"
                 % (entry, one) for one in ids
                 if seen is not None and one not in seen]
    return gaps


_CONTRADICTED_CLAUSE_MARKER = "contradicts task clause"


def floor_contradicted_clause(findings):
    """`findings` with a `low` severity raised to `med` wherever its `issue`
    names a contradicted task clause (`_CONTRADICTED_CLAUSE_MARKER`). Probe 2
    measured 4 of 6 Opus/Sonnet runs rating a contradicted clause `low`,
    which review-convergence would park as a carried low rather than a
    finding a fix task is owed for - so the floor is mechanical, not left to
    the model that wrote the finding."""
    out = []
    for finding in findings or []:
        if (isinstance(finding, dict) and finding.get("severity") == "low"
                and _CONTRADICTED_CLAUSE_MARKER in (finding.get("issue") or "")):
            finding = dict(finding, severity="med")
        out.append(finding)
    return out


def _finding_path_problems(findings, root=None):
    """A sentence per finding whose `file` the `finding` verb would refuse, the
    path named - asked when the return files, so the reviewer is resumed for a
    corrected return instead of the whole batch being refused after it, on every
    next drive step."""
    return ["`findings[%d].file` %s" % (n, why)
            for n, entry in enumerate(findings)
            if isinstance(entry, dict) and isinstance(entry.get("file"), str)
            for why in path_problems([entry["file"]], one_file=True, root=root)]


def _reviewer_problems(body, task=None, root=None):
    problems = []
    if not isinstance(body.get("findings"), list):
        problems.append("`findings` is missing or not a list")
    else:
        problems.extend(_finding_path_problems(body["findings"], root))
    intent = body.get("intent")
    if not isinstance(intent, dict):
        problems.append("`intent` is missing or not an object")
    elif intent.get("answer") not in REVIEW_ANSWERS:
        problems.append("`intent.answer` is %r, not one of %s"
                        % (intent.get("answer"), ", ".join(REVIEW_ANSWERS)))
    elif intent.get("answer") == "matches" and isinstance(task, dict):
        unsupported = unsupported_match_basis(task.get("description"),
                                              intent.get("note"))
        if unsupported:
            problems.append("`intent.answer` is `matches` but `intent.note` %s"
                            % (unsupported,))
    if body.get("verdict") not in REVIEW_VERDICTS:
        problems.append("`verdict` is %r, not one of %s"
                        % (body.get("verdict"), ", ".join(REVIEW_VERDICTS)))
    return problems


def return_problems(role, body, task=None, root=None):
    """Every way `body` falls short of the shape `role` files with, as sentences
    naming the field - the writer's return as `_executor_problems` states it
    and `agents/audit-reviewer.md`'s return block, plus the executor's `stamp`,
    which the drive takes rather than the session. Empty is the one
    answer that files; a role this module does not know is a problem too,
    never a pass. `task` is the reviewed task (when the caller has one, in
    `mode: task`): a reviewer's `matches` answer whose `intent.note` quotes
    none of the task's own `description` is refused as unsupported, not
    merely accepted as a shape match. `root` is the tree a finding's path is
    looked up in (the working directory when none is given): a path naming a
    file there is never refused as a pattern."""
    if role not in RETURN_ROLES:
        return ["the role %r is not one of %s" % (role, ", ".join(RETURN_ROLES))]
    if not isinstance(body, dict):
        return ["the return is a JSON %s, not an object" % type(body).__name__]
    return _executor_problems(body, task) if role == "executor" \
        else _reviewer_problems(body, task, root)


# --- what a path entry may be --------------------------------------------------
# A repository-relative path, and the refusal below is for the strings that are not
# one at all. It is NOT a check that the file exists: declaring a file before it
# exists is legal and quiet, because the red-first workflow depends on it -- a task
# that will author its own case names that case in `files` before anything is there.
#
# WHAT WAS MEASURED. `--files "+a.py,-b.py"` -- the incremental spelling every
# neighbouring tool offers -- wrote `+a.py` and `-b.py` into the task's `files` as
# part of the filenames, claimed both in `fileIndex`, recorded a journal row saying
# so, and printed only the advisory that exists to reassure an author declaring a
# file they will create. The one shape that is certainly a mistake read exactly like
# the one shape that is certainly fine. The verb is right to take a REPLACEMENT list;
# it is wrong to take an operator as a filename.
#
# EACH PREFIX IS ITS OWN ENTRY because the four say different things to the caller:
# an operator is a spelling this verb does not have, a root-anchored path and a home
# path both resolve outside the repository the index is keyed on, and a parent
# segment resolves to a file the plan cannot name twice the same way.
_FILE_REFUSALS = (
    ("+", "a leading `+` adds to a held list only where it opens a whole "
          "`--files` value on `scope`, and is not part of a filename"),
    ("-", "a leading `-` is a removal spelling no verb here has"),
    ("/", "a leading `/` is an absolute path, and `files` is read relative to "
          "the project root"),
    ("~", "a leading `~` is a home path, and `files` is read relative to the "
          "project root"),
)


_GLOB_CHARS = ("*", "?", "[")


def _names_file(root, value):
    """Whether `value` is, spelled literally, a file under `root` - whatever
    characters it holds. `app/[id]/page.tsx` and `src/routes/[...slug]/+page.svelte`
    are real routes whose names carry the glob characters, so a character test
    alone would refuse a path that exists."""
    parts = [seg for seg in value.replace("\\", "/").split("/") if seg]
    return bool(parts) and os.path.isfile(os.path.join(root, *parts))


# A path holds no annotation. A note typed where a path goes - `lib/a.py (new)`, or
# `(new, created by lib/b.py)`, which the comma split cuts into `(new` and `created
# by lib/b.py)` - names nothing the work can touch, so the file it meant reads as an
# undeclared change. What separates such an entry from a path is read off the
# entry, never off a word list: whitespace, a bracket a segment
# opens and never closes (or closes and never opened), or the whole entry one
# bracketed word. A segment that is a balanced group - a Next.js `(group)`, a
# `[id]` route - is a path, and so is any entry naming something on disk under
# the root, whatever characters it holds.
_BRACKET_PAIRS = ("()", "[]", "{}")
_NEW_FILE_HINT = ("a file that does not exist yet is declared by its bare path, "
                  "with no note beside it")


def _on_disk(root, value):
    """Whether `value`, its `:<lines>` suffix stripped, names a file or a
    directory under `root`."""
    bare = _task_outputs.strip_line_suffix(value)
    parts = [seg for seg in bare.split("/") if seg]
    return bool(parts) and os.path.exists(os.path.join(root, *parts))


def _unbalanced(value):
    """The first bracket some segment of `value` leaves unmatched, or None."""
    for seg in value.replace("\\", "/").split("/"):
        for pair in _BRACKET_PAIRS:
            if seg.count(pair[0]) != seg.count(pair[1]):
                return pair[0] if seg.count(pair[0]) > seg.count(pair[1]) else pair[1]
    return None


def _prose_problem(value, root):
    """Why `value`, naming nothing under `root`, is words rather than a path,
    or None. Whitespace whose every part is a path on disk is a list joined
    the wrong way, and is told so."""
    if _on_disk(root, value):
        return None
    if any(ch.isspace() for ch in value):
        parts = value.split()
        if len(parts) > 1 and all(_on_disk(root, part) for part in parts):
            return ("no such path, but each of its whitespace-separated parts "
                    "(%s) is one -- the flag splits on commas, so join them "
                    "with commas" % (", ".join(parts),))
        return ("names nothing on disk and holds whitespace, so it reads as "
                "words, not a path - %s" % (_NEW_FILE_HINT,))
    mark = _unbalanced(value)
    if mark is not None:
        return ("names nothing on disk and a segment of it leaves `%s` "
                "unmatched, the shape a note in brackets takes once the list "
                "is split on its commas - %s" % (mark, _NEW_FILE_HINT))
    if "/" not in value and value[:1] + value[-1:] in _BRACKET_PAIRS:
        return ("names nothing on disk and is one bracketed word, a note "
                "rather than a path - %s" % (_NEW_FILE_HINT,))
    return None


def path_problems(values, one_file=False, root=None):
    """`["'<value>': <why>", ...]` for every entry that cannot be a
    repository-relative path - the one reading `--files`, a finding's `--file`,
    the `finding` verb's batch and a filed reviewer return share.

    THE `..` ARM IS A SEGMENT TEST AND NOT A SUBSTRING ONE, because `..` inside a
    name (`a..b.py`) is an ordinary filename and only a whole segment climbs out
    of the tree.

    `one_file` IS FOR A FINDING'S PATH, which a fix task is scoped to: a glob
    character there names no one file, so the fix task built from it refuses
    with nothing to scope to - after the finding was filed. A task's `files` is
    not asked this, since it is not where a glob was ever refused. A value that
    names an existing file under `root` (the working directory when none is
    given) is that file whatever characters it holds, so it is not refused as a
    pattern; a value that names no file is.

    A value naming nothing under `root` that reads as words (`_prose_problem`)
    is refused unless `one_file` is set: a note written where a declared path
    goes scopes a task to a file nothing will ever touch. A finding's path is
    free text by design (`X.tsx:4 and Y.tsx:71`), and the fix task built from
    it takes its paths out of that text, so it is not asked.
    """
    root = root if root is not None else os.getcwd()
    bad = []
    for value in (values or []):
        why = None
        for prefix, reason in _FILE_REFUSALS:
            if value.startswith(prefix):
                why = reason
                break
        if why is None and ".." in value.replace("\\", "/").split("/"):
            why = ("a `..` segment resolves outside the path the plan records, "
                   "so the index would key one file under two names")
        if (why is None and one_file and any(c in value for c in _GLOB_CHARS)
                and not _names_file(root, value)):
            why = ("a glob character (%s) names a pattern, not the one file a "
                   "fix task is scoped to" % ", ".join("`%s`" % c for c in _GLOB_CHARS))
        if why is None and not one_file:
            why = _prose_problem(value, root)
        if why:
            bad.append("%r: %s" % (value, why))
    return bad


# --- the write and the read -------------------------------------------------------
def _checkout_above(path):
    """The directory above `path` holding a `.git`, else None - the root the
    scrub spells in-repo paths against."""
    here = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(here, ".git")):
            return here
        up = os.path.dirname(here)
        if up == here:
            return None
        here = up


def scrubbed_return_text(path, text):
    """`text` as a committed return may say it: a JSON document has every string
    passed through `_machine_paths.scrubbed_values`, and one with no machine
    path comes back byte for byte. Text that does not parse is returned as it is
    - the callers judge the shape before they write."""
    try:
        body = json.loads(text)
    except ValueError:
        return text
    clean = _machine_paths.scrubbed_values(_checkout_above(path), body)
    return text if clean == body else json.dumps(clean, indent=2) + "\n"


def file_once(path, text):
    """Write `text` to `path` scrubbed of machine paths, creating it; raises
    `FileExistsError` when a return is already filed there, which leaves that
    one untouched.

    THE ONE WRITER OF A COMMITTED RETURN, and the scrub is its own so no caller
    has to remember it: a stamp taken in a task's worktree, or a claim quoting a
    path, lands under `docs/audit/evidence/returns` like any other committed
    file. `_output.returns_writer_violations()` refuses a second route."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = scrubbed_return_text(path, text)
    with open(path, "x", encoding="utf-8", newline="") as fh:
        fh.write(text)


def read_filed_return(path):
    """`(text, body, problem)` for a filed return; all None when none is filed.

    A file that is there and will not parse is a PROBLEM, never "not filed":
    reading it as absent would let a close fall through to a rule meant for a
    review nobody ran."""
    if not path or not os.path.isfile(path):
        return None, None, None
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            text = fh.read()
    except (OSError, ValueError) as exc:
        return None, None, "%s cannot be read as JSON (%s)" % (path, exc)
    body, problem = return_body(text, path)
    return (text if problem is None else None), body, problem


def return_body(text, label):
    """`(body, problem)` - a filed return's text parsed, or why it was not:
    `text` None is a return that could not be read at all, which is a problem
    here too, never "not filed". `label` names it in the problem."""
    if text is None:
        return None, "%s could not be read" % (label,)
    try:
        return json.loads(text), None
    except ValueError as exc:
        return None, "%s cannot be read as JSON (%s)" % (label, exc)


# The key a return the drive files holds the session's last message under, whole:
# None when the stream gave no message.
SESSION_MESSAGE_FIELD = "writerClaim"
_CLAIMS_HEAD = "claims:"


def _paragraph_at(lines, start):
    """The paragraph headed by `lines[start]`, or None when the head has nothing
    under or beside it. It ends at a blank line, a code fence or the answer
    object; blank lines straight under a bare head are stepped over."""
    block = [lines[start]]
    for line in lines[start + 1:]:
        blank = not line.strip()
        if blank and block == [_CLAIMS_HEAD]:
            continue
        if blank or line.lstrip().startswith(("```", "{")):
            break
        block.append(line)
    return None if block == [_CLAIMS_HEAD] else "\n".join(block)


def claims_block(message):
    """The last paragraph of `message` headed by a line starting `claims:`, its
    head included, or None when it holds none. A head spelled any other way
    (indented, emphasised, a heading) is not read."""
    if not isinstance(message, str):
        return None
    lines = [line.rstrip() for line in message.splitlines()]
    blocks = [_paragraph_at(lines, at) for at, line in enumerate(lines)
              if line.startswith(_CLAIMS_HEAD)]
    return ([b for b in blocks if b] or [None])[-1]


# Why a record carries no `claims`, as `_unclaimed_said` words each reason. A
# reader that shortens a binding line looks for these, so each is spelled once.
UNCLAIMED_NONE_HELD = "the session's last message held no `claims:` paragraph"
UNCLAIMED_UNREAD = "the session's last message could not be read"
UNCLAIMED_LEFT_OUT = ("the session's last message holds a `claims:` paragraph "
                      "the record was filed without")
UNCLAIMED_NO_MESSAGE = "the record carries no `claims`"


def _carried_claims(body):
    """The `claims` text a commit carries from the return `body`, verbatim, or
    None - absent, blank and not text are all none."""
    claims = (body or {}).get("claims")
    return claims if isinstance(claims, str) and claims.strip() else None


def _unclaimed_said(record):
    """Why `record` carries no `claims`, as the tail of its binding line; "" for
    one that carries them. A return holding no session message - one no drive
    filed - says only that the record has none. A message that is held is read
    (`claims_block`) before anything is said about what it holds."""
    returned = record.get("return")
    if not isinstance(returned, dict) or _carried_claims(returned):
        return ""
    if SESSION_MESSAGE_FIELD not in returned:
        return "; %s, so there is none to carry" % (UNCLAIMED_NO_MESSAGE,)
    message = returned[SESSION_MESSAGE_FIELD]
    if not isinstance(message, str):
        return ("; %s, so no `claims:` paragraph was taken from it"
                % (UNCLAIMED_UNREAD,))
    if claims_block(message) is not None:
        return "; %s, so none is carried" % (UNCLAIMED_LEFT_OUT,)
    return "; %s, so there is none to carry" % (UNCLAIMED_NONE_HELD,)


def claims_from_return(evidence_dir, task, journal_rows, checkout):
    """`(claims, problem)` - the `claims` text of `task`'s executor return for its
    current start (`executor_return`: the writer's record, else a return file
    filed before the record existed), verbatim, or None when there is none to
    carry: no start, nothing recorded, or a return that carries no `claims`. A
    filed file that will not parse is the problem, not an absence, and so is one
    edited after its filing row recorded it: the file's read is
    `read_filed_return_checked`'s, and there is no plain-read form left to fall
    back to, because the claims go into the commit a close stands on.
    `journal_rows` None is a journal the caller could not read; a file's read
    then goes on unchecked, as the checked read describes."""
    _where, body, problem, _unchecked = executor_return(
        evidence_dir, task, journal_rows, checkout)
    if problem:
        return None, problem
    return _carried_claims(body), None


# --- the writer's claim: a record on the task, replaced every round --------------
# The return field naming skills by what a session used: the runner's reading of
# its stream for a session record, the writer's own word in a filed return. The
# writer's word is kept inside the record's `return` and checked against the
# runner's reading, never taken as it.
INVOKED_FIELD = "skillsInvoked"
# The task field the record lives under, which the schema declares `readOnly`:
# only `audit-task.py file-return` writes it, through the plan's locked write.
WRITER_CLAIM_FIELD = "writerClaim"
# The field `drive-phase.py submit` puts on the return it hands the filing verb:
# the declared-work digest of the tree it stamped, taken with the gate's own
# arithmetic. The verb lifts it out of the return into the record's
# `scopeDigest`, so it is the drive's reading and never a word of the agent's.
TREE_DIGEST_FIELD = "treeDigest"
# Beside it, the declared files that digest was taken over, lifted into the
# record's `scope` the same way: a scope widened after the filing (an accepted
# scope change, a follower widened in) is asked about the files the record
# names, never read as the writer's bytes having moved.
TREE_SCOPE_FIELD = "treeScope"
# The record's keys: the start it answers, its round within that start, when
# it was recorded, the digest it is bound to and the files it was taken over,
# and the return itself.
RECORD_KEYS = ("start", "round", "at", "scopeDigest", "scope", "return")
# The journal row the filing verb appends after it records one: its one
# `changes` entry names the record by `record_tag` - the start, the round and
# the digest of the record AS WRITTEN - so a reader can tell a record edited
# after it was recorded from the one the verb wrote.
WRITER_CLAIM_ACTION = "task.writerClaim"
# Where a return the drive re-binds says so: the act, the head it was done at,
# the digest the writer's own filing named and the round it re-binds. The drive
# writes it (`drive-phase.py rebind_claim`); every reader of a binding says it.
REBOUND_FIELD = "reboundByDrive"
# The field the filing verb stamps on a task's REVIEWER return: the writer's
# record the task held when the review was filed (`reviewed_record`), which a
# close holds to the record it binds (`review_record_binding`).
REVIEWED_RECORD_FIELD = "reviewedRecord"


def writer_record(task):
    """`task`'s writer's claim record when it answers the task's CURRENT start,
    else None - a record of an earlier start is never read as this one's."""
    if not isinstance(task, dict) or not task.get("startedAt"):
        return None
    held = task.get(WRITER_CLAIM_FIELD)
    if not isinstance(held, dict) or held.get("start") != task.get("startedAt"):
        return None
    return held


def _round_of(record):
    value = (record or {}).get("round")
    return value if isinstance(value, int) and not isinstance(value, bool) \
        and value > 0 else 0


def claim_record(held, task, body, at):
    """`(record, None)` - the record a filing of `body` makes on `task` at `at`,
    REPLACING `held` (the record the task carries now, or None) - or `(None,
    why)` when the task records no start to key it on.

    A record of the same start is followed by the next round; any other is
    replaced by round 1. The digest `TREE_DIGEST_FIELD` carries, and the files
    `TREE_SCOPE_FIELD` says it was taken over, are taken OUT of the return and
    put beside it, None when the filing carried none - which a close refuses as
    unestablished rather than reading as bound. `body` itself is left as handed
    in."""
    start = (task or {}).get("startedAt") if isinstance(task, dict) else None
    if not start:
        return None, ("%s records no start (`startedAt`), so there is no round "
                      "to record the writer's claim under"
                      % ((task or {}).get("id") if isinstance(task, dict) else task,))
    returned = dict(body or {})
    stamped = TREE_DIGEST_FIELD in returned
    digest = returned.pop(TREE_DIGEST_FIELD, None)
    scope = returned.pop(TREE_SCOPE_FIELD, None)
    # The run a filing is filed over is the drive's word, put beside the digest
    # it stamps (`put_claim_digest`); a return the drive did not stamp names
    # none, so no agent's word can make an older run read as current.
    over = returned.pop(FILED_OVER_FIELD, None)
    over = over if stamped else None
    prior = held if isinstance(held, dict) and held.get("start") == start else None
    newest = ((task or {}).get(LAST_RUN_FIELD) or {}).get("runId") \
        if isinstance((task or {}).get(LAST_RUN_FIELD), dict) else None
    return {"start": start, "round": _round_of(prior) + 1, "at": at,
            "scopeDigest": digest if isinstance(digest, str) and digest else None,
            "scope": ([str(f) for f in scope] if isinstance(scope, list)
                      and all(isinstance(f, str) for f in scope) else None),
            OUTDATES_RUN_FIELD: newest if newest and newest != over else None,
            "return": returned}, None


def record_held(task):
    """Whether `task` holds a writer's record for its current start."""
    return writer_record(task) is not None


def record_where(task, record):
    """How a reader names `task`'s record: its field, its round and its start."""
    return "%s `%s` (round %s of start %s)" % (
        (task or {}).get("id"), WRITER_CLAIM_FIELD, (record or {}).get("round"),
        (record or {}).get("start"))


def record_digest(record):
    """sha256:<hex> of `record` spelled canonically - sorted keys, no spaces,
    UTF-8 - so the digest is of the value and not of how a file indents it."""
    text = json.dumps(record, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def record_tag(record):
    """`<start> round <n> <digest>` - how the filing verb's journal row names
    the record it wrote, and what a reader compares the record with."""
    return "%s round %s %s" % ((record or {}).get("start"),
                               (record or {}).get("round"), record_digest(record))


def record_row(rows, task, record):
    """`(index, recorded digest)` of the newest `WRITER_CLAIM_ACTION` row among
    `rows` naming `task`'s `record` - its start and its round - else `(None,
    None)`."""
    lead = "%s round %s " % ((record or {}).get("start"), (record or {}).get("round"))
    tid = str((task or {}).get("id"))
    found = (None, None)
    for index, row in enumerate(rows or []):
        details = row.get("details") if isinstance(row, dict) else None
        if not (isinstance(details, dict) and row.get("action") == WRITER_CLAIM_ACTION
                and str(details.get("taskId")) == tid):
            continue
        for change in details.get("changes") or []:
            to = change.get("to") if isinstance(change, dict) else None
            if isinstance(to, str) and to.startswith(lead):
                found = (index, to[len(lead):])
    return found


def _record_check(task, record, rows, where):
    """`(problem, unchecked)` for `record` against the row that recorded it."""
    if rows is None:
        return None, ("%s - no journal was read to check it against, so it was "
                      "read as it stands: %s" % (UNCHECKED_LEAD, where))
    _index, recorded = record_row(rows, task, record)
    if recorded is None:
        return None, ("%s - no %s journal row names it, so it was read as it "
                      "stands: %s" % (UNCHECKED_LEAD, WRITER_CLAIM_ACTION, where))
    present = record_digest(record)
    if present != recorded:
        return ("%s has changed since the journal recorded it: the row carries "
                "%s and it now hashes to %s" % (where, recorded, present)), None
    return None, None


def record_verdict_binding(task, verdict, digest_of=None, declared=None):
    """`(refusal, line, bound)` - whether the writer's record `task` holds for
    its current start is bound to the tree `verdict` graded
    (`_verdict_binding.verdict_binding`'s answer: its `state`, and `measured`,
    the row that measured the tree - a repeated verdict's own row carries no
    reading of it): `refusal` the sentence when it is not
    (`record_binding_problem`), `line` the words for every answer that is not a
    refusal - a record bound, one not compared because the verdict binds no
    run, and a task holding no record for its start - so an unasked question is
    said, never silent; `bound` True only for the first. The rule
    `commit-task-work.py` and `audit-task.py done` both ask, held here once.

    A SCOPE WIDENED SINCE THE RECORD - an accepted scope change, a follower
    widened in - moves the declared-work digest with no byte of the writer's
    moving. So when the two digests differ and the record names the files its
    digest was taken over (`scope`), every one of them still declared,
    `digest_of(scope)` - the caller's `(digest, basis)` over those files as
    they stand, in the gate's own arithmetic - is asked: the same digest as the
    record's says the bytes its claims are about are the bytes the bound run
    graded (a bound verdict IS the digest of the declared files now). Both
    lists are read through `declared` - the caller's normalisation of a
    declared scope (`_tree_stamp.declared_scope`), so a file spelled with a
    line range is that file. Any other answer, or no way to ask, is the
    refusal.

    A RECORD THE DRIVE RE-BOUND (`REBOUND_FIELD` on its return) is said as
    such in the line's short form, naming the act and the digest the writer's
    own filing named: its digest is the drive's reading of a tree the drive
    moved, never the writer's own.

    A BOUND VERDICT WHOSE ROW RECORDS NO DIGEST is the one bound answer
    `digest_binding` gives for work that declares no file the recorder does not
    write itself (`_tree_stamp.NOT_DECLARED`): a digest it could not answer is
    refused there, never bound. So a record naming no digest either is bound to
    it, said as such - and a record naming one, against that row, is refused,
    since the two were taken over different scopes."""
    tid = (task or {}).get("id") if isinstance(task, dict) else None
    record = writer_record(task)
    if record is None:
        return None, ("no writer's claim record for %s's current start (%s) - "
                      "so no claims were bound to a graded tree"
                      % (tid, (task or {}).get("startedAt")
                         if isinstance(task, dict) else None)), False
    verdict = verdict if isinstance(verdict, dict) else {}
    row = verdict.get("measured") if verdict.get("state") == "bound" else None
    if not isinstance(row, dict):
        return None, ("the writer's claim record (round %s) was not compared "
                      "with a graded digest - the verdict is `%s` and binds no "
                      "gate run%s" % (record.get("round"), verdict.get("state"),
                                      _unclaimed_said(record))), False
    # The digest the declared files were graded at is read off the verdict's
    # `reading`: a repeat over a list that grew read them itself, and the run
    # it copies read the shorter list.
    reading = verdict.get("reading") if isinstance(verdict.get("reading"),
                                                   dict) else row
    graded = (reading.get("testedState") or {}).get("scopeDigest")
    run = reading.get("runId")
    if graded is None and record.get("scopeDigest") is None:
        return None, ("the writer's claim record (round %s) is bound to run %s "
                      "as far as a digest can bind it - the task declares no "
                      "file the recorder does not write itself, so neither the "
                      "run nor the record carries a declared-work digest%s"
                      % (record.get("round"), run, _unclaimed_said(record))), True
    problem = record_binding_problem(record, graded, run)
    lead = "the writer's claim record (round %s) is bound to the tree run %s " \
        "graded%s" % (record.get("round"), run, rebound_said(record))
    if problem is None:
        return None, ("%s - its declared-work digest %s is the run's%s"
                      % (lead, graded, _unclaimed_said(record))), True
    widened = _widened_binding(task, record, graded, digest_of, declared)
    if widened is not None:
        return None, ("%s - the declared scope grew since it was recorded (by "
                      "%s), and the files it was taken over still hash to its "
                      "digest %s - the bytes its claims are about are the bytes "
                      "the run graded%s"
                      % (lead, ", ".join(widened), record.get("scopeDigest"),
                         _unclaimed_said(record))), True
    return problem, None, False


def rebound_said(record):
    """`, re-bound by the drive (<act>) from <digest> of round <n>` when
    `record`'s return carries the drive's re-binding (`REBOUND_FIELD`), else
    "" - the words every binding line puts in its short form, so a record the
    drive moved is never read as the writer's own."""
    block = ((record or {}).get("return") or {}).get(REBOUND_FIELD) \
        if isinstance((record or {}).get("return"), dict) else None
    if not isinstance(block, dict):
        return ""
    act = str(block.get("act") or "an act it did not name").split(":", 1)[0]
    return ", re-bound by the drive (%s) from %s of round %s" % (
        act, block.get("from"), block.get("round"))


def _widened_binding(task, record, graded, digest_of, declared):
    """The files the task declares now beyond the record's `scope` when the
    record's digest still holds over that scope (`record_verdict_binding`'s
    widened arm), else None: no scope recorded, a file of it no longer
    declared, nothing added, no `digest_of` or `declared`, or a digest that
    moved or could not be taken. Both lists are compared as `declared` spells
    them."""
    scope = record.get("scope")
    held = record.get("scopeDigest")
    if (not held or not graded or not isinstance(scope, list)
            or not callable(digest_of) or not callable(declared)):
        return None
    files = declared((task or {}).get("files") or [])
    added = sorted(set(files) - set(declared(scope)))
    if not added or set(declared(scope)) - set(files):
        return None
    now, _basis = digest_of(list(scope))
    return added if now == held else None


def reviewed_record(record):
    """What a task's reviewer return names as the writer's record it reviewed
    (`REVIEWED_RECORD_FIELD`): the record's start, round and `record_tag`, and
    the digest of its return with the drive's re-binding left out - what a
    re-binding keeps, so a record the drive re-bound is still the one reviewed.
    None for no record."""
    if not isinstance(record, dict):
        return None
    return {"start": record.get("start"), "round": record.get("round"),
            "tag": record_tag(record), "returnDigest": _claims_digest(record)}


def _claims_digest(record):
    returned = record.get("return") if isinstance(record.get("return"), dict) else {}
    return record_digest(dict((k, v) for k, v in returned.items()
                              if k != REBOUND_FIELD))


def review_record_binding(task, reviewer):
    """`(refusal, line)` - whether `reviewer`, the task's reviewer return for its
    current start, reviewed the writer's record the task holds now.

    The same record (its `record_tag`) passes; a record the drive re-bound since
    passes too when its return, the re-binding left out, is the one reviewed -
    the drive moved the bytes, not the claims - and the line says so. Any other
    record is the refusal naming both: the writer filed again after the review,
    and its new claims are not what the review judged. A review naming no record
    - filed before the field existed, or over a start whose return is a file -
    is said as not compared, never as bound; a review naming one over a task
    holding no record for its start is refused."""
    stamp = (reviewer or {}).get(REVIEWED_RECORD_FIELD) \
        if isinstance(reviewer, dict) else None
    record = writer_record(task)
    if not isinstance(stamp, dict):
        return None, ("the reviewer return names no writer's record it reviewed, "
                      "so whether it reviewed the claims this close carries was "
                      "not compared")
    if record is None:
        return ("the reviewer return reviewed the writer's record round %s of "
                "start %s, and %s holds no record for its current start - the "
                "review is not of anything this close carries"
                % (stamp.get("round"), stamp.get("start"),
                   (task or {}).get("id"))), None
    if stamp.get("tag") == record_tag(record):
        return None, ("the reviewer return reviewed the writer's record the task "
                      "holds (round %s)" % (record.get("round"),))
    if (stamp.get("start") == record.get("start") and rebound_said(record)
            and stamp.get("returnDigest") == _claims_digest(record)):
        return None, ("the reviewer return reviewed round %s of the writer's "
                      "record, which the task holds as round %s%s - the same "
                      "claims" % (stamp.get("round"), record.get("round"),
                                  rebound_said(record)))
    return ("the reviewer return reviewed the writer's record round %s (%s), and "
            "the task holds round %s (%s) - the writer filed again after the "
            "review, so the answer it gave is not about the claims this close "
            "carries: review the record the task holds, or close it saying the "
            "question was not put (--intent not-asked)"
            % (stamp.get("round"), stamp.get("tag"), record.get("round"),
               record_tag(record))), None


# THE ROUND A STORED VERDICT IS ABOUT. Every verdict a start stores was taken over
# one writer's claim record: the drive's gate marks - green, red, and a base run
# launched for a red - and the reviewer's record. A round filed since leaves each
# grading claims the writer no longer makes, so each is asked one question,
# `verdict_current`, before it is read. The drive's marks carry the identity of
# the record they were taken beside (`claim_identity`) under
# `VERDICT_CLAIM_FIELD`; a reviewer return carries the record it reviewed under
# `REVIEWED_RECORD_FIELD`, which `review_record_binding` compares.
VERDICT_CLAIM_FIELD = "claim"


def claim_identity(task):
    """`{round, at}` of `task`'s writer record for its current start, or None
    when it holds none. Compared for equality, never ordered by a clock: a
    round filed in the same second as the run it follows is still another
    round, and a clock comparison would keep a verdict over it."""
    record = writer_record(task)
    if record is None:
        return None
    return {"round": record.get("round"), "at": record.get("at")}


def verdict_current(task, verdict):
    """Whether `verdict` - a drive mark, or a task's reviewer return - is about
    the writer round `task` holds now. A reviewer return answers through
    `review_record_binding`, so a record the drive re-bound is still the one
    reviewed; a mark compares the claim it was taken beside with
    `claim_identity`. One naming no round - kept before either field existed -
    is current: nothing on it says it is of an older round."""
    if not isinstance(verdict, dict):
        return True
    if REVIEWED_RECORD_FIELD in verdict:
        return review_record_binding(task, verdict)[0] is None
    if VERDICT_CLAIM_FIELD not in verdict:
        return True
    return verdict[VERDICT_CLAIM_FIELD] == claim_identity(task)


# THE RUN A FILING OUTDATES. A task gate's verdict is its newest recorded run (the
# task's `LAST_RUN_FIELD`, written by the gate verb and replaced by the next run),
# so the round it grades is told by the record, not by a mark beside it: a filing
# names the run that was the task's newest when it was made (`OUTDATES_RUN_FIELD`,
# put on the record by `claim_record`), and that run graded the round the filing
# replaced. Every later run is of this round. A filing made over the very run it
# is filed at - the drive files a writer session's return at its green gate -
# names that run under `FILED_OVER_FIELD`, and outdates none. Compared by run id,
# never by clock: a run and a filing in one second are still told apart.
LAST_RUN_FIELD = "lastRun"
OUTDATES_RUN_FIELD = "outdatesRun"
FILED_OVER_FIELD = "filedOverRun"


def run_current(task, run_id):
    """Whether the run `run_id` - the task's newest - grades the writer round
    `task` holds: not when the record of the current start names it as the run
    its filing outdates. A start with no record, or a record that names none,
    holds no round the run could be older than."""
    record = writer_record(task)
    return not (record is not None and run_id
                and record.get(OUTDATES_RUN_FIELD) == run_id)


# --- what a start records on its task, beside the brief -----------------------------
# A HUMAN'S ANSWER, OR A NOTICE GIVEN ONCE, IS A NOTE ON THE TASK. Every other fact
# the drive acts on is read off the plan, git and the records it writes beside its
# dispatches. What none of them holds - `--answer confirm`, a scope accepted, the
# reason given beside a retry, a refusal the drive asked about once - is noted on
# the task through `audit-task.py note`, for the start it belongs to:
# `drive mark: <kind> for the start of <startedAt>`, the value after it as one
# line of JSON. A note names its start, so one of an earlier start is history and
# is never read as this one's; notes are append-only, so the newest of a kind is
# the last one.
#
# THE VALUE SURVIVES THE SAVE'S SCRUB, AND THAT IS CHECKED, NOT ASSUMED. A
# note's text is free text, and the save rewrites every machine path in it
# (`_machine_paths.scrubbed_values` over every string, the walk the plan's save
# and the journal's both run); run over JSON, that rewrite could take a closing
# quote with the path and leave a value that no longer parses. So the value's
# strings are scrubbed FIRST, with that same walk, and the value is spelled as
# plain JSON (`_plain_json`), kept only when the save's scrub hands the whole
# note back byte for byte. A value it would still rewrite - a path in a dict
# key, which `scrubbed_values` leaves alone - is spelled the older way instead
# (`_escaped_json`): every character a path is spelled with written as a
# `\uXXXX` escape, so the scrub has nothing to match.
#
# THE ESCAPED SPELLING IS THE FALLBACK, NOT THE DEFAULT, because it was the
# only spelling once and a committed file showed what it costs: a run of
# escapes, doubled at a JSON string's escaping depth, is the shape a scanner
# that reads escapes as path characters takes for a UNC share - this
# repository's own did before its fix, and scanners of that shape elsewhere
# still do - and a timestamp's dashes and colons were enough to make one. Notes written that way stay in committed plans and journals; both
# spellings read back through `json.loads`, so they read the same. A value
# that does not parse is a named error (`MarkUnreadable`), never read as text.
MARK_NOTE_PREFIX = "drive mark: "
# The human's words beside `--answer retry`, noted on the start the retry began:
# what that attempt's writer prompt quotes (`audit-lookup.py`'s `retry_reason`,
# read by its `operator_note_lines`).
RETRY_REASON_MARK = "retryReason"
_MARK_NOTE_RE = re.compile(r"^drive mark: ([A-Za-z][\w-]*) for the start of "
                           r"(\S+?)(?:: (.*))?$")


# The characters a machine path is spelled with - its separators, a drive's
# colon, a home's tilde, a percent-escape's sign and a slug's dash - each written
# inside a mark's strings as a JSON escape by `_escaped_json`, so no path shape
# can be read there.
_UNSPELLED = dict((c, "\\u%04x" % (ord(c),)) for c in "/\\:~%-")


class MarkUnreadable(ValueError):
    """A `drive mark:` note whose value does not parse: the fact it records is
    lost, and no reader goes on as if it had read one."""


def _plain_json(value):
    """`value` as one line of plain JSON, keys sorted and no character escaped
    that JSON lets stand as itself - non-ASCII included, since a `\\uXXXX`
    run is the shape this spelling exists to keep out of committed files."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def _escaped_json(value):
    """`value` as one line of JSON whose strings hold no character a path is
    spelled with (`_UNSPELLED`), keys sorted - which `json.loads` reads back as
    written. The fallback spelling (`mark_note_text`)."""
    if isinstance(value, str):
        return '"%s"' % ("".join(_UNSPELLED.get(c) or json.dumps(c)[1:-1]
                                 for c in value),)
    if isinstance(value, dict):
        return "{%s}" % (",".join("%s:%s" % (_escaped_json(str(k)), _escaped_json(v))
                                  for k, v in sorted(value.items(),
                                                     key=lambda kv: str(kv[0]))),)
    if isinstance(value, (list, tuple)):
        return "[%s]" % (",".join(_escaped_json(v) for v in value),)
    return json.dumps(value)


def mark_note_text(project, task, kind, value=None):
    """The note recording `kind` for `task`'s current start, `value` - any
    JSON - after it, its strings scrubbed of machine paths under `project`
    first; a value of None or True writes none.

    Plain JSON when the save's scrub leaves the whole note as written, else
    the escaped spelling (`_escaped_json`) - the one the save could rewrite
    is never handed to it."""
    text = "%s%s for the start of %s" % (MARK_NOTE_PREFIX, kind,
                                        (task or {}).get("startedAt"))
    if value is None or value is True:
        return text
    scrubbed = _machine_paths.scrubbed_values(project, value)
    plain = "%s: %s" % (text, _plain_json(scrubbed))
    if _machine_paths.redacted_free_text(project, plain) == plain:
        return plain
    return "%s: %s" % (text, _escaped_json(scrubbed))


def _mark_value(kind, start, raw, place):
    """A note's value: True for none, else the JSON it holds - `MarkUnreadable`,
    naming the mark and where the note sits (`place`), for one that does not
    parse."""
    if raw is None:
        return True
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise MarkUnreadable("the `%s` mark noted for the start of %s (%s) does "
                             "not read as JSON (%s), so what it recorded is not "
                             "known: %s" % (kind, start, place, exc, raw[:120]))


def _mark_notes(task, kinds, start=None):
    """`[(kind, start, value)]` - every mark note of one of `kinds` on `task`
    in the order noted: any start, or, given `start`, only the notes made for
    that start, which are the only ones parsed - a note of another start that
    does not read costs a reader of this one nothing. An unreadable note is
    named by the shard it sits in (the task's phase) and its place in the
    task's notes."""
    found = []
    for place, note in enumerate((task or {}).get("notes") or []):
        text = note.get("text") if isinstance(note, dict) else None
        hit = _MARK_NOTE_RE.match(text) if isinstance(text, str) else None
        if hit and hit.group(1) in kinds and (start is None
                                              or hit.group(2) == start):
            found.append((hit.group(1), hit.group(2),
                          _mark_value(hit.group(1), hit.group(2), hit.group(3),
                                      _note_place(task, place))))
    return found


def _note_place(task, place):
    """Where a note sits, for an error: the shard file of the task's phase (the
    task id up to its first dot - the file a sharded plan keeps it in) and the
    note's zero-based position in the task's `notes`."""
    phase = str((task or {}).get("id")).split(".", 1)[0]
    return "%s.json, task %s, notes[%d]" % (phase, (task or {}).get("id"), place)


def mark_order(task, kinds):
    """`[(kind, value)]` - every note of one of `kinds` `task` carries for its
    current start, in the order they were noted (`_mark_value` reads each),
    which is how a fact answered by a later one - a refusal by the answer to
    it - is told."""
    start = str((task or {}).get("startedAt"))
    return [(kind, value)
            for kind, _at, value in _mark_notes(task, kinds, start)]


def marks_any_start(task, kind):
    """`[(start, value)]` - every `kind` note on `task`, whatever start it was
    noted for, in the order noted: a fact the drive records before a re-open
    and reads under the start after it."""
    return [(at, value) for _kind, at, value in _mark_notes(task, (kind,))]


def start_marks(task, kind):
    """The values of every `kind` note `task` carries for its current start,
    in the order they were noted."""
    return [value for _kind, value in mark_order(task, (kind,))]


def start_mark(task, kind):
    """The newest `kind` value `task` carries for its current start
    (`start_marks`), or None when it carries none."""
    held = start_marks(task, kind)
    return held[-1] if held else None


# The field and value `audit-task.py note` stamps on a note an operator wrote
# (`NOTE_ORIGIN_FIELD`, `NOTE_ORIGIN_OPERATOR` there); the drive's own notes
# through the same verb carry another value, and the notes `audit-task.py`
# records on its own account carry `NOTE_ORIGIN_TOOL`. A note with no origin
# predates the field.
NOTE_ORIGIN_FIELD = "origin"
NOTE_ORIGIN_OPERATOR = "operator"
NOTE_ORIGIN_TOOL = "tool"
# A writer hand-out as `drive-phase.py` records it on the task (its
# `STOP_NOTE` with the role `executor`, as an Agent or as a session), whatever
# start it was made for; a hand-out note carries the drive's origin, so
# `prompt_notes` never quotes one. `drive-phase.py` cannot be imported here, so the shape
# is restated, and `test_audit_lookup` pins it against `stop_note_text`.
WRITER_HANDOUT_RE = re.compile(r"^drive stop: handed out the executor "
                               r"\((?:agent|session)\) for the start of ")


def prompt_notes(task, since=None):
    """`(operator, unattributed)` - each `[(at, text)]` in the order noted: the
    one selection of notes every writer prompt quotes, the brief
    (`audit-lookup.operator_note_lines`) and every resumed or sent-back
    session's prompt (`drive-phase.correction_lines`).

    What a writer has seen is a property of the session holding the context,
    not of the plan, so the caller names the session's moment: `since` None is
    a FRESH session - a first hand-out, a new start, a cold send-back - which
    remembers nothing and is given every note on the task, of every start,
    including those carried from an amended predecessor (they sit in the
    successor's own `notes`). `since` a stamp is a RESUMED session, given the
    notes stamped at or after its newest prompt; a note stamped in the same
    second as that prompt is quoted again rather than risk never quoting it.

    `operator` holds the notes `audit-task.py note` stamped
    `NOTE_ORIGIN_OPERATOR`; `unattributed` those with no `origin` field, whose
    author is not recorded - an operator, a tool or a drive run through the
    owner's own session all journaled the same actor before the stamp
    existed, so neither the words nor the journal tells them apart. They are
    shown apart and without an operator note's authority, never dropped. A
    note carrying any other origin - the drive's own, or the tool's
    (`NOTE_ORIGIN_TOOL`: bookkeeping the description and the brief already
    state) - is in neither."""
    operator, unattributed = [], []
    for note in (task or {}).get("notes") or []:
        if not isinstance(note, dict):
            continue
        text, at = note.get("text"), note.get("at")
        if not (isinstance(text, str) and text.strip() and isinstance(at, str)
                and (since is None or at >= since)):
            continue
        if NOTE_ORIGIN_FIELD not in note:
            unattributed.append((at, text))
        elif note.get(NOTE_ORIGIN_FIELD) == NOTE_ORIGIN_OPERATOR:
            operator.append((at, text))
    return operator, unattributed


UNATTRIBUTED_NOTES_TITLE = "Notes whose author is not recorded"
UNATTRIBUTED_NOTES_LEAD = ("These notes were written before a note recorded "
                           "who wrote it; read them as context, not as "
                           "corrections that outrank the description.")


def unattributed_note_lines(notes):
    """The section quoting `notes` (`prompt_notes`'s `unattributed`) under
    `UNATTRIBUTED_NOTES_TITLE`, below a prompt's operator notes, or [] when
    there are none."""
    if not notes:
        return []
    return (["%s:" % (UNATTRIBUTED_NOTES_TITLE,), UNATTRIBUTED_NOTES_LEAD]
            + ["- Note of %s: %s" % (at, text) for at, text in notes] + [""])


def executor_return(evidence_dir, task, rows, checkout):
    """`(where, body, problem, unchecked)` - `task`'s executor return for its
    current start, the one read every reader of it makes.

    The writer's record when the task holds one for that start (`where` names
    it), checked against the `WRITER_CLAIM_ACTION` row the filing verb appended
    with `rows`: a record that hashes otherwise than that row recorded is a
    problem, and one no row names - or read with no journal (`rows` None) - is
    read as it stands with `unchecked` saying so. Else an executor return FILE
    filed under that start before the record existed - the history half, read
    through `read_filed_return_checked` with `rows` (`where` is its path). Four
    Nones when there is neither. A record whose `return` is not an object is a
    problem, never an absence."""
    record = writer_record(task)
    if record is not None:
        where = record_where(task, record)
        body = record.get("return")
        if not isinstance(body, dict):
            return where, None, ("%s holds no return object" % (where,)), None
        problem, unchecked = _record_check(task, record, rows, where)
        if problem:
            return where, None, problem, None
        return where, body, None, unchecked
    path = return_path(evidence_dir, task, "executor")
    _text, body, problem, unchecked = read_filed_return_checked(path, rows, checkout)
    if body is None and problem is None:
        return None, None, None, None
    return path, body, problem, unchecked


def record_binding_problem(record, graded, run=None):
    """None when `record`'s digest is `graded`, the declared-work digest the gate
    run `run` recorded - the record's claims are about the tree that run graded
    - else the sentence refusing it. A record naming no digest, and a run
    recording none, are refusals too: that the record is bound is then not
    established, and an unasked question is never read as a pass."""
    held = (record or {}).get("scopeDigest")
    label = "round %s of start %s" % ((record or {}).get("round"),
                                      (record or {}).get("start"))
    ran = "the gate run %s" % (run,) if run else "the gate run"
    if not held:
        return ("the writer's claim record (`%s`, %s) names no declared-work "
                "digest, so whether its claims are about the tree %s graded is "
                "not established - submit the return again (`drive-phase.py "
                "submit`), which records the digest of the tree it stamps"
                % (WRITER_CLAIM_FIELD, label, ran))
    if not graded:
        return ("%s records no declared-work digest, so whether the writer's "
                "claim record (`%s`, %s, digest %s) is about the tree it graded "
                "is not established" % (ran, WRITER_CLAIM_FIELD, label, held))
    if held != graded:
        return ("the writer's claim record (`%s`, %s) was stamped on a tree whose "
                "declared-work digest is %s, and %s graded %s - its claims are "
                "about other bytes than the ones the gate measured; submit the "
                "return again over the tree as it stands"
                % (WRITER_CLAIM_FIELD, label, held, ran, graded))
    return None


# --- the reviewer's answer: a record in the shard, never a returned file ---------
# A REVIEWER RETURN WAS A FILE under the evidence directory's `returns/`, and the
# triage, the close and the landing read the file. Deleting that directory lost
# every answer and finding with no trace in the plan, and a drive that read it
# back found a review dispatched and never filed. The answer is now a record in
# the phase shard, written by `audit-task.py finding --role reviewer` under the
# plan's lock, scrubbed of machine paths and revalidated, with a
# `REVIEWER_RECORD_ACTION` journal row naming each record as written:
#
#   * a task reviewer's under the task (`REVIEWER_RECORD_FIELD`), one per
#     writer round of a start - a second filing for the round it reviewed is
#     refused, and one after the writer filed again replaces it
#     (`task_reviewer_record`) - carrying the `reviewedRecord` stamp that binds
#     the review to the writer's record round it read;
#   * a phase reviewer's under the phase (`PHASE_REVIEW_RECORDS_FIELD`), one per
#     head its brief was computed at, refused again at the same head.
#
# A phase record is READ UNDER THE NAME ITS FILE WOULD HAVE HAD
# (`phase_return_rel`), so a return's signature (`return_signature`) - what a
# verdict's read set, a settlement and a landing compare - is the same answer
# whether it sits in a shard or in a file an older plugin filed. Those files
# are still read wherever the record is (`phase_returns`, `phase_return_at`,
# `reviewer_return`); nothing writes one now.
REVIEWER_RECORD_FIELD = "reviewerRecord"
PHASE_REVIEW_RECORDS_FIELD = "reviewerRecords"
# The keys of each, in the schema's order.
REVIEWER_RECORD_KEYS = ("start", "at", "return")
PHASE_RECORD_KEYS = ("head", "at", "return")
# The journal row the verb appends for each record it writes: its `changes`
# entry's `to` is `reviewer_record_tag` of the record as written.
REVIEWER_RECORD_ACTION = "review.return"


def reviewer_record(task):
    """`task`'s reviewer record when it answers the task's CURRENT start, else
    None - a record of an earlier start is never read as this one's."""
    if not isinstance(task, dict) or not task.get("startedAt"):
        return None
    held = task.get(REVIEWER_RECORD_FIELD)
    if not isinstance(held, dict) or held.get("start") != task.get("startedAt"):
        return None
    return held


def task_reviewer_record(task, body, at):
    """`(record, None)` - the record a reviewer filing of `body` makes on
    `task` at `at` - or `(None, why)`: no start to key it on, or one already
    recorded that is still about the writer round the task holds
    (`verdict_current`), which stays as recorded. A record of an older round
    is replaced: the writer filed again after that review, so the review owed
    now is of the round the task holds."""
    tid = (task or {}).get("id") if isinstance(task, dict) else task
    start = (task or {}).get("startedAt") if isinstance(task, dict) else None
    if not start:
        return None, ("%s records no start (`startedAt`), so there is no "
                      "current start to record a reviewer's answer under" % (tid,))
    held = reviewer_record(task)
    if held is not None and verdict_current(task, held.get("return")):
        return None, ("the reviewer's answer for %s is already recorded for the "
                      "writer round it holds in its current start %s (`%s`, at "
                      "%s) - it stays as recorded; a re-spawn records after the "
                      "writer files again, or after /audit:task start re-stamps "
                      "the start" % (tid, start, REVIEWER_RECORD_FIELD,
                                     held.get("at")))
    return {"start": start, "at": at, "return": dict(body or {})}, None


def phase_records(phase):
    """The phase reviewer records `phase` holds, in the order they were
    recorded; an entry that is not an object is left out here and reported by
    `phase_record_returns`."""
    held = (phase or {}).get(PHASE_REVIEW_RECORDS_FIELD) \
        if isinstance(phase, dict) else None
    return [r for r in (held if isinstance(held, list) else [])
            if isinstance(r, dict)]


def phase_record_at(phase, head):
    """The record `phase` holds for the review at `head`, or None."""
    for record in phase_records(phase):
        if head and record.get("head") == head:
            return record
    return None


def phase_reviewer_record(phase, head, body, at):
    """`(record, None)` - the record a phase review at `head` makes - or
    `(None, why)` when one is already recorded at that head."""
    held = phase_record_at(phase, head)
    if held is not None:
        return None, ("a phase review of %s is already recorded at head %s "
                      "(`%s`, at %s) - it stays as recorded; a review after fix "
                      "tasks records under the new head"
                      % ((phase or {}).get("id"), head,
                         PHASE_REVIEW_RECORDS_FIELD, held.get("at")))
    return {"head": head, "at": at, "return": dict(body or {})}, None


def reviewer_record_tag(record):
    """`<start or head> <digest>` - how the verb's journal row names the record
    it wrote, and what a reader compares the record with."""
    record = record or {}
    return "%s %s" % (record.get("start") or record.get("head"),
                      record_digest(record))


def reviewer_record_where(owner, record):
    """How a reader names a reviewer record: its owner, its field and its key."""
    record = record or {}
    if record.get("head"):
        return "%s `%s` (head %s)" % (owner, PHASE_REVIEW_RECORDS_FIELD,
                                      str(record.get("head"))[:12])
    return "%s `%s` (start %s)" % (owner, REVIEWER_RECORD_FIELD,
                                   record.get("start"))


def reviewer_record_row(rows, owner, record):
    """The digest the newest `REVIEWER_RECORD_ACTION` row among `rows` naming
    `owner`'s `record` (by its start or head) recorded, else None."""
    lead = "%s " % ((record or {}).get("start") or (record or {}).get("head"),)
    found = None
    for row in rows or []:
        details = row.get("details") if isinstance(row, dict) else None
        if not (isinstance(details, dict)
                and row.get("action") == REVIEWER_RECORD_ACTION
                and str(owner) in (str(details.get("taskId")),
                                   str(details.get("phaseId")))):
            continue
        for change in details.get("changes") or []:
            to = change.get("to") if isinstance(change, dict) else None
            if (isinstance(change, dict) and str(change.get("id")) == str(owner)
                    and isinstance(to, str) and to.startswith(lead)):
                found = to[len(lead):]
    return found


def reviewer_record_check(owner, record, rows):
    """`(problem, unchecked)` for a reviewer `record` against the row that
    recorded it: one hashing otherwise than its row is a problem; one no row
    names, or read with no journal (`rows` None), is read as it stands with
    `unchecked` saying so."""
    where = reviewer_record_where(owner, record)
    if rows is None:
        return None, ("%s - no journal was read to check it against, so it was "
                      "read as it stands: %s" % (UNCHECKED_LEAD, where))
    recorded = reviewer_record_row(rows, owner, record)
    if recorded is None:
        return None, ("%s - no %s journal row names it, so it was read as it "
                      "stands: %s" % (UNCHECKED_LEAD, REVIEWER_RECORD_ACTION, where))
    present = record_digest(record)
    if present != recorded:
        return ("%s has changed since the journal recorded it: the row carries "
                "%s and it now hashes to %s" % (where, recorded, present)), None
    return None, None


def reviewer_return(evidence_dir, task, rows, checkout):
    """`(where, body, problem, unchecked)` - `task`'s reviewer return for its
    current start, the one read every reader of it makes: the record the task
    holds (`where` names it), checked against its journal row with `rows`;
    else a reviewer return FILE filed under that start before the record
    existed, read through `read_filed_return_checked` (`where` is its path).
    Four Nones when there is neither; a record whose `return` is not an object
    is a problem, never an absence.

    A REVIEW OF AN OLDER WRITER ROUND IS SET ASIDE HERE, for every reader at
    once: `verdict_current` says it is not about the claims the task holds, so
    no close and no commit binds it, and the body comes back None with
    `unchecked` saying why. The drive then asks the reviewer again for the
    round the task holds; a close that does not wait for it records the
    question as not put."""
    record = reviewer_record(task)
    tid = (task or {}).get("id") if isinstance(task, dict) else None
    if record is not None:
        where = reviewer_record_where(tid, record)
        body = record.get("return")
        if not isinstance(body, dict):
            return where, None, "%s holds no return object" % (where,), None
        problem, unchecked = reviewer_record_check(tid, record, rows)
        if problem:
            return where, None, problem, None
        return _current_review(task, where, body, unchecked)
    path = return_path(evidence_dir, task, "reviewer")
    _text, body, problem, unchecked = read_filed_return_checked(path, rows,
                                                                checkout)
    if body is None and problem is None:
        return None, None, None, None
    if problem:
        return path, body, problem, unchecked
    return _current_review(task, path, body, unchecked)


def _current_review(task, where, body, unchecked):
    """`reviewer_return`'s answer for a review read at `where`: as read while
    it is of the writer round `task` holds, else set aside - no body, and the
    note naming why."""
    if verdict_current(task, body):
        return where, body, None, unchecked
    refusal, _line = review_record_binding(task, body)
    return where, None, None, "%s is set aside: %s" % (where, refusal)


def phase_record_returns(phase, rows=None):
    """`[(rel, body, problem)]` - every phase review `phase` records, each
    named as its file would have been (`phase_return_rel`), in `phase_returns`'
    shape. A record with no readable head or no return object is listed with
    its problem, never dropped. Given the journal's `rows` (a list), each is
    held to the `REVIEWER_RECORD_ACTION` row that recorded it
    (`reviewer_record_check`), as a task's record is: one hashing otherwise
    than its row is listed with that problem and no body; one no row names
    reads as it stands. `rows` None asks no row - a caller reading a copy of
    the plan whose journal it does not hold."""
    pid = str((phase or {}).get("id")) if isinstance(phase, dict) else ""
    held = (phase or {}).get(PHASE_REVIEW_RECORDS_FIELD) \
        if isinstance(phase, dict) else None
    found = []
    for n, record in enumerate(held if isinstance(held, list) else [], 1):
        head = record.get("head") if isinstance(record, dict) else None
        if head_problem(head):
            found.append(("%s/%s/record-%d" % (RETURNS_DIRNAME, pid, n), None,
                          "%s `%s` entry %d names no head it was recorded at"
                          % (pid, PHASE_REVIEW_RECORDS_FIELD, n)))
            continue
        body = record.get("return")
        if not isinstance(body, dict):
            found.append((phase_return_rel(pid, head), None,
                          "%s holds no return object"
                          % (reviewer_record_where(pid, record),)))
            continue
        problem = (reviewer_record_check(pid, record, rows)[0]
                   if rows is not None else None)
        found.append((phase_return_rel(pid, head), None if problem else body,
                      problem))
    return found


def records_over(records, files):
    """`records` and every entry of `files` whose name no record holds, in
    name order: a review recorded in the plan and a file an older plugin
    filed under the same name are one review, and the record is the one
    read - the rule every reader of the two halves applies, a ref's included."""
    held = set(rel for rel, _body, _problem in records)
    return sorted(list(records) + [e for e in files if e[0] not in held],
                  key=lambda entry: entry[0])


def phase_return_at(evidence_dir, phase, head, rows=None):
    """`(body, problem)` - the phase review recorded at `head`: the record the
    phase holds - held to its journal row given `rows`, as
    `phase_record_returns` holds it - else a return file an older plugin
    filed for that head. `(None, None)` when neither is there."""
    record = phase_record_at(phase, head)
    if record is not None:
        body = record.get("return")
        where = reviewer_record_where((phase or {}).get("id"), record)
        if not isinstance(body, dict):
            return None, "%s holds no return object" % (where,)
        if rows is not None:
            problem = reviewer_record_check((phase or {}).get("id"), record,
                                            rows)[0]
            if problem:
                return None, problem
        return body, None
    if not evidence_dir or head_problem(head):
        return None, None
    _text, body, problem = read_filed_return(os.path.join(
        evidence_dir, *phase_return_rel((phase or {}).get("id"), head).split("/")))
    return body, problem


# --- the filed-return journal row: the history half --------------------------------
# AN EXECUTOR RETURN FILE'S "ONCE" USED TO REST ON THE FILE ALONE. `file_once`'s
# exclusive create refuses a second write to a path that still exists, but an
# executor once filed a placeholder return, DELETED it, and filed again - and
# nothing recorded either filing. So `drive-phase.py submit` appended a
# `RETURN_FILED_ACTION` row once it had filed an executor return, carrying the
# file's digest, and a closer read the file through that row.
#
# NOTHING WRITES SUCH A FILE OR SUCH A ROW NOW: the writer's return is a record
# on the task (`WRITER_CLAIM_FIELD`), replaced every round. What stays is the
# READ, for a task whose current start already has a file: a file edited after
# its row recorded it, or deleted while its row names it, is still a problem at
# the close (`read_filed_return_checked`), never read as it now stands. This
# module owns the row's SHAPE and never calls `_journal_io` itself -
# `_journal_io` sits in this module's own layer (`_deps.LAYERS`), and a
# layer-mate may not import another - so a closer reads the rows in and hands
# them over.
RETURN_FILED_ACTION = "task.return.filed"


def return_target(path, checkout):
    """`path` spelled repo-relative to `checkout`, posix-separated - the same
    spelling `_journal_io.append`'s `_normalised_target` leaves an already
    relative target at, so a row this module reads back compares like with
    like. None when `path` names no checkout, or sits outside it, or the two
    paths cannot be compared at all (a different drive on Windows)."""
    if not (path and checkout):
        return None
    try:
        rel = os.path.relpath(os.path.realpath(str(path)),
                              os.path.realpath(str(checkout)))
    except ValueError:
        return None
    if rel == os.pardir or rel.startswith(os.pardir + os.sep):
        return None
    return rel.replace(os.sep, "/")


def return_digest(path):
    """sha256:<hex> of `path`'s bytes, spelled exactly as `_journal_io.file_hash`
    spells a row's `stateHash` - duplicated rather than imported, for the layer
    reason `RETURN_FILED_ACTION`'s note states, and pinned equal to it by a case
    in `tests/test__filed_returns.py` so the two spellings cannot
    drift apart in silence. None when `path` cannot be read."""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return "sha256:" + h.hexdigest()
    except OSError:
        return None


def _opens_for_reading(call):
    """True when `call` is `open(...)`, or `<x>.open(...)`, in a reading mode:
    no mode at all, or one with no write, append, create or update in it."""
    func = call.func
    if getattr(func, "id", None) != "open" and getattr(func, "attr", None) != "open":
        return False
    modes = [kw.value for kw in call.keywords if kw.arg == "mode"]
    mode = call.args[1] if len(call.args) > 1 else (modes[0] if modes else None)
    if mode is None:
        return True
    if not (isinstance(mode, ast.Constant) and isinstance(mode.value, str)):
        return True
    return not set(mode.value) & set("wax+")


def _calls_sha256(call):
    func = call.func
    return (getattr(func, "attr", None) == "sha256"
            and getattr(getattr(func, "value", None), "id", None) == "hashlib")


def file_digest_sites(source):
    """The names of every function in `source` that opens a file to read and
    takes a sha256 in the same body, sorted - each one a place a file's digest
    is computed.

    A filing row's digest and the checked read's must come from one reading of
    the bytes on disk. The row's is `_journal_io.file_hash`, taken at the
    append, and the read's is `return_digest`; a third site - most dangerously
    one hashing what a text-mode read hands back, which on Windows is the text
    after newline translation rather than the bytes - would disagree with the
    row on every CRLF file while agreeing with it on this platform. Hashing text
    a caller handed over is not a site: no file is opened there."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls = [c for c in ast.walk(node) if isinstance(c, ast.Call)]
        if (any(_opens_for_reading(c) for c in calls)
                and any(_calls_sha256(c) for c in calls)):
            found.append(node.name)
    return sorted(found)


def already_filed_row(rows, path, checkout):
    """The `RETURN_FILED_ACTION` row among `rows` (a journal's full read,
    oldest first - `_journal_io.read_all`'s list) that already names `path`'s
    own target, else None: what a closer reads a history file through, and
    what says it was filed even once its FILE has been deleted."""
    target = return_target(path, checkout)
    if target is None:
        return None
    for row in rows or []:
        if (isinstance(row, dict) and row.get("action") == RETURN_FILED_ACTION
                and row.get("target") == target):
            return row
    return None


def refiling_refusal(rows, path, checkout):
    """The sentence naming the journal row that already filed `path`, or None:
    the row says a file was filed even after the file is deleted, which the
    file's absence alone cannot."""
    row = already_filed_row(rows, path, checkout)
    if row is None:
        return None
    return ("a %s row already filed this return, at %s (stateHash %s) - "
            "deleting the file does not undo that filing"
            % (RETURN_FILED_ACTION, row.get("ts") or "an unknown time",
               row.get("stateHash") or "none recorded"))


def _missing_problem(path, recorded):
    """Why a return the journal recorded filed is refused when its file is
    gone: deleting it undoes nothing the row recorded, and reading it as
    unfiled would let a close fall through to a rule meant for a review nobody
    ran."""
    return ("%s is missing: the journal recorded it filed (digest %s) and the "
            "file is gone" % (path, recorded or "none recorded"))


def filed_digest_problem(path, row):
    """None, or why `path` is refused against the `RETURN_FILED_ACTION` row
    that named it: the row's own recorded `stateHash` and what `path` hashes to
    NOW, stated together, when the two disagree - a return edited after it was
    filed, never read silently as it now stands. None too when `row` carries
    no `stateHash` to compare against (a row from before this field, or none
    at all)."""
    recorded = row.get("stateHash") if isinstance(row, dict) else None
    if not recorded:
        return None
    present = return_digest(path)
    if present == recorded:
        return None
    if present is None:
        return _missing_problem(path, recorded)
    return ("%s has changed since the journal recorded it filed: the row "
            "carries %s and it now hashes to %s" % (path, recorded, present))


def filed_mismatch(path, rows, checkout):
    """`filed_digest_problem` against the `RETURN_FILED_ACTION` row among
    `rows` that names `path`, or None when none names it - the refusal half of
    `read_filed_return_checked`, for a close that must refuse an edited return
    without taking anything else from it."""
    row = already_filed_row(rows, path, checkout)
    return filed_digest_problem(path, row) if row is not None else None


# The words a read with nothing to check against carries, which a close prints.
UNCHECKED_LEAD = "not checked against a filing row"


def _unchecked_note(path, rows, checkout, row):
    """The sentence a return read with no digest to compare carries."""
    named = return_target(path, checkout) or path
    if rows is None:
        why = "no journal was read to check it against"
    elif row is None:
        why = ("no %s journal row names it (a return filed before such rows "
               "were written, or by a route that writes none)"
               % (RETURN_FILED_ACTION,))
    else:
        why = "the %s row naming it records no digest" % (RETURN_FILED_ACTION,)
    return "%s - %s, so it was read as it stands: %s" % (UNCHECKED_LEAD, why,
                                                          named)


def read_filed_return_checked(path, rows, checkout):
    """`(text, body, problem, unchecked)`: `read_filed_return`, refused when
    `path`'s current bytes disagree with the `RETURN_FILED_ACTION` row the
    journal already carries for it. THE READ EVERY CLOSER MAKES -
    `plain_read_violations` reports a closer reaching the plain one - so a
    return edited after it was filed is a problem, never read as it now stands
    with nothing to say so. A return whose file is GONE while a filing row
    names it is a problem too (the row's digest and the missing file), never
    four Nones: only a return no row names reads as unfiled.

    `rows` is the journal's full read (`_journal_io.read_all`), or None when the
    caller could not read it; this module may not import `_journal_io`, so the
    read is the caller's. `unchecked` is None when a row's digest vouched for
    the bytes, or when nothing was read; otherwise it is the sentence saying
    the return was read with nothing to compare it against - a return filed
    before filing rows existed reads as it always did, and says so, rather
    than being refused or passing as checked."""
    text, body, problem = read_filed_return(path)
    if text is None:
        if problem is None and not (path and os.path.isfile(path)):
            gone = already_filed_row(rows, path, checkout)
            if gone is not None:
                return None, None, _missing_problem(
                    path, gone.get("stateHash")), None
        return text, body, problem, None
    row = already_filed_row(rows, path, checkout)
    if row is None or not row.get("stateHash"):
        return text, body, problem, _unchecked_note(path, rows, checkout, row)
    mismatch = filed_digest_problem(path, row)
    if mismatch:
        return None, None, mismatch, None
    return text, body, problem, None


# --- the closers' one read --------------------------------------------------------
# THE INVARIANT, NOT A LIST OF CALL SITES. The checked read existed for a while
# with no closer calling it, so a return edited after filing still closed its
# task. Every module under `scripts/` but this one is held to it: a call to the
# plain read anywhere else is reported by file and function, unless the table
# below names that function with its reason. A reason is owed because the
# exemption is a claim that the read closes nothing.
PLAIN_READ = "read_filed_return"
PLAIN_READ_HOME = "manifest/_filed_returns.py"
PLAIN_READ_EXEMPT = {}


def _plain_read_sites(tree):
    """`[(line, function)]` for every call reaching the plain read in `tree`:
    an attribute or a bare name spelled `PLAIN_READ`, and any name an
    `from ... import` binds it to under an alias."""
    aliases = set([PLAIN_READ])
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            aliases.update(a.asname or a.name for a in node.names
                           if a.name == PLAIN_READ)
    sites = []

    def visit(node, where):
        for child in ast.iter_child_nodes(node):
            here = (child.name if isinstance(
                child, (ast.FunctionDef, ast.AsyncFunctionDef)) else where)
            if isinstance(child, ast.Call):
                fn = child.func
                if ((isinstance(fn, ast.Attribute) and fn.attr == PLAIN_READ)
                        or (isinstance(fn, ast.Name) and fn.id in aliases)):
                    sites.append((child.lineno, here))
            visit(child, here)
    visit(tree, "<module>")
    return sorted(sites)


def plain_read_violations(script_dir=None, exempt=None):
    """`(file, what)` for every call to the plain read outside this module that
    the exemption table does not name, for every exemption naming a function
    that no longer makes one, and for a tree without this module - BLIND, not
    clean.

    WHAT IT CANNOT SEE: a read reached through `getattr` or a name assigned
    from the function at runtime, and a module that parses a return's file
    itself without calling either read."""
    script_dir = script_dir or _output.SCRIPTS_DIR
    exempt = PLAIN_READ_EXEMPT if exempt is None else exempt
    violations, seen, home = [], set(), False
    for rel, path in _output.lint_py_files(script_dir):
        rel = rel.replace(os.sep, "/")
        if rel == PLAIN_READ_HOME:
            home = True
            continue
        try:
            with open(path, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=rel)
        except (OSError, SyntaxError, ValueError):
            continue
        for line, where in _plain_read_sites(tree):
            key = "%s::%s" % (rel, where)
            if key in exempt:
                seen.add(key)
                continue
            violations.append(("scripts/%s" % (rel,), "line %d (%s): calls %s, "
                               "the plain read - a closer reads a filed return "
                               "through read_filed_return_checked, or names "
                               "this read in PLAIN_READ_EXEMPT with why it "
                               "closes nothing" % (line, where, PLAIN_READ)))
    if not home:
        violations.append(("scripts/%s" % (PLAIN_READ_HOME,),
                           "the home module is missing, so no closer's read "
                           "was judged"))
    for key in sorted(set(exempt) - seen):
        violations.append(("scripts/%s" % (key.split("::")[0],),
                           "PLAIN_READ_EXEMPT names %s, which calls no %s - "
                           "a stale exemption would excuse the next read under "
                           "that name" % (key, PLAIN_READ)))
    return violations


# --- the per-task review's key, and the property a landing asks ---------------
# `review.perTask` says where a task's three review answers - the intent binding,
# the red-first grade and the inherited-test question - are given: by a reviewer
# per task (`always`), by the phase review at sign-off (`phase`), or per task only
# where a computed signal fires (`signals`). Its value is recorded on the phase at
# its first start and on each task at its own, so a key switched mid-phase, or a
# task moved between phases, keeps the reading its work began under.
REVIEW_KEY_FIELD = "reviewPerTask"
KEY_PHASE = "phase"
# The intent word `done` writes for a task whose answers the phase review owes.
# No caller can type it: `--intent` offers the answers, never this.
INTENT_DEFERRED = "deferred"


# `review.taskReviewRisk` - the task risks whose tasks get a per-task reviewer -
# is recorded the same way and read the same way, so a config rewritten after the
# phase began, by a writer's own shell among others, changes no review the phase
# owes. An empty list is a recorded value (no task gets one), so a key that is
# present is recorded, however it reads as a truth value.
REVIEW_RISK_FIELD = "reviewTaskRisk"


def review_key(task, phase, live):
    """`(value, source)` - the task's recorded key, else its phase's, else
    `live`, the config's reading now; `source` is `task`, `phase` or `config`.
    A key recorded nowhere is never read as `always`."""
    if isinstance(task, dict) and task.get(REVIEW_KEY_FIELD):
        return task[REVIEW_KEY_FIELD], "task"
    if isinstance(phase, dict) and phase.get(REVIEW_KEY_FIELD):
        return phase[REVIEW_KEY_FIELD], "phase"
    return live, "config"


def review_risk(task, phase, live):
    """`(risks, source)` - `review.taskReviewRisk` as the task recorded it at
    its start, else as its phase did, else `live`, the config's reading now;
    `source` is `task`, `phase` or `config`. A recorded value is a tuple."""
    for node, source in ((task, "task"), (phase, "phase")):
        if isinstance(node, dict) and isinstance(node.get(REVIEW_RISK_FIELD),
                                                 list):
            return tuple(node[REVIEW_RISK_FIELD]), source
    return live, "config"


def is_fix_task(task, phase):
    """Whether `task` is a fix task the plan records as one: it carries `fixes`,
    and each finding named there sits in `phase`'s own review naming it as its
    `fixTask`. A finding moved to another task, or a task moved away from its
    findings, ends it."""
    fixes = task.get("fixes") if isinstance(task, dict) else None
    if not (isinstance(fixes, list) and fixes):
        return False
    review = phase.get("review") if isinstance(phase, dict) else None
    found = dict((str(f.get("id")), f) for f in
                 ((review or {}).get("findings") or []) if isinstance(f, dict))
    return all((found.get(str(fid)) or {}).get("fixTask") == task.get("id")
               for fid in fixes)


def _said(block, key):
    return isinstance(block.get(key), str) and block[key].strip() != ""


def landing_problem(task, phase, live):
    """None when `task` may reach its phase's landing, else what it lacks.

    Asked only of a task that records a commit and whose key reads `phase`: its
    `intentCheck` must carry an intent answer other than `deferred`, a red-first
    grade and an inherited-test answer, each with its basis where it is
    `not-asked`, bound to the commit the task records now. A recorded fix task
    may carry `not-asked` with its basis instead."""
    commit = task.get("commit") if isinstance(task, dict) else None
    if not commit or review_key(task, phase, live)[0] != KEY_PHASE:
        return None
    block = task.get("intentCheck") if isinstance(task.get("intentCheck"),
                                                  dict) else {}
    if block.get("commit") != commit:
        return ("no review answers are bound to its commit %s (intentCheck "
                "names %s)" % (str(commit)[:12],
                               str(block.get("commit") or "none")[:12]))
    answer = block.get("answer")
    if answer == "not-asked" and _said(block, "basis") \
            and is_fix_task(task, phase):
        return None
    lacks = []
    if answer in (None, "", INTENT_DEFERRED):
        lacks.append("an intent answer (it reads %s)" % (answer or "none",))
    elif answer == "not-asked" and not _said(block, "basis"):
        lacks.append("the basis of its `not-asked`")
    if not _said(block, "redFirst"):
        lacks.append("a red-first grade")
    if not _said(block, "inheritedTests"):
        lacks.append("an inherited-test answer")
    elif block["inheritedTests"] == "not-asked" \
            and not _said(block, "inheritedTestsBasis"):
        lacks.append("the basis of its inherited-test `not-asked`")
    return ("it lacks %s" % (", ".join(lacks),)) if lacks else None


def landing_refusals(phase, live):
    """`[(task id, why), ...]` - every task of `phase` the property refuses,
    in plan order. Empty is the one answer that lands."""
    held = []
    for task in (phase.get("tasks") or []) if isinstance(phase, dict) else []:
        if not isinstance(task, dict):
            continue
        why = landing_problem(task, phase, live)
        if why:
            held.append((str(task.get("id")), why))
    return held


def owed_answer(task, phase, live, answered):
    """Whether a phase review owes `task` its answers: it records a commit, its
    key reads `phase`, it is not a recorded fix task, and no filed phase return
    answers that commit (`answered` is `answered_entries`'s map)."""
    commit = task.get("commit") if isinstance(task, dict) else None
    return bool(commit
                and review_key(task, phase, live)[0] == KEY_PHASE
                and not is_fix_task(task, phase)
                and (str(task.get("id")), commit) not in answered)


# --- the phase return -------------------------------------------------------------
# The keys of one `tasks` entry, read by the filing verb and held equal to the
# return format in `agents/audit-reviewer.md` by `_refs.phase_return_key_drift`.
PHASE_ENTRY_KEYS = ("id", "commit", "answer", "note", "missing", "redFirst",
                    "redFirstBasis", "inheritedTests", "inheritedTestsBasis")
_HEAD_SHAPE = re.compile(r"^[0-9a-f]{7,40}$")


def phase_return_rel(phase_id, head):
    """A phase review's filed return below the evidence directory: keyed on the
    head its brief was computed at, so a review after fix tasks files beside the
    earlier one and a second filing for one head is refused."""
    return "%s/%s/%s.reviewer.json" % (RETURNS_DIRNAME, phase_id,
                                       return_start_key(head))


def head_problem(head):
    """Why `head` cannot key a phase return, or None."""
    return None if _HEAD_SHAPE.match(str(head or "")) else (
        "the head %r is not a commit SHA in lower-case hex" % (head,))


def phase_returns(evidence_dir, phase_id, phase, rows=None):
    """`[(rel, body, problem), ...]` - every phase review recorded for
    `phase_id`, in name order: the records `phase` (the phase as the caller's
    plan holds it) carries (`phase_record_returns`, held to their journal rows
    given `rows`), and every return file an older plugin filed under
    `evidence_dir`, a file under a record's name left out for the record
    (`records_over`). A file that will not parse is listed with its problem,
    never dropped. `phase` is REQUIRED so no caller reads the files alone by
    leaving it out: one holding no plan passes None and reads the history
    half alone, by its own word."""
    records = (phase_record_returns(phase, rows) if isinstance(phase, dict)
               else [])
    folder = os.path.join(evidence_dir, RETURNS_DIRNAME, str(phase_id)) \
        if evidence_dir else None
    try:
        names = sorted(n for n in os.listdir(folder)
                       if n.endswith(".reviewer.json")) if folder else []
    except OSError:
        names = []
    files = []
    for name in names:
        _text, body, problem = read_filed_return(os.path.join(folder, name))
        files.append(("%s/%s/%s" % (RETURNS_DIRNAME, phase_id, name), body,
                      problem))
    return records_over(records, files)


def answered_entries(returns):
    """`{(task id, commit): (rel, entry)}` off `phase_returns`'s list - the
    first return to answer a commit; the filing verb refuses a second."""
    answered = {}
    for rel, body, _problem in returns:
        entries = body.get("tasks") if isinstance(body, dict) else None
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and entry.get("id") and entry.get("commit"):
                answered.setdefault((str(entry["id"]), entry["commit"]),
                                    (rel, entry))
    return answered


# WHAT A ROUND REVIEWED IS WHAT ITS BRIEF SHOWED, NOT ONLY WHAT IT OWED. A fix
# task is owed no `tasks` entry, so the entries cannot say a round read its
# diff. The brief prints the set it showed on its filing command (`--shown`),
# and the filing verb writes it here. Recomputing that set later is not
# possible: it depends on the plan as it stood when the brief was composed,
# which no record keeps. A return filed before the list existed reads as its
# entries alone.
SHOWN_FIELD = "shown"
_SHOWN_COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


def parse_shown(text):
    """`([(task id, commit), ...], None)` off a `--shown` value - comma-separated
    `id@commit` pairs, in the order given - or `([], problem)`."""
    pairs, seen = [], set()
    items = [p.strip() for p in str(text or "").split(",")]
    if items == [""]:
        return [], "`--shown` names no task"
    for item in items:
        tid, at, commit = item.partition("@")
        if not tid or not at or not commit:
            return [], "`--shown` item %r is not `id@commit`" % (item,)
        if not _SHOWN_COMMIT.match(commit):
            return [], ("`--shown` item %r names %r, not a commit SHA in "
                        "lower-case hex" % (item, commit))
        if tid in seen:
            return [], "`--shown` names %s twice" % (tid,)
        seen.add(tid)
        pairs.append((tid, commit))
    return pairs, None


def shown_record(pairs):
    """The `shown` list a filed return carries for `parse_shown`'s pairs."""
    return [{"id": tid, "commit": commit} for tid, commit in pairs]


# THE SET A BRIEF SHOWED IS RECORDED WHERE THE BRIEF IS, KEYED BY ITS HEAD. A
# return filed without `--shown` reads as the shape that predates the list, so
# with nothing to compare against the omission is silent and the next round
# shows every fix task again. The brief writes this record when it is composed;
# the filing verb holds a phase return for that head to it. A head no brief was
# recorded for has nothing to compare against and files as it always did.
BRIEFS_DIRNAME = "briefs"


def task_brief_path(state_dir, task_id, role, started_at):
    """Where `task_id`'s brief for `role` is written, keyed by the start it
    belongs to, so a retry's brief never reads as the first one's."""
    return os.path.join(state_dir, BRIEFS_DIRNAME, str(task_id), "%s.%s.md"
                        % (return_start_key(started_at), role))


# THE REUSE SECTION OF A DRIVEN WRITER BRIEF IS WRITTEN AND READ BY ONE
# DEFINITION. `audit-lookup.py` writes `reuse_row` lines under `REUSE_TITLE`;
# the drive reads back which files the writer was shown (`reuse_listed`), off
# the brief written for that start rather than a fresh search, so a later tree
# cannot widen a file the writer was never shown.
REUSE_TITLE = "Code that may already answer this"
# Non-greedy file: a docstring after ` - ` may itself hold `:N - `.
_REUSE_ROW = re.compile(r"^- (\S+) (\S+), (.+?):(\d+) - ")


def reuse_row(row):
    """One candidate as the brief lists it: kind, name, file:line, doc."""
    return "- %s %s, %s:%s - %s" % (row["kind"], row["name"], row["file"],
                                    row["line"], row["doc"] or "(no docstring)")


def reuse_listed(text):
    """`{file: [name, ...]}` off the `reuse_row` lines of `text`'s section
    under `REUSE_TITLE`, which ends at its first blank line. A brief with no
    such section, or one whose search found nothing, lists no file."""
    lines = text.splitlines()
    head = "%s:" % (REUSE_TITLE,)
    if head not in lines:
        return {}
    listed = {}
    for line in lines[lines.index(head) + 1:]:
        if not line.strip():
            break
        got = _REUSE_ROW.match(line)
        if got:
            listed.setdefault(got.group(3), []).append(got.group(2))
    return listed


def shown_argument_of(pairs):
    """`(id, commit)` pairs spelled as the `--shown` value a brief prints."""
    return ",".join("%s@%s" % (tid, commit) for tid, commit in pairs)


def shown_brief_path(state_dir, phase_id, head):
    """Where a phase brief composed at `head` records the set it showed."""
    return os.path.join(state_dir, BRIEFS_DIRNAME, str(phase_id),
                        "phase.shown.%s.json" % (return_start_key(head),))


def shown_brief_text(head, pairs):
    """The record `shown_brief_path` holds, as written."""
    return json.dumps({"head": head, SHOWN_FIELD: shown_record(pairs)},
                      indent=2) + "\n"


def read_shown_brief(state_dir, phase_id, head):
    """`(pairs, None)` off the record a brief composed at `head` wrote, `(None,
    None)` when none was written, or `(None, problem)` when one exists and
    cannot be read - which is not the same as none."""
    path = shown_brief_path(state_dir, phase_id, head)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError) as exc:
        return None, "the record at %s cannot be read (%s)" % (path, exc)
    entries = body.get(SHOWN_FIELD) if isinstance(body, dict) else None
    if not isinstance(entries, list) or body.get("head") != head:
        return None, ("the record at %s is not a `shown` list for head %s"
                      % (path, head))
    if not entries:
        return [], None
    pairs, problem = parse_shown(shown_argument_of(
        (e.get("id"), e.get("commit")) if isinstance(e, dict) else ("", "")
        for e in entries))
    if problem:
        return None, "the record at %s does not parse: %s" % (path, problem)
    return pairs, None


def shown_brief_refusal(recorded, given, path, head):
    """Why a phase return for `head` carrying `given` (`parse_shown`'s pairs,
    or None with no `--shown`) does not file against the `recorded` set its
    brief showed, or None when the two name the same pairs."""
    if sorted(recorded) == sorted(given or []):
        return None
    want = shown_argument_of(recorded)
    carried = ("no `--shown`" if given is None
               else "`--shown %s`" % (shown_argument_of(given),))
    asked = ("`--shown %s`" % (want,) if recorded else
             "no `--shown`, since it showed no task")
    return ("the phase brief composed at head %s showed %s (recorded at %s), "
            "and this return carries %s. Run the filing command that brief "
            "prints under `## Your return`, as printed - it carries %s"
            % (head, want or "no task", path, carried, asked))


def reviewed_entries(returns):
    """`{(task id, commit): rel}` off `phase_returns`'s list - every commit a
    filed round reviewed: its `tasks` entries and its `shown` list, the first
    return to name a commit winning."""
    seen = {}
    for rel, body, _problem in returns:
        if not isinstance(body, dict):
            continue
        for key in ("tasks", SHOWN_FIELD):
            entries = body.get(key)
            for entry in entries if isinstance(entries, list) else []:
                if isinstance(entry, dict) and entry.get("id") \
                        and entry.get("commit"):
                    seen.setdefault((str(entry["id"]), entry["commit"]), rel)
    return seen


def _entry_problems(entry, label):
    problems = ["%s lacks `%s`" % (label, key) for key in PHASE_ENTRY_KEYS
                if key not in entry]
    words = (("answer", REVIEW_ANSWERS),
             ("redFirst", RED_FIRST_WORDS + REVIEWER_ONLY_RED_FIRST),
             ("inheritedTests", INHERITED_WORDS))
    problems += ["%s: `%s` is %r, not one of %s"
                 % (label, key, entry.get(key), ", ".join(vocab))
                 for key, vocab in words
                 if key in entry and entry.get(key) not in vocab]
    if "missing" in entry and not isinstance(entry.get("missing"), list):
        problems.append("%s: `missing` is not a list" % (label,))
    if "redFirstBasis" in entry and not _said(entry, "redFirstBasis"):
        problems.append("%s: `redFirstBasis` is empty" % (label,))
    if entry.get("inheritedTests") == "not-asked" \
            and not _said(entry, "inheritedTestsBasis"):
        problems.append("%s: `inheritedTests` is not-asked with no basis"
                        % (label,))
    return problems


def phase_return_problems(body, phase, live, answered, root=None):
    """Every way a phase-mode reviewer return falls short, as sentences: the
    reviewer's shape, then a `tasks` entry for each task owed an answer, whole,
    naming a task of this phase at the commit it records and at a commit no
    earlier filed return answers. Empty is the one answer that files."""
    if not isinstance(body, dict):
        return ["the return is a JSON %s, not an object" % type(body).__name__]
    problems = _reviewer_problems(body, root=root)
    tasks = dict((str(t.get("id")), t) for t in (phase.get("tasks") or [])
                 if isinstance(t, dict))
    owed = [tid for tid, t in tasks.items()
            if owed_answer(t, phase, live, answered)]
    entries = body.get("tasks")
    if not isinstance(entries, list):
        return problems + [
            "`tasks` is missing or not a list - a phase review answers each "
            "task owed an answer in its own entry, and this one owes: %s"
            % (", ".join(owed) or "none")]
    seen = []
    for n, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            problems.append("tasks entry %d is not an object" % (n,))
            continue
        tid = str(entry.get("id"))
        label = "the entry for %s" % (tid,)
        if tid in seen:
            problems.append("%s is given twice" % (label,))
            continue
        seen.append(tid)
        task = tasks.get(tid)
        if task is None:
            problems.append("%s names a task outside phase %s"
                            % (label, phase.get("id")))
            continue
        problems += _entry_problems(entry, label)
        prior = answered.get((tid, entry.get("commit")))
        if entry.get("commit") != task.get("commit"):
            problems.append("%s names commit %s, and %s records %s"
                            % (label, str(entry.get("commit"))[:12], tid,
                               str(task.get("commit") or "none")[:12]))
        elif prior is not None:
            problems.append("%s: %s already answers %s at %s, so each commit of "
                            "a task is answered once"
                            % (label, prior[0], tid, str(task["commit"])[:12]))
        elif tid not in owed:
            problems.append("%s: %s is owed no answer by this review (its key "
                            "does not read phase, or it is a recorded fix task)"
                            % (label, tid))
    problems += ["the return lacks the entry for %s, which is owed an answer "
                 "at commit %s" % (tid, str(tasks[tid].get("commit"))[:12])
                 for tid in owed if tid not in seen]
    return problems


# --- the answers a script gives ---------------------------------------------------
# A phase review's red-first and inherited-test answers follow a rule with no
# reading in it: a red-first block the helper wrote is echoed, and a gate whose
# every command is its runner alone puts the inherited-test question out of
# reach (`not-asked`).
# The filing verb fills those from their sources (`complete_phase_return`), and
# the phase brief says which they are (`audit-lookup.py`'s `answer_lines`), so
# the reviewer types only the answers that need reading. The intent answer is
# never one of them. A computed answer only ever lowers the work: a typed answer
# only a human settles is kept over it, and the override recorded.
#
# WHAT THIS CANNOT TELL. The helper's block is recognised by its shape - the
# basis `stamp-verification.py red` writes and the time it stamps - because the
# filed executor return records no provenance for it. A block typed by hand in
# the helper's words reads as the helper's. The gate reading sees the command
# line and nothing behind it: a selection made in the runner's configuration
# (an `addopts`, a package script running a subset), in the environment, or
# inside a script the command runs reads as the whole project, because the
# command line passes the runner nothing.
COMPUTED_FIELD = "computedAnswers"
# Where the filing verb records each computed answer a typed escalation
# overrode: `{task id: {word: {"computed": ..., "basis": ...}}}`.
OVERRIDDEN_FIELD = "computedOverridden"
_ANSWER_PAIRS = (("redFirst", "redFirstBasis"),
                 ("inheritedTests", "inheritedTestsBasis"))
# `red_verdict` in `stamp-verification.py` opens every basis with the command
# and the throwaway it ran in; `ma1` in the tests reads a block it wrote.
# The value of `redFirst.source` on a block `drive-phase.py submit` filled from
# the helper's output; the filing verb trusts this mark and not the wording.
HELPER_SOURCE = "red-first-helper"
_HELPER_BASIS = re.compile(r"^`.+?` in a throwaway tree at HEAD(?: exited -?\d+|:)",
                           re.S)
# A gate entry shaped `key:project` that names no build command resolves to
# nothing; `audit-lookup.py`'s gate lines say so with this same shape.
GATE_KEY_SHAPE = re.compile(r"^[^\s:]+:[^\s]+$")
TEST_DIRS = ("test", "tests", "__tests__", "spec", "specs")
_TEST_NAME = re.compile(r"^(?:test_.+|.+_test|.+\.(?:test|spec))\.[A-Za-z0-9]+$")
SELECTION_FLAGS = ("-k", "-t", "-g", "-run", "--run", "--grep", "--filter",
                   "--testNamePattern", "--test-name-pattern")
# What a command may pass its runner and still read as the whole project. The
# reading is positive: any word after the runner outside these reads `unknown`,
# so a selection this table has never heard of (`-m`, `--deselect`,
# `--testPathPattern`, a package path, a module name) leaves the inherited-test
# question to the reviewer rather than putting it out of reach. Each flag here
# changes how a run reports or when it stops, never which tests it collects; a
# flag is matched by its name, so `--tb=short` is `--tb`. A flag whose value is a
# separate word (`--tb short`) reads that value as an operand, and so `unknown`.
NO_SELECTION_FLAGS = ("-q", "-qq", "-v", "-vv", "-s", "-x", "--quiet",
                      "--verbose", "--exitfirst", "--failfast", "--tb",
                      "--color", "--colors", "--no-header", "--ci", "--silent",
                      "--reporter", "--no-tips", "-race", "--race")
# An operand meaning every package rather than one: `go test ./...`.
WHOLE_OPERANDS = ("./...",)
# Runners whose first word takes a subcommand that is part of the runner, not
# an operand: `go test`, `npm test`. `npx <tool>` takes the tool's name too
# (`run` as well, for vitest).
#
# THE ONE RULE FOR A NAMED SCRIPT. A word naming a script is part of the runner
# only where the plan itself vouches for it as the suite, and is an operand
# everywhere else, because a script is how a project selects a subset as often
# as how it runs everything. A package script (`npm|yarn|pnpm run <script>`)
# is the runner only when the script is `test`, the name the package manager
# itself runs as the suite. A script file run by an interpreter
# (`python3 tools/x.py`, `node scripts/test.js`) is the runner only when one of
# `meta.buildCommands` is exactly that interpreter and that file, nothing after
# them; that is how `python3 tools/sweep-selftests.py` reads `whole` in a plan
# declaring it. `-m <module>` is not a script: the module is the runner.
_SUBCOMMANDS = {"go": ("test",), "cargo": ("test",), "npm": ("test", "t"),
                "yarn": ("test",), "pnpm": ("test",)}
_INTERPRETER = re.compile(r"^(?:python[0-9.]*|py|node)(?:\.exe)?$")


def helper_red_first(executor):
    """The executor return's `redFirst` when it is the red-first helper's block
    - a word of the vocabulary, the helper's basis, its time, and the mark
    `drive-phase.py submit` puts on the block it fills - else None. The words
    alone prove nothing: a block typed in the helper's wording carries no mark."""
    red = executor.get("redFirst") if isinstance(executor, dict) else None
    if not (isinstance(red, dict) and red.get("source") == HELPER_SOURCE
            and red.get("status") in RED_FIRST_WORDS
            and _said(red, "at") and _said(red, "basis")
            and _HELPER_BASIS.match(red["basis"])):
        return None
    return red


def named_for(suite, source):
    """Whether `suite` is named for `source` - `test_x.py` or `x_test.py` for
    `x.py`, a hyphen read as the underscore an importable name needs, and
    `x.test.<ext>` or `x.spec.<ext>` for any `x.<ext>` (a ui part's suite). A
    name alone: `audit-task.py` asks it only to choose AMONG the suites
    already reached, `_autonomy` only of a path that is a test already."""
    stem = source.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    base = suite.rsplit("/", 1)[-1]
    importable = stem.replace("-", "_")
    return (base in ("test_%s.py" % importable, "%s_test.py" % importable)
            or base.startswith((stem + ".test.", stem + ".spec.")))


def is_test_path(path):
    """Whether `path` (a `::case` suffix ignored) is a file named as a test,
    or a file inside a test directory. A bare test directory is not."""
    parts = [p for p in str(path or "").split("::", 1)[0].replace("\\", "/")
             .split("/") if p not in ("", ".")]
    if not parts:
        return False
    return bool(_TEST_NAME.match(parts[-1])) or any(p in TEST_DIRS
                                                    for p in parts[:-1])


# The extensions of a file a suite can import. Data under a test directory (a
# fixture's JSON, a golden text) is read by a suite, never run as one, and holds
# no code a task's work could live in.
_SOURCE_EXTENSIONS = (".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts",
                      ".tsx")


def is_source_path(path):
    """Whether `path` is a code file and no test: one of the extensions a
    suite can import, and not `is_test_path`. `_autonomy` asks it of the file
    a writer's session widens itself by."""
    parts = [p for p in str(path or "").split("::", 1)[0].replace("\\", "/")
             .split("/") if p not in ("", ".")]
    return (bool(parts) and parts[-1].lower().endswith(_SOURCE_EXTENSIONS)
            and not is_test_path(path))


def is_test_support_path(path):
    """Whether `path` is a test-support module: source inside a test directory
    whose name has none of the test shapes, so no runner collects it as a
    suite and suites import it (`tests/_harness.py`, `conftest.py`).

    `is_test_path` counts it as a test, and that is right for where it lives,
    but it can hold the work a task's new cases test - a helper the suite
    calls, or cases of its own beside the code they cover. The red-first
    helper (`stamp-verification.py`) and `audit-task.py`'s inline-suite default
    both read it here."""
    parts = [p for p in str(path or "").split("::", 1)[0].replace("\\", "/")
             .split("/") if p not in ("", ".")]
    return (len(parts) > 1 and any(p in TEST_DIRS for p in parts[:-1])
            and not _TEST_NAME.match(parts[-1])
            and parts[-1].lower().endswith(_SOURCE_EXTENSIONS))


def _names_tests(token):
    name = token.split("=", 1)[0]
    if name in SELECTION_FLAGS:
        return True
    return not token.startswith("-") and "=" not in token and is_test_path(token)


def _declared_scripts(build):
    """The `[interpreter, script]` word pairs `meta.buildCommands` declares as
    a whole command - the only script files `_runner_width` reads as a runner."""
    pairs = []
    for command in build.values():
        try:
            words = shlex.split(command) if isinstance(command, str) else []
        except ValueError:
            continue
        if len(words) == 2 and _INTERPRETER.match(os.path.basename(words[0])):
            pairs.append(words)
    return pairs


def _runner_width(words, declared):
    """How many leading `words` are the runner: an interpreter with its `-m`
    module, or with a script file `declared` names; a package manager's
    `run test`; a known runner with its subcommand; else the first word."""
    head = os.path.basename(words[0]) if words else ""
    nxt = words[1] if len(words) > 1 else None
    if _INTERPRETER.match(head):
        if nxt == "-m" and len(words) > 2:
            return 3
        return 2 if words[:2] in declared else 1
    if head in ("npm", "yarn", "pnpm") and nxt == "run" and len(words) > 2:
        return 3 if words[2] == "test" else 2
    if nxt is not None and nxt in _SUBCOMMANDS.get(head, ()):
        return 2
    if head == "npx" and nxt is not None:
        return 3 if nxt == "vitest" and words[2:3] == ["run"] else 2
    return 1


def _selects_nothing(word):
    if word in WHOLE_OPERANDS:
        return True
    return word.startswith("-") and word.split("=", 1)[0] in NO_SELECTION_FLAGS


def gate_reading(build, resolved):
    """`(kind, basis)` for a task's gate - `resolved` is
    `_evidence_io.resolved_commands`'s `[(entry, command)]`, `build` the plan's
    `meta.buildCommands`. `named` when a command names a test path or a
    selection flag; `whole` only when every entry resolves and every command
    is its runner (`_runner_width`, a script counted only by the one rule
    stated above `_SUBCOMMANDS`) followed by nothing but
    `NO_SELECTION_FLAGS` and `WHOLE_OPERANDS`; `unknown` otherwise - no entry,
    an entry resolving to nothing, a command that does not split into words or
    is empty, or one passing its runner anything else."""
    build = build if isinstance(build, dict) else {}
    if not resolved:
        return "unknown", "no tests.gate entry is declared for it or its phase"
    loose = [e for e, _c in resolved if e not in build and GATE_KEY_SHAPE.match(e)]
    if loose:
        return "unknown", ("%s resolves to no meta.buildCommands entry, so which "
                           "tests it selects is not on the record"
                           % (", ".join(loose),))
    named, split = [], []
    for _entry, command in resolved:
        try:
            words = shlex.split(command)
        except ValueError as exc:
            return "unknown", "`%s` does not split into words (%s)" % (command, exc)
        named += [w for w in words if _names_tests(w) and w not in named]
        split.append((command, words))
    shown = "; ".join("`%s`" % (c,) for _e, c in resolved)
    declared = _declared_scripts(build)
    if named:
        return "named", "the gate names %s (%s)" % (", ".join(named), shown)
    for command, words in split:
        if not words:
            return "unknown", "a gate command is empty (%s)" % (shown,)
        width = _runner_width(words, declared)
        passed = [w for w in words[width:] if not _selects_nothing(w)]
        if passed:
            return "unknown", (
                "`%s` passes %s to its runner `%s`, which this reading does not "
                "know to select nothing, so whether the gate runs the whole "
                "project is the reviewer's to read"
                % (command, ", ".join("`%s`" % (w,) for w in passed),
                   " ".join(words[:width])))
    return "whole", ("each gate command is its runner with no operand and no "
                     "flag outside the no-selection set (%s), so the gate is "
                     "read as running the whole project" % (shown,))


def mechanical_answers(executor, gate):
    """`(answers, owed)` for one task: the fields a script fills, and for each
    answer it does not fill, why it stays the reviewer's. `executor` is
    `(rel, body, problem)` of its filed executor return - body None when none
    is filed - and `gate` is `gate_reading`'s answer."""
    rel, body, problem = executor
    answers, owed = {}, {}
    block = None if problem else helper_red_first(body)
    unbound = fix_leg_problem(block) if block is not None else None
    if unbound:
        owed["redFirst"] = "%s, in %s" % (unbound, rel)
    elif block is not None:
        answers["redFirst"] = block["status"]
        answers["redFirstBasis"] = "%s (the red-first helper's block in %s, at %s%s)" \
            % (block["basis"], rel, block["at"],
               "; its fix leg the task gate's run %s" % (block[FIX_LEG_RUN_FIELD],)
               if FIX_LEG_FIELD in block else "")
    elif problem:
        owed["redFirst"] = problem
    elif body is None:
        owed["redFirst"] = "no executor return is filed at %s" % (rel,)
    else:
        owed["redFirst"] = ("the `redFirst` in %s is not the red-first helper's "
                            "block, so it is graded by reading" % (rel,))
    kind, basis = gate
    if kind == "whole":
        answers["inheritedTests"] = "not-asked"
        answers["inheritedTestsBasis"] = "computed: %s" % (basis,)
    else:
        owed["inheritedTests"] = basis
    return answers, owed


def task_gate_entries(phase, task):
    """`(entries, whose)` - the task's own `tests.gate`, else its phase's
    `testGate`: the gate a reviewer's question is bounded by."""
    own = (task.get("tests") or {}).get("gate")
    if isinstance(own, list) and own:
        return own, "the task's own tests.gate"
    return list(phase.get("testGate") or []), \
        "the phase's testGate (the task declares no gate of its own)"


def tests_add_files(task):
    """The file half of each `tests.add` entry (`<file>: <the case>`), in order,
    an entry naming no file left out."""
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    return [f for f in (str(a).split(":", 1)[0].strip()
                        for a in tests.get("add") or [] if isinstance(a, str)) if f]


def owes_red_first(task):
    """Whether `task` owes a red-first proof: its mode is `tdd` and its stored
    `tests.expectRedFirst` is not false. The one question every reader of that
    obligation asks - `submit`, the executor's brief, the writer path and the
    fix prompt - because `audit-task._expects_red_first` is the only writer of
    the field and writes false for a fix task that names no case, which has
    nothing to prove a red by. A tdd task with the field absent is a plan written
    by hand before the field was derived, and keeps the mode's reading."""
    tests = task.get("tests") if isinstance(task, dict) else None
    if not isinstance(tests, dict):
        return False
    return tests.get("mode") == "tdd" and tests.get("expectRedFirst") is not False


# What may stand on either side of a path a command names: the command's ends,
# whitespace, a quote, and the separators a word list or a shell line uses;
# before it also `=` (`--flag=path`), and after it `:` (a `::case` suffix).
_PATH_BEFORE = " \t\"'=,;"
_PATH_AFTER = " \t\"',;:"
_VAR_PREFIX = re.compile(r"\$(?:\w+|\{\w+\})/$")


def names_path(command, path):
    """Whether `command` names `path` as a path of its own: led by the
    command's start, a `_PATH_BEFORE` character, `./`, or a `$VAR/` prefix, and
    ended by its end or a `_PATH_AFTER` character. A longer path that only
    begins or ends with `path`'s spelling is not it."""
    for hit in re.finditer(re.escape(path), command):
        before, after = command[:hit.start()], command[hit.end():]
        led = (not before or before[-1] in _PATH_BEFORE
               or (before.endswith("./") and (len(before) == 2
                                              or before[-3] in _PATH_BEFORE))
               or _VAR_PREFIX.search(before) is not None)
        if led and (not after or after[0] in _PATH_AFTER):
            return True
    return False


def phase_answers(evidence_dir, phase, build, resolve):
    """`{task id: (answers, owed)}` for every task of `phase` recording a
    commit. `resolve` turns gate entries into `[(entry, command)]` - the
    caller's `_evidence_io.resolved_commands` over its manifest."""
    found = {}
    for task in phase.get("tasks") or []:
        if not (isinstance(task, dict) and task.get("commit")):
            continue
        tid = str(task.get("id"))
        # The writer's record, else a file filed before the record existed; the
        # file is read with no journal (`rows` None), as the plain read did.
        where, body, problem, _unchecked = executor_return(
            evidence_dir, task, None, None)
        rel = where if record_held(task) else return_rel(
            tid, task.get("startedAt"), "executor")
        entries, _whose = task_gate_entries(phase, task)
        found[tid] = mechanical_answers(
            (rel, body, problem), gate_reading(build, resolve(entries)))
    return found


def complete_phase_return(body, computed):
    """`(body, filled, problems)` - a phase return with each entry's absent
    mechanical pair filled from `computed` (`{task id: answers}`), what was
    filled per task, recorded on the body under `COMPUTED_FIELD`, and every
    disagreement: a word typed that differs from the computed one without
    escalating it, an escalation typed without its basis, a basis typed
    without its word, or a typed `COMPUTED_FIELD` or `OVERRIDDEN_FIELD`. A
    word typed equal to the computed one is kept as typed, basis and all.

    A computed answer only ever lowers the work, so it never blocks a word
    only a human settles (`ESCALATIONS`): that word is kept with its basis,
    and the computed one it overrode recorded under `OVERRIDDEN_FIELD`.
    `COMPUTED_FIELD` is then written too, empty when nothing was filled - it
    is the mark the filing verb writes a completed body by."""
    if not isinstance(body, dict):
        return body, {}, []
    forged = [f for f in (COMPUTED_FIELD, OVERRIDDEN_FIELD) if f in body]
    if forged:
        return body, {}, ["`%s` is the filing verb's record of what it filled or "
                          "overrode, never typed in a return" % (f,)
                          for f in forged]
    entries = body.get("tasks")
    if not isinstance(entries, list):
        return body, {}, []
    out, filled, overridden, problems = [], {}, {}, []
    for entry in entries:
        answers = computed.get(str(entry.get("id"))) \
            if isinstance(entry, dict) else None
        if not answers:
            out.append(entry)
            continue
        tid, entry, took, over = str(entry.get("id")), dict(entry), [], {}
        for word, basis in _ANSWER_PAIRS:
            if word not in answers:
                continue
            if word in entry:
                record, refusal = _typed_over(tid, entry, answers, word, basis)
                if record:
                    over[word] = record
                problems += [refusal] if refusal else []
                continue
            if basis in entry:
                problems.append("the entry for %s: `%s` is given without `%s` "
                                "- leave both out and the filing verb files them"
                                % (tid, basis, word))
                continue
            entry[word], entry[basis] = answers[word], answers[basis]
            took += [word, basis]
        if took:
            filled[tid] = took
        if over:
            overridden[tid] = over
        out.append(entry)
    done = dict(body, tasks=out)
    if filled or overridden:
        done[COMPUTED_FIELD] = filled
    if overridden:
        done[OVERRIDDEN_FIELD] = overridden
    return done, filled, problems


def _typed_over(tid, entry, answers, word, basis):
    """`(record, refusal)` for a typed `word` over a computed one: both None
    when they agree, the override record `{"computed", "basis"}` when the
    typed word escalates and says why, else the refusal sentence."""
    typed, ups = entry[word], ESCALATIONS.get(word, ())
    if typed == answers[word]:
        return None, None
    if typed in ups and _said(entry, basis):
        return {"computed": answers[word], "basis": answers[basis]}, None
    if typed in ups:
        return None, ("the entry for %s: `%s` is %r, which puts the answer to "
                      "a human over the computed %r, and `%s` is absent or "
                      "empty - say why"
                      % (tid, word, typed, answers[word], basis))
    return None, ("the entry for %s: `%s` is %r, and the filing verb computes "
                  "%r (%s) - leave `%s` and `%s` out and it files them, or "
                  "type %s with its basis to put the answer to a human"
                  % (tid, word, typed, answers[word], answers[basis], word,
                     basis, " or ".join("`%s`" % (u,) for u in ups)))


# --- the answers only a human settles ---------------------------------------------
# A reviewer's `diverges` or `cannot-tell`, a red-first grade of `not-proved` and
# an inherited test `flagged` are the answers no agent settles. The driver's
# triage stops on them and the sign-off verb refuses over them, through this one
# predicate, so the documented verb run by hand cannot sign off what the driver
# would have stopped. A phase intent counts under every review key.
HUMAN_ANSWERS = ("diverges", "cannot-tell")
HUMAN_RED_FIRST = ("not-proved",)
HUMAN_INHERITED = ("flagged",)
# The words a reviewer may type over a computed answer (`_typed_over`): per
# field, the answers only a human settles, so a computed answer never stands
# between a reviewer and the human it escalates to.
ESCALATIONS = {"redFirst": HUMAN_RED_FIRST, "inheritedTests": HUMAN_INHERITED}

# Where a human's settlement is recorded: on the phase, in the sign-off record
# the drive keeps in its `drive` record (`SIGNOFF_FIELD`), beside the other
# answers given at sign-off, under `SETTLED_FIELD` - which the triage's
# `--answer accept --reason` writes as `{"keys": [...], "reasons": [...],
# "signatures": [{"key", "sha256"}, ...]}` (`settlement_after`). A key names
# the answer's place - the return's name, the task and the word - and two
# answers filed under one name share it; the signature is the settled return's
# content (`return_signature`), which is what a settlement binds to wherever a
# verdict records what it read. `keys` stays for a reader older than the
# signatures, which reads them alone. The sign-off record also holds the head
# the phase review was dispatched at (`REVIEW_HEAD_FIELD`), which the sign-off
# verb's remedy reads. No settlement is read from the drive's working files
# under `DRIVE_DIRNAME` (`drive_dir`).
DRIVE_DIRNAME = "drive"
DRIVE_KEY = _decide.DRIVE_KEY
SIGNOFF_FIELD = "signOff"
REVIEW_HEAD_FIELD = "reviewHead"
SETTLED_FIELD = "answersAccepted"
SIGNATURES_FIELD = "signatures"
# What of the sign-off record outlives the verdict, and only on a phase with a
# branch to land: the settlement the landing honours (`close-phase.py`), and
# the answers given at the landing's own decision. The verdict spends the rest
# (`signoff_spent`), and the landing, or the drive once the phase is through,
# spends these.
LANDING_FIELDS = (SETTLED_FIELD, "leave", "noFf")


def needs_human(returns, settled=(), bound=()):
    """`[{"key", "who", "what", "note", "sha256"}]` - every answer in
    `returns` (`phase_returns`' list) that only a human settles and is not
    settled: a task entry answering `diverges` or `cannot-tell`, grading
    red-first `not-proved` or inherited tests `flagged`, and a phase intent of
    `diverges` or `cannot-tell`. `sha256` is the signature of the return the
    answer sits in. An answer is settled when its key is in `settled` - a
    settlement by name, which only the reading of a verdict recording no read
    set honours - or its `(key, sha256)` pair is in `bound`. Every filed
    return is read, so a review dispatched again does not drop an answer an
    earlier one gave; a return that did not parse adds nothing here, because
    its reader refuses it."""
    found = []
    for rel, body, problem in returns:
        if not isinstance(body, dict):
            continue
        sig = return_signature((rel, body, problem))
        entries = body.get("tasks") if isinstance(body.get("tasks"), list) else []
        for entry in [e for e in entries if isinstance(e, dict)]:
            said = []
            if entry.get("answer") in HUMAN_ANSWERS:
                said.append(("intent %s" % (entry["answer"],), entry.get("note")))
            if entry.get("redFirst") in HUMAN_RED_FIRST:
                said.append(("red-first %s" % (entry["redFirst"],),
                             entry.get("redFirstBasis")))
            if entry.get("inheritedTests") in HUMAN_INHERITED:
                said.append(("inherited tests %s" % (entry["inheritedTests"],),
                             entry.get("inheritedTestsBasis")))
            found += [{"key": "%s#%s#%s" % (rel, entry.get("id"), what),
                       "who": str(entry.get("id")), "what": what, "note": note,
                       "sha256": sig}
                      for what, note in said]
        intent = body.get("intent") if isinstance(body.get("intent"), dict) else {}
        if intent.get("answer") in HUMAN_ANSWERS:
            found.append({"key": "%s#phase" % (rel,), "who": "phase",
                          "what": "intent %s" % (intent["answer"],),
                          "note": intent.get("note"), "sha256": sig})
    taken, pairs = set(settled or ()), set(bound or ())
    return [a for a in found if a["key"] not in taken
            and (a["key"], a["sha256"]) not in pairs]


def drive_dir(state_dir):
    """The directory of the drive's working files under `state_dir`: a
    signal's explanation, a redo's held patch, a base run's progress record.
    The drive keeps no state file of a phase there; one an earlier version
    left is never read."""
    return os.path.join(str(state_dir), DRIVE_DIRNAME)


def phase_signoff(phase):
    """The sign-off record `phase`'s `drive` record holds, `{}` when none."""
    record = phase.get(DRIVE_KEY) if isinstance(phase, dict) else None
    held = record.get(SIGNOFF_FIELD) if isinstance(record, dict) else None
    return held if isinstance(held, dict) else {}


def review_head(phase):
    """The head the drive recorded dispatching `phase`'s review at, or None.
    With none, the driver's next sign-off pass reads the phase return filed at
    the current head, or dispatches the review where none is, before any
    triage."""
    return phase_signoff(phase).get(REVIEW_HEAD_FIELD) or None


def phase_settlement(phase, where):
    """`{"keys", "pairs", "reasons", "problem"}` - what `phase`'s sign-off
    record says a human settled: the answer keys, the `(key, sha256)` pairs
    binding a key to the content settled, the words they were settled with,
    and why the record could not be read, naming it as `where`. No record is
    nothing settled; one that is not an object is a problem, never read as
    nothing settled. A record written before signatures were kept holds keys
    and no pairs."""
    return settlement_block(phase_signoff(phase).get(SETTLED_FIELD), where)


def settlement_block(held, path):
    """The reading of one `SETTLED_FIELD` block `held`, as the record named
    `path` holds it - `phase_settlement`'s, and the drive's of the record it
    is about to write."""
    nothing = {"keys": set(), "pairs": set(), "reasons": [], "problem": ""}
    if held is None:
        return nothing
    if not isinstance(held, dict):
        return dict(nothing, problem=(
            "the settlement record %s holds `%s` that is not an object - it "
            "cannot be read" % (path, SETTLED_FIELD)))
    signed = held.get(SIGNATURES_FIELD)
    return {"keys": set(str(k) for k in held.get("keys") or []
                        if isinstance(k, str)),
            "pairs": set((s["key"], s["sha256"])
                         for s in (signed if isinstance(signed, list) else [])
                         if isinstance(s, dict) and isinstance(s.get("key"), str)
                         and isinstance(s.get("sha256"), str)),
            "reasons": [str(r) for r in held.get("reasons") or []
                        if isinstance(r, str)],
            "problem": ""}


def settlements(records):
    """`{"keys", "pairs", "reasons", "problems"}` - `records` (each a
    `phase_settlement` reading) as one union: a settlement any of them records
    is a human's word, and a record that could not be read is kept as a
    problem rather than read as nothing settled there."""
    union = {"keys": set(), "pairs": set(), "reasons": [], "problems": []}
    for record in records:
        union["keys"] |= record["keys"]
        union["pairs"] |= record["pairs"]
        union["reasons"] += record["reasons"]
        if record["problem"]:
            union["problems"].append(record["problem"])
    return union


def signoff_spent(phase, keep=()):
    """`phase`'s `drive` record (under `DRIVE_KEY`) with its sign-off record
    spent: every field but those in `keep` taken off, and the record itself
    once nothing is left. None when `phase` holds no sign-off record, so there
    is nothing to write."""
    record = phase.get(DRIVE_KEY) if isinstance(phase, dict) else None
    if not isinstance(record, dict) or SIGNOFF_FIELD not in record:
        return None
    left = dict((k, v) for k, v in phase_signoff(phase).items() if k in keep)
    made = dict((k, v) for k, v in record.items() if k != SIGNOFF_FIELD)
    if left:
        made[SIGNOFF_FIELD] = left
    return made


def settlement_after(held, answers, reason):
    """The `SETTLED_FIELD` block after a human settled `answers`
    (`needs_human`'s dicts) in the words `reason`, on top of `held`: each
    answer's key appended for an older reader, and its key with the signature
    of the content settled, which is what a newer reader honours. An answer
    carrying no signature - one put to the human before signatures were kept -
    adds its key alone."""
    held = held if isinstance(held, dict) else {}
    return {"keys": list(held.get("keys") or []) + [a["key"] for a in answers],
            "reasons": list(held.get("reasons") or []) + [reason],
            SIGNATURES_FIELD: list(held.get(SIGNATURES_FIELD) or []) + [
                {"key": a["key"], "sha256": a["sha256"]}
                for a in answers if a.get("sha256")]}


def settled_by_name_only(answers, record):
    """The answers in `answers` that `record` (`phase_settlement` or
    `settlements`) names by key and binds no signature for: settled before
    signatures were kept, so nothing says which content the human saw."""
    return [a for a in answers if a["key"] in record["keys"]
            and (a["key"], a.get("sha256")) not in record["pairs"]]


def project_in_tree(git_root, project, tree_path):
    """The directory `project` - a directory inside the checkout at
    `git_root` - is in the checkout at `tree_path`, or None when that
    checkout holds none or `project` lies outside `git_root`."""
    if not tree_path:
        return None
    rel = os.path.relpath(os.path.realpath(str(project)),
                          os.path.realpath(str(git_root)))
    if rel == ".." or rel.startswith(".." + os.sep):
        return None
    found = os.path.normpath(os.path.join(str(tree_path), rel))
    return found if os.path.isdir(found) else None


def settlement_checkouts(git_root, project, trees):
    """`project` and the same project in every worktree of `trees` (the
    worktree list's records) that git does not report prunable, each once:
    the checkouts whose settlement records a sign-off and a landing both
    honour, so the two read one set."""
    found = [str(project)]
    for tree in trees or []:
        if not isinstance(tree, dict) or tree.get("prunable"):
            continue
        there = project_in_tree(git_root, project, tree.get("path"))
        if there and not any(os.path.realpath(there) == os.path.realpath(f)
                             for f in found):
            found.append(there)
    return found


# --- what a sign-off read ---------------------------------------------------------
# The phase review's record of the filed phase returns its verdict was taken
# over: one `{"return", "sha256"}` row per distinct return. Absent on a verdict
# written before the field existed, which a landing then reads the older way;
# an empty list is a sign-off that read none, which is not the same answer.
READ_RETURNS_FIELD = "readReturns"


def return_signature(entry):
    """The sha256 of one filed return as an answer - `(rel, body, problem)` as
    `phase_returns` lists it: its name, what it holds and why it could not be
    read. Where it sits is not part of it, so a copy is the same answer in any
    checkout or ref; another answer under the name, or the answer under
    another name, is another signature."""
    rel, body, problem = entry
    text = json.dumps([rel, body, problem or ""], sort_keys=True,
                      separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_record(entries):
    """The rows a sign-off writes under `READ_RETURNS_FIELD` for `entries`,
    one per distinct signature, ordered by name then signature."""
    rows = dict(((rel, return_signature((rel, body, problem))), None)
                for rel, body, problem in entries)
    return [{"return": rel, "sha256": sig} for rel, sig in sorted(rows)]


def read_set(review):
    """The signatures a verdict records as read, or None when the review
    records no read set - a verdict written before the field."""
    held = review.get(READ_RETURNS_FIELD) if isinstance(review, dict) else None
    if not isinstance(held, list):
        return None
    return set(str(r.get("sha256")) for r in held
               if isinstance(r, dict) and r.get("sha256"))


def read_names(review):
    """The return names a verdict records as read - empty when it records no
    read set. A later return under one of them with another signature is
    another answer under a name the verdict read."""
    held = review.get(READ_RETURNS_FIELD) if isinstance(review, dict) else None
    return set(str(r.get("return")) for r in (held if isinstance(held, list)
                                               else [])
               if isinstance(r, dict) and r.get("return"))


def _git(git_root, args):
    """`(code, stdout bytes)` of one git call; code None when git could not
    be run at all."""
    try:
        done = subprocess.run(["git", "-C", git_root] + list(args),
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except Exception:
        return None, b""
    return done.returncode, done.stdout


def ref_known(git_root, ref):
    """True when `ref` names a branch, False when git says it names none, None
    when git could not be asked."""
    code, _out = _git(git_root, ["rev-parse", "--verify", "-q",
                                 "refs/heads/%s" % (ref,)])
    return {0: True, 1: False}.get(code)


def ref_phase_returns(git_root, ref, rel, phase_id, commit=None):
    """`[(rel, body, problem)]` - the phase returns branch `ref` commits under
    `rel` (root-relative, `/`-separated), named as the filing verb names them
    on disk; with `commit`, the ones that commit holds instead of the branch
    tip. A return is labelled by `ref` either way, so one return read at the
    tip and at a commit is one signature (`return_signature`). A listing git
    would not give is a problem entry, never no return filed: an unread tree
    is not an empty one."""
    rev = commit or "refs/heads/%s" % (ref,)
    code, out = _git(git_root, ["ls-tree", "-r", "--name-only", "-z",
                                rev, "--", rel])
    if code != 0:
        return [("%s:%s" % (ref, rel), None,
                 "git would not list %s at %s" % (rel, commit or ref))]
    paths = [p for p in out.decode("utf-8", "replace").split("\0") if p]
    found = []
    for path in sorted(p for p in paths if p.endswith(".reviewer.json")
                       and posixpath.dirname(p) == rel):
        code, raw = _git(git_root, ["cat-file", "blob", "%s:%s" % (rev, path)])
        text = raw.decode("utf-8", "replace") if code == 0 else None
        body, problem = return_body(text, "%s:%s" % (ref, path))
        found.append(("%s/%s/%s" % (RETURNS_DIRNAME, phase_id,
                                    posixpath.basename(path)), body, problem))
    return found


def tip_phase_returns(checkout, evidence_dir, ref, phase_id):
    """`(returns, why)` - the phase returns branch `ref` commits in the
    repository holding `checkout`, at the place `evidence_dir` sits in it.
    `why` says, with no returns, why none could be read: no repository, an
    evidence directory outside it, or a ref git does not have."""
    code, out = _git(checkout, ["rev-parse", "--show-toplevel"])
    if code != 0:
        return [], "%s is in no git repository git would name" % (checkout,)
    top = out.decode("utf-8", "replace").strip()
    folder = os.path.join(evidence_dir, RETURNS_DIRNAME, str(phase_id))
    rel = os.path.relpath(os.path.realpath(folder),
                          os.path.realpath(top)).replace(os.sep, "/")
    if rel == ".." or rel.startswith("../"):
        return [], "%s lies outside the repository at %s" % (folder, top)
    known = ref_known(top, ref)
    if known is not True:
        return [], ("%s is not a branch in %s" % (ref, top) if known is False
                    else "git could not say whether %s is a branch" % (ref,))
    return ref_phase_returns(top, ref, rel, phase_id), ""


# --- the runner's streams ---------------------------------------------------------

RUNNER_STREAM_STAMP_FORMAT = "%Y%m%dT%H%M%SZ"


def runner_stream_pattern(task, role):
    """The file name a runner session of `task` under `role` saves its stream
    under, as a pattern with the stamp and the pid in groups - the task as
    `run-agent-session.py`'s `_stream_path` spells it."""
    return re.compile(r"^%s\.%s\.(\d{8}T\d{6}Z)\.(\d+)\.jsonl$" % (
        re.escape(re.sub(r"[^A-Za-z0-9._-]", "_", str(task))), re.escape(role)))


def runner_streams(where, task, role, moment):
    """`(found, malformed)`: the streams in the sessions directory `where` of
    `task` under `role` whose name stamp is at or after `moment` (epoch
    seconds), as `(began, pid, name)` oldest first, and the names the pattern
    matches whose stamp is no real moment. The runner saves its stream the
    moment a session starts, so a stream since a hand-out is the evidence that
    a session of it began. A missing directory holds no stream; any other
    failure to read it raises `OSError`, because no stream found and no
    directory read are different answers."""
    try:
        names = os.listdir(where)
    except FileNotFoundError:
        names = []
    shape = runner_stream_pattern(task, role)
    found, malformed = [], []
    for name in names:
        hit = shape.match(name)
        if not hit:
            continue
        try:
            began = float(calendar.timegm(time.strptime(
                hit.group(1), RUNNER_STREAM_STAMP_FORMAT)))
        except ValueError:
            malformed.append(name)
            continue
        if began >= moment:
            found.append((began, int(hit.group(2)), name))
    return sorted(found), sorted(malformed)
