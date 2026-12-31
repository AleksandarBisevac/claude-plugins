#!/usr/bin/env python3
"""
The cases for `_filed_returns.py` - where a filed return lives, the shape each
role owes, the write-once create and the read.

WHAT IS PINNED, and why each one is here rather than trusted:

- **The shape is the brief's.** `fr6` reads the field list off
  `agents/audit-reviewer.md`'s own return block and deletes each declared field
  in turn, so a field the brief grows is one the check must refuse the absence
  of or this case must list as optional; `fr7` holds the red-first words equal
  to the schema enum. Neither keeps a second copy of what it compares.
- **Both directions.** Every refusal sits beside the whole return that files, so
  a check refusing everything fails here as surely as one refusing nothing.
- **A start is part of the path.** Two starts of one task read two files; a
  return under an earlier start is never this start's.
- **A file that will not parse is a problem, never an absence.**

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import ast
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _output                                     # noqa: E402  (PLUGIN_ROOT, the agent briefs)
import _refs                                       # noqa: E402  (the brief's return block, the schema enum)
import _filed_returns as M                         # noqa: E402
import _journal_io                                 # noqa: E402  (pins `M.return_digest` to `file_hash`)

_START = "2026-01-01T00:00:00Z"


def _executor(**over):
    body = {"gates": {"python3 t.py": "pass"},
            "redFirst": {"status": "proved", "basis": "the run exited non-zero on its own case",
                         "at": "z"},
            "outcome": {"technical": "ran the gate command and it exited zero",
                        "descriptive": "the change landed and the gate stayed green"},
            "testsAdded": ["one"], "stamp": "audit-stamp: v2 x"}
    body.update(over)
    return body


def _reviewer(answer="matches"):
    return {"findings": [], "intent": {"answer": answer}, "verdict": "clean"}


def _cases(check):
    root = _harness.fixture_root("filed-returns-")
    task = {"id": "P1.1", "startedAt": _START}

    check("rp1 the path is `returns/<task>/<start>.<role>.json`, the start "
          "spelled with letters and digits only: %r"
          % (M.return_rel("P1.1", _START, "executor"),),
          M.return_rel("P1.1", _START, "executor")
          == "returns/P1.1/20260101T000000Z.executor.json")
    later = dict(task, startedAt="2026-01-02T00:00:00Z")
    check("rp2 two starts of one task are two paths, and a task with no start "
          "has none - so an earlier start's return is never read as this one's",
          M.return_path(root, task, "executor")
          != M.return_path(root, later, "executor")
          and M.return_path(root, {"id": "P1.1"}, "executor") is None
          and M.return_path(root, task, "executor").startswith(root))

    # ---- the shape ----------------------------------------------------------
    # The agents directory holds the reviewer's brief alone: the writer is a
    # session with no brief file, so its shape has no document to be read off
    # and is pinned by the cases below (`rp3`...). What a document can still
    # declare is the reviewer's return block, read here.
    with open(os.path.join(_output.PLUGIN_ROOT, "agents", "audit-reviewer.md"),
              "r", encoding="utf-8") as fh:
        brief = fh.read()
    block = brief.split("## Return format", 1)[-1].split("\n## ", 1)[0] \
        if "## Return format" in brief else ""
    keys = re.findall(r'^ "([A-Za-z]+)":', block, re.M)
    # Declared and deliberately not demanded: `preExisting` is findings the diff
    # did not cause, and `tasks` is the phase return's per-task answers.
    optional = ["preExisting", "tasks"]
    unnamed = []
    for key in keys:
        if key in optional:
            continue
        body = _reviewer()
        body.pop(key, None)
        if not any("`%s" % (key,) in p for p in M.return_problems("reviewer", body)):
            unnamed.append(key)
    check("fr6 every field agents/audit-reviewer.md declares is one the check "
          "refuses the absence of, BY NAME, or one this case lists as optional "
          "- the keys read off the brief, so a field it grows is demanded here "
          "too; and a whole return has no problem: %r" % ((keys, optional, unnamed),),
          len(keys) >= 3 and unnamed == []
          and set(optional) <= set(keys)
          and M.return_problems("reviewer", _reviewer()) == [])
    enum, problem = _refs._red_first_enum(_refs.REPO_ROOT)
    check("fr7 the red-first words are the schema's enum, in its order - the "
          "plugin runs from an installed copy where the schema is not where the "
          "lint reads it, so this tuple is kept here and this case keeps it from "
          "being a second vocabulary: %r" % ((M.RED_FIRST_WORDS, enum, problem),),
          problem is None and list(M.RED_FIRST_WORDS) == enum)
    bad_red = M.return_problems("executor", _executor(
        redFirst={"status": "not-proved", "basis": ""}))
    check("rp3 an executor word outside the vocabulary - the reviewer's own "
          "`not-proved` included - and an empty basis are each named: %r"
          % (bad_red,),
          any("not-proved" in p for p in bad_red)
          and any("redFirst.basis" in p for p in bad_red))
    check("rp4 the reviewer's shape: a word outside the three answers and a "
          "verdict outside its two are named, and a whole return files: %r"
          % (M.return_problems("reviewer", {"findings": [],
                                            "intent": {"answer": "yes"},
                                            "verdict": "ok"}),),
          len(M.return_problems("reviewer", {"findings": [],
                                             "intent": {"answer": "yes"},
                                             "verdict": "ok"})) == 2
          and M.return_problems("reviewer", _reviewer()) == [])
    check("rp5 a role the module does not know, or a body that is not an "
          "object, is a problem and never a pass",
          M.return_problems("phase", _reviewer()) != []
          and M.return_problems("executor", ["not", "an", "object"]) != [])
    check("rp6 `claims` is optional text: absent files, a non-text value is "
          "named",
          M.return_problems("executor", _executor()) == []
          and any("claims" in p for p in
                  M.return_problems("executor", _executor(claims=["x"]))))

    placeholder = M.return_problems("executor", _executor(
        outcome={"technical": "placeholder", "descriptive": "placeholder"}))
    short = M.return_problems("executor", _executor(
        outcome={"technical": "did it", "descriptive": "done"}))
    check("rp13 an outcome whose `technical` and `descriptive` are both the "
          "bare word `placeholder` is refused - named for the template word "
          "and the identical pair - and so is one that merely falls under "
          "the stated floor, before anything is written: %r"
          % ((placeholder, short),),
          any("placeholder" in p for p in placeholder)
          and any("identical" in p for p in placeholder)
          and any("outcome.technical" in p and "floor" in p for p in short)
          and any("outcome.descriptive" in p and "floor" in p for p in short))

    tdd_task = dict(task, tests={"mode": "tdd",
                                 "add": ["tests/test_x.py: a case worth filing"]})
    empty_added = M.return_problems("executor", _executor(testsAdded=[]), tdd_task)
    filed_added = M.return_problems(
        "executor", _executor(testsAdded=["tests/test_x.py: a case worth filing"]),
        tdd_task)
    gate_only_task = dict(task, tests={"mode": "gate-only", "add": []})
    check("rp14 a tdd or regression return with `testsAdded` empty while the "
          "task's tests.add names a case is refused by naming `testsAdded`; "
          "one that files the case is not, and a gate-only task with no "
          "`tests.add` is never asked: %r"
          % ((empty_added, filed_added),),
          any("testsAdded" in p for p in empty_added)
          and filed_added == []
          and M.return_problems("executor", _executor(testsAdded=[]),
                                gate_only_task) == [])

    # The refusal is of an outcome that IS a placeholder - the whole trimmed
    # text, never a template word or a `<...>` span merely present somewhere
    # in a real sentence. Replayed over outcome text copied verbatim from
    # filed returns of this phase (fixtures, not a read of the evidence
    # directory at test time: a suite's cwd is pointed at scratch space under
    # `tools/sweep-selftests.py`, so a path relative to the project would read
    # nothing there) - every placeholder-shaped one refused, every real one
    # not, even where the real text uses the word "placeholder" to describe
    # the feature or carries a `<home>/...`- or `<taskId>`-shaped path.
    _PLACEHOLDER_OUTCOMES = (
        ("P125.1/20261013T125847Z", "placeholder", "placeholder"),
        ("P125.2/20261013T141945Z", "placeholder", "placeholder"),
        ("P125.11/20261013T144615Z", "pending", "pending"),
        ("P125.12/20261013T233613Z", "placeholder", "placeholder"),
        ("P125.22/20261013T175751Z", "placeholder", "placeholder"),
        ("P125.28/20261013T215547Z", "placeholder", "placeholder"),
        ("P125.36-0h5/20261014T022925Z", "placeholder", "placeholder"),
    )
    _REAL_OUTCOMES = (
        ("P125.18/20261014T010828Z",
         "Threaded a new chain line through drive-phase.py's finish() and a "
         "context-size reading through audit-status.py, reading the "
         "orchestrator's own transcript at <home>/projects/*/<sessionId>.jsonl "
         "for the snapshot, and naming the next phase as <next> when one is "
         "ready.",
         "A phase chain now tells the orchestrator to clear context before "
         "the next phase, and /audit:status names the orchestrator's own "
         "current context size."),
        ("P125.31-0h5/20261014T010832Z",
         "Factored the move/basename check into is_plugin_py_path(path) and "
         "moved_file_target(path, repo_root=None, index=None), the new home "
         "a plugin .py path <name> moved to, or None; audit-task.py now "
         "refuses a .py --files entry whose file moved elsewhere.",
         "add and scope now refuse a .py --files entry whose file moved "
         "elsewhere in the plugin, naming the new home."),
        ("P125.32-0h5/20261014T010836Z",
         "manifest_revalidated's breach now appends a write-provenance "
         "clause naming which journal row last wrote the index before the "
         "offending commit, composed as '(last written by <action> via "
         "<via> at <ts>)' or '(the write is not in the journal)'.",
         "An index-validity breach now names which journal-recorded "
         "command last wrote the manifest index before the offending "
         "commit, instead of leaving the operator to guess."),
        ("P125.8/20261013T215538Z",
         "New module _affected_tests.py selects suites a change can break "
         "by its related/python/e2e-changed/coupling/e2e-widening arms, "
         "run-test-gate.py now runs them attributed per arm, and every "
         "mutation this task relies on was confirmed to turn the guarding "
         "case red - none of this is a placeholder, the real work is the "
         "selection itself.",
         "A task's recorded gate now also runs every suite its change can "
         "break, each attributed to the arm that selected it."),
        ("P125.29-0h5/20261014T022918Z",
         "Added _outcome_problems() and _tests_add_empty_problem() so an "
         "executor return is refused whenever its outcome is a placeholder "
         "- the bare word, never a sentence that merely explains what a "
         "placeholder is while describing the feature.",
         "An agent can no longer file a placeholder or empty-testsAdded "
         "executor return through drive-phase.py submit."),
    )

    def _outcome_flagged(tech, desc):
        problems = M.return_problems("executor", _executor(
            outcome={"technical": tech, "descriptive": desc}))
        return any("outcome." in p or "identical" in p for p in problems)

    placeholder_misses = [name for name, t, d in _PLACEHOLDER_OUTCOMES
                          if not _outcome_flagged(t, d)]
    real_false_positives = [name for name, t, d in _REAL_OUTCOMES
                            if _outcome_flagged(t, d)]
    check("rp15 replayed over outcome text copied verbatim from filed "
          "returns of this phase: every placeholder-shaped one is refused "
          "and every real one passes, including one using the word "
          "\"placeholder\" in passing and ones carrying a `<home>/...`- or "
          "`<taskId>`-shaped path - the refusal is of an outcome that IS a "
          "placeholder, never one that merely CONTAINS one: misses=%r, "
          "false positives=%r" % (placeholder_misses, real_false_positives),
          placeholder_misses == [] and real_false_positives == [])

    # ---- the write and the read ----------------------------------------------
    path = M.return_path(root, task, "executor")
    first = json.dumps(_executor(claims="claims:\n1 n/a")) + "\n"
    M.file_once(path, first)
    raised = False
    try:
        M.file_once(path, "{}")
    except FileExistsError:
        raised = True
    with open(path, "r", encoding="utf-8", newline="") as fh:
        kept = fh.read()
    check("rp7 the create is exclusive: a second write to one path raises and "
          "the first stays byte-identical", raised and kept == first)
    text, body, why = M.read_filed_return(path)
    none = M.read_filed_return(M.return_path(root, later, "executor"))
    check("rp8 a filed return reads back verbatim and parsed; one not filed "
          "reads as three Nones", text == first and body.get("stamp")
          and why is None and none == (None, None, None))
    broken = M.return_path(root, {"id": "P1.2", "startedAt": _START}, "executor")
    M.file_once(broken, "{not json")
    check("rp9 a file that is there and will not parse is a PROBLEM, never read "
          "as not filed: %r" % (M.read_filed_return(broken)[2],),
          M.read_filed_return(broken)[2] is not None
          and M.claims_from_return(root, {"id": "P1.2", "startedAt": _START},
                                   [], root)[1] is not None)
    claims, problem = M.claims_from_return(root, task, [], root)
    check("rp10 `claims_from_return` hands back the current start's `claims` "
          "verbatim, and None for a start with no return or a return without "
          "the field: %r" % (claims,),
          claims == "claims:\n1 n/a" and problem is None
          and M.claims_from_return(root, later, [], root) == (None, None)
          and M.claims_from_return(root, {"id": "P1.1"}, [], root)
          == (None, None))
    dirty = M.return_path(root, {"id": "P1.3", "startedAt": _START}, "executor")
    machine = "/Users/someone/work/proj/docs/audit/audit-plan.json"
    M.file_once(dirty, json.dumps(_executor(
        stamp='audit-stamp:{"manifest":"%s"}' % (machine,))) + "\n")
    with open(dirty, "r", encoding="utf-8", newline="") as fh:
        wrote = fh.read()
    check("rp11 a return carrying a machine path is filed with it scrubbed, "
          "and still parses as the same return otherwise: %r" % (wrote,),
          "someone" not in wrote and "/Users/" not in wrote
          and json.loads(wrote).get("gates") == _executor().get("gates"))
    clean = M.return_path(root, {"id": "P1.4", "startedAt": _START}, "executor")
    plain = json.dumps(_executor(
        stamp='audit-stamp:{"manifest":"docs/audit/audit-plan.json"}')) + "\n"
    M.file_once(clean, plain)
    with open(clean, "r", encoding="utf-8", newline="") as fh:
        check("rp12 THE ALLOW TWIN: a return with only a repo-relative path is "
              "filed byte for byte as given", fh.read() == plain)


_SHA = "0123456789abcdef0123456789abcdef01234567"
_SHA2 = "fedcba9876543210fedcba9876543210fedcba98"


def _answered(commit=_SHA, **over):
    """An `intentCheck` carrying the three answers a phase review writes."""
    block = {"answer": "matches", "commit": commit, "at": "z",
             "redFirst": "proved", "redFirstBasis": "t.py exit 1",
             "inheritedTests": "none-found", "inheritedTestsBasis": "t.py"}
    block.update(over)
    return block


def _entry(tid="P1.1", commit=_SHA, **over):
    """One `tasks` entry of a phase-mode reviewer return."""
    entry = {"id": tid, "commit": commit, "answer": "matches", "note": "n",
             "missing": [], "redFirst": "proved",
             "redFirstBasis": "t.py exit 1, its own case",
             "inheritedTests": "not-asked",
             "inheritedTestsBasis": "the gate runs the whole suite"}
    entry.update(over)
    return entry


def _phase_return(entries):
    return {"findings": [], "preExisting": [],
            "intent": {"answer": "matches", "note": "n", "missing": []},
            "verdict": "clean", "tasks": entries}


def _phase(tasks, key=None, findings=None):
    phase = {"id": "P1", "tasks": tasks}
    if key is not None:
        phase["reviewPerTask"] = key
    if findings is not None:
        phase["review"] = {"findings": findings}
    return phase


def _um_cases(check):
    """`unsupported_match_basis` and its wiring into `return_problems`: a
    reviewer's `matches` note restating the executor's claim with none of the
    task's own words."""
    description = "src is set when the card enters the viewport"
    task = {"id": "P5.3", "description": description}
    quoting_note = ("the diff does what the description says - src is set "
                    "when the card enters the viewport, and nothing more")
    restating_note = ("ships a 200px rootMargin so the card loads near the "
                      "viewport before it is visible")
    check("um1 a `matches` note quoting the task's own clause holds up; one "
          "restating the claim with none of the task's words is named, "
          "quoting both: %r"
          % ((M.unsupported_match_basis(description, quoting_note),
             M.unsupported_match_basis(description, restating_note)),),
          M.unsupported_match_basis(description, quoting_note) is None
          and M.unsupported_match_basis(description, restating_note) is not None
          and description in M.unsupported_match_basis(description, restating_note)
          and restating_note in M.unsupported_match_basis(description,
                                                           restating_note))
    check("um2 no description, or no note, is nothing to grade - never a false "
          "unsupported: %r"
          % ((M.unsupported_match_basis("", restating_note),
             M.unsupported_match_basis(description, "")),),
          M.unsupported_match_basis("", restating_note) is None
          and M.unsupported_match_basis(description, "") is None)

    unsupported = M.return_problems("reviewer", {
        "findings": [], "verdict": "clean",
        "intent": {"answer": "matches", "note": restating_note}}, task)
    held = M.return_problems("reviewer", {
        "findings": [], "verdict": "clean",
        "intent": {"answer": "matches", "note": quoting_note}}, task)
    diverges = M.return_problems("reviewer", {
        "findings": [], "verdict": "findings",
        "intent": {"answer": "diverges", "note": restating_note}}, task)
    check("um3 `return_problems` refuses an unsupported `matches` when it is "
          "handed the task, files a quoting one, and never flags `diverges` "
          "or `cannot-tell` on this basis: %r"
          % ((unsupported, held, diverges),),
          any("unsupported" in p or "quotes no clause" in p for p in unsupported)
          and held == [] and diverges == [])

    own = {"id": "P9.1", "title": "Retire the stale sweep lock",
           "description": "Delete the `sweep_lock` handling from the runner and "
                          "keep `run_all` unchanged.",
           "tests": {"add": ["tests/test_x.py: a held lock is refused with its "
                             "owner named"]}}

    def _graded(note):
        return M.return_problems("reviewer", {
            "findings": [], "verdict": "clean",
            "intent": {"answer": "matches", "note": note}}, own)

    by_title = _graded("the diff retires nothing else - Retire the stale sweep "
                       "lock is what it does")
    by_unmarked = _graded("it removes the sweep lock handling from the runner")
    by_tests_add = _graded("a held lock is refused with the owner named, as "
                           "the case asks")
    check("um4 a `matches` note quoting four words of the task's TITLE, one "
          "quoting a description clause without the backticks the description "
          "carries, and one quoting a `tests.add` clause are each accepted: %r"
          % ((by_title, by_unmarked, by_tests_add),),
          by_title == [] and by_unmarked == [] and by_tests_add == [])

    rule = M.clause_quote_rule()
    paraphrase = _graded("drops the old lock logic from the sweep runner")
    # The over-fire twin of um4: three words of the title is below the span,
    # and a stemmed spelling of its last four is not the words verbatim.
    short_quote = _graded("the diff does retire the stale thing")
    stemmed = _graded("retires the stale sweeps locks")
    check("um5 a pure paraphrase is refused with `clause_quote_rule()` held "
          "verbatim in the refusal, and so are a three-word quote and a "
          "stemmed one: %r" % ((paraphrase, short_quote, stemmed),),
          len(paraphrase) == 1 and rule in paraphrase[0]
          and len(short_quote) == 1 and rule in short_quote[0]
          and len(stemmed) == 1 and rule in stemmed[0])
    check("um6 the rule is built from the span and the text it grades against: "
          "%r" % (rule,),
          str(M.CLAUSE_QUOTE_SPAN) in rule and M.CLAUSE_QUOTE_TEXT in rule
          and rule.count(".") == 1 and M.CLAUSE_QUOTE_SPAN == 4)


    # A description shorter than the span holds no run to quote, so it is graded
    # whole - also when a longer `tests.add` clause is among the task's texts.
    short = {"id": "P1.1", "title": "task 1",
             "description": "change src/f1.txt\n\nAcceptance:",
             "tests": {"add": ["tests/test_f1.py: the f1 case"]}}

    def _short_graded(note):
        return M.return_problems("reviewer", {
            "findings": [], "verdict": "clean",
            "intent": {"answer": "matches", "note": note}}, short)

    whole = _short_graded("as asked: change src/f1.txt\n\nAcceptance:")
    partial = _short_graded("as asked: change src/f1.txt")
    by_clause = _short_graded("covers the f1 case the clause names: "
                              "tests/test_f1.py: the f1 case")
    title_only = _short_graded("it does what the task says")
    check("um7 a description of fewer words than the span, quoted whole, "
          "is held with a longer clause beside it; its twin quoting only part of "
          "it, and one quoting only the short title, are refused, and a clause "
          "quote still holds: %r" % ((whole, partial, by_clause, title_only),),
          whole == [] and by_clause == []
          and len(partial) == 1 and len(title_only) == 1)

    # Each text is judged by its own length: the title holds the span, the
    # description does not, and the note contains the description whole.
    title = "Retire the stale sweep lock from the runner"
    desc = "change src/f1.txt Acceptance:"
    quoted = M._clause_quoted([title, desc], "as asked: change src/f1.txt Acceptance:")
    partial = M._clause_quoted([title, desc], "as asked: change src/f1.txt")
    unrelated = M._clause_quoted([title, desc], "it does something else entirely")
    run = M._clause_quoted([title, desc], "it must retire the stale thing")
    check("um8 a note containing a text shorter than the span whole quotes it "
          "although another text holds the span; part of the short text, an "
          "unrelated note, and a three-word run of the long one do not: %r"
          % ((quoted, partial, unrelated, run),),
          quoted is True and partial is False and unrelated is False
          and run is False)
    longer = M._clause_quoted([title, desc], "so: the stale sweep lock from it")
    check("um9 a text of at least the span is quoted by any run of the span "
          "words, wherever it sits in the text: %r" % (longer,), longer is True)


def _held_cases(check):
    """The per-task review's key, read once per phase and kept by the task, and
    the one property a landing asks of the plan's record under `phase`."""
    t = {"id": "P1.1", "commit": _SHA}
    check("pk1 the key is the task's own when it records one, else its phase's, "
          "else the live config's - and the answer names which it was",
          M.review_key(dict(t, reviewPerTask="always"), _phase([], "phase"),
                       "phase") == ("always", "task")
          and M.review_key(t, _phase([], "always"), "phase") == ("always", "phase")
          and M.review_key(t, _phase([]), "phase") == ("phase", "config"))
    # The second direction: a key recorded nowhere is NOT read as `always`.
    check("pk2 a key recorded nowhere reads the live config, never `always` by "
          "default: %r" % (M.review_key(t, _phase([]), "phase"),),
          M.review_key(t, _phase([]), "phase")[0] == "phase"
          and M.review_key(t, _phase([]), "always")[0] == "always")

    # A round reviewed what its brief showed. A return records that in
    # `shown`; one filed before the list existed records it only in `tasks`.
    rounds = [("r1", {"tasks": [{"id": "P1.1", "commit": "a" * 12}]}, None),
              ("r2", {"tasks": [{"id": "P1.2", "commit": "b" * 12}],
                      "shown": [{"id": "P1.2", "commit": "b" * 12},
                                {"id": "P1.4", "commit": "e" * 12}]}, None),
              ("r3", {"tasks": [], "shown": [{"id": "P1.4",
                                              "commit": "e" * 12}]}, None)]
    seen = M.reviewed_entries(rounds) if hasattr(M, "reviewed_entries") else None
    check("pk5 what each round reviewed is its `tasks` entries and its `shown` "
          "list, keyed on the commit, the first return to name a commit "
          "winning; an older return with no list reads as its entries: %r"
          % (seen,),
          seen == {("P1.1", "a" * 12): "r1", ("P1.2", "b" * 12): "r2",
                   ("P1.4", "e" * 12): "r2"})
    parsed = [M.parse_shown(s) if hasattr(M, "parse_shown") else None
              for s in ("P1.1@%s,P1.4@%s" % ("a" * 12, "e" * 40), "",
                        "P1.1", "P1.1@zz", "P1.1@%s,P1.1@%s" % ("a" * 12,
                                                               "a" * 12))]
    check("pk6 a `--shown` list reads as its (id, commit) pairs in order, and "
          "an empty list, a pair with no commit, a commit that is not hex and "
          "a task named twice each read as a problem with no pairs: %r"
          % (parsed,),
          parsed[0] == ([("P1.1", "a" * 12), ("P1.4", "e" * 40)], None)
          and all(p is not None and p[0] == [] and p[1] for p in parsed[1:]))
    _shown_brief_cases(check)

    with open(os.path.join(_output.PLUGIN_ROOT, "schema",
                           "audit-plan.schema.json"), "r", encoding="utf-8") as fh:
        ic = json.load(fh)["$defs"]["intentCheck"]["properties"]
    check("pk4 the reviewer-only grade is `_refs`'s, and the red-first and "
          "inherited-test words a phase entry may carry are the plan schema's "
          "`intentCheck` enums, so the filing verb holds no vocabulary of its "
          "own: %r" % ((ic.get("redFirst"), ic.get("inheritedTests")),),
          M.REVIEWER_ONLY_RED_FIRST == tuple(_refs.RED_FIRST_REVIEWER_ONLY)
          and list(M.INHERITED_WORDS) == (ic.get("inheritedTests") or {})
          .get("enum")
          and list(M.RED_FIRST_WORDS + M.REVIEWER_ONLY_RED_FIRST)
          == (ic.get("redFirst") or {}).get("enum")
          and M.INTENT_DEFERRED in ((ic.get("answer") or {}).get("enum") or []))

    fix = dict(t, fixes=["P1-R1"])
    linked = [{"id": "P1-R1", "fixTask": "P1.1"}]
    check("pk3 a task is a recorded fix task only while it carries `fixes` and "
          "every finding it names, in its own phase's review, names it as "
          "`fixTask` - the link alone is not the key, and a link moved away "
          "ends it",
          M.is_fix_task(fix, _phase([fix], findings=linked))
          and not M.is_fix_task(t, _phase([t], findings=linked))
          and not M.is_fix_task(fix, _phase([fix], findings=[
              {"id": "P1-R1", "fixTask": "P1.9"}]))
          and not M.is_fix_task(fix, _phase([fix], findings=[])))

    ok = dict(t, reviewPerTask="phase", intentCheck=_answered())
    deferred = dict(t, reviewPerTask="phase",
                    intentCheck={"answer": "deferred", "commit": _SHA})
    check("pp1 ALLOW: under `phase`, a task whose intentCheck carries the three "
          "answers bound to its commit passes the property",
          M.landing_refusals(_phase([ok]), "phase") == [])
    check("pp2 a task closed `deferred` fails the property, named by id",
          [r[0] for r in M.landing_refusals(_phase([deferred]), "phase")]
          == ["P1.1"])
    missing = []
    for field in ("answer", "redFirst", "inheritedTests"):
        block = _answered()
        block.pop(field)
        if not M.landing_refusals(_phase([dict(ok, intentCheck=block)]), "phase"):
            missing.append(field)
    check("pp3 each of the three answers removed alone fails the property: %r"
          % (missing,), missing == [])
    check("pp4 answers bound to another commit fail the property - the task's "
          "own commit moved, or the answer's",
          M.landing_refusals(_phase([dict(ok, commit=_SHA2)]), "phase")
          and M.landing_refusals(_phase([dict(ok, intentCheck=_answered(
              commit=_SHA2))]), "phase"))
    check("pp5 an inherited-test `not-asked` needs its basis",
          M.landing_refusals(_phase([dict(ok, intentCheck=_answered(
              inheritedTests="not-asked", inheritedTestsBasis=""))]), "phase")
          and not M.landing_refusals(_phase([dict(ok, intentCheck=_answered(
              inheritedTests="not-asked", inheritedTestsBasis="whole suite"))]),
              "phase"))
    fixed = dict(fix, reviewPerTask="phase",
                 intentCheck={"answer": "not-asked", "basis": "a fix task",
                              "commit": _SHA})
    check("pp6 ALLOW: a recorded fix task closed `not-asked` with its basis "
          "passes; the same record on a task with no `fixes` fails",
          M.landing_refusals(_phase([fixed], findings=linked), "phase") == []
          and M.landing_refusals(_phase([dict(fixed, fixes=None)],
                                        findings=linked), "phase"))
    # The second direction: the property must not fire where G1 is off.
    check("pp7 ALLOW: a task whose key reads `always` - its own, its phase's or "
          "the live config's - and a task with no commit are not asked",
          M.landing_refusals(_phase([dict(deferred, reviewPerTask="always")]),
                             "phase") == []
          and M.landing_refusals(_phase([{"id": "P1.1", "intentCheck": {}}]),
                                 "phase") == []
          and M.landing_refusals(_phase([dict(t, intentCheck={})]),
                                 "always") == [])

    # ---- the phase return ----------------------------------------------------
    two = _phase([dict(t, reviewPerTask="phase"),
                  {"id": "P1.2", "commit": _SHA2, "reviewPerTask": "phase"}])
    good = _phase_return([_entry(), _entry("P1.2", _SHA2)])
    check("ps1 ALLOW: a phase return with one whole entry per task owed an "
          "answer has no problem: %r"
          % (M.phase_return_problems(good, two, "phase", {}),),
          M.phase_return_problems(good, two, "phase", {}) == [])
    short = M.phase_return_problems(_phase_return([_entry()]), two, "phase", {})
    check("ps2 a return lacking the entry of a task owed an answer is refused "
          "naming that task: %r" % (short,),
          any("P1.2" in p for p in short))
    stray = M.phase_return_problems(_phase_return(
        [_entry(), _entry("P1.2", _SHA2), _entry("P9.9")]), two, "phase", {})
    moved = M.phase_return_problems(_phase_return(
        [_entry(), _entry("P1.2", _SHA)]), two, "phase", {})
    check("ps3 an entry naming a task outside the phase, or a commit other than "
          "the one its task records, is named: %r" % ((stray, moved),),
          any("P9.9" in p for p in stray) and any(_SHA[:12] in p for p in moved))
    earlier = M.phase_return_problems(
        good, two, "phase", {("P1.1", _SHA): ("returns/P1/x.reviewer.json", {})})
    check("ps4 an entry for a commit an earlier filed return already answers is "
          "refused, and the task it names is then not owed: %r" % (earlier,),
          any("already answers" in p for p in earlier)
          and M.phase_return_problems(
              _phase_return([_entry("P1.2", _SHA2)]), two, "phase",
              {("P1.1", _SHA): ("returns/P1/x.reviewer.json", {})}) == [])
    lacking = []
    for key in M.PHASE_ENTRY_KEYS:
        entry = _entry()
        entry.pop(key)
        if not M.phase_return_problems(_phase_return(
                [entry, _entry("P1.2", _SHA2)]), two, "phase", {}):
            lacking.append(key)
    check("ps5 every key of the entry is one whose absence is refused: %r"
          % (lacking,), lacking == [])
    bare = M.phase_return_problems(_phase_return(
        [_entry(inheritedTestsBasis=""), _entry("P1.2", _SHA2)]), two, "phase",
        {})
    check("ps6 `not-asked` with no basis is refused", bare != [])
    check("ps7 a return with no `tasks` array at all is refused as the old "
          "definition's shape, naming the entries it owes",
          any("P1.1" in p for p in M.phase_return_problems(
              dict(good, tasks=None), two, "phase", {})))
    check("ps8 the phase return's path is keyed on the head its brief was "
          "computed at: %r" % (M.phase_return_rel("P1", _SHA),),
          M.phase_return_rel("P1", _SHA)
          == "returns/P1/%s.reviewer.json" % (_SHA,))


def _shown_brief_cases(check):
    """The record a phase brief writes of the set it showed, read back: absent
    is not unreadable, and the refusal compares sets, not their order."""
    import shutil
    import tempfile
    root = tempfile.mkdtemp(prefix="fr-shown-brief-")
    try:
        head = "c" * 40
        pairs = [("P1.1", "a" * 40), ("P1.4", "e" * 40)]
        none = M.read_shown_brief(root, "P1", head)
        path = M.shown_brief_path(root, "P1", head)
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(M.shown_brief_text(head, pairs))
        back = M.read_shown_brief(root, "P1", head)
        other_head = M.read_shown_brief(root, "P1", "d" * 40)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        broken = M.read_shown_brief(root, "P1", head)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    check("pk7 a brief's shown record reads back as the pairs it was written "
          "with; a head with no record reads as none, not as a problem; a "
          "record that will not parse reads as a problem, not as none: %r"
          % ((none, back, other_head, broken),),
          none == (None, None) and back == (pairs, None)
          and other_head == (None, None)
          and broken[0] is None and bool(broken[1]))
    same = M.shown_brief_refusal(pairs, list(reversed(pairs)), "p", head)
    empty_ok = M.shown_brief_refusal([], None, "p", head)
    absent = M.shown_brief_refusal(pairs, None, "p", head)
    fewer = M.shown_brief_refusal(pairs, pairs[:1], "p", head)
    extra = M.shown_brief_refusal([], pairs[:1], "p", head)
    want = "P1.1@%s,P1.4@%s" % ("a" * 40, "e" * 40)
    check("pk8 the refusal names the set the brief showed when the return "
          "carries none or another, and is None for the same pairs in another "
          "order or for a brief that showed nothing filed without `--shown`: %r"
          % ((same, empty_ok, absent, fewer, extra),),
          same is None and empty_ok is None
          and absent and want in absent and "no `--shown`" in absent
          and fewer and want in fewer
          and extra and "showed no task" in extra)


def _absent(*_args, **_kw):
    """Stands in for a function the module does not define yet, so a case asks
    its question and fails it rather than raising out of the block."""
    return None


def _helper_block():
    """A red-first block as `stamp-verification.py red` writes it - its own
    `red_verdict` over a run with no HEAD baseline - never a hand-typed copy."""
    import _loader                                 # noqa: E402  (load_script)
    sv = _loader.load_script("stamp-verification.py",
                             modname="stamp_verification_for_fr")
    run = {"cmd": ["python3", "tests/test_mine.py"], "code": 1,
           "text": "AssertionError\n", "problem": None, "second": None,
           "head": None, "fix": None}
    ctx = {"root": None, "implementation": [], "tests": ["tests/test_mine.py"],
           "cases": [], "symbols": [], "dropped": [], "new": [],
           "head_files": None, "head_defs": None, "head_modules": None,
           "path": None}
    block = sv.red_verdict(run, ctx)[2]
    # `drive-phase.py submit` marks the block it files from the helper's output.
    return dict(block, source=M.HELPER_SOURCE) if isinstance(block, dict) else block


def _mechanical_cases(check):
    """The answers of a phase review a script gives: the red-first word when
    the executor's block is the helper's, and `not-asked` when the gate runs the
    whole project - filled at filing, and left to the reviewer everywhere else."""
    helper_red = getattr(M, "helper_red_first", _absent)
    gate_reading = getattr(M, "gate_reading", _absent)
    is_test = getattr(M, "is_test_path", _absent)
    answers_of = getattr(M, "mechanical_answers", _absent)
    complete = getattr(M, "complete_phase_return", _absent)

    block = _helper_block()
    typed = {"status": "proved", "basis": "python3 t.py exit 1", "at": "z"}
    mark = getattr(M, "HELPER_SOURCE", None)
    bare = dict((k, v) for k, v in block.items() if k != "source")
    check("ma1 the helper's own block - written by stamp-verification's "
          "`red_verdict`, not typed here - reads as the helper's only once "
          "`drive-phase.py submit` has marked it; the helper's exact words with "
          "no mark, a block typed by hand with the same word, and a mark of "
          "another value are not: %r" % ((block,),),
          isinstance(block, dict) and bool(mark)
          and helper_red(_executor(redFirst=block)) == block
          and helper_red(_executor(redFirst=bare)) is None
          and helper_red(_executor(redFirst=dict(bare, source="typed"))) is None
          and helper_red(_executor(redFirst=typed)) is None
          and helper_red(None) is None)

    build = {"test": "python3 -m pytest tests", "sweep": "python3 tools/sweep.py",
             "selftests": "python3 tools/sweep-selftests.py"}

    def kind(entries):
        resolved = [(e, build.get(e, e)) for e in entries]
        return (gate_reading(build, resolved) or (None, ""))[0]
    whole = [kind(["sweep"]), kind(["npx vitest run"]), kind(["true"]),
             kind(["python3 tools/sweep-selftests.py"]), kind(["pytest"]),
             kind(["npm test"]), kind(["pytest -q"]), kind(["go test ./..."])]
    named = [kind(["python3 tests/test_refund.py --selftest"]),
             kind(["python3 -m pytest -k refund"]),
             kind(["pytest tests/test_a.py::test_b"]),
             kind(["npx vitest run --testNamePattern=refund"]),
             kind(["sweep", "python3 tests/test_refund.py"])]
    unknown = [kind([]), kind(["unit:api"]), kind(["python3 'unclosed"]),
               kind(["test"])]
    check("ma2 a gate reads as the whole project only when every entry resolves "
          "and each command is its runner with no operand and no flag outside "
          "the no-selection set; one naming a test file or a selection flag "
          "selects named tests, and no entry, an unresolved `key:project`, a "
          "command that will not split, or a runner handed a bare test "
          "directory is unknown: %r"
          % ((whole, named, unknown),),
          whole == ["whole"] * 8 and named == ["named"] * 5
          and unknown == ["unknown"] * 4)
    selecting = ("pytest -m unit", "pytest --deselect x",
                 "go test ./internal/auth/...", "cargo test auth::login",
                 "npx jest src/auth", "npx jest --testPathPattern auth",
                 "npx vitest run src/auth", "python -m unittest pkg.test_auth")
    read = dict((c, gate_reading({}, [(c, c)]) or (None, ""))
                for c in selecting)
    check("ma9 a command passing its runner an operand or a flag the reading "
          "does not know to select nothing reads `unknown`, never `whole`, and "
          "its basis names what was passed - the allow twins are ma2's bare "
          "runners: %r" % (read,),
          all(read[c][0] == "unknown" for c in selecting)
          and "`-m`" in read["pytest -m unit"][1]
          and "`auth::login`" in read["cargo test auth::login"][1]
          and "`pkg.test_auth`" in read["python -m unittest pkg.test_auth"][1])
    # A package script other than `test`, and a script file the plan's build
    # commands do not declare, are operands; each allow twin below is the
    # mutation that reads every script as part of its runner gone the other way.
    sweep = "python3 tools/sweep-selftests.py"
    declared = {"selftests": sweep, "unit": "npm run test:unit"}
    scripts = dict((label, (gate_reading(b, r) or (None, ""))) for label, b, r in (
        ("npm run test:unit", {}, [("npm run test:unit",) * 2]),
        ("unit key", declared, [("unit", "npm run test:unit")]),
        ("node scripts/test.js", {}, [("node scripts/test.js",) * 2]),
        ("undeclared sweep", {}, [(sweep, sweep)]),
        ("declared with more", {"u": "node scripts/test.js --only unit"},
         [("node scripts/test.js",) * 2]),
        ("npm test", {}, [("npm test",) * 2]),
        ("npm run test", {}, [("npm run test",) * 2]),
        ("yarn run test", {}, [("yarn run test",) * 2]),
        ("selftests key", declared, [("selftests", sweep)]),
        ("declared sweep -q", declared, [(sweep + " -q",) * 2])))
    check("ma12 a package script other than `test`, and a script file run by an "
          "interpreter that `meta.buildCommands` does not declare as a command of "
          "its own, read `unknown` with the script named; `npm test`, "
          "`npm run test` and a declared sweep read `whole`: %r" % (scripts,),
          [k for k, v in scripts.items() if v[0] == "unknown"] == [
              "npm run test:unit", "unit key", "node scripts/test.js",
              "undeclared sweep", "declared with more"]
          and [k for k, v in scripts.items() if v[0] == "whole"] == [
              "npm test", "npm run test", "yarn run test", "selftests key",
              "declared sweep -q"]
          and "`test:unit`" in scripts["npm run test:unit"][1]
          and "`scripts/test.js`" in scripts["node scripts/test.js"][1]
          and "`tools/sweep-selftests.py`" in scripts["undeclared sweep"][1])
    paths = dict((p, bool(is_test(p))) for p in (
        "tests/test_refund.py", "lib/specs/test__x.rb",
        "tools/ui-tests/a.test.js", "src/b.spec.ts", "pkg/x_test.go",
        "tests/unit/helpers.py", "src/refund.py", "tests", "tools/sweep.py",
        "docs/testing.md"))
    check("ma3 a test path is a file named as a test or one inside a test "
          "directory; a source file, a runner and a bare test directory are "
          "not: %r" % (paths,),
          [p for p, v in paths.items() if v] == [
              "tests/test_refund.py", "lib/specs/test__x.rb",
              "tools/ui-tests/a.test.js", "src/b.spec.ts", "pkg/x_test.go",
              "tests/unit/helpers.py"])

    rel = "returns/P1.1/20260101T000000Z.executor.json"
    got = answers_of((rel, _executor(redFirst=block), None),
                     ("whole", "the gate runs the whole project")) or ({}, {})
    check("ma4 a helper block and a whole-project gate give every mechanical field "
          "- the helper's word, a basis quoting its basis and naming the "
          "return, and `not-asked` with the gate's basis - and owe nothing: %r"
          % (got,),
          got[0].get("redFirst") == block["status"]
          and block["basis"] in got[0].get("redFirstBasis", "")
          and rel in got[0].get("redFirstBasis", "")
          and got[0].get("inheritedTests") == "not-asked"
          and "whole project" in got[0].get("inheritedTestsBasis", "")
          and got[1] == {})
    owed_typed = answers_of((rel, _executor(redFirst=typed), None),
                            ("named", "the gate names tests/test_a.py")) or ({}, {})
    owed_none = answers_of((rel, None, None), ("whole", "w")) or ({}, {})
    owed_bad = answers_of((rel, None, "%s cannot be read as JSON" % rel),
                          ("unknown", "unit:api resolves to nothing")) or ({}, {})
    check("ma5 REFUSAL TWINS of ma4: a hand-typed red-first, a gate naming "
          "tests, no executor return and an unreadable one each leave that "
          "answer to the reviewer, the reason said: %r"
          % ((owed_typed, owed_none, owed_bad),),
          set(owed_typed[0]) == set() and set(owed_typed[1]) == {
              "redFirst", "inheritedTests"}
          and "tests/test_a.py" in owed_typed[1]["inheritedTests"]
          and set(owed_none[0]) == {"inheritedTests", "inheritedTestsBasis"}
          and rel in owed_none[1].get("redFirst", "")
          and "cannot be read" in owed_bad[1].get("redFirst", "")
          and "unit:api" in owed_bad[1].get("inheritedTests", ""))

    two = _phase([{"id": "P1.1", "commit": _SHA, "reviewPerTask": "phase"},
                  {"id": "P1.2", "commit": _SHA2, "reviewPerTask": "phase"}])
    computed = {"P1.1": got[0], "P1.2": owed_typed[0]}
    bare = _entry()
    for key in ("redFirst", "redFirstBasis", "inheritedTests",
                "inheritedTestsBasis"):
        bare.pop(key)
    filed, filled, problems = complete(
        _phase_return([bare, _entry("P1.2", _SHA2)]), computed) or (
            {}, {}, ["not completed"])
    entry = ((filed.get("tasks") or [{}])[0]) if isinstance(filed, dict) else {}
    check("ma6 a phase return filed without the mechanical fields is completed "
          "from the executor's filed block and the gate's shape, the filled "
          "fields recorded under `computedAnswers`, and the completed return "
          "has no problem: %r" % ((entry, filled, problems),),
          problems == [] and entry.get("redFirst") == block["status"]
          and entry.get("inheritedTests") == "not-asked"
          and filed.get("computedAnswers") == {"P1.1": [
              "redFirst", "redFirstBasis", "inheritedTests",
              "inheritedTestsBasis"]}
          and M.phase_return_problems(filed, two, "phase", {}) == [])
    short = _entry("P1.2", _SHA2)
    short.pop("inheritedTests")
    short.pop("redFirst")
    filed2, _f2, p2 = complete(_phase_return([bare, short]), computed) or (
        {}, {}, [])
    left = M.phase_return_problems(filed2, two, "phase", {}) if filed2 else []
    check("ma7 REFUSAL TWIN of ma6: the task whose red-first the helper did not "
          "grade and whose gate names tests gets neither filled, so the entry "
          "lacking them is refused naming each: %r" % (left,),
          p2 == [] and any("P1.2" in p and "`redFirst`" in p for p in left)
          and any("P1.2" in p and "`inheritedTests`" in p for p in left))
    same, same_filled, same_p = complete(_phase_return([_entry(
        redFirst=block["status"]), _entry("P1.2", _SHA2)]), computed) or (
            {}, {"x": 1}, ["not completed"])
    # The computed red-first here is the helper's `could-not-prove`, so a typed
    # `proved` LOWERS the work: the disagreement an escalation does not cover.
    _d, _df, differ = complete(_phase_return([_entry(
        redFirst="proved"), _entry("P1.2", _SHA2)]), computed) or (
            {}, {}, [])
    _t, _tf, forged = complete(dict(_phase_return([bare]), computedAnswers={
        "P1.1": ["redFirst"]}), computed) or ({}, {}, [])
    check("ma8 a reviewer word equal to the computed one files as typed and is "
          "not recorded as computed; one that differs without escalating, and "
          "a typed `computedAnswers`, are refused by name: %r"
          % ((same_filled, same_p, differ, forged),),
          block["status"] != "proved"
          and same_p == [] and same_filled == {}
          and "computedAnswers" not in same
          and same.get("tasks", [{}])[0].get("redFirstBasis")
          == _entry()["redFirstBasis"]
          and any("'proved'" in p and "P1.1" in p for p in differ)
          and any("computedAnswers" in p for p in forged))

    up = _entry(redFirst="not-proved", redFirstBasis="no red was seen",
                inheritedTests="flagged",
                inheritedTestsBasis="test_b passes with the branch deleted")
    esc, esc_filled, esc_p = complete(_phase_return([up, _entry(
        "P1.2", _SHA2)]), computed) or ({}, {}, ["not completed"])
    kept = (esc.get("tasks") or [{}])[0] if isinstance(esc, dict) else {}
    over = (esc.get("computedOverridden") or {}).get("P1.1", {}) \
        if isinstance(esc, dict) else {}
    check("ma10 a typed answer only a human settles - `not-proved` over a "
          "computed red-first, `flagged` over a computed `not-asked` - is an "
          "escalation: it files with its own word and basis, nothing filled "
          "over it, the computed word recorded as overridden, and the return "
          "has no problem: %r" % ((kept, esc_filled, over, esc_p),),
          esc_p == [] and esc_filled == {}
          and kept.get("redFirst") == "not-proved"
          and kept.get("redFirstBasis") == "no red was seen"
          and kept.get("inheritedTests") == "flagged"
          and kept.get("inheritedTestsBasis")
          == "test_b passes with the branch deleted"
          and over.get("redFirst", {}).get("computed") == block["status"]
          and over.get("inheritedTests", {}).get("computed") == "not-asked"
          and "computedAnswers" in esc
          and M.phase_return_problems(esc, two, "phase", {}) == [])
    no_basis = dict(up)
    no_basis.pop("inheritedTestsBasis")
    _n, _nf, unsaid = complete(_phase_return([no_basis, _entry(
        "P1.2", _SHA2)]), computed) or ({}, {}, [])
    lower = _entry(inheritedTests="none-found",
                   inheritedTestsBasis="read every test")
    _l, _lf, lowered = complete(_phase_return([lower, _entry(
        "P1.2", _SHA2)]), computed) or ({}, {}, [])
    _o, _of, forged_over = complete(dict(_phase_return([bare]),
                                         computedOverridden={"P1.1": {}}),
                                    computed) or ({}, {}, [])
    check("ma11 REFUSAL TWINS of ma10: an escalation typed without its basis, a "
          "typed `none-found` over a computed `not-asked`, and a typed "
          "`computedOverridden` are each refused by name: %r"
          % ((unsaid, lowered, forged_over),),
          any("P1.1" in p and "inheritedTestsBasis" in p for p in unsaid)
          and any("P1.1" in p and "none-found" in p for p in lowered)
          and any("computedOverridden" in p for p in forged_over))


# A return as a committed one is filed before a start carried anything finer
# than its second: the key is `startedAt` with the punctuation stripped, and the
# body is the executor's shape plus the stamp the submit takes.
_COMMITTED_AT = "2026-10-13T11:23:43Z"
_COMMITTED_KEY = "20261013T112343Z"


def _same_second_cases(check):
    root = _harness.fixture_root("filed-returns-same-second-")
    try:
        first = M.next_start_at(None, _COMMITTED_AT)
        second = M.next_start_at(first, _COMMITTED_AT)
        paths = [M.return_path(root, {"id": "P1.9", "startedAt": at}, "executor")
                 for at in (first, second)]
        committed = os.path.join(root, M.RETURNS_DIRNAME, "P1.9",
                                 "%s.executor.json" % (_COMMITTED_KEY,))
        os.makedirs(os.path.dirname(committed))
        with open(committed, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(_executor(), indent=2) + "\n")
        found = M.read_filed_return(paths[0])
        check("ss1 two starts of one task in the same second get distinct return "
              "paths, and a return filed under the old one-second key is still "
              "found for the start it answers: %r" % ((first, second, paths),),
              first == _COMMITTED_AT and paths[0] != paths[1]
              and os.path.normcase(paths[0]) == os.path.normcase(committed)
              and found[1] == _executor() and found[2] is None
              and M.read_filed_return(paths[1]) == (None, None, None))
        # The twin, for the guard that always fires: a start in a later second
        # keeps the wall clock, and only a clock at or behind the last start is
        # moved - to the first second after it, so the order of starts holds.
        later = M.next_start_at(_COMMITTED_AT, "2026-10-13T11:23:50Z")
        behind = M.next_start_at(_COMMITTED_AT, "2026-10-13T11:23:40Z")
        check("ss2 a start in a later second keeps its own clock reading, and one "
              "whose clock reads at or before the last start is the second after "
              "it: %r" % ((later, behind, second),),
              later == "2026-10-13T11:23:50Z"
              and behind == "2026-10-13T11:23:44Z" == second)
    finally:
        _harness.remove_tree(root)


def _case_binding_cases(check):
    """A declared test is bound to the case that carries it by id, never by the
    wording of a title. The entries and printed labels are the ones the
    phase's own filed returns drew false gaps over: three entries sharing the id
    `gx1` in three suites, an entry covering several ids (`sv35 sv36`), and a
    clause no title carries."""
    add = ["tests/test__manifest_phases.py: the gate-entry shape "
           "predicate reports an entry naming one path twice",
           "tests/test_audit_task.py: add, add --from-file and "
           "scope --gate refuse a malformed gate entry",
           "tests/test_stamp_verification.py: (clause + detail)"]
    task = {"tests": {"add": add}}
    printed = ["gx1 the gate-entry shape predicate reports an entry whose first "
               "path word is a suite file", "gx2 ...and the reason names the paths",
               "sv35 first of four", "sv36 second", "plain unidentified label"]
    right = M.case_binding_gaps(task, ["gx1", "gx2", ["sv35", "sv36"]], printed)
    unprinted = M.case_binding_gaps(task, ["gx1", "gx9", "sv99"], printed)
    missing = M.case_binding_gaps(task, ["gx1", None], printed)
    absent = M.case_binding_gaps(task, None, printed)
    # The deny twin of the id match: a bound word that is only a PREFIX of a
    # printed id, or the first word of an id-less label, is no printed case.
    prefix = M.case_binding_gaps(task, ["gx", "gx2", "sv3"], printed)
    unknown = M.case_binding_gaps(task, ["gx1", "gx9", "anything"], None)
    check("cb1 a return binding each tests.add entry to a printed case id draws "
          "no gap regardless of the title wording, while an unprinted id or a "
          "missing binding draws a gap naming the entry (%r)"
          % ((right, unprinted, missing, absent, prefix, unknown),),
          right == []
          and len(unprinted) == 2 and unprinted[0].startswith(add[1])
          and "`gx9`" in unprinted[0] and unprinted[1].startswith(add[2])
          and "`sv99`" in unprinted[1]
          and len(missing) == 2 and missing[0].startswith(add[1])
          and "no case id" in missing[0] and missing[1].startswith(add[2])
          and len(absent) == 3 and all(g.startswith(e) and "no case id" in g
                                       for g, e in zip(absent, add))
          and [g.split(" - ")[0] for g in prefix] == [add[0], add[2]]
          and unknown == [])
    check("cb2 a task declaring nothing has no gap, and a binding longer than "
          "the declared list adds none (%r)"
          % ((M.case_binding_gaps({}, None, printed),
              M.case_binding_gaps(task, ["gx1", "gx2", "sv35", "extra9"], printed)),),
          M.case_binding_gaps({}, None, printed) == []
          and M.case_binding_gaps({"tests": {"add": []}}, ["x1"], printed) == []
          and M.case_binding_gaps(task, ["gx1", "gx2", "sv35", "extra9"],
                                  printed) == [])
    # A command that ran suite A while the task binds ids in suites A and B:
    # A's ids are graded against A's labels; B's are not checked, whatever the
    # labels say, and the reason is that the suite was not run - never that the
    # suite "did not print" it.
    two = {"tests": {"add": ["tests/test_audit_task.py: first suite case",
                             "tests/test_commit_task_work.py: second suite case"]}}
    ran = ["python3", "tests/test_audit_task.py", "--selftest"]
    seen_a = ["aa1 first suite case"]
    graded = M.case_binding_gaps(two, ["aa1", "bb1"], seen_a, ran)
    wrong_a = M.case_binding_gaps(two, ["aa9", "bb1"], seen_a, ran)
    skipped = M.case_binding_unchecked(two, ran)
    both = M.case_binding_unchecked(two, ran + ["tests/test_commit_task_work.py"])
    blind = M.case_binding_unchecked(two, ["python3", "tools/sweep-selftests.py"])
    check("cb4 an id bound to a case in a suite the submit did not run is "
          "reported not checked, while an id in the suite it ran is graded "
          "against that suite's labels (%r)"
          % ((graded, wrong_a, skipped, both, blind),),
          graded == []
          and len(wrong_a) == 1 and wrong_a[0].startswith(two["tests"]["add"][0])
          and "`aa9`" in wrong_a[0]
          and len(skipped) == 1 and skipped[0].startswith(two["tests"]["add"][1])
          and "not checked" in skipped[0] and "did not print" not in skipped[0]
          and both == [] and blind == [])
    unchecked = M.case_binding_unchecked(two, ran)
    named = {M.CASES_FIELD, M.GAPS_FIELD, M.UNCHECKED_FIELD}
    check("cb5 the sentences `case_binding_unchecked` gives are filed under a "
          "field of their own, distinct from the claim and from the gaps, and a "
          "return carrying it is still whole: %r"
          % ((M.UNCHECKED_FIELD, unchecked),),
          len(named) == 3 and len(unchecked) == 1
          and M.return_problems("executor", _executor(
              **{M.UNCHECKED_FIELD: unchecked, M.GAPS_FIELD: []})) == [])
    check("cb6 `unchecked_suite` gives the suite of the entry a sentence opens "
          "with, and None for text that opens with no declared entry: %r"
          % ((M.unchecked_suite(two, unchecked[0]),
              M.unchecked_suite(two, "tests/other.py: x - not checked: no"),
              M.unchecked_suite(two, two["tests"]["add"][1])),),
          M.unchecked_suite(two, unchecked[0]) == "tests/test_commit_task_work.py"
          and M.unchecked_suite(two, "tests/other.py: x - not checked: no") is None
          and M.unchecked_suite(two, two["tests"]["add"][1]) is None)
    shape = [M.return_problems("executor", _executor(casesAdded=v))
             for v in (["gx1"], [["sv35", "sv36"], "gx1"], "gx1", [7], [[]], [""])]
    check("cb3 the shape takes a list of ids or id lists and refuses any other "
          "`casesAdded`, and a return without the field is still whole (%r)"
          % (shape, ),
          shape[0] == [] and shape[1] == []
          and all(len(p) == 1 and "casesAdded" in p[0] for p in shape[2:])
          and M.return_problems("executor", _executor()) == [])


def _case_id_title_cases(check):
    import _loader                                 # noqa: E402  (load_script)
    clause = ("a filed title of one case-id token, then the clause verbatim, "
              "then its detail, names that clause; a paraphrase or an id glued "
              "to the clause does not")
    names = M.title_names_clause
    accepted = [names("se3 " + clause, clause),
                names("ldoc1 " + clause + " (3 of 3)", clause),
                names("cas60 " + clause, clause)]
    refused = [names("se3 a paraphrase of the clause", clause),
               names("se3 ldoc1 " + clause, clause),
               names("se3" + clause, clause),
               names("se3  " + clause, clause),
               names("plain " + clause, clause),
               names("se3 " + clause + "s and more", clause),
               names("se3 " + clause + " extra", clause),
               names("se3 ", clause)]
    runner = _loader.load_script("_runner_output.py")
    shared = M._CASE_ID_TOKEN.pattern == runner._HOUSE_CASE_ID.pattern
    check(clause + " (id-prefixed titles accepted, paraphrase, two ids, glued "
          "id, run-on clause refused, id shape is the runner's own: %r)"
          % ((accepted, refused, shared),),
          accepted == [True] * 3 and refused == [False] * 8
          and shared)


def _clause_marker_cases(check):
    import _loader                                 # noqa: E402  (load_script)
    lookup = _loader.load_script("audit-lookup.py")
    brief = "\n".join(lookup.CLAUSE_QUOTING_LINES)
    marker = M._CONTRADICTED_CLAUSE_MARKER
    # Written exactly as the brief directs: the issue STARTS with the marker.
    directed = {"severity": "low", "issue": marker + " (3): the diff narrows it"}
    # The deny twin: the same complaint in other words carries no marker, so the
    # floor leaves it low - it is what fails if the match is widened to guess.
    reworded = {"severity": "low", "issue": "the diff diverges from the clause"}
    floored = M.floor_contradicted_clause([directed, reworded])
    check("the reviewer brief's clause-quoting lines state the contradicted-clause "
          "marker built from the constant the floor matches, so a finding written "
          "as the brief directs is floored to med (%r)"
          % ((brief.count(marker), [f["severity"] for f in floored]),),
          brief.count(marker) == 1 and 'start the issue with "%s"' % marker in brief
          and [f["severity"] for f in floored] == ["med", "low"])


def _falsifiers_cases(check):
    """A return that still carries `falsifiers` (an agent body older than the
    retirement may) is judged on its other fields alone, whatever the field
    holds, and the module reads it nowhere."""
    mutation = {"file": "a.py", "find": "x", "replace": "y", "command": ["t"]}
    held = {"object": {"t.py: c": mutation}, "list": ["t.py: c"],
            "inner-string": {"t.py: c": "x"}, "scalar": 7}
    said = dict((name, M.return_problems("executor", _executor(falsifiers=value)))
                for name, value in sorted(held.items()))
    check("fz1 a `falsifiers` field of any shape adds no problem to a return "
          "that is otherwise whole: %r" % (said,),
          all(problems == [] for problems in said.values())
          and M.return_problems("executor", _executor()) == [])
    broken = _executor(falsifiers={"t.py: c": mutation})
    del broken["stamp"]
    check("fz2 the field does not hide the fault a return really has: one "
          "missing stamp is still the one problem: %r"
          % (M.return_problems("executor", broken),),
          len(M.return_problems("executor", broken)) == 1
          and "`stamp`" in M.return_problems("executor", broken)[0])
    demanded = {}
    for key in ("gates", "outcome", "testsAdded", "redFirst", "stamp"):
        short = _executor()
        del short[key]
        demanded[key] = M.return_problems("executor", short)
    check("fz2b an executor return missing any one key it demands is refused "
          "with exactly one problem, and it names that key: %r" % (demanded,),
          all(len(found) == 1 and "`%s`" % (key,) in found[0]
              for key, found in demanded.items()))
    gone = [name for name in ("return_falsifiers", "falsifier_gaps",
                              "RETURN_FALSIFIERS") if hasattr(M, name)]
    check("fz3 the module holds none of the falsifier readings (%r still "
          "defined)" % (gone,), gone == [])


def _session_claims_cases(check):
    """The `claims:` paragraph of a writer session's last message, from the
    message to the commit message's paragraphs."""
    import _loader                                 # noqa: E402  (load_script)
    drive = _loader.load_script("drive-phase.py", modname="audit_drive_claims")
    commit = _loader.load_script("_scoped_commit.py")
    lift = getattr(M, "claims_block", lambda _message: "absent")
    claims = "claims:\n1 src/a.py:1 is the change\n  wrapped onto a second line\n2 n/a"
    tail = '\n{"1": {"delivered": false, "reason": "r"}}\n'
    message = "All done.\n\n%s\n\nDependants: none.\n%s" % (claims, tail)
    sha = "sha256:" + "a" * 64
    row = {"runId": "R1", "testedState": {"scopeDigest": sha}}

    def filed(last, why=None):
        body = drive.writer_return({"id": "P1.1"}, ["src/a.py"],
                                   {"status": "not-attempted", "basis": "b"},
                                   "audit-stamp: v2 x", last, why)
        body[M.TREE_DIGEST_FIELD] = sha
        task = {"id": "P1.1", "startedAt": _START}
        record, _why = M.claim_record(None, task, body, _START)
        task[M.WRITER_CLAIM_FIELD] = record
        return task

    def carried(task):
        return M.claims_from_return(_harness.fixture_root("claims-"), task, [],
                                    None)

    def line(task):
        return M.record_verdict_binding(
            task, {"state": "bound", "measured": row})[1]

    task = filed(message)
    got, problem = carried(task)
    paragraphs = commit.commit_message("h", "Co: x", got)
    check("sc1 a last message holding a claims: block puts the block in the task "
          "commit's message, as its own paragraph with nothing of the message "
          "around it: %r" % ((got, problem, paragraphs),),
          problem is None and paragraphs == ["h", claims, "Co: x"])
    check("sc2 ...and the binding line of that record says nothing about a "
          "missing block: %r" % (line(task),),
          "claims:` paragraph" not in line(task))

    got = [lift("```\n%s\n```\n" % (claims,)),
           lift("%s\n%s" % (claims, tail)),
           lift("claims:\n1 old\n\nthen\n\n%s" % (claims,)),
           lift("claims:\n\n1 spaced from its head\n"),
           lift(claims.replace("\n", "\r\n"))]
    check("sc3 the block ends at a closing fence or at the answer object, the "
          "last of two wins, a blank line under the head is stepped over, and "
          "CRLF reads as LF: %r" % (got,),
          got == [claims, claims, claims, "claims:\n1 spaced from its head",
                  claims])
    got = [lift("All done." + tail), lift("the claims: were checked"),
           lift("claims:\n"), lift("claims:\n\n" + tail.lstrip()), lift(None)]
    check("sc4 a message with no paragraph headed `claims:` gives none - prose "
          "naming the word, a bare head, a head over the answer object, no "
          "message: %r" % (got,), got == [None] * 5)

    none = filed("All done." + tail)
    lost = filed(None, "its stream holds no result text")
    got = (carried(none), line(none), line(lost),
           M.record_verdict_binding(none, {"state": "no-gate"})[1])
    check("sc5 with no block the commit carries no claims and the claims line "
          "says the session's last message held none - bound or not compared - "
          "and a message that could not be read is said as unread, not as "
          "holding none: %r" % (got,),
          got[0] == (None, None)
          and "last message held no `claims:` paragraph" in got[1]
          and "last message held no `claims:` paragraph" in got[3]
          and "last message could not be read" in got[2]
          and "held no" not in got[2])

    # A RECORD FILED BEFORE THE DRIVE LIFTED THE PARAGRAPH: its message ends
    # in a `claims:` block and it carries no `claims` key.
    older = filed(message)
    del older[M.WRITER_CLAIM_FIELD]["return"]["claims"]
    got = (carried(older), line(older),
           M.record_verdict_binding(older, {"state": "no-gate"})[1])
    check("sc6 a record carrying no claims whose session message does hold a "
          "`claims:` paragraph is said to have been filed without it - bound or "
          "not compared - never to hold none: %r" % (got,),
          got[0] == (None, None)
          and all("holds a `claims:` paragraph the record was filed without"
                  in said and "held no" not in said for said in got[1:]))

    # A RETURN NO DRIVE FILED has no session message to speak of, and is still
    # said to carry none; blank claims are none, as the commit reads them.
    plain = filed(message)
    del plain[M.WRITER_CLAIM_FIELD]["return"]["claims"]
    del plain[M.WRITER_CLAIM_FIELD]["return"][M.SESSION_MESSAGE_FIELD]
    blank = filed(message)
    blank[M.WRITER_CLAIM_FIELD]["return"]["claims"] = "  \n"
    got = (carried(plain), line(plain), carried(blank), line(blank))
    check("sc7 a record carrying no claims says so on its binding line though no "
          "drive filed it, and claims that are only blanks are not claims: %r"
          % (got,),
          got[0] == (None, None) and got[2] == (None, None)
          and "the record carries no `claims`" in got[1]
          and "session's last message" not in got[1]
          and "filed without" in got[3])


_BUG = {"id": "BUG-1", "title": "Refund drops a cent",
        "description": "A three-way split loses money.",
        "repro": "split(100, 3) returns [33, 33, 33]",
        "expected": "the parts add up to the amount passed in",
        "actual": "the parts add up to ninety-nine"}


def _described_cases(check):
    """`described`: a task with no text of its own is read with the report its
    `bugId` or `fixes` names."""
    # Read with a default so a module without it fails these cases by name.
    described = getattr(M, "described", lambda task, _phase, _man: task)
    manifest = {"bugs": [_BUG]}
    phase = {"id": "P1", "review": {"findings": [
        {"id": "R-1", "issue": "the sum is never asserted",
         "resolution": "assert the parts add back to the amount"}]}}
    bare = {"id": "P1.1", "description": "", "bugId": "BUG-1"}
    got = described(bare, phase, manifest).get("description") or ""
    check("dsc1 an empty description and a bugId give the bug's title, "
          "description, repro, expected and actual verbatim, labelled with "
          "the bug: %r" % (got,),
          "bug BUG-1" in got and bare["description"] == ""
          and all(got.count(_BUG[k]) == 1 for k in (
              "title", "description", "repro", "expected", "actual")))
    own = {"id": "P1.2", "description": "Own words here.", "bugId": "BUG-1",
           "fixes": ["R-1"]}
    check("dsc2 a task with its own description is returned unchanged, "
          "whatever it links: %r" % (described(own, phase, manifest),),
          described(own, phase, manifest) == own)
    fix = described({"id": "P1.3", "fixes": ["R-1"]}, phase,
                    manifest).get("description") or ""
    check("dsc3 `fixes` gives the finding's issue and resolution, labelled "
          "with the finding: %r" % (fix,),
          "finding R-1" in fix and "the sum is never asserted" in fix
          and "assert the parts add back to the amount" in fix)
    lost = described({"id": "P1.4", "bugId": "BUG-9", "fixes": ["R-9"]},
                     phase, manifest)
    said = M.claim_section(lost, "{}")
    check("dsc4 a link naming nothing leaves the description empty and the "
          "reviewer's task section says none is recorded, naming each dangling "
          "link: %r" % (said,),
          not lost.get("description") and "records no description" in said
          and "BUG-9" in said and "R-9" in said)
    half = described({"id": "P1.5", "fixes": ["R-1", "R-9"]}, phase,
                     manifest).get("description") or ""
    mixed = described({"id": "P1.5", "fixes": ["R-1", "R-9"]}, phase, manifest)
    check("dsc5 one finding found and one not: the found one's text is given, "
          "and the other is named on the dangling-link key, not in the "
          "description a clause is numbered from: %r" % (mixed,),
          "the sum is never asserted" in half and "R-9" not in half
          and "plan holds no report text" not in half
          and mixed.get("danglingLinks") == ["finding R-9"]
          and "finding R-9" in M.dangling_notice(mixed)
          and "finding R-9" in M.claim_section(mixed, "{}"))
    whole = described({"id": "P1.7", "fixes": ["R-1"]}, phase, manifest)
    check("dsc5b a task whose links all resolved carries no dangling key and "
          "no notice: %r" % (whole,),
          "danglingLinks" not in whole and M.dangling_notice(whole) == "")
    unlinked = {"id": "P1.6", "description": ""}
    check("dsc6 no description and no link is left as it was, so the task "
          "section stays empty: %r" % (M.claim_section(unlinked, "{}"),),
          described(unlinked, phase, manifest) == unlinked
          and M.claim_section(unlinked, "{}").startswith("## Task\n\n"))
    problems = M.return_problems("reviewer", {
        "findings": [], "verdict": "clean",
        "intent": {"answer": "matches",
                   "note": "now the parts add up to the amount passed in"}},
        described(bare, phase, manifest))
    restated = M.return_problems("reviewer", {
        "findings": [], "verdict": "clean",
        "intent": {"answer": "matches", "note": "rounding handled"}},
        described(bare, phase, manifest))
    check("dsc7 a `matches` quoting the bug's text files, and one quoting none "
          "of it is refused: %r" % ((problems, restated),),
          problems == [] and bool(got) and len(restated) == 1)


def _selftest():
    def body(check):
        _harness.stage(check, "sc-block", _session_claims_cases)
        _harness.stage(check, "fz-block", _falsifiers_cases)
        _harness.stage(check, "cm-block", _clause_marker_cases)
        _harness.stage(check, "cb-block", _case_binding_cases)
        _harness.stage(check, "ci-block", _case_id_title_cases)
        _harness.stage(check, "fr-block", _cases)
        _harness.stage(check, "ss-block", _same_second_cases)
        _harness.stage(check, "um-block", _um_cases)
        _harness.stage(check, "dsc-block", _described_cases)
        _harness.stage(check, "ma-block", _mechanical_cases)
        _harness.stage(check, "fl-block", _fix_leg_cases)
        _harness.stage(check, "pk-block", _held_cases)
        _harness.stage(check, "orf-block", _owes_red_first_cases)
        _harness.stage(check, "rl-block", _reuse_listed_cases)
        _harness.stage(check, "tn-block", _tool_note_cases)
        _harness.stage(check, "wc-block", _writer_claim_cases)
        _harness.stage(check, "hn-block", _human_cases)
        _harness.stage(check, "dm-block", _drive_mark_cases)
        _harness.stage(check, "ro-block", _run_outdated_cases)
        _harness.stage(check, "mn-block", _mark_note_cases)
        _harness.stage(check, "rd-block", _read_set_cases)
        _harness.stage(check, "rj-block", _journaled_cases)
        _harness.stage(check, "pr-block", _plain_read_cases)
        _harness.stage(check, "rc-block", _crlf_cases)
        _harness.stage(check, "ds-block", _digest_site_cases)
        _harness.stage(check, "tsp-block", _support_path_cases)
        _harness.stage(check, "rw-block", _reviewer_record_cases)
        _harness.stage(check, "fp-block", _finding_path_cases)
        _harness.stage(check, "rs-block", _runner_stream_cases)
        _harness.stage(check, "si-block", _skills_claimed_cases)
    return _harness.run(body)


def _skills_claimed_cases(check):
    """A writer return naming the skills it applied keeps them inside the
    record's `return`, under the one field name the drive reads."""
    task = {"id": "P1.1", "startedAt": _START}
    body = _executor(skillsInvoked=["writing-python"])
    record, problem = M.claim_record(None, task, body, _START)
    check("si1 the applied skills are recorded with the return, under %r: %r"
          % (M.INVOKED_FIELD, record),
          problem is None and M.INVOKED_FIELD == "skillsInvoked"
          and record["return"][M.INVOKED_FIELD] == ["writing-python"]
          and M.INVOKED_FIELD not in record)
    bare, _p = M.claim_record(None, task, _executor(), _START)
    check("si2 a return naming none records no such field",
          M.INVOKED_FIELD not in bare["return"])


def _runner_stream_cases(check):
    """`runner_streams`: the streams of one task and role stamped at or after a
    moment, oldest first, with a stamp that is no real moment named apart."""
    root = tempfile.mkdtemp(prefix="fr-rs-")
    try:
        for name in ("P1.2.writer.20260101T000005Z.11.jsonl",
                     "P1.2.writer.20260101T000001Z.12.jsonl",
                     "P1.2.writer.20251231T235959Z.13.jsonl",
                     "P1.2.writer.20261399T000000Z.14.jsonl",
                     "P1.2.reviewer.20260101T000009Z.15.jsonl",
                     "P1.20.writer.20260101T000009Z.16.jsonl"):
            with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
                fh.write("")
        moment = 1767225600.0  # 2026-01-01T00:00:00Z
        found, malformed = M.runner_streams(root, "P1.2", "writer", moment)
        check("rs1 only the task's and role's streams at or after the moment, "
              "oldest first, with their pids; the bad stamp named apart: %r"
              % ((found, malformed),),
              [(b, p) for b, p, _n in found] == [(moment + 1, 12),
                                                 (moment + 5, 11)]
              and malformed == ["P1.2.writer.20261399T000000Z.14.jsonl"])
        later = M.runner_streams(root, "P1.2", "writer", moment + 6)
        check("rs2 a moment after every stream finds none - the twin of rs1: %r"
              % (later,), later[0] == [])
        gone = M.runner_streams(os.path.join(root, "absent"), "P1.2",
                                "writer", moment)
        check("rs3 a missing sessions directory holds no stream: %r" % (gone,),
              gone == ([], []))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _finding_path_cases(check):
    """(fp) A reviewer finding's path is judged when the return files, by the
    same rule the `finding` verb applies to its batch - so a path the verb
    would refuse resumes the reviewer instead of stalling every next drive step.
    Each refusal sits beside a near path that must stay quiet."""
    import _loader                                 # noqa: E402  (load_script)
    at = _loader.load_script("audit-task.py", modname="audit_task_for_fp")

    def filed(path, root=None):
        body = _reviewer("matches")
        body["verdict"] = "findings"
        body["findings"] = [{"severity": "med", "file": path, "issue": "i",
                             "resolution": "r"}]
        return M.return_problems("reviewer", body, root=root)

    def verb(path):
        return at._finding_problems({"severity": "med", "file": path,
                                     "issue": "the issue", "resolution": "the fix"})

    climb = filed("../x.ts")
    check("fp1 a reviewer return whose finding names ../x.ts is refused at "
          "filing, the field and the path named: %r" % (climb,),
          len(climb) == 1 and "findings[0].file" in climb[0]
          and "'../x.ts'" in climb[0] and "`..` segment" in climb[0])
    glob_filed, glob_verb = filed("src/**/*.ts"), verb("src/**/*.ts")
    check("fp2 a finding naming src/**/*.ts is refused at filing and by the "
          "findings verb alike, both naming the path and the glob: %r"
          % ((glob_filed, glob_verb),),
          len(glob_filed) == 1 and "'src/**/*.ts'" in glob_filed[0]
          and "glob character" in glob_filed[0]
          and len(glob_verb) == 1 and "'src/**/*.ts'" in glob_verb[0]
          and "glob character" in glob_verb[0])
    quiet = [(path, filed(path), verb(path)) for path in ("a.b..c.ts", "src/a.ts")]
    check("fp3 a.b..c.ts and src/a.ts are accepted at both points - `..` inside "
          "a name is not a segment, and an ordinary path is no glob: %r" % (quiet,),
          [q[1:] for q in quiet] == [([], []), ([], [])])
    check("fp4 a task's `files` is not asked the glob arm, and a climb is "
          "refused there as before: %r"
          % ((M.path_problems(["src/*.ts"]), M.path_problems(["../x.ts"])),),
          M.path_problems(["src/*.ts"]) == []
          and len(M.path_problems(["../x.ts"])) == 1)
    # A framework route names its parameter in brackets, and the file is real.
    routes = ("app/[id]/page.tsx", "src/routes/[...slug]/+page.svelte")
    real = tempfile.mkdtemp(prefix="fr-fp-")
    here = os.getcwd()
    try:
        for path in routes:
            target = os.path.join(real, *path.split("/"))
            os.makedirs(os.path.dirname(target))
            with open(target, "w") as fh:
                fh.write("x\n")
        # The verb asks the working directory, as it has no tree to be handed.
        os.chdir(real)
        named = [(path, filed(path, real), verb(path)) for path in routes]
        unnamed = [(path, filed(path, real), verb(path))
                   for path in ("app/[id]/missing.tsx", "app/*/page.tsx",
                                "src/routes/[...slug]/+page.sv?lte")]
    finally:
        os.chdir(here)
        shutil.rmtree(real, ignore_errors=True)
    check("fp5 a path naming an existing file is accepted whatever characters it "
          "holds, at the verb's reading and in a filed reviewer return - a "
          "bracketed route is no glob: %r" % (named,),
          all(n[1] == [] and n[2] == [] for n in named))
    check("fp6 THE QUIET TWIN: a bracketed or starred path that names no file "
          "is still refused as a pattern, at both points: %r" % (unnamed,),
          all(len(u[1]) == 1 and "glob character" in u[1][0]
              and len(u[2]) == 1 and "glob character" in u[2][0]
              for u in unnamed))


def _run_outdated_cases(check):
    """(ro) A filing names the task's newest run as the run it outdates, so that
    run is not read as a verdict on the round the filing made; a filing made
    over the very run it is filed at names none, and every run after a filing
    is of the round it made. Compared by run id, never by clock."""
    start = _START
    task = {"id": "P1.1", "startedAt": start,
            "lastRun": {"runId": "R1", "status": "failed", "at": start}}
    first, _why = M.claim_record(None, task, {"x": 1}, start)
    task[M.WRITER_CLAIM_FIELD] = first
    check("ro1 a filing made while run R1 is the task's newest names R1 as the "
          "run it outdates, and R1 is not current for the round it made: %r"
          % ((first.get(M.OUTDATES_RUN_FIELD), M.run_current(task, "R1")),),
          first.get(M.OUTDATES_RUN_FIELD) == "R1"
          and M.run_current(task, "R1") is False)
    check("ro2 THE TWIN: a run recorded after that filing - in the same second "
          "as it - is current for its round: %r" % (M.run_current(task, "R2"),),
          M.run_current(task, "R2") is True)
    at_r2 = dict(task, lastRun={"runId": "R2", "status": "passed", "at": start})
    # The agent's own return naming the run: no stamp of the drive's beside it.
    claimed, _why = M.claim_record(first, at_r2, {"x": 2, M.FILED_OVER_FIELD: "R2"},
                                   start)
    check("ro3b a return naming the run it is filed over, unstamped by the "
          "drive, makes no run current - the newest is outdated as by any "
          "filing - and the field is dropped from the return: %r" % (claimed,),
          claimed.get(M.OUTDATES_RUN_FIELD) == "R2"
          and M.FILED_OVER_FIELD not in claimed["return"])
    over, _why = M.claim_record(first, at_r2, {
        "x": 2, M.FILED_OVER_FIELD: "R2", M.TREE_DIGEST_FIELD: None}, start)
    task[M.WRITER_CLAIM_FIELD] = over
    check("ro3 a filing made over the green it is filed at names no run it "
          "outdates, keeps that green current, and leaves the field out of the "
          "writer's return: %r" % (over,),
          over.get(M.OUTDATES_RUN_FIELD) is None and over["round"] == 2
          and M.run_current(task, "R2") is True
          and M.FILED_OVER_FIELD not in over["return"])
    check("ro4 a start with no record holds no round a run could be older than: "
          "%r" % (M.run_current({"id": "P1.1", "startedAt": start}, "R1"),),
          M.run_current({"id": "P1.1", "startedAt": start}, "R1") is True)


def _mark_note_cases(check):
    """(mn) A human's answer or a notice given once is a note naming its start:
    read back newest-last for the current start only, its value as JSON."""
    task = {"id": "P1.1", "startedAt": _START, "notes": []}
    earlier = dict(task, startedAt="2025-01-01T00:00:00Z")

    def add(on, kind, value=None):
        task["notes"].append({"at": "z", "text": M.mark_note_text(None, on, kind, value)})
    add(earlier, "confirmed")
    check("mn1 a note of an earlier start is that start's, never this one's: %r"
          % (M.start_mark(task, "confirmed"),),
          M.start_mark(task, "confirmed") is None
          and M.start_mark(earlier, "confirmed") is True)
    add(task, "commitRefusal", {"run": "R1", "words": "refused: a: b"})
    add(task, "commitOverride", "the human's reason")
    add(task, "commitRefusal", False)
    check("mn2 values read back as written, the newest of a kind last, and the "
          "order across kinds kept: %r"
          % ((M.start_marks(task, "commitRefusal"),
              M.mark_order(task, ("commitRefusal", "commitOverride"))),),
          M.start_marks(task, "commitRefusal")
          == [{"run": "R1", "words": "refused: a: b"}, False]
          and [k for k, _v in M.mark_order(task, ("commitRefusal",
                                                  "commitOverride"))]
          == ["commitRefusal", "commitOverride", "commitRefusal"]
          and M.start_mark(task, "commitRefusal") is False)
    # An unreadable note of an EARLIER start is that start's, so a read of this
    # one never parses it; the same note under this start is still an error,
    # naming the shard it sits in and its place among the task's notes.
    stale = {"id": "P1.1", "startedAt": _START, "notes": [
        {"at": "z", "text": "drive mark: y for the start of "
                            "2025-01-01T00:00:00Z: not json"},
        {"at": "z", "text": M.mark_note_text(None, task, "y", {"n": 1})}]}
    try:
        current, trouble = M.mark_order(stale, ("y",)), None
    except M.MarkUnreadable as exc:
        current, trouble = None, str(exc)
    check("mn2b an unparseable note of an earlier start does not poison a read "
          "of the current one: %r" % ((current, trouble),),
          current == [("y", {"n": 1})] and trouble is None
          and M.start_mark(stale, "y") == {"n": 1})
    stale["notes"].append({"at": "z", "text": "drive mark: y for the start of "
                           "%s: {broken" % (_START,)})
    try:
        M.mark_order(stale, ("y",))
        place = None
    except M.MarkUnreadable as exc:
        place = str(exc)
    try:
        M.marks_any_start(stale, "y")
        any_place = None
    except M.MarkUnreadable as exc:
        any_place = str(exc)
    check("mn2c an unreadable note names the shard file and the note's "
          "position - the any-start read meets the earlier one first, at "
          "notes[0]: %r" % ((place, any_place),),
          place is not None and "P1.json" in place and "notes[2]" in place
          and any_place is not None and "notes[0]" in any_place)
    del stale
    task["notes"].append({"at": "z", "text": "drive mark: x for the start of %s"
                          ": not json" % (_START,)})
    try:
        read, raised = M.start_mark(task, "x"), None
    except M.MarkUnreadable as exc:
        read, raised = None, str(exc)
    check("mn3 a value that does not read as JSON is an error naming the mark, "
          "never a value taken from the raw text: %r" % ((read, raised),),
          read is None and raised is not None and "`x` mark" in raised
          and "not json" in raised)
    # The save scrubs every note (`_journal_io.redacted_free_text`), and a
    # quoted path in a value spelled as plain JSON came back as text that no
    # longer parsed. Each value below held one in the shape that broke it.
    home = os.path.expanduser("~")
    values = {"quoted home": {"words": 'refused: "%s/x/y.py" moved' % (home,)},
              "windows": {"words": 'at "C:\\Users\\a\\b.py" and C:/x'},
              "unc": ["\\\\host\\share\\f", "~/notes", "%2Fetc"],
              "plain": {"n": -3, "ok": True, "s": "a-b: c/d \u00e9 \U0001f600\n"},
              # A path in a dict KEY, which the value scrub leaves alone: the
              # plain spelling would be rewritten by the save, so this is the
              # one that takes the escaped fallback.
              "key path": {"%s/k" % (home,): 1}}
    root = _harness.fixture_root("mn4")
    survived = {}
    for label, value in values.items():
        text = M.mark_note_text(root, task, "y", value)
        saved = _journal_io.redacted_free_text(root, text)
        held = {"id": "P1.1", "startedAt": _START,
                "notes": [{"at": "z", "text": saved}]}
        try:
            back = M.start_mark(held, "y")
        except M.MarkUnreadable as exc:
            back = "unreadable: %s" % (exc,)
        survived[label] = (saved == text, back)
    check("mn4 a noted value comes through the save's scrub unchanged - a quoted "
          "home path, a quoted windows path, a UNC path - and reads back as "
          "JSON, its machine paths scrubbed before it was spelled: %r"
          % (survived,),
          all(same for same, _b in survived.values())
          and survived["plain"][1] == values["plain"]
          and isinstance(survived["quoted home"][1], dict)
          and home not in json.dumps(survived["quoted home"][1])
          and isinstance(survived["windows"][1], dict)
          and isinstance(survived["unc"][1], list)
          and isinstance(survived["key path"][1], dict))

    # The plain spelling, and the reason it is the default: the escaped one,
    # doubled at a JSON string's depth in a committed file, matched this UNC
    # shape - the commit-time detector's own before its path-scanner fix, and
    # still the shape of any third-party scanner written that way.
    old_unc = re.compile(r"\\{2,4}[A-Za-z0-9._-]+\\{1,2}[A-Za-z0-9._$-]+\\")
    record = {"at": "2026-12-08T18:35:41Z", "words": "a-b: c-d \u00e9"}
    plain = M.mark_note_text(root, task, "y", record)
    keyed = M.mark_note_text(root, task, "y", values["key path"])
    # Spelled the way the plan's writer spells a document (`ensure_ascii`
    # off), so the bytes checked are the bytes a plan or a shard would hold.
    landed = json.dumps({"notes": [{"text": plain}]}, ensure_ascii=False)
    check("mn5 a mark of a record holding '-' and ':' is plain JSON: no "
          "backslash in the note, no match of the old UNC shape where it lands "
          "in a JSON file, and it reads back as the record - while a value the "
          "save would rewrite (a path in a key) still takes the escaped "
          "fallback: %r" % ((plain, landed, old_unc.findall(landed), keyed),),
          plain.count("\\") == 0
          and old_unc.findall(landed) == []
          and M.start_mark({"startedAt": _START,
                            "notes": [{"text": plain}]}, "y") == record
          and "\\u002f" in keyed)

    # A note as an older plugin wrote it into committed plans and journals,
    # spelled here by hand rather than by `_escaped_json`, so the case pins
    # the bytes those files hold and not whatever the fallback writes today.
    old = ('drive mark: y for the start of %s: {"at":"2026\\u002d12\\u002d08T18'
           '\\u003a35\\u003a41Z","words":"a\\u002db\\u003a c\\u002dd \\u00e9"}'
           % (_START,))

    def readers(text):
        on = {"id": "P1.1", "startedAt": _START, "notes": [{"at": "z", "text": text}]}
        return (M.start_marks(on, "y"), M.mark_order(on, ("y",)),
                M.marks_any_start(on, "y"))
    check("mn6 a mark written the old escaped way reads, through every "
          "reader, to the same values as the plain spelling of that record: "
          "%r" % ((readers(old), readers(plain)),),
          old_unc.findall(json.dumps(old)) != []
          and readers(old) == readers(plain)
          and readers(old)[0] == [record])


def _reviewer_record_cases(check):
    """The reviewer's answer as a record in the shard: a task's once per start,
    a phase's once per head, read before any file an older plugin filed and
    named as that file would be, so a signature is the same answer wherever
    it sits; checked against its journal row like the writer's record."""
    task = {"id": "P1.1", "startedAt": _START}
    body = {"findings": [], "intent": {"answer": "matches", "note": "n"},
            "verdict": "clean"}
    record, why = M.task_reviewer_record(task, body, "2026-01-01T00:00:05Z")
    held = dict(task, **{M.REVIEWER_RECORD_FIELD: record})
    again = M.task_reviewer_record(held, body, "2026-01-01T00:00:09Z")
    restarted = dict(held, startedAt="2026-01-02T00:00:00Z")
    check("rw1 a task reviewer's record is keyed on the current start and "
          "made once: a second for the start is refused naming the field, a "
          "record of an earlier start is not read as the current one, and a "
          "task with no start has nowhere to record: %r"
          % ((record, again, M.reviewer_record(restarted)),),
          why is None and record == {"start": _START, "at": "2026-01-01T00:00:05Z",
                                     "return": body}
          and M.reviewer_record(held) == record
          and again[0] is None and M.REVIEWER_RECORD_FIELD in again[1]
          and M.reviewer_record(restarted) is None
          and M.task_reviewer_record({"id": "P1.1"}, body, "x")[0] is None)

    head, other = "a" * 40, "b" * 40
    phase_body = {"findings": [], "verdict": "clean", "tasks": [],
                  "intent": {"answer": "matches", "note": "n"}}
    first, _ = M.phase_reviewer_record({"id": "P1"}, head, phase_body, "t1")
    phase = {"id": "P1", M.PHASE_REVIEW_RECORDS_FIELD: [first]}
    twice = M.phase_reviewer_record(phase, head, phase_body, "t2")
    later, _ = M.phase_reviewer_record(phase, other, phase_body, "t3")
    check("rw2 a phase review is recorded once per head: a second at the same "
          "head is refused, one at another head is made: %r" % ((twice, later),),
          twice[0] is None and head in twice[1]
          and later == {"head": other, "at": "t3", "return": phase_body})

    root = _harness.fixture_root("filed-returns-records-")
    try:
        folder = os.path.join(root, M.RETURNS_DIRNAME, "P1")
        os.makedirs(folder)
        file_body = dict(phase_body, verdict="findings")
        older = os.path.join(folder, "%s.reviewer.json" % (other,))
        with open(older, "w", encoding="utf-8") as fh:
            json.dump(file_body, fh)
        shadowed = os.path.join(folder, "%s.reviewer.json" % (head,))
        with open(shadowed, "w", encoding="utf-8") as fh:
            json.dump({"verdict": "a file under the record's name"}, fh)
        got = M.phase_returns(root, "P1", phase)
        names = [rel for rel, _b, _p in got]
        files_only = M.phase_returns(root, "P1", None)
        gone = os.path.join(root, "nowhere")
        check("rw3 `phase_returns` lists the records the phase holds and every "
              "file an older plugin filed, a file under a record's name left "
              "out for the record, in name order; with the returns directory "
              "gone the records alone are still listed; given no phase it "
              "reads the files alone: %r" % ((names, files_only),),
              names == [M.phase_return_rel("P1", head),
                        M.phase_return_rel("P1", other)]
              and got[0][1] == phase_body and got[1][1] == file_body
              and [rel for rel, _b, _p in M.phase_returns(gone, "P1", phase)]
              == [M.phase_return_rel("P1", head)]
              and len(files_only) == 2)
        as_file = (M.phase_return_rel("P1", head), phase_body, None)
        check("rw4 a record's signature is the signature of the same return "
              "filed as a file under that name - a verdict's read set and a "
              "settlement bind one answer wherever it sits: %r"
              % (M.return_signature(got[0])[:12],),
              M.return_signature(got[0]) == M.return_signature(as_file))
        at_head = M.phase_return_at(root, phase, head)
        at_file = M.phase_return_at(root, phase, other)
        at_none = M.phase_return_at(root, phase, "c" * 40)
        broken = M.phase_return_at(root, {"id": "P1", M.PHASE_REVIEW_RECORDS_FIELD:
                                          [{"head": head, "at": "t",
                                            "return": "not an object"}]}, head)
        check("rw5 `phase_return_at` reads the record at the head first, a file "
              "an older plugin filed where no record is, nothing where neither "
              "is, and a record holding no return object as a problem - never "
              "as no review: %r" % ((at_head, at_file, at_none, broken),),
              at_head == (phase_body, None) and at_file == (file_body, None)
              and at_none == (None, None)
              and broken[0] is None and "no return object" in broken[1])
    finally:
        _harness.remove_tree(root)

    tag = M.reviewer_record_tag(record)
    row = {"action": M.REVIEWER_RECORD_ACTION,
           "details": {"taskId": "P1.1", "phaseId": "P1", "changes": [
               {"id": "P1.1", "field": M.REVIEWER_RECORD_FIELD, "from": None,
                "to": tag}]}}
    ok = M.reviewer_return("/nowhere", held, [row], None)
    edited = dict(held, **{M.REVIEWER_RECORD_FIELD: dict(
        record, **{"return": dict(body, verdict="findings")})})
    bad = M.reviewer_return("/nowhere", edited, [row], None)
    unrowed = M.reviewer_return("/nowhere", held, [], None)
    none = M.reviewer_return("/nowhere", task, [], None)
    check("rw6 `reviewer_return` reads the task's record checked against the "
          "row that wrote it: the record as written passes, one edited since is "
          "a problem naming both digests, one no row names is read and said "
          "unchecked, and a task holding neither record nor file is four "
          "Nones: %r" % ((ok[2:], bad[2], unrowed[3], none),),
          ok[1] == body and ok[2] is None and ok[3] is None
          and bad[1] is None and "changed since" in (bad[2] or "")
          and unrowed[1] == body and M.UNCHECKED_LEAD in (unrowed[3] or "")
          and none == (None, None, None, None))

    # A PHASE RECORD IS HELD TO ITS ROW TOO: the same check, keyed on the head.
    head = "d" * 40
    precord = {"head": head, "at": "2026-01-01T00:00:00Z",
               "return": {"findings": [], "verdict": "clean", "tasks": []}}
    pphase = {"id": "P1", M.PHASE_REVIEW_RECORDS_FIELD: [precord]}
    prow = {"action": M.REVIEWER_RECORD_ACTION,
            "details": {"phaseId": "P1", "changes": [
                {"id": "P1", "field": M.PHASE_REVIEW_RECORDS_FIELD,
                 "from": None, "to": M.reviewer_record_tag(precord)}]}}
    tampered = {"id": "P1", M.PHASE_REVIEW_RECORDS_FIELD: [dict(
        precord, **{"return": dict(precord["return"], verdict="findings")})]}
    p_ok = M.phase_record_returns(pphase, [prow])
    p_bad = M.phase_record_returns(tampered, [prow])
    p_unasked = M.phase_record_returns(tampered)
    at_bad = M.phase_return_at(None, tampered, head, [prow])
    check("rw7 a phase record is held to the `review.return` row that wrote "
          "it, given the rows: as written it reads, edited since it is listed "
          "with the problem and no body - in `phase_record_returns` and "
          "`phase_return_at` alike - and with no rows asked it reads as it "
          "stands: %r" % ((p_bad, at_bad),),
          p_ok[0][1] == precord["return"] and p_ok[0][2] is None
          and p_bad[0][1] is None and "changed since" in (p_bad[0][2] or "")
          and at_bad[0] is None and "changed since" in (at_bad[1] or "")
          and p_unasked[0][1] is not None)
    rec_e = ("returns/P1/%s.reviewer.json" % (head,), {"from": "record"}, None)
    file_same = ("returns/P1/%s.reviewer.json" % (head,), {"from": "file"}, None)
    file_other = ("returns/P1/%s.reviewer.json" % ("e" * 40,), {"f": 1}, None)
    over = M.records_over([rec_e], [file_other, file_same])
    check("rw8 `records_over` - the rule a ref's reading shares with the disk's "
          "- keeps the record over a file under its name and every other file, "
          "in name order: %r" % (over,),
          over == [rec_e, file_other])


def _support_path_cases(check):
    """`is_test_support_path`: source in a test directory that no runner
    collects as a suite. The red-first helper may hold one at HEAD's copy and
    `audit-task.py add` reads one alone as an inline suite, so a file this
    calls support when it is a suite, or data, moves both."""
    support = ["tests/_harness.py", "tests/conftest.py", "tests/helpers/fx.ts",
               "spec/support.mjs", "tests\\_win.py", "tests/_harness.py::case"]
    other = ["tests/test_x.py", "tests/x_test.go", "tests/x.test.js",
             "tests/fixtures/data.json", "tests/golden.txt", "src/x.py",
             "_harness.py", "tests", "tests/", ""]
    said = dict((p, M.is_test_support_path(p)) for p in support + other)
    check("tsp1 source in a test directory with no test name is support "
          "(a `::case` suffix and a backslash path read the same); a test-named "
          "file, data under a test directory, source outside one and a bare "
          "directory are not - and every support path is still a test path: %r"
          % (said,),
          [said[p] for p in support] == [True] * len(support)
          and [said[p] for p in other] == [False] * len(other)
          and all(M.is_test_path(p) for p in support))


def _plain_read_tree(root, files):
    """A scripts directory holding the home module and `files`
    (`{scripts-relative path: source}`), for the lint to walk."""
    for rel, text in dict({M.PLAIN_READ_HOME: "def read_filed_return(p):\n"
                                               "    return p\n"},
                          **files).items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return root


def _plain_read_cases(check):
    """The checked read is the one a closer may call, held as an invariant
    over the source rather than one call site at a time: the plain read is
    reachable only from its own module and from the reads the exemption
    table names, each with its reason."""
    root = _harness.fixture_root("filed-returns-plain-")
    try:
        plain = _plain_read_tree(os.path.join(root, "plain"), {
            "governance/closer-x.py":
                "import _filed_returns as _fr\n\n"
                "def close_it(path):\n"
                "    return _fr.read_filed_return(path)\n",
            "manifest/closer-y.py":
                "from _filed_returns import read_filed_return as r\n\n"
                "def other(path):\n"
                "    return r(path)\n"})
        found = M.plain_read_violations(plain, exempt={})
        real = M.plain_read_violations()
        named = "\n".join("%s: %s" % pair for pair in found)
        check("pr1 every module that closes a task reads returns only through "
              "read_filed_return_checked (a closer calling the plain read is "
              "reported by name): %r / the tree: %r" % (found, real),
              real == [] and len(found) == 2
              and "scripts/governance/closer-x.py" in named
              and "close_it" in named
              and "scripts/manifest/closer-y.py" in named
              and "read_filed_return" in named)

        checked = _plain_read_tree(os.path.join(root, "checked"), {
            "governance/closer-x.py":
                "import _filed_returns as _fr\n\n"
                "def close_it(path, rows, here):\n"
                "    return _fr.read_filed_return_checked(path, rows, here)\n"})
        quiet = M.plain_read_violations(checked, exempt={})
        check("pr2 THE ALLOW TWIN, for the over-fire mutation: a closer "
              "calling only the checked read is reported by nothing, and the "
              "home module's own plain read is its own: %r" % (quiet,),
              quiet == [])

        held = _plain_read_tree(os.path.join(root, "held"), {
            "governance/closer-x.py":
                "import _filed_returns as _fr\n\n"
                "def show(path):\n"
                "    return _fr.read_filed_return(path)\n"})
        exempt = {"governance/closer-x.py::show": "a display read",
                  "governance/closer-x.py::gone": "a read since removed"}
        stale = M.plain_read_violations(held, exempt=exempt)
        check("pr3 an exempted read is quiet, and an exemption naming a "
              "function that no longer calls the plain read is reported as "
              "stale - an exemption outliving its read would excuse the next "
              "one under that name: %r" % (stale,),
              len(stale) == 1 and "gone" in stale[0][1]
              and "show" not in stale[0][1])

        blind = os.path.join(root, "blind")
        os.makedirs(blind)
        check("pr4 a tree without the home module is BLIND, never clean: %r"
              % (M.plain_read_violations(blind, exempt={}),),
              len(M.plain_read_violations(blind, exempt={})) == 1)
        reasons = [why for why in M.PLAIN_READ_EXEMPT.values()
                   if not (isinstance(why, str) and why.strip())]
        real = M.plain_read_violations()
        check("pr5 every exemption of the real table carries a reason, and the "
              "real tree makes no plain read the table does not name - the "
              "phase review is read through `phase_return_at` now, so the table "
              "may stand empty without the tree reading one: %r"
              % ((sorted(M.PLAIN_READ_EXEMPT), real),),
              isinstance(M.PLAIN_READ_EXEMPT, dict) and reasons == []
              and real == [])
    finally:
        _harness.remove_tree(root)


def _history_row(path, root, task_id):
    """A `task.return.filed` row as `drive-phase.py submit` appended one after
    filing an executor return FILE, before the writer's claim became a record
    on the task. Nothing writes such a row now; a start that has one is read
    through it, so the cases lay one down by hand."""
    return {"action": M.RETURN_FILED_ACTION,
            "target": M.return_target(path, root),
            "summary": "%s executor return filed (redFirst: proved)" % (task_id,),
            "details": {"taskId": str(task_id)}}


def _journaled_cases(check):
    """A filed return's "once" used to rest on the file alone - delete
    it and a second filing went unrecorded - so an executor return FILE was
    followed by a `task.return.filed` row. Nothing files such a file or row
    now (the writer's claim is a record on the task), and these hold the
    history half: a start that has both is still read through the row. This
    module's own layer may not import `_journal_io` (`_deps.LAYERS`), so the
    cases drive the row shape this module owns directly."""
    root = _harness.fixture_root("filed-returns-journal-")
    task = {"id": "P1.9", "startedAt": _START}
    path = M.return_path(root, task, "executor")
    first = json.dumps(_executor()) + "\n"
    M.file_once(path, first)
    row = dict(_history_row(path, root, task["id"]), ts="2026-01-01T00:00:01Z",
               stateHash=M.return_digest(path))
    check("rj1 the writer half is gone - no row builder for a filing is left - "
          "and a history row naming the file's own path is the one the read "
          "finds: %r" % (row,),
          not hasattr(M, "filed_return_row")
          and row["target"] == "returns/P1.9/20260101T000000Z.executor.json"
          and M.already_filed_row([row], path, root) == row)

    os.remove(path)
    refused = M.refiling_refusal([row], path, root)
    check("rj2 a history file deleted after its row was appended is still "
          "named as filed - the FILE is gone, and the sentence names the "
          "journal row of the filing: %r" % (refused,),
          not os.path.exists(path) and refused is not None
          and row["stateHash"] in refused)
    allowed = M.refiling_refusal([], path, root)
    check("rj2a THE ALLOW TWIN: with no such row in the journal, this check "
          "refuses nothing", allowed is None)

    M.file_once(path, first)
    intact = M.filed_digest_problem(path, row)
    check("rj3 a return whose bytes still match the row's recorded digest "
          "reads clean at the close: %r" % (intact,), intact is None)
    # `newline=""`, as `file_once` writes: a text-mode write on Windows turns
    # every "\n" into CRLF, which is a change of bytes the row is right to refuse.
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(_executor(claims="claims:\n1 a tampered edit")) + "\n")
    changed = M.filed_digest_problem(path, row)
    check("rj4 a return whose bytes changed after filing is refused at the "
          "close, naming both the recorded and the present digest: %r"
          % (changed,),
          changed is not None and row["stateHash"] in changed
          and M.return_digest(path) in changed
          and row["stateHash"] != M.return_digest(path))

    text, body, problem, unchecked = M.read_filed_return_checked(
        path, [row], root)
    check("rj5 `read_filed_return_checked` is the close's reading: it "
          "refuses the same edited return through the row, rather than "
          "reading its current bytes silently: %r"
          % ((text, body, problem, unchecked),),
          text is None and body is None and problem is not None
          and row["stateHash"] in problem and unchecked is None
          and M.filed_mismatch(path, [row], root) == problem)
    claims, why = M.claims_from_return(root, task, [row], root)
    check("rj5c `claims_from_return` reads through the checked read, so the "
          "same edited return is a problem for the claims too, naming both "
          "digests: %r" % ((claims, why),),
          claims is None and why is not None and row["stateHash"] in why
          and M.return_digest(path) in why)

    # A RETURN WITH NO FILING ROW is read as it stands, and says so: never
    # refused, and never read as one the row vouched for.
    old = M.return_path(root, {"id": "P1.8", "startedAt": _START}, "executor")
    old_text = json.dumps(_executor(claims="claims:\n1 old")) + "\n"
    M.file_once(old, old_text)
    text, body, problem, unchecked = M.read_filed_return_checked(
        old, [row], root)
    unread = M.read_filed_return_checked(old, None, root)
    check("rj7 a return no `task.return.filed` row names reads as it stands "
          "and the reading says it was not checked against a row - the "
          "journal read and holding no row, or not read at all: %r"
          % ((problem, unchecked, unread[3]),),
          text == old_text and problem is None
          and unchecked is not None and M.UNCHECKED_LEAD in unchecked
          and "returns/P1.8/" in unchecked
          and unread[0] == old_text and unread[3] is not None
          and M.UNCHECKED_LEAD in unread[3])
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(first)
    text, body, problem, unchecked = M.read_filed_return_checked(
        path, [row], root)
    no_hash = M.read_filed_return_checked(
        path, [dict(row, stateHash=None)], root)
    check("rj8 SECOND DIRECTION: a return whose bytes match its row reads "
          "with NO unchecked note - a note on every read would say nothing - "
          "while a row recording no digest vouches for nothing and is noted: "
          "%r" % ((problem, unchecked, no_hash[3]),),
          text == first and problem is None and unchecked is None
          and no_hash[0] == first and no_hash[3] is not None)
    nothing = M.read_filed_return_checked(
        M.return_path(root, {"id": "P1.7", "startedAt": _START}, "executor"),
        [row], root)
    check("rj9 nothing filed reads as four Nones - no return, so no note "
          "about checking one: %r" % (nothing,),
          nothing == (None, None, None, None))

    # A DELETED RETURN whose filing row is in the journal. rj9 holds the
    # no-row half, and `other` below is the over-fire direction: a row for
    # ANOTHER return must not turn an unfiled one into a problem.
    os.remove(path)
    gone = M.read_filed_return_checked(path, [row], root)
    bare = M.read_filed_return_checked(path, [dict(row, stateHash=None)], root)
    other = M.read_filed_return_checked(
        M.return_path(root, {"id": "P1.7", "startedAt": _START}, "executor"),
        [row], root)
    check("a filed return whose file was deleted reads as a problem naming "
          "the filing row's digest and the missing file, never as unfiled "
          "(rj10 %r; a row recording no digest still refuses: %r; a row for "
          "another return refuses nothing: %r)" % (gone, bare[2], other),
          gone[0] is None and gone[1] is None and gone[3] is None
          and gone[2] is not None and row["stateHash"] in gone[2]
          and path in gone[2] and "missing" in gone[2]
          and M.filed_mismatch(path, [row], root) == gone[2]
          and bare[2] is not None and path in bare[2] and "missing" in bare[2]
          and other == (None, None, None, None))
    claims, why = M.claims_from_return(root, task, [row], root)
    check("rj10c `claims_from_return` reads through the checked read, so a "
          "deleted return is a problem for the claims too, not an absence: %r"
          % ((claims, why),),
          claims is None and why is not None and row["stateHash"] in why)

    pin_path = os.path.join(root, "pin.txt")
    with open(pin_path, "w", encoding="utf-8") as fh:
        fh.write("pin\n")
    check("rj6`return_digest` spells a file's sha256 exactly as "
          "`_journal_io.file_hash` would - duplicated because that module is "
          "this one's own layer-mate, so the two are pinned equal here "
          "rather than left to drift apart in silence: %r"
          % (M.return_digest(pin_path),),
          M.return_digest(pin_path) == _journal_io.file_hash(pin_path))


def _crlf_cases(check):
    """A return whose bytes carry CRLF, as a text-mode write on Windows leaves
    them, written by hand here so a POSIX run sees the bytes that platform
    does. The row is appended through `_journal_io` for real, so its digest is
    the one a filing records, not one this case computed."""
    root = _harness.fixture_root("filed-returns-crlf-")
    try:
        task = {"id": "P1.9", "startedAt": _START}
        path = M.return_path(root, task, "executor")
        crlf = json.dumps(_executor(), indent=2).replace("\n", "\r\n") + "\r\n"
        M.file_once(path, crlf)
        with open(path, "rb") as fh:
            on_disk = fh.read()
        row = _history_row(path, root, task["id"])
        written, why = _journal_io.append_from_cli_why(root, row)
        rows = _journal_io.read_all(root)
        filed = [r for r in rows if r.get("action") == M.RETURN_FILED_ACTION]
        recorded = filed[0].get("stateHash") if len(filed) == 1 else None
        # The digest a reading over the TRANSLATED text would take: what the
        # fixture value must tell apart from the bytes, or the case proves
        # nothing about line endings.
        lf_bytes = crlf.replace("\r\n", "\n").encode("utf-8")
        untranslated = "sha256:" + hashlib.sha256(lf_bytes).hexdigest()
        text, _body, problem, unchecked = M.read_filed_return_checked(
            path, rows, root)
        with open(path, "wb") as fh:
            fh.write(lf_bytes)
        gone = M.read_filed_return_checked(path, rows, root)
        check("rc1 a return written with CRLF line endings and its filing row "
              "agree on one digest, and a return whose bytes changed after "
              "filing is still refused (row %r, untranslated %r, read %r, "
              "after the CRLF became LF %r, append %r)"
              % (recorded, untranslated, (problem, unchecked), gone[2],
                 (written, why)),
              bool(written) and on_disk == crlf.encode("utf-8")
              and on_disk.count(b"\r\n") > 1
              and recorded is not None and recorded != untranslated
              and text == crlf and problem is None and unchecked is None
              and gone[0] is None and gone[2] is not None
              and recorded in gone[2] and untranslated in gone[2])
    finally:
        _harness.remove_tree(root)


def _digest_function(source, name):
    """`ast.dump` of the `try` body of `name` in `source`, or None."""
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.FunctionDef) and node.name == name
                and node.body and isinstance(node.body[-1], ast.Try)):
            return ast.dump(ast.Module(body=node.body[-1].body,
                                       type_ignores=[]))
    return None


def _state_hash_sources(source):
    """The names called on the right of every `<x>["stateHash"] = <call>`."""
    names = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1):
            continue
        tgt = node.targets[0]
        key = getattr(tgt, "slice", None)
        if key.__class__.__name__ == "Index":       # the 3.8 wrapper
            key = key.value
        if not (isinstance(tgt, ast.Subscript)
                and isinstance(key, ast.Constant) and key.value == "stateHash"):
            continue
        call = node.value
        names.append(getattr(getattr(call, "func", None), "id", None)
                     if isinstance(call, ast.Call) else repr(
                         getattr(call, "value", call)))
    return names


def _calls(source, function):
    """Every bare or attribute name `function` in `source` calls."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name == function:
            return sorted(set(
                getattr(c.func, "id", None) or getattr(c.func, "attr", None)
                for c in ast.walk(node) if isinstance(c, ast.Call)))
    return None


def _digest_site_cases(check):
    """The filing row's digest is `_journal_io.file_hash`'s, taken at the
    append; the checked read's is `return_digest`'s. The two modules are
    layer-mates and may not import each other, so the one function is held
    as one body in two places, and any other site that hashes a file a
    reading opened is reported by name."""
    def source(rel):
        with open(os.path.join(_output.SCRIPTS_DIR, rel), "r",
                  encoding="utf-8") as fh:
            return fh.read()
    filed_src = source(os.path.join("manifest", "_filed_returns.py"))
    journal_src = source(os.path.join("governance", "_journal_io.py"))
    drive_src = source(os.path.join("governance", "drive-phase.py"))
    # With no reader there is no way to report a second site, so its absence
    # fails these cases rather than raising past them.
    read_sites = getattr(M, "file_digest_sites", lambda _src: None)
    sites = (read_sites(filed_src), read_sites(journal_src),
             read_sites(drive_src))
    bodies = (_digest_function(filed_src, "return_digest"),
              _digest_function(journal_src, "file_hash"))
    hashes = _state_hash_sources(journal_src)
    compared = _calls(filed_src, "filed_digest_problem")
    check("ds1 the digest a filing row records and the digest the checked "
          "read compares are computed by the same function over the same "
          "bytes (sites %r, row's stateHash from %r, the comparison calls %r, "
          "one body: %r)" % (sites, hashes, compared,
                             bodies[0] is not None and bodies[0] == bodies[1]),
          sites[0] == ["return_digest"] and "file_hash" in (sites[1] or [])
          and sites[2] == []
          and bodies[0] is not None and bodies[0] == bodies[1]
          and "file_hash" in hashes
          and set(hashes) <= set(["file_hash", "None"])
          and compared is not None and "return_digest" in compared
          and "sha256" not in compared)
    second = (filed_src + "\n\ndef _text_digest(path):\n"
              "    with open(path, encoding=\"utf-8\") as fh:\n"
              "        return hashlib.sha256(fh.read().encode()).hexdigest()\n")
    check("ds2 a second hashing site - one over the text a text-mode read "
          "hands back, which is the shape that sees translated bytes - is "
          "reported by name: %r" % (read_sites(second),),
          read_sites(second) == ["_text_digest", "return_digest"])
    handed = ("import hashlib\n\ndef sig(text):\n"
              "    return hashlib.sha256(text.encode()).hexdigest()\n\n"
              "def peek(path):\n    with open(path, \"rb\") as fh:\n"
              "        return fh.read()\n")
    check("ds2a THE ALLOW TWIN: hashing text a caller handed over, and opening "
          "a file without hashing it, are neither a site: %r"
          % (read_sites(handed),),
          read_sites(handed) == [])


def _signed_phase(signoff):
    """A phase whose drive record holds `signoff` as its sign-off record -
    none at all when None."""
    phase = {"id": "P1", "tasks": []}
    if signoff is not None:
        phase[M.DRIVE_KEY] = {"stop": {"decision": "triage"},
                              M.SIGNOFF_FIELD: signoff}
    return phase


def _drive_mark_cases(check):
    """The head the phase review was dispatched at, read off the phase's
    sign-off record for what the sign-off verb's remedy says the driver will
    do next, and a return's text parsed by the one rule a landing reading the
    branch tip shares with the read off disk."""
    seen = [M.review_head(_signed_phase(held)) for held in (
        None, {M.REVIEW_HEAD_FIELD: "abc1234"}, {"findingsAt": "abc1234"},
        "not a record")]
    check("dm1 a phase with no sign-off record holds no review head; one whose "
          "record names the head the review was dispatched at holds that head; "
          "one naming no such head - the driver reads or dispatches a review "
          "there - holds none, and a record that is not an object holds none: "
          "%r" % (seen,),
          seen == [None, "abc1234", None, None])
    ok, bad, gone = (M.return_body('{"verdict": "clean"}', "x"),
                     M.return_body("{not json", "tip:x"),
                     M.return_body(None, "tip:y"))
    check("dm2 a return's text parses to its body; text that will not parse and "
          "text that could not be read are each a problem naming the label, "
          "never an empty body: %r" % ((ok, bad, gone),),
          ok == ({"verdict": "clean"}, None) and bad[0] is None
          and "tip:x" in bad[1] and gone[0] is None and "tip:y" in gone[1])


def _hn_body(entries, intent="matches"):
    return {"findings": [], "preExisting": [], "verdict": "clean",
            "intent": {"answer": intent, "note": "phase note", "missing": []},
            "tasks": entries}


def _hn_entry(tid, **over):
    entry = {"id": tid, "commit": _SHA, "answer": "matches", "note": "n",
             "missing": [], "redFirst": "proved", "redFirstBasis": "rb",
             "inheritedTests": "not-asked", "inheritedTestsBasis": "ib"}
    entry.update(over)
    return entry


def _human_cases(check):
    """The answers only a human settles - one predicate the sign-off verb and
    the driver's triage both read - and the settlement record they are read
    against."""
    rel = "returns/P1/abc1234.reviewer.json"
    mixed = [(rel, _hn_body([
        _hn_entry("P1.1", answer="diverges", note="does the other thing"),
        _hn_entry("P1.2", redFirst="not-proved", redFirstBasis="no red seen"),
        _hn_entry("P1.3", inheritedTests="flagged", inheritedTestsBasis="t.py"),
        _hn_entry("P1.4")], intent="cannot-tell"), "")]
    got = M.needs_human(mixed)
    check("hn1 a `diverges` intent, a `not-proved` red-first grade, a `flagged` "
          "inherited test and a phase intent of `cannot-tell` are each one "
          "answer for a human, keyed by return, task and word, with the "
          "reviewer's note - and the `matches` entry beside them is none: %r"
          % (got,),
          [(a["key"], a["who"], a["what"], a["note"]) for a in got] == [
              (rel + "#P1.1#intent diverges", "P1.1", "intent diverges",
               "does the other thing"),
              (rel + "#P1.2#red-first not-proved", "P1.2",
               "red-first not-proved", "no red seen"),
              (rel + "#P1.3#inherited tests flagged", "P1.3",
               "inherited tests flagged", "t.py"),
              (rel + "#phase", "phase", "intent cannot-tell", "phase note")])
    # The second direction: a predicate firing on every answer fails here.
    clean = [(rel, _hn_body([_hn_entry("P1.1"), _hn_entry("P1.2")]), "")]
    check("hn2 ALLOW: a return answering `matches`, `proved` and `not-asked` "
          "throughout holds nothing for a human, and an unreadable return "
          "(its body None) adds nothing here - it is the filing reader's "
          "refusal: %r" % (M.needs_human(clean + [(rel, None, "bad json")]),),
          M.needs_human(clean + [(rel, None, "bad json")]) == [])
    keys = [a["key"] for a in got]
    left = M.needs_human(mixed, settled=keys[:2])
    check("hn3 a settled key is not asked again and an unsettled one still is: "
          "%r" % ([a["key"] for a in left],),
          [a["key"] for a in left] == keys[2:]
          and M.needs_human(mixed, settled=keys) == [])

    none_yet = M.phase_settlement(_signed_phase(None), "here")
    recorded = M.phase_settlement(_signed_phase({M.SETTLED_FIELD: {
        "keys": keys[:1], "reasons": ["the human's words"]}}), "here")
    broken = M.phase_settlement(_signed_phase({M.SETTLED_FIELD: "{not json"}),
                                "in the plan at x")
    check("hn4 the settlement is read off the phase's sign-off record: no "
          "record is nothing settled, a recorded accept is its keys and "
          "reasons, and a record that is not an object is a problem naming "
          "where it sits, never nothing settled: %r"
          % ((none_yet, recorded, broken),),
          none_yet == {"keys": set(), "pairs": set(), "reasons": [],
                       "problem": ""}
          and (recorded["keys"], recorded["reasons"], recorded["problem"])
          == (set(keys[:1]), ["the human's words"], "")
          and broken["keys"] == set() and "in the plan at x" in broken["problem"]
          and M.SETTLED_FIELD in broken["problem"])

    import _loader                                 # noqa: E402  (load_script)
    drive = _loader.load_script("drive-phase.py")
    ev = _harness.fixture_root("filed-returns-drive-")
    try:
        folder = os.path.join(ev, M.RETURNS_DIRNAME, "P1")
        os.makedirs(folder)
        with open(os.path.join(folder, "abc1234.reviewer.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(mixed[0][1], fh)
        theirs = drive.human_answers({"evidence": ev}, {"id": "P1"})
        ours = M.needs_human(M.phase_returns(ev, "P1", {"id": "P1"}))
        where = (drive.DRIVE_KEY, drive.SIGNOFF_FIELD, drive.REVIEW_HEAD_FIELD)
        check("hn5 the driver's triage reads the same answers the sign-off verb "
              "does, and keeps its sign-off record - the settlement and the "
              "review head - under the names the verb reads them by - two "
              "readings here would let one route sign off what the other "
              "stops: %r" % ((len(theirs), len(ours), where),),
              theirs == ours and len(ours) == 4
              and where == (M.DRIVE_KEY, M.SIGNOFF_FIELD, M.REVIEW_HEAD_FIELD))
    finally:
        _harness.remove_tree(ev)
    _bound_settlement_cases(check, rel, mixed)


def _bound_settlement_cases(check, rel, mixed):
    """A human's settlement binds to the answer it settled - the return's
    content signature - never to the name alone, which another answer filed
    later under the same name would share."""
    first = M.needs_human(mixed)
    sig = M.return_signature(mixed[0])
    check("hn6 every answer for a human carries the signature of the return it "
          "came from - the content a settlement binds to: %r"
          % (sorted(set(a.get("sha256") for a in first)),),
          len(first) == 4 and all(a.get("sha256") == sig for a in first))
    other = [(rel, _hn_body([_hn_entry("P1.1", answer="diverges",
                                       note="another note")]), "")]
    pairs = set((a["key"], a["sha256"]) for a in first)
    same_name = M.needs_human(other, bound=pairs)
    check("hn7 a settlement bound to one answer's signature does not cover "
          "another answer filed under the same name: %r"
          % ([a["key"] for a in same_name],),
          [a["key"] for a in same_name] == [rel + "#P1.1#intent diverges"])
    check("hn7b THE ALLOW TWIN: ...and it covers the answer it was given for, "
          "a byte-identical copy included: %r" % (M.needs_human(
              json.loads(json.dumps(mixed)), bound=pairs),),
          M.needs_human([tuple(e) for e in json.loads(json.dumps(mixed))],
                        bound=pairs) == [])

    held = M.settlement_after({}, first[:2], "the human's word")
    again = M.settlement_after(held, first[2:3], "a second word")
    check("hn8 the record a settlement writes keeps the key list older readers "
          "read and adds one key-and-signature entry per answer, appending "
          "across settlements: %r" % (again,),
          again["keys"] == [a["key"] for a in first[:3]]
          and again["reasons"] == ["the human's word", "a second word"]
          and again[M.SIGNATURES_FIELD] == [
              {"key": a["key"], "sha256": sig} for a in first[:3]])

    named = M.phase_settlement(_signed_phase({M.SETTLED_FIELD: {
        "keys": [first[0]["key"]], "reasons": ["by name only"]}}), "here")
    signed = M.phase_settlement(_signed_phase({M.SETTLED_FIELD: again}),
                                "there")
    both = M.settlements([named, signed])
    check("hn9 a record naming keys alone binds no signature; read across "
          "several checkouts' records, the bound pairs, the keys and the words "
          "are each one union: %r" % ((named, both),),
          named["pairs"] == set() and named["keys"] == set([first[0]["key"]])
          and both["pairs"] == set((a["key"], sig) for a in first[:3])
          and both["keys"] == set(a["key"] for a in first[:3])
          and both["reasons"] == ["by name only", "the human's word",
                                  "a second word"]
          and both["problems"] == [])
    only_named = M.settled_by_name_only(first, named)
    check("hn10 the answers a record settles by name only - the key there, "
          "its signature not - are named so a refusal can say how to "
          "settle them again: %r" % ([a["key"] for a in only_named],),
          [a["key"] for a in only_named] == [first[0]["key"]]
          and M.settled_by_name_only(first, both) == [])
    broken = M.settlements([M.phase_settlement(_signed_phase(
        {M.SETTLED_FIELD: ["not", "a", "record"]}), "here"), signed])
    check("hn11 a record that is not an object is a problem the union keeps, "
          "never read as nothing settled there: %r" % (broken["problems"],),
          len(broken["problems"]) == 1
          and broken["pairs"] == set((a["key"], sig) for a in first[:3]))
    held = {M.SETTLED_FIELD: again, "leave": "by hand", "summary": "words",
            "extraRounds": 1}
    kept = M.signoff_spent(_signed_phase(held), M.LANDING_FIELDS)
    gone = M.signoff_spent(_signed_phase(held))
    check("hn13 the verdict spends the sign-off record but the fields it keeps "
          "for the landing, and the rest of the drive record stays; spent "
          "whole, the sign-off record goes and the stop stays; a phase with "
          "no sign-off record has nothing to write: %r"
          % ((kept, gone, M.signoff_spent(_signed_phase(None))),),
          kept == {"stop": {"decision": "triage"}, M.SIGNOFF_FIELD: {
              M.SETTLED_FIELD: again, "leave": "by hand"}}
          and gone == {"stop": {"decision": "triage"}}
          and M.signoff_spent(_signed_phase(None)) is None
          and M.signoff_spent({"id": "P1", M.DRIVE_KEY: {"waves": 1}}) is None)

    top = _harness.fixture_root("filed-returns-checkouts-")
    try:
        main, linked, gone = (os.path.join(top, n) for n in ("main", "wt", "gone"))
        for path in (os.path.join(main, "sub"), os.path.join(linked, "sub")):
            os.makedirs(path)
        trees = [{"path": main}, {"path": linked},
                 {"path": gone, "prunable": True}]
        found = M.settlement_checkouts(main, os.path.join(main, "sub"), trees)
        check("hn12 the checkouts whose settlement records count are the "
              "project's and the same project inside every worktree git lists, "
              "each once, a prunable one skipped: %r" % (found,),
              [os.path.realpath(p) for p in found]
              == [os.path.realpath(os.path.join(main, "sub")),
                  os.path.realpath(os.path.join(linked, "sub"))])
    finally:
        _harness.remove_tree(top)


def _git_repo(root):
    """`git -C root ...` in a fresh repository on `main` with a repo-local
    identity, returning the CompletedProcess."""
    import subprocess

    def git(*a):
        return subprocess.run(["git", "-C", root] + list(a),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    git("init", "-q", "-b", "main")
    git("config", "user.name", "t")
    git("config", "user.email", "t@t")
    return git


def _put_return(evidence, phase_id, head, body):
    rel = M.phase_return_rel(phase_id, head)
    path = os.path.join(evidence, *rel.split("/"))
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(body, fh)
    return rel


def _read_set_cases(check):
    """What a sign-off records as read, and the one signature a landing
    compares against it - one definition for both verbs, so a copy of a read
    return is covered wherever it sits and a different answer never is."""
    a = ("returns/P1/abc1234.reviewer.json", _reviewer("diverges"), None)
    a_copy = ("returns/P1/abc1234.reviewer.json",
              json.loads(json.dumps(_reviewer("diverges"))), None)
    other_answer = ("returns/P1/abc1234.reviewer.json", _reviewer("matches"),
                    None)
    other_name = ("returns/P1/def5678.reviewer.json", _reviewer("diverges"),
                  None)
    unread = ("returns/P1/abc1234.reviewer.json", None, "will not parse")
    sig = M.return_signature
    check("rd1 a copy of a return signs the same wherever it was read from; "
          "another answer under the name, the answer under another name, and "
          "a copy that will not parse each sign differently: %r"
          % ([sig(e)[:12] for e in (a, a_copy, other_answer, other_name,
                                    unread)],),
          sig(a) == sig(a_copy)
          and len(set(sig(e) for e in (a, other_answer, other_name,
                                       unread))) == 4)
    record = M.read_record([other_name, a, a_copy])
    check("rd2 the record a sign-off writes is one row per distinct return, "
          "in a total order, naming each return beside its signature: %r"
          % (record,),
          record == sorted(record, key=lambda r: (r["return"], r["sha256"]))
          and len(record) == 2
          and set(r["sha256"] for r in record) == set([sig(a), sig(other_name)])
          and set(r["return"] for r in record) == set([a[0], other_name[0]]))
    absent = M.read_set({"status": "passed"})
    empty = M.read_set({"status": "passed", M.READ_RETURNS_FIELD: []})
    held = M.read_set({"status": "passed", M.READ_RETURNS_FIELD: record})
    check("rd3 a verdict recording no read set reads as None - the landing's "
          "older reading - and one recording an empty set reads as the empty "
          "set, never as None: %r" % ((absent, empty, held),),
          absent is None and empty == set() and isinstance(empty, set)
          and held == set([sig(a), sig(other_name)])
          and M.read_set(None) is None)
    names = M.read_names({"status": "passed", M.READ_RETURNS_FIELD: record})
    check("rd3n the names a verdict records as read are their own reading - "
          "what a landing compares a later return's name against - and a "
          "verdict recording no read set names none: %r" % (names,),
          names == set([a[0], other_name[0]])
          and M.read_names({"status": "passed"}) == set())

    root = _harness.fixture_root("filed-returns-tip-")
    outside = _harness.fixture_root("filed-returns-tip-outside-")
    try:
        git = _git_repo(root)
        evidence = os.path.join(root, "docs", "audit", "evidence")
        with open(os.path.join(root, "seed.txt"), "w") as fh:
            fh.write("seed\n")
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        git("checkout", "-q", "-b", "audit/p1")
        rel = _put_return(evidence, "P1", "abc1234", _reviewer("diverges"))
        git("add", "-A")
        git("commit", "-q", "-m", "return")
        _put_return(evidence, "P1", "def5678", _reviewer("matches"))
        at_tip, why = M.tip_phase_returns(root, evidence, "audit/p1", "P1")
        on_main, _w = M.tip_phase_returns(root, evidence, "main", "P1")
        nowhere, gone_why = M.tip_phase_returns(root, evidence, "no-such",
                                                "P1")
        out, out_why = M.tip_phase_returns(root, outside, "audit/p1", "P1")
        check("rd4 a ref's committed returns are read off git, named as the "
              "filing verb names them on disk - an uncommitted return is not "
              "the tip's; a ref with none commits none; a ref git does not "
              "have, and evidence outside the repository, are said, never "
              "read as an empty tip: %r"
              % ((at_tip, why, on_main, nowhere, gone_why, out, out_why),),
              [(r, b) for r, b, _p in at_tip] == [(rel, _reviewer("diverges"))]
              and why == "" and on_main == [] and nowhere == []
              and "no-such" in gone_why and out == [] and out_why)
    finally:
        _harness.remove_tree(root)
        _harness.remove_tree(outside)


def _fix_leg_cases(check):
    """A proof that leaves its fix leg to the task gate (`red --fix-by-gate`)
    is filable only with the gate run that showed the fix bound to it: unbound,
    the block claims a fix no run here was seen passing."""
    bound = {"status": "proved", "basis": "b", "at": "z", "fixLeg": "task-gate",
             "fixLegRunId": "run-7"}
    unbound = dict((k, v) for k, v in bound.items() if k != "fixLegRunId")
    empty = dict(bound, fixLegRunId="  ")
    other = dict(bound, fixLeg="skipped")
    plain = {"status": "proved", "basis": "b", "at": "z"}

    def said(red):
        return [p for p in M.return_problems("executor", _executor(redFirst=red))
                if "fixLeg" in p]
    got = dict((name, said(red)) for name, red in (
        ("bound", bound), ("unbound", unbound), ("empty", empty),
        ("other", other), ("plain", plain)))
    check("fl1 an executor return whose block says `fixLeg: task-gate` is refused "
          "with no gate run bound (`fixLegRunId` missing or blank) and with a "
          "`fixLeg` naming anything else, and is filable once a run is bound - "
          "and a block with no `fixLeg` at all, every proof that made its fix "
          "run, is untouched: %r" % (got,),
          got["bound"] == [] and got["plain"] == []
          and len(got["unbound"]) == 1 and "fixLegRunId" in got["unbound"][0]
          and len(got["empty"]) == 1 and "fixLegRunId" in got["empty"][0]
          and len(got["other"]) == 1 and "'skipped'" in got["other"][0]
          and (getattr(M, "FIX_LEG_FIELD", None), getattr(M, "FIX_LEG_BY_GATE", None),
               getattr(M, "FIX_LEG_RUN_FIELD", None))
          == ("fixLeg", "task-gate", "fixLegRunId"))

    block = _helper_block()
    by_gate = dict(block, fixLeg="task-gate", fixLegRunId="run-7")
    rel = "returns/P1.1/20260101T000000Z.executor.json"
    took = M.mechanical_answers((rel, _executor(redFirst=by_gate), None),
                                ("whole", "w"))
    left = M.mechanical_answers(
        (rel, _executor(redFirst=dict((k, v) for k, v in by_gate.items()
                                      if k != "fixLegRunId")), None),
        ("whole", "w"))
    check("fl2 a helper block whose fix leg is the task gate's gives its word, "
          "the basis naming the gate run that showed the fix; the same block "
          "with no run bound gives no word, and says why it is the reviewer's: "
          "%r / %r" % (took, left),
          took[0].get("redFirst") == block["status"]
          and "run-7" in took[0].get("redFirstBasis", "")
          and "task gate" in took[0].get("redFirstBasis", "")
          and "redFirst" not in left[0]
          and "fixLegRunId" in left[1].get("redFirst", ""))


def _writer_claim_cases(check):
    """The writer's claim is a RECORD on the task, replaced every round, and a
    return file filed under the task's start before the record existed is still
    read as that start's return - the history half, never written again. The
    record is bound to the declared-work digest of the tree it was stamped on,
    and a binding the reader cannot establish is refused, never read as bound."""
    root = _harness.fixture_root("filed-returns-claim-")
    field = getattr(M, "WRITER_CLAIM_FIELD", None)
    claim = getattr(M, "claim_record", None)
    read = getattr(M, "executor_return", None)
    bind = getattr(M, "record_binding_problem", None)
    check("wc0 the module names the record's task field `writerClaim` and has "
          "the record's maker, its reader and its binding: %r"
          % ((field, claim, read, bind),),
          field == "writerClaim" and callable(claim) and callable(read)
          and callable(bind))
    if not (field and callable(claim) and callable(read) and callable(bind)):
        return

    # THE HISTORY HALF: a task that has a filed return for its current start
    # and no record reads the file, through the checked read.
    task = {"id": "P1.1", "startedAt": _START}
    old = _executor(claims="claims:\n1 the filed return's own claim")
    path = M.return_path(root, task, "executor")
    M.file_once(path, json.dumps(old) + "\n")
    where, body, problem, unchecked = read(root, task, [], root)
    check("wc1 an old filed executor return is still read for a task that has "
          "one and no record: the file's body, named by its path, with the "
          "unchecked note a return no filing row names carries: %r"
          % ((where, body, problem, unchecked),),
          body == old and problem is None and where == path
          and unchecked is not None and M.UNCHECKED_LEAD in unchecked)
    gone = read(root, {"id": "P1.2", "startedAt": _START}, [], root)
    check("wc1a ...and a task with neither reads as nothing filed - four Nones, "
          "not a body: %r" % (gone,), gone == (None, None, None, None))

    # THE RECORD: made from the return as submitted, the digest lifted out of
    # the body into the record, round 1 of the current start.
    first_body = dict(_executor(claims="claims:\n1 case A"),
                      **{M.TREE_DIGEST_FIELD: "sha256:" + "a" * 64})
    first, why = claim(None, task, first_body, "2026-01-01T00:00:05Z")
    check("wc2 the first record of a start is round 1, keyed on the start, "
          "carrying the return without the digest field and the digest beside "
          "it: %r" % ((first, why),),
          why is None and first.get("round") == 1 and first.get("start") == _START
          and first.get("scopeDigest") == "sha256:" + "a" * 64
          and M.TREE_DIGEST_FIELD not in (first.get("return") or {})
          and (first.get("return") or {}).get("claims") == "claims:\n1 case A"
          and M.TREE_DIGEST_FIELD in first_body)
    second, why2 = claim(first, task, dict(
        _executor(claims="claims:\n1 case B"),
        **{M.TREE_DIGEST_FIELD: "sha256:" + "b" * 64}), "2026-01-01T00:00:09Z")
    restarted = dict(task, startedAt="2026-01-02T00:00:00Z")
    third, _why3 = claim(second, restarted, _executor(), "2026-01-02T00:00:01Z")
    check("wc3 a second record in the same start REPLACES the first as round 2 "
          "- its body and digest are the second round's - and a record of a new "
          "start begins again at round 1, with no digest when none was given: %r"
          % ((second, why2, third),),
          why2 is None and second.get("round") == 2
          and (second.get("return") or {}).get("claims") == "claims:\n1 case B"
          and second.get("scopeDigest") == "sha256:" + "b" * 64
          and third.get("round") == 1 and third.get("start") == restarted["startedAt"]
          and third.get("scopeDigest") is None)
    nostart, why4 = claim(None, {"id": "P1.1"}, _executor(), "z")
    check("wc3a a task with no start has no round to record: refused, no record: "
          "%r" % ((nostart, why4),), nostart is None and why4)

    with_record = dict(task, **{field: second})
    where, body, problem, unchecked = read(root, with_record, [], root)
    check("wc4 a task holding a record for its current start reads the record "
          "and not the file filed under that start - and with no journal row "
          "naming the record, says it was read unchecked: %r"
          % ((where, body, problem, unchecked),),
          body == second["return"] and problem is None
          and unchecked is not None and M.UNCHECKED_LEAD in unchecked
          and where is not None and "writerClaim" in where and "round 2" in where)
    row = {"action": M.WRITER_CLAIM_ACTION, "ts": "2026-01-01T00:00:10Z",
           "details": {"taskId": "P1.1", "changes": [
               {"id": "P1.1", "field": field, "from": None,
                "to": M.record_tag(second)}]}}
    vouched = read(root, with_record, [row], root)
    edited = dict(second, **{"return": dict(second["return"], claims="claims:\n1 forged")})
    forged = read(root, dict(task, **{field: edited}), [row], root)
    check("wc4a the row the filing verb appends vouches for the record as "
          "written - read clean, nothing unchecked - and a record edited after "
          "that row is refused, naming the recorded and the present digest: %r"
          % ((vouched, forged),),
          vouched[1] == second["return"] and vouched[2] is None
          and vouched[3] is None and forged[1] is None and forged[2] is not None
          and M.record_digest(second) in forged[2]
          and M.record_digest(edited) in forged[2]
          and M.record_digest(second) != M.record_digest(edited))
    stale = dict(restarted, **{field: second})
    where, body, problem, unchecked = read(root, stale, [], root)
    check("wc5 a record of an EARLIER start is never read as this start's: a "
          "restarted task with no file of its own reads as nothing filed: %r"
          % ((where, body, problem, unchecked),),
          (where, body, problem, unchecked) == (None, None, None, None)
          and M.writer_record(stale) is None
          and M.writer_record(with_record) == second)
    claims, cproblem = M.claims_from_return(root, with_record, [], root)
    check("wc6 the claims a commit carries come from the record when the task "
          "has one: %r" % ((claims, cproblem),),
          cproblem is None and claims == "claims:\n1 case B")

    # THE BINDING, both directions and the two unanswerable halves.
    graded = "sha256:" + "b" * 64
    got = [bind(second, graded), bind(second, "sha256:" + "c" * 64),
           bind(third, graded), bind(second, None)]
    check("wc7 a record is bound when its digest is the one the gate graded and "
          "refused - naming both digests - when it is not; a record naming no "
          "digest and a gate recording none are refusals too, never read as "
          "bound: %r" % (got,),
          got[0] is None and got[1] is not None and graded in got[1]
          and "sha256:" + "c" * 64 in got[1]
          and got[2] is not None and got[3] is not None)

    # THE VERDICT'S MEASURED ROW is what the record is held to - never the
    # newest row, which for a repeated verdict carries no reading of the tree.
    # And a bound row naming no digest is the not-declared bound answer: a
    # record naming none is bound to it, one naming a digest is refused.
    vb = getattr(M, "record_verdict_binding", None)
    holder = dict(with_record)
    undeclared = dict(second, scopeDigest=None)
    measured = {"runId": "r1", "testedState": {"scopeDigest": graded}}
    repeated = {"runId": "r2", "testedState": {}}
    got = (None if not callable(vb) else [
        vb(holder, {"state": "bound", "row": repeated, "measured": measured}),
        vb(holder, {"state": "bound", "row": measured, "measured": repeated}),
        vb(dict(holder, **{field: undeclared}),
           {"state": "bound", "row": repeated, "measured": repeated}),
        vb(holder, {"state": "refused", "row": measured, "measured": None})])
    check("wc8 the verdict's binding reads the row that MEASURED the tree: "
          "bound through `measured` though the newest row carries no digest; "
          "refused when only the newest row carries one; a record and a bound "
          "row both naming no digest - the task declares nothing the recorder "
          "does not write - is bound and says why; a refused verdict is "
          "said as not compared, never bound: %r" % (got,),
          got is not None
          and got[0][0] is None and got[0][2] is True and graded in got[0][1]
          and got[1][0] is not None and got[1][2] is False
          and got[2][0] is None and got[2][2] is True
          and "declares no file" in got[2][1]
          and got[3][0] is None and got[3][2] is False
          and "not compared" in got[3][1])

    # A SCOPE WIDENED AFTER THE RECORD: the run graded more files, so the two
    # digests differ with no byte of the writer's moving. The record's own
    # files, asked as they stand, decide - and only those.
    held_digest, wider = "sha256:" + "d" * 64, "sha256:" + "e" * 64
    scoped = dict(second, scopeDigest=held_digest, scope=["src/a.py"])
    widened_task = dict(holder, files=["src/a.py", "src/b.py"],
                        **{field: scoped})
    shrunk_task = dict(holder, files=["src/b.py"], **{field: scoped})
    wide_row = {"state": "bound", "measured": {"runId": "r9", "testedState": {
        "scopeDigest": wider}}}
    asked = []

    def same(scope):
        asked.append(list(scope))
        return held_digest, "test"

    def moved(scope):
        return "sha256:" + "f" * 64, "test"
    # The callers hand the gate's own normalisation of a declared scope.
    import _tree_stamp
    norm = _tree_stamp.declared_scope
    got = (None if not callable(vb) else [
        vb(widened_task, wide_row, same, norm),
        vb(widened_task, wide_row, moved, norm),
        vb(shrunk_task, wide_row, same, norm), vb(widened_task, wide_row, None, norm)])
    check("wc9 a scope widened after the record binds it when the files the "
          "record names still hash to its digest - the line naming the file "
          "added, the digest asked over the record's files alone; refused "
          "when those files moved, when one of them is no longer declared, "
          "and when the caller gives no way to ask: %r" % ((got, asked),),
          got is not None
          and got[0][0] is None and got[0][2] is True and "src/b.py" in got[0][1]
          and asked and asked[0] == ["src/a.py"]
          and got[1][0] is not None and got[1][2] is False
          and got[2][0] is not None and got[3][0] is not None
          and held_digest in got[3][0] and wider in got[3][0])

    # THE SAME FILE SPELLED WITH A LINE RANGE is the same declared file: the
    # widened arm compares the declared scope as the digest reads it
    # (`:1-5` stripped), so a range on either side is not a file dropped.
    ranged_task = dict(holder, files=["src/a.py:1-5", "src/b.py"],
                       **{field: scoped})
    ranged_record = dict(scoped, scope=["src/a.py:1-5"])
    asked[:] = []
    got = (None if not callable(vb) else [
        vb(ranged_task, wide_row, same, norm),
        vb(dict(widened_task, **{field: ranged_record}), wide_row, same, norm)])
    check("wc11 a declared file spelled with a line range - on the task or in "
          "the record's scope - is the file itself: the widened arm binds, "
          "naming only the file really added: %r" % ((got, asked),),
          got is not None
          and got[0][0] is None and got[0][2] is True and "src/b.py" in got[0][1]
          and "src/a.py:1-5" not in got[0][1].split(" - ")[1]
          and got[1][0] is None and got[1][2] is True)

    # A RECORD THE DRIVE RE-BOUND after a recut: bound, and said as the
    # drive's act - never the plain word a writer's own filing gets.
    act = ("redo: the member's tree recut at the phase head with its work "
           "merged three-way")
    was = "sha256:" + "9" * 64
    rebound_field = getattr(M, "REBOUND_FIELD", "reboundByDrive")
    rebound = dict(second, round=3, scopeDigest=graded, **{"return": dict(
        second["return"], **{rebound_field: {
            "act": act, "head": "a" * 40, "from": was, "round": 2,
            "why": "the drive moved these bytes"}})})
    got = (None if not callable(vb) else
           vb(dict(holder, **{field: rebound}),
              {"state": "bound", "measured": measured}))
    plain = None if not callable(vb) else vb(holder, {"state": "bound",
                                                      "measured": measured})
    check("wc10 a record whose return the drive re-bound is bound and SAYS it "
          "was re-bound by the drive, naming the act and the digest the writer's "
          "own filing named, in the line's short form; a writer's own record "
          "says no such thing: %r" % ((got, plain),),
          got is not None and got[0] is None and got[2] is True
          and "re-bound by the drive (redo)" in got[1].split(" - ")[0]
          and was in got[1]
          and "re-bound" not in (plain[1] or ""))

    # THE REVIEWER'S RETURN NAMES THE RECORD IT REVIEWED, and a close holds it
    # to the record the task holds now.
    stamp_of = getattr(M, "reviewed_record", None)
    review_bind = getattr(M, "review_record_binding", None)
    rfield = getattr(M, "REVIEWED_RECORD_FIELD", None)
    if not (callable(stamp_of) and callable(review_bind) and rfield):
        check("wc12 the module has the reviewer's record stamp and its binding: "
              "%r" % ((stamp_of, review_bind, rfield),), False)
        return
    on_first = {"verdict": "clean", rfield: stamp_of(first)}
    on_second = {"verdict": "clean", rfield: stamp_of(second)}
    holds_second = dict(task, **{field: second})
    holds_rebound = dict(task, **{field: rebound})
    got = [review_bind(holds_second, on_second),
           review_bind(holds_second, on_first),
           review_bind(holds_rebound, on_second),
           review_bind(holds_second, {"verdict": "clean"}),
           review_bind(task, on_second)]
    check("wc12 a reviewer return names the record it reviewed: the same "
          "record passes; a record replaced since (round 2 after a review of "
          "round 1) is refused naming both rounds; one the drive re-bound with "
          "the same return passes and says so; a reviewer return naming none "
          "is said as not compared; a task holding no record for its start, "
          "against a review that named one, is refused: %r" % (got,),
          got[0][0] is None and "round 2" in got[0][1]
          and got[1][0] is not None and "round 1" in got[1][0]
          and "round 2" in got[1][0]
          and got[2][0] is None and "re-bound by the drive" in got[2][1]
          and got[3][0] is None and "not compared" in got[3][1]
          and got[4][0] is not None)


def _owes_red_first_cases(check):
    """`owes_red_first`: tdd with the stored `expectRedFirst` not false. The
    absent field is the discriminator between reading the field and reading the
    mode alone, so it is a case of its own."""
    def task(mode, expect="unset"):
        tests = {"mode": mode, "add": [], "gate": []}
        if expect != "unset":
            tests["expectRedFirst"] = expect
        return {"id": "P1.1", "tests": tests}
    got = [M.owes_red_first(task("tdd", False)), M.owes_red_first(task("tdd")),
           M.owes_red_first(task("tdd", True)),
           M.owes_red_first(task("regression", True)),
           M.owes_red_first(task("gate-only", False)),
           M.owes_red_first({"id": "P1.1"}), M.owes_red_first(None)]
    check("orf1 a task owes a red-first proof when it is tdd and its stored "
          "expectRedFirst is not false: tdd+false no, tdd+absent yes (a plan "
          "written before the field), tdd+true yes, regression no even with the "
          "field true, gate-only no, no tests object no, no task no: %r" % (got,),
          got == [False, True, True, False, False, False, False])


def _tool_note_cases(check):
    """(tn) The notes `audit-task.py add` writes on its own account are the
    tool's, so a writer's prompt quotes none of them as an operator's or as one
    whose author is unknown; a note written before origins existed still reads
    as unattributed, and one an operator wrote still reads as theirs."""
    import io
    import _loader                                 # noqa: E402  (load_script)
    import _manifest_io as mio
    at = _loader.load_script("audit-task.py", modname="audit_task_for_tn")
    root = tempfile.mkdtemp(prefix="filed-returns-tn-")
    try:
        proj = os.path.join(root, "p")
        os.makedirs(os.path.join(proj, ".claude"))
        with open(os.path.join(proj, ".claude", "audit.config.json"), "w") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(mpath))
        with open(mpath, "w") as fh:
            json.dump({"meta": {"version": 2, "buildCommands": {"test": "true"}},
                       "phases": [{"id": "P1", "title": "P1",
                                   "status": "in_progress", "testGate": ["test"],
                                   "tasks": []}],
                       "fileIndex": {}}, fh)

        def verb(*argv):
            real, sys.stdin = sys.stdin, io.StringIO("")
            try:
                return at.main(list(argv) + ["--project-dir", proj],
                               out=lambda line: None)
            finally:
                sys.stdin = real

        def task():
            return mio.load_manifest(mpath)["phases"][0]["tasks"][0]

        code = verb("add", "Add a new export button", "--phase", "P1",
                    "--tests-add", "tests/export.test.ts: it downloads the CSV",
                    "--description", "lets the user download a CSV")
        added = task()
        notes = added.get("notes") or []
        got = M.prompt_notes(added)
        check("tn1 a task `add` made with no --tests-mode shows none of its "
              "add-time notes in the writer's operator or unattributed "
              "sections - and it did write one, the derivation of the mode: %r"
              % ((code, notes, got),),
              code == 0 and len(notes) >= 1
              and any("tdd" in n.get("text", "") for n in notes)
              and got == ([], []))
        check("tn2 every add-time note carries the tool's origin: %r"
              % ([n.get("origin") for n in notes],),
              [n.get("origin") for n in notes]
              == [M.NOTE_ORIGIN_TOOL] * len(notes))

        # THE TWINS: a note that predates the field and a note an operator
        # typed are still quoted, so a filter that dropped every note (or
        # every note but the tool's) goes red here.
        plan = mio.load_manifest(mpath)
        plan["phases"][0]["tasks"][0]["notes"].append(
            {"at": "2026-01-01T00:00:00Z", "text": "written by hand, no origin"})
        with open(mpath, "w") as fh:
            json.dump(plan, fh)
        code = verb("note", added["id"], "--text", "the operator says so")
        got = M.prompt_notes(task())
        check("tn3 a legacy note with no origin is still unattributed and a "
              "`note --text` is still the operator's, the tool's notes in "
              "neither: %r" % ((code, got),),
              code == 0
              and [t for _at, t in got[1]] == ["written by hand, no origin"]
              and [t for _at, t in got[0]] == ["the operator says so"])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _reuse_listed_cases(check):
    """`reuse_listed` reads back the rows `reuse_row` writes under
    `REUSE_TITLE`, and only those: a row under another section, or past the
    blank line closing this one, lists nothing."""
    rows = [{"kind": "same-name", "name": "helper", "file": "lib/a.py",
             "line": 4, "doc": "see b.py:9 - not a file"},
            {"kind": "already-called", "name": "other", "file": "lib/a.py",
             "line": 9, "doc": None},
            {"kind": "same-name", "name": "far", "file": "lib/c.py",
             "line": 1, "doc": "d"}]
    text = "\n".join(["Who depends on this:", M.reuse_row(rows[2]), "",
                      "%s:" % (M.REUSE_TITLE,), "Before writing a reader...",
                      M.reuse_row(rows[0]), M.reuse_row(rows[1]), "",
                      "Tests to add:", M.reuse_row(rows[2])])
    got = M.reuse_listed(text)
    check("rl1 the reuse section's rows come back as file -> candidates, the "
          "docstring's own `:N - ` not read as a file, and a row outside the "
          "section not listed: %r" % (got,),
          got == {"lib/a.py": ["helper", "other"]})
    check("rl2 a brief with no reuse section lists no file: %r"
          % (M.reuse_listed("Tests to add:\n" + M.reuse_row(rows[0])),),
          M.reuse_listed("Tests to add:\n" + M.reuse_row(rows[0])) == {})
    path = M.task_brief_path("/s", "P1.2", "writer", "2026-12-21T10:00:00Z")
    check("rl3 a task brief is keyed by its start and role: %r" % (path,),
          path == os.path.join("/s", "briefs", "P1.2",
                               "20261221T100000Z.writer.md"))


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__filed_returns.py --selftest\n")
    raise SystemExit(2)
