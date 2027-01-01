#!/usr/bin/env python3
"""
The cases for `_clause_coverage.py` - whether a writer answered every clause the
task owes, and whether the path an answer cites is one the diff touches.

- **The numbering is one list.** `cc1` builds a task whose description numbers its
  own steps BEFORE the Acceptance marker and asserts the clauses come out as the
  `tests.add` entries first, then only the items after the marker. A numbering
  that read every `(n)` in the description, or put the acceptance items first,
  would number a different list than the one the writer was asked to answer.
- **Each gap is asserted as the exact set of clause numbers.** `cc3` omits clause 4
  and asserts the gap is `[4]` - not that clause 4 is among the gaps, which a check
  reporting every clause would also satisfy. `cc2` is the other direction: a
  complete answer has NO gap, so a check that always reported one goes red there.
- **A missing or unreadable answer is a gap of every clause.** `cc5` pins four
  shapes of it, among them an object that is present but not the message's last
  thing, because the closing line asks for the object LAST and an object in the
  middle of prose is a quotation, not the answer.
- **A cited path is read against the diff, nothing else.** `cc4` cites a file the
  diff does not touch and asserts the gap names it; `cc8` writes the same file
  three ways (`./x`, an absolute path under the tree, backslashes) and asserts all
  three are the file the diff touches, because a spelling that made a delivered
  clause look undelivered would resume a writer that had done the work.
- **`delivered: false` is a gap, with its reason.** `cc7` asserts the declined
  clause is exactly the gap and carries the writer's reason; `cc7c` that the
  resume hands the reason back with the deliver-or-ask instruction, and `cc7e`
  is its quiet twin - an unanswered clause gets no such line.
- **The reading drops nothing unsaid, and the expectation is not the reader's.**
  `cq8` builds descriptions from segments whose role it knows - items, parts left
  out, marker and numbering text, disturbances - and compares the reading and the
  line with what it built; the conservation subtraction counts the region's
  characters off the text, never off the reader's spans. `cq12` is the quiet twin
  of every clause: a plain list printing anything goes red there.
- **A bare marker word is prose unless a list numbered one opens under it.** `cw9`
  holds the lines that only begin with the word and must print nothing, `cw10`
  the heading and label over a list from one that the wide reading still takes;
  `cw11` generates plain lists whose prose holds the word and takes its
  expectation from the construction - which wrapped line begins with which word -
  never from the reader.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import re
import sys
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio, some_of            # noqa: E402
import _clause_coverage as M                       # noqa: E402
import _loader                                     # noqa: E402
_LOOKUP = _loader.load_script("audit-lookup.py", modname="audit_lookup")
_TASK = _loader.load_script("audit-task.py", modname="audit_task")


DESCRIPTION = ("Do the thing. Steps: (1) read it, (2) write it. "
               "Acceptance: (1) the first item; (2) the second item.")


def _task():
    return {"description": DESCRIPTION,
            "tests": {"add": ["tests/a.py: one", "tests/b.py: two", "tests/c.py: three"]}}


def _answer(**entries):
    return "All done.\n" + json.dumps(entries, sort_keys=True)


def _delivered(path, line=3):
    return {"delivered": True, "file": path, "line": line}


def _full(paths):
    """A complete answer for five clauses, each citing the path at its index."""
    return dict((str(i + 1), _delivered(p)) for i, p in enumerate(paths))


PATHS = ["tests/a.py", "tests/b.py", "tests/c.py", "src/x.py", "src/y.py"]


def _gap_ns(result):
    return [g["n"] for g in result["gaps"]]


def _numbering_cases(check):
    clauses = M.task_clauses(_task())
    check("cc1 three tests.add entries then two Acceptance items are five clauses "
          "numbered one to five in that order, and the steps the description "
          "numbers before its Acceptance marker are not clauses: %r"
          % ([(c["n"], c["kind"]) for c in clauses],),
          [(c["n"], c["kind"]) for c in clauses]
          == [(1, "tests.add"), (2, "tests.add"), (3, "tests.add"),
              (4, "acceptance"), (5, "acceptance")]
          and clauses[3]["text"].startswith("the first item")
          and clauses[4]["text"].startswith("the second item"))

    # A bug's joined report: Acceptance list, then its Repro/Expected/Actual blocks.
    bug = ("Title:\nT\n\nDescription:\nFix it. Acceptance: (1) the first item; "
           "(2) the last item alone.\n\nRepro:\nrun it (3) twice\n\n"
           "Expected:\nfine\n\nActual:\nbroken")
    items = M.acceptance_items(bug)
    check("cc1b the last Acceptance item of a bug ends at the next report label, "
          "so its text is the item alone and not the Repro, Expected and Actual "
          "blocks after it: %r" % (items,),
          items == ["the first item;", "the last item alone."])
    inline = M.acceptance_items("Acceptance: (1) one; (2) see Expected: nothing.")
    check("cc1c a label mid-line is the item's own words, not a report label "
          "(the allow case: a label found anywhere would cut this item): %r"
          % (inline,),
          inline == ["one;", "see Expected: nothing."])

    # A Markdown list and plain prose after the marker are clauses too: before
    # the wider reading both gave no Acceptance item, so the task owed only its
    # tests.add entries and the executor was held to nothing it was asked.
    added = {"tests": {"add": ["tests/t.py: case"]}}
    listed = dict(added, description="Fix it.\nAcceptance:\n1. the first\n"
                                     "2. the second\n3. the third")
    prose = dict(added, description="Fix it. Acceptance: the sweep is green.")
    kinds_listed = [(c["n"], c["kind"]) for c in M.task_clauses(listed)]
    kinds_prose = [(c["n"], c["kind"]) for c in M.task_clauses(prose)]
    prose_line = M.reading_line(prose["description"])
    check("cc1d a '1.' list after Acceptance: is read as that many clauses after "
          "the tests.add one, and prose as ONE clause whose reading line says it "
          "was not numbered: %r / %r / %r" % (kinds_listed, kinds_prose, prose_line),
          kinds_listed == [(1, "tests.add"), (2, "acceptance"),
                           (3, "acceptance"), (4, "acceptance")]
          and M.task_clauses(listed)[3]["text"] == "the third"
          and kinds_prose == [(1, "tests.add"), (2, "acceptance")]
          and M.task_clauses(prose)[1]["text"] == "the sweep is green."
          and "unnumbered" in prose_line)

    # The report-label cut holds for a line-numbered list too, and the reading
    # line names the report it left out rather than dropping it unsaid.
    md_bug = ("Fix.\nAcceptance:\n1. the first\n2. the last alone.\n\n"
              "Repro:\n3. run it\n\nExpected:\nfine")
    md_items = M.acceptance_items(md_bug)
    md_line = M.reading_line(md_bug)
    check("cc1e a '1.' list's last item ends at the next report label - the "
          "label's own numbered steps open no clause - and the line names the "
          "report left out: %r / %r" % (md_items, md_line),
          md_items == ["the first", "the last alone."]
          and md_line.count("the report from the label on line 6") == 1)


def _verdict_cases(check):
    clauses = M.task_clauses(_task())

    whole = M.check(clauses, _answer(**_full(PATHS)), PATHS)
    check("cc2 an answer covering all five clauses with every cited path in the "
          "diff is covered, with no gap (the allow case: a check that always "
          "reported a gap goes red here): %r" % (whole,),
          whole["covered"] is True and whole["gaps"] == []
          and whole["owed"] == 5)

    partial = _full(PATHS)
    del partial["4"]
    omitted = M.check(clauses, _answer(**partial), PATHS)
    check("cc3 an answer omitting clause 4 is a gap naming exactly clause 4 as "
          "unanswered: %r" % (omitted,),
          omitted["covered"] is False and _gap_ns(omitted) == [4]
          and omitted["gaps"][0]["reason"] == "no-answer")

    outside = M.check(clauses, _answer(**_full(PATHS)),
                      [p for p in PATHS if p != "src/y.py"])
    check("cc4 a delivered answer citing a path the diff does not touch is a gap "
          "naming that clause and that path, and only that clause: %r"
          % (outside["gaps"],),
          outside["covered"] is False and _gap_ns(outside) == [5]
          and outside["gaps"][0]["reason"] == "path-not-in-diff"
          and outside["gaps"][0]["path"] == "src/y.py")

    good = json.dumps(_full(PATHS), sort_keys=True)
    shapes = [
        ("no JSON at all", "I finished everything and it all passes."),
        ("an unparsable object", 'Done.\n{"1": {"delivered": true, '),
        ("an object followed by more prose", "%s\nand then I kept talking." % (good,)),
        ("an object followed by prose that ends in braces",
         "%s\nlater I wrote {x}" % (good,)),
        ("a JSON array", "Done.\n[1, 2, 3]"),
        ("an empty message", ""),
    ]
    results = [(label, M.check(clauses, text, PATHS)) for label, text in shapes]
    check("cc5 no JSON, unparsable JSON, an object that is not the last thing "
          "(whether the prose after it ends in a brace or not), an array and an "
          "empty message are each a gap of EVERY clause, never covered: %r" % ([(label, r["covered"], _gap_ns(r)) for label, r in results],),
          all(r["covered"] is False and _gap_ns(r) == [1, 2, 3, 4, 5]
              and all(g["reason"] == "no-json" for g in r["gaps"])
              for _label, r in results))

    fenced = M.check(clauses, "Done.\n```json\n%s\n```\n" % (good,), PATHS)
    check("cc5b an object closed by a code fence is still the message's last "
          "object - the fence is not text the writer answered with: %r"
          % (fenced["gaps"],), fenced["covered"] is True)

    note = "Note: I also touched the docs, nothing else changed."
    fenced_note = "Done.\n```json\n%s\n```\n%s" % (good, note)
    got, why = M.parse_answer(fenced_note)
    # Red before: the generic `the message does not end with a JSON object`,
    # which sent a writer holding a complete object to look for a fault in it.
    check("cc5c a complete fenced object followed by a prose line is refused "
          "with a reason that says prose follows a JSON object that parses, "
          "counts it and quotes its start - not the generic one: %r" % (why,),
          got is None and why is not None
          and "a JSON object parses" in why
          and "%d characters of prose" % (len(note),) in why
          and json.dumps(note[:40].rstrip() + "...") in why
          and "put any note before the JSON" in why
          and "does not end with" not in why)
    plain_prose = M.parse_answer("I finished everything and it all passes.")[1]
    unparsable = M.parse_answer('Done.\n{"1": {"delivered": true, ')[1]
    # THE OTHER DIRECTION: the new reason must not fire when no object parses,
    # or every no-JSON message would be told to move a note that is not there.
    check("cc5d a message with no object that parses keeps the generic reasons, "
          "not the prose-after-JSON one: %r" % ((plain_prose, unparsable),),
          plain_prose == "the message does not end with a JSON object"
          and "prose follow" not in plain_prose and "prose follow" not in unparsable)
    # THE ALLOW CASE: the fence rule is unchanged - an object closed by its fence
    # is the answer, whether or not a note sits ABOVE it.
    closed, closed_why = M.parse_answer("A note first.\n```json\n%s\n```\n" % (good,))
    check("cc5e a message ending with the JSON inside a closing code fence "
          "parses, a note before it or not: %r" % (closed_why,),
          closed == _full(PATHS) and closed_why is None
          and M.parse_answer("```\n%s\n```" % (good,))[0] == _full(PATHS))

    said = M.check(clauses, fenced_note, PATHS)
    summary = M.gap_summary(said)
    check("cc5f when every gap is no-json the summary says it once with the "
          "parser's reason, not once per clause without it: %r" % (summary,),
          summary.count("no-json") == 1 and "prose follow" in summary
          and "clause 1" not in summary)
    mixed = M.check(clauses, _answer(**{k: v for k, v in _full(PATHS).items()
                                        if k != "4"}), PATHS)
    check("cc5g a result with a clause answered keeps one clause per gap and "
          "no no-json sentence: %r" % (M.gap_summary(mixed),),
          M.gap_summary(mixed) == "clause 4: no-answer"
          and M.no_json_reason(mixed) is None)
    lines = M.resume_text(said, clauses).splitlines()
    check("cc5h the resume text's first line is the parser's reason, ahead of "
          "the clause list: %r" % (lines[:2],),
          "prose follow" in lines[0] and lines[1].startswith("These acceptance")
          and lines[2].startswith("clause 1:")
          and sum(ln.count("prose follow") for ln in lines) == 1)

    broken = _full(PATHS)
    broken["1"] = "yes, delivered"
    broken["2"] = {"delivered": True, "line": 4}
    broken["3"] = {"delivered": True, "file": "tests/c.py", "line": True}
    broken["4"] = {"delivered": False}
    broken["5"] = {"delivered": "true", "file": "src/y.py", "line": 2}
    malformed = M.check(clauses, _answer(**broken), PATHS)
    check("cc6 a string where an object belongs, a delivered answer with no file, "
          "a boolean standing as a line number, a not-delivered answer with no "
          "reason and a non-boolean delivered are each a malformed gap: %r"
          % ([(g["n"], g["reason"]) for g in malformed["gaps"]],),
          _gap_ns(malformed) == [1, 2, 3, 4, 5]
          and all(g["reason"] == "malformed" for g in malformed["gaps"]))

    zero_line = _full(PATHS)
    zero_line["1"] = _delivered("tests/a.py", 0)
    check("cc6b a line number below one cites no line: %r"
          % (M.check(clauses, _answer(**zero_line), PATHS)["gaps"],),
          _gap_ns(M.check(clauses, _answer(**zero_line), PATHS)) == [1])

    declined = _full(PATHS)
    declined["3"] = {"delivered": False, "reason": "needs  the\nbrowser"}
    said = M.check(clauses, _answer(**declined), PATHS)
    check("cc7 a not-delivered answer is a gap of exactly that clause, reason "
          "`declined`, carrying the writer's reason on one line as its detail - "
          "a task closed over it would ship without a requirement its writer "
          "said it skipped: %r" % (said,),
          said["covered"] is False and _gap_ns(said) == [3]
          and said["gaps"][0]["reason"] == "declined"
          and said["gaps"][0]["detail"] == "needs the browser"
          and M.declined_gaps(said) == said["gaps"])
    told = M.resume_text(said, clauses).splitlines()
    check("cc7c a declined clause's resume line carries the writer's reason, "
          "and the text ends on the instruction to deliver it or name its file "
          "under the scope key - once: %r" % (told,),
          any(ln.startswith("clause 3: ") and ln.endswith(
              " - you answered it not delivered: needs the browser") for ln in told)
          and told[-1] == M.DECLINED_RESUME_LINE
          and told.count(M.DECLINED_RESUME_LINE) == 1
          and '"%s" key' % (M.SCOPE_REQUEST_KEY,) in M.DECLINED_RESUME_LINE)
    check("cc7d gap_summary names the declined clause with the start of its "
          "reason: %r" % (M.gap_summary(said),),
          M.gap_summary(said) == 'clause 3: declined "needs the browser"')
    # THE QUIET TWIN: a gap that is not a decline carries no decline line.
    partial_only = _full(PATHS)
    del partial_only["3"]
    plain_gap = M.resume_text(M.check(clauses, _answer(**partial_only), PATHS),
                              clauses)
    check("cc7e a resume over an unanswered clause, none declined, carries no "
          "decline instruction: %r" % (plain_gap,),
          bool(plain_gap) and M.DECLINED_RESUME_LINE not in plain_gap
          and "not delivered" not in plain_gap)

    extra = _full(PATHS)
    extra["9"] = _delivered("src/z.py")
    unknown = M.check(clauses, _answer(**extra), PATHS)
    check("cc7b an entry for a clause the task does not number is neither a gap "
          "nor silently dropped: it is reported as unknown: %r" % (unknown,),
          unknown["covered"] is True and unknown["unknown"] == ["9"])


def _path_cases(check):
    clauses = M.task_clauses(_task())
    root = os.path.abspath(os.path.join(os.sep, "work", "tree"))
    spelled = _full(PATHS)
    spelled["1"] = _delivered("./tests/a.py")
    spelled["2"] = _delivered(os.path.join(root, "tests", "b.py"))
    spelled["3"] = _delivered("tests\\c.py")
    result = M.check(clauses, _answer(**spelled), PATHS, root=root)
    check("cc8 `./x`, an absolute path under the tree and a backslashed path are "
          "each the file the diff touches: %r" % (result["gaps"],),
          result["covered"] is True)

    elsewhere = _full(PATHS)
    elsewhere["2"] = _delivered(os.path.abspath(os.path.join(os.sep, "other", "tests", "b.py")))
    away = M.check(clauses, _answer(**elsewhere), PATHS, root=root)
    check("cc8b an absolute path OUTSIDE the tree is not the diff's file even "
          "though its tail matches: %r" % (away["gaps"],),
          _gap_ns(away) == [2] and away["gaps"][0]["reason"] == "path-not-in-diff")

    # A tool the clause names as a command to run is cited by the writer that
    # ran it; it is no file the diff must change.
    ran = ["Run tools/count-ui-pins.py and confirm the pin count.",
           "`node tools/check-report-interactive.mjs examples/a.html` stays green.",
           "node tools/check-report-interactive.mjs examples/a.html passes.",
           "`tools/verify.sh --fast` passes.",
           "python3 -I tools/count-ui-pins.py --json prints the shape."]
    cited = ["tools/count-ui-pins.py", "tools/check-report-interactive.mjs",
             "examples/a.html", "tools/verify.sh", "tools/count-ui-pins.py"]
    graded = [M.check([{"n": 1, "kind": "acceptance", "text": t}],
                      _answer(**{"1": _delivered(p)}), ["src/x.py"])
              for t, p in zip(ran, cited)]
    check("cc8j a delivered clause naming its cited file only as a command to "
          "run - after a runner or `run`, or inside a backticked command - is "
          "covered with that file out of the diff: %r"
          % ([g["gaps"] for g in graded],),
          len(graded) == 5 and all(g["covered"] is True for g in graded))
    # ...and the twin: the same file named as one to change stays owed.
    edited = ["Edit tools/count-ui-pins.py so it counts computed pins.",
              "Change `tools/count-ui-pins.py` and run it.",
              "Update tools/count-ui-pins.py, then run python3 tools/count-ui-pins.py.",
              "`tools/count-ui-pins.py` counts computed pins."]
    owed = [M.check([{"n": 1, "kind": "acceptance", "text": t}],
                    _answer(**{"1": _delivered("tools/count-ui-pins.py")}),
                    ["src/x.py"])
            for t in edited]
    check("cc8k TWIN: a clause naming the cited file as one to edit - alone, "
          "or beside a run of it, or as a bare backticked path - is still "
          "path-not-in-diff: %r" % ([g["gaps"] for g in owed],),
          len(owed) == 4 and all(
              [(g["n"], g["reason"]) for g in o["gaps"]]
              == [(1, "path-not-in-diff")] for o in owed))


def _prohibition_cases(check):
    clauses = M.task_clauses({"description": "Guard it. Acceptance: (1) Do not "
                              "weaken src/guard.py; (2) the plain item.",
                              "tests": {}})
    answer = _answer(**{"1": _delivered("src/guard.py"),
                        "2": _delivered("src/plain.py")})
    untouched = M.check(clauses, answer, ["src/plain.py"])
    check("cc8c a 'Do not weaken X' clause citing X with X left out of the diff "
          "is covered, the plain clause beside it citing a changed path too: %r"
          % (untouched,),
          M.is_prohibition(clauses[0]["text"]) and untouched["covered"] is True
          and untouched["gaps"] == [])

    clauses = M.task_clauses({"description": "Guard it. Acceptance: (1) Do not "
                              "edit src/guard.py; (2) the plain item.",
                              "tests": {}})
    touched = M.check(clauses, answer, ["src/plain.py", "src/guard.py"])
    check("cc8d a 'Do not edit X' clause with X in the diff is exactly one gap, clause 1, "
          "named path-in-diff with X as its path, and gap_summary and the resume "
          "text name it: %r" % (touched["gaps"],),
          _gap_ns(touched) == [1] and touched["gaps"][0]["reason"] == "path-in-diff"
          and touched["gaps"][0]["path"] == "src/guard.py"
          and M.gap_summary(touched) == "clause 1: path-in-diff src/guard.py"
          and "src/guard.py" in M.resume_text(touched, clauses)
          and "forbids editing src/guard.py" in touched["gaps"][0]["detail"])

    outside = M.check(clauses, answer, ["src/guard.py"])
    check("cc8e an ordinary clause citing a path outside the diff is still "
          "path-not-in-diff, beside the prohibition's own path-in-diff: %r"
          % (outside["gaps"],),
          not M.is_prohibition(clauses[1]["text"])
          and [(g["n"], g["reason"]) for g in outside["gaps"]]
          == [(1, "path-in-diff"), (2, "path-not-in-diff")])

    openings = ["Never edit x", "(3) don\u2019t touch x", "must not change x",
                "Without changing x, add y", "- Do not weaken x"]
    plain = ["Document x", "Add a note that does not change x", "notice x",
             "Neverland x"]
    check("cc8f is_prohibition reads the opening only: each forbidding opening "
          "is one, and a clause merely containing `not` or opening with a "
          "word that starts with `never` is not: %r"
          % ([(t, M.is_prohibition(t)) for t in openings + plain],),
          all(M.is_prohibition(t) for t in openings)
          and not any(M.is_prohibition(t) for t in plain))

    # A negated opening is mostly a requirement on behaviour, delivered by
    # editing the cited file: each must be covered with that file in the diff.
    behavioural = ["Leave a comment in a.py naming the basis.",
                   "Never leave the cell blank where an answer exists.",
                   "Do not route through a shell a command the drive built, "
                   "keep it an argv."]
    graded = [M.check([{"n": 1, "kind": "acceptance", "text": t}],
                      _answer(**{"1": _delivered("a.py")}), ["a.py"])
              for t in behavioural]
    check("cc8g a behavioural clause opening with a negation, delivered citing "
          "a file the diff changes, is covered: %r" % ([g["gaps"] for g in graded],),
          len(graded) == 3 and all(M.is_prohibition(t) for t in behavioural)
          and all(g["covered"] is True and g["gaps"] == [] for g in graded))

    edit = M.check([{"n": 1, "kind": "acceptance", "text": "Do not edit a.py."}],
                   _answer(**{"1": _delivered("a.py")}), ["a.py"])
    weaken = M.check([{"n": 1, "kind": "acceptance",
                       "text": "Do not weaken the refusal in a.py"}],
                     _answer(**{"1": _delivered("a.py")}), ["b.py"])
    check("cc8h 'Do not edit a.py.' citing a changed a.py is one path-in-diff gap "
          "naming a.py, and 'Do not weaken the refusal in a.py' citing an "
          "untouched a.py is covered: %r" % ((edit["gaps"], weaken["gaps"]),),
          [(g["reason"], g["path"]) for g in edit["gaps"]] == [("path-in-diff", "a.py")]
          and weaken["covered"] is True and weaken["gaps"] == [])

    forbidding = [("Never edit src/a.py", "src/a.py"),
                  ("Without changing a.py, add y", "src/a.py"),
                  ("Do not rename lib/a.py", "lib/a.py")]
    allowing = [("Do not edit b.py", "a.py"),
                ("Do not weaken a.py", "a.py"),
                ("Edit a.py", "a.py"),
                ("Do not edit xa.py", "a.py")]
    check("cc8i forbids_edit_of holds only for a prohibition whose edit verb "
          "follows the opening and whose text names the cited path or its "
          "basename: %r" % ([(t, p, M.forbids_edit_of(t, p))
                             for t, p in forbidding + allowing],),
          all(M.forbids_edit_of(t, p) for t, p in forbidding)
          and not any(M.forbids_edit_of(t, p) for t, p in allowing))


def _empty_cases(check):
    none = M.check(M.task_clauses({"description": "no list here", "tests": {}}),
                   "nothing to answer", [])
    check("cc9 a task that numbers no clause owes no answer: covered, and the "
          "result says it owed nothing rather than that everything was answered: %r"
          % (none,),
          none["covered"] is True and none["owed"] == 0 and none["gaps"] == [])


def _resume_cases(check):
    clauses = M.task_clauses(_task())
    partial = _full(PATHS)
    del partial["4"]
    partial["5"] = _delivered("src/gone.py")
    result = M.check(clauses, _answer(**partial), PATHS)
    text = M.resume_text(result, clauses)
    check("cc10 the resume text names each uncovered clause with its number, its "
          "words and what was wrong, names the path that is not in the diff, and "
          "does not mention a clause that was answered: %r" % (text,),
          "clause 4" in text and "the first item" in text
          and "clause 5" in text and "src/gone.py" in text
          and "clause 1" not in text and "tests/a.py" not in text)
    check("cc10b a covered result has no resume text - an empty string, so a "
          "caller testing truthiness cannot resume a writer with nothing to say: %r"
          % (M.resume_text(M.check(clauses, _answer(**_full(PATHS)), PATHS), clauses),),
          M.resume_text(M.check(clauses, _answer(**_full(PATHS)), PATHS),
                        clauses) == "")


def _reading(description):
    """(shape, items) of one description, as the clause reader reads it."""
    got = M.acceptance_reading(description)
    return got["shape"], got["items"]


def _shape_cases(check):
    """The shapes an Acceptance list is read in, and the silences.

    Every fixture is built so that a reader with one rule missing reads a
    DIFFERENT list: the line-start anchor dropped opens an item at a version
    number, the sequence rule dropped opens one at a nested line or a year,
    the unnumbered shape dropped reads prose as nothing, a whitespace tail read
    as text reads a blank marker as one item, and shapes allowed to mix read a
    parenthesised list's inner `1.` line as an item of its own.
    """
    md = "Do it.\nAcceptance:\n1. the first item\n2. the second item\n3. the third\n"
    check("cs1 a Markdown numbered list after the marker is one item per number, "
          "each the text after its number with surrounding whitespace removed, "
          "read by the line-start shape: %r" % (_reading(md),),
          _reading(md) == ("line-numbered",
                           ["the first item", "the second item", "the third"])
          and M.acceptance_items(md)
          == ["the first item", "the second item", "the third"])

    paren_close = "Acceptance:\n1) one thing\n2) another thing"
    check("cs1b a number closed by a parenthesis at a line start is the same "
          "shape: %r" % (_reading(paren_close),),
          _reading(paren_close) == ("line-numbered", ["one thing", "another thing"]))

    crlf = "Acceptance:\r\n1. first\r\n2. second\r\n"
    check("cs1c Windows line endings read the same items, with no carriage "
          "return left in any item: %r" % (_reading(crlf),),
          _reading(crlf) == ("line-numbered", ["first", "second"]))

    same_line = "Acceptance: 1. first\n2. second"
    check("cs1d a `1.` right after the marker on its own line opens item one: "
          "the marker ends a label, not a sentence: %r" % (_reading(same_line),),
          _reading(same_line) == ("line-numbered", ["first", "second"]))

    version_mid = ("Acceptance:\n1. bump to version 2. then rebuild\n"
                   "2. the decimal 3.5 stays as written")
    check("cs2 a number and a full stop in the MIDDLE of an item's line opens "
          "nothing - `2.` inside `version 2. then` stays inside item one (the "
          "line-start anchor's case): %r" % (_reading(version_mid),),
          _reading(version_mid)
          == ("line-numbered", ["bump to version 2. then rebuild",
                                "the decimal 3.5 stays as written"]))

    version_prose = ("Acceptance: ruff 1. and vermin 2. are both clean, "
                     "and coverage holds at 2.5 percent.")
    check("cs2b a marker followed by prose whose numbers all sit mid-sentence "
          "is one unnumbered item - no number opened anything: %r"
          % (_reading(version_prose),),
          _reading(version_prose)
          == ("unnumbered", ["ruff 1. and vermin 2. are both clean, and "
                             "coverage holds at 2.5 percent."]))

    nested = ("Acceptance:\n1. the first, which lists\n3. an aside that is not "
              "next\n2. the second")
    check("cs3 a line-start number that is NOT the next in sequence stays "
          "inside the item it sits in (the sequence rule's case): %r"
          % (_reading(nested),),
          _reading(nested)
          == ("line-numbered", ["the first, which lists\n3. an aside that is "
                                "not next", "the second"]))

    from_two = "Acceptance:\n2. the second\n3. the third"
    check("cs3b a list starting at 2 opens no numbered item - the first must "
          "be 1 - so it is read whole, as ONE unnumbered item, never as "
          "nothing: %r" % (_reading(from_two),),
          _reading(from_two) == ("unnumbered", ["2. the second\n3. the third"]))

    year = ("Acceptance: the release holds the fix it shipped in\n"
            "2026. The sweep is green.")
    check("cs3c a sentence that begins a line with a year and a full stop "
          "opens nothing; the text is one unnumbered item: %r" % (_reading(year),),
          _reading(year)
          == ("unnumbered", ["the release holds the fix it shipped in\n"
                             "2026. The sweep is green."]))

    year_twin = ("Acceptance: the release holds the fix it shipped in\n"
                 "1. The sweep is green.")
    check("cs3d TWIN of cs3c: the same text with `1.` at the line start opens "
          "item one there, so the year's silence is the sequence rule and not "
          "a reader that ignores line starts: %r" % (_reading(year_twin),),
          _reading(year_twin) == ("line-numbered", ["The sweep is green."]))

    paren_wins = ("Acceptance:\n(1) the list reads:\n1. an inner line\n"
                  "(2) the second")
    shape, items = _reading(paren_wins)
    check("cs4 a parenthesised list whose first item holds a line-start `1.` "
          "is read as parenthesised: two items, the inner line inside the "
          "first (the shapes do not mix): %r" % ((shape, items),),
          shape == "parenthesised" and len(items) == 2
          and "1. an inner line" in items[0]
          and items[1].startswith("the second"))

    plain = "Acceptance: the full sweep is green; ruff and vermin are clean."
    check("cs5 a marker followed by unnumbered text is exactly ONE item holding "
          "that text: %r" % (_reading(plain),),
          _reading(plain)
          == ("unnumbered",
              ["the full sweep is green; ruff and vermin are clean."]))

    padded = "Acceptance:\n\n  line one,\n\n  line two  \n\t"
    check("cs5b the unnumbered item is the text with SURROUNDING whitespace "
          "removed and nothing else changed - the inner blank line and indent "
          "stay: %r" % (_reading(padded),),
          _reading(padded) == ("unnumbered", ["line one,\n\n  line two"]))

    blank = "Do it.\nAcceptance:  \n\t\r\n  "
    check("cs6 a marker followed by nothing but whitespace yields NO item and "
          "no shape (the twin of cs5: a reader taking whitespace as text "
          "reads one item here): %r" % (_reading(blank),),
          _reading(blank) == (None, []) and M.acceptance_items(blank) == [])
    check("cs6b no marker at all yields no item and no shape: %r"
          % (_reading("no list here (1) a (2) b"),),
          _reading("no list here (1) a (2) b") == (None, []))

    paren = DESCRIPTION
    check("cs7 the parenthesised form reads as before and names its shape: %r"
          % (_reading(paren),),
          _reading(paren)[0] == "parenthesised"
          and M.acceptance_items(paren) == _reading(paren)[1]
          and len(_reading(paren)[1]) == 2)

    clauses = M.task_clauses({"description": md, "tests": {"add": ["tests/a.py: x"]}})
    check("cs8 task_clauses numbers a Markdown list's items after the tests.add "
          "entries, as acceptance clauses: %r"
          % ([(c["n"], c["kind"], c["text"]) for c in clauses],),
          [(c["n"], c["kind"], c["text"]) for c in clauses]
          == [(1, "tests.add", "tests/a.py: x"),
              (2, "acceptance", "the first item"),
              (3, "acceptance", "the second item"),
              (4, "acceptance", "the third")])


def _reading_line_cases(check):
    """The one line `add` and `scope` print about how acceptance was read."""
    md = "Acceptance:\n1. the first\n2. the second"
    plain = "Acceptance: the sweep is green."
    lines = [M.reading_line(md), M.reading_line(plain)]
    check("cs9 the reading line names the item count and the shape for a "
          "line-numbered list and for unnumbered text: %r" % (lines,),
          lines[0].startswith("acceptance: 2 items") and "numbered" in lines[0]
          and lines[1].startswith("acceptance: 1 item") and "unnumbered" in lines[1]
          and all("\n" not in ln for ln in lines))
    quiet = [M.reading_line(DESCRIPTION), M.reading_line("no marker"),
             M.reading_line("Acceptance:  ")]
    check("cs9b the parenthesised form and no marker print nothing - an empty "
          "string, so a caller printing it only when truthy adds no line - and "
          "a marker followed by nothing says no clause was read: %r" % (quiet,),
          quiet[:2] == ["", ""] and quiet[2].startswith("acceptance: no clause "
                                                        "was read"))


def _marker_cases(check):
    """Where the marker counts: opening a line or a sentence, outside a code
    fence, never inside a sentence or behind a backtick or a quote.

    Each deny row has its allow twin, so a reader that took the marker
    anywhere again (the deny rows go red) is told apart from one that took it
    nowhere (the twins go red).
    """
    one_line = ("Do it. Acceptance: (1) a passes (2) b passes. Notes: see the "
                "Acceptance: list above.")
    md_then = ("Do it.\nAcceptance:\n1. a passes\n2. b passes\n\nNotes: see the "
               "Acceptance: list above.")
    got = [_reading(one_line), _reading(md_then)]
    check("cr1 a marker mentioned inside a sentence opens no list, and the real "
          "list before it is read - in both shapes: %r" % (got,),
          got[0][0] == "parenthesised" and len(got[0][1]) == 2
          and got[0][1][0] == "a passes"
          and got[1][0] == "line-numbered" and len(got[1][1]) == 2
          and got[1][1][0] == "a passes" and got[1][1][1].startswith("b passes"))

    ticked = "Teach the reader that an `Acceptance:` list numbered `1.` is read too."
    quoted = "The brief must say \"Acceptance: see below\" verbatim.\n"
    check("cr2 a marker in backticks or inside a quotation is no marker: no "
          "shape and no item, and the line says no clause was read and names "
          "the mention: %r"
          % ([_reading(ticked), _reading(quoted), M.reading_line(ticked)],),
          _reading(ticked) == (None, []) and _reading(quoted) == (None, [])
          and all("no clause was read" in M.reading_line(d)
                  and "not read as a marker" in M.reading_line(d)
                  for d in (ticked, quoted)))

    sentence = "Do it. Acceptance: the sweep is green."
    bold = "Do it. **Acceptance:** (1) a (2) b"
    check("cr2b TWIN of cr2: a marker that opens a sentence part-way along a "
          "line still counts, bare or in bold: %r"
          % ([_reading(sentence), _reading(bold)],),
          _reading(sentence) == ("unnumbered", ["the sweep is green."])
          and _reading(bold) == ("parenthesised", ["a", "b"]))

    fenced = ("Do it.\nAcceptance:\n1. a\n2. b\n\nExample of a bad description:\n"
              "```\nAcceptance: none\n```\n")
    check("cr3 a marker inside a code fence after the real list opens nothing: "
          "the list is read, the reading line names no second marker, and it "
          "names the fenced word as a mention: %r"
          % ((_reading(fenced), M.reading_line(fenced)),),
          _reading(fenced)[0] == "line-numbered"
          and _reading(fenced)[1][0] == "a" and len(_reading(fenced)[1]) == 2
          and "Acceptance markers" not in M.reading_line(fenced)
          and '1 mention of the marker word not read as a marker, first '
              '"Acceptance: none"' in M.reading_line(fenced))

    bold_empty = "Do it.\n\n**Acceptance:**"
    heading_empty = "## Acceptance:\n\n## Notes\nnothing here"
    check("cr4 a bold marker with nothing after it, and a heading marker "
          "followed by another heading, yield no item - neither the closing "
          "asterisks nor the next section: %r"
          % ([_reading(bold_empty), _reading(heading_empty)],),
          _reading(bold_empty) == (None, []) and _reading(heading_empty) == (None, []))

    bold_list = "**Acceptance:**\n1. a\n2. b"
    heading_list = "## Acceptance:\n1. a\n2. b\n\n## Notes\nnothing here"
    check("cr4b TWIN of cr4: a bold marker and a heading marker over a real "
          "list read that list, and the heading after it ends the last item: %r"
          % ([_reading(bold_list), _reading(heading_list)],),
          _reading(bold_list) == ("line-numbered", ["a", "b"])
          and _reading(heading_list) == ("line-numbered", ["a", "b"]))


def _two_marker_cases(check):
    """More than one line-opening marker: the reading says so, and takes the
    one holding a numbered list when exactly one does, else the last."""
    first_holds = ("Acceptance:\n1. a passes\n2. b passes\n\n"
                   "Acceptance: see the list above.")
    line = M.reading_line(first_holds)
    check("cr5 two line-opening markers, the first holding the numbered list: "
          "that list is read, and the reading line names both markers and why "
          "it took the first: %r" % ((_reading(first_holds), line),),
          _reading(first_holds) == ("line-numbered", ["a passes", "b passes"])
          and "2 Acceptance markers" in line and "numbered list" in line
          and "\n" not in line)

    both_hold = "Acceptance: (1) old a (2) old b\nAcceptance: (1) new a"
    line_b = M.reading_line(both_hold)
    check("cr5b both markers hold a numbered list: the last is read, and the "
          "line says the last was taken: %r" % ((_reading(both_hold), line_b),),
          _reading(both_hold) == ("parenthesised", ["new a"])
          and "2 Acceptance markers" in line_b and "last" in line_b)

    neither = "Acceptance: first prose.\nAcceptance: second prose."
    check("cr5c neither marker holds a numbered list: the last is read as its "
          "one unnumbered item: %r" % (_reading(neither),),
          _reading(neither) == ("unnumbered", ["second prose."])
          and "2 Acceptance markers" in M.reading_line(neither))

    crlf = first_holds.replace("\n", "\r\n")
    check("cr5d Windows line endings read two markers the same: %r"
          % ((_reading(crlf), M.reading_line(crlf)),),
          _reading(crlf) == _reading(first_holds)
          and M.reading_line(crlf) == line)


def _shape_rule_cases(check):
    """A parenthesised number opens an item only at the body's start or after
    whitespace, and when both shapes yield items the one opening first is
    read and the other is named."""
    call = ("Acceptance:\n1. a bad flag ends the script with sys.exit(1)\n"
            "2. the sweep is green\n3. ruff is clean")
    check("cr6 a line-numbered list whose first item ends in a call with a "
          "literal argument is read as all three numbered items, the call "
          "inside item one: %r" % ((_reading(call), M.reading_line(call)),),
          _reading(call) == ("line-numbered",
                             ["a bad flag ends the script with sys.exit(1)",
                              "the sweep is green", "ruff is clean"])
          and M.reading_line(call).startswith("acceptance: 3 items"))

    prose_call = ("Acceptance: the hook ends with sys.exit(1) when refused; the "
                  "sweep is green.")
    check("cr6b a call glued to a word inside unnumbered text opens nothing: "
          "the whole text is one item: %r" % (_reading(prose_call),),
          _reading(prose_call)
          == ("unnumbered", ["the hook ends with sys.exit(1) when refused; the "
                             "sweep is green."]))

    spaced = ("Acceptance:\n1. the function returns (1) for an empty input\n"
              "2. the sweep is green\n3. ruff is clean")
    line = M.reading_line(spaced)
    check("cr6c a `(1)` after a space inside a numbered item does not win: the "
          "list opening first is read, all three items, and the line says the "
          "parenthesised shape would have given one item: %r"
          % ((_reading(spaced), line),),
          _reading(spaced)[0] == "line-numbered" and len(_reading(spaced)[1]) == 3
          and "parenthesised shape would give 1 item" in line)

    starts = ["Acceptance: (1) a\n(2) b", "Acceptance:(1) a (2) b"]
    check("cr6d TWIN of cr6: a `(1)` after whitespace or at the very start of "
          "the body still opens the parenthesised list: %r"
          % ([_reading(s) for s in starts],),
          all(_reading(s) == ("parenthesised", ["a", "b"]) for s in starts))

    substeps = "Acceptance: (1) do:\n1. x\n2. y\n(2) b"
    check("cr6e ALLOW: a parenthesised item holding sub-steps numbered `1.` "
          "`2.` stays one item, and a parenthesised list accounting for the "
          "whole body prints nothing: %r"
          % ((_reading(substeps), M.reading_line(substeps)),),
          _reading(substeps)[0] == "parenthesised"
          and len(_reading(substeps)[1]) == 2
          and "1. x" in _reading(substeps)[1][0]
          and "2. y" in _reading(substeps)[1][0]
          and M.reading_line(substeps) == "")


def _boundary_cases(check):
    """Item boundaries of the line-numbered shape, and what the reading line
    owes when the reading is not the plain one."""
    lead = "Acceptance: the suite is green on python 3.8, and:\n1. a\n2. b"
    line = M.reading_line(lead)
    check("cr7 text between the marker and the first item is left out of "
          "every item, and the line says so, quoting it: %r"
          % ((_reading(lead), line),),
          _reading(lead) == ("line-numbered", ["a", "b"])
          and "in no item" in line and "the suite is green" in line)

    paren_lead = ("Acceptance: the helper prints (1) and nothing else; the sweep "
                  "is green.")
    check("cr7b a parenthesised list with text before its `(1)` is not the "
          "plain reading, so the line is printed: %r"
          % (M.reading_line(paren_lead),),
          "in no item" in M.reading_line(paren_lead)
          and "the helper prints" in M.reading_line(paren_lead))

    restart = "Acceptance:\n1. a\n1. b\n1. c"
    check("cr8 a list numbered `1.` `1.` `1.` is three items, and the line "
          "says the numbering restarts: %r"
          % ((_reading(restart), M.reading_line(restart)),),
          _reading(restart) == ("line-numbered", ["a", "b", "c"])
          and "restart" in M.reading_line(restart))

    nested = ("Acceptance:\n1. the build:\n   1. compiles\n   2. links\n"
              "2. the sweep is green")
    check("cr9 a nested sub-step at a deeper indent opens no item: two items, "
          "the sub-steps inside the first: %r" % (_reading(nested),),
          _reading(nested) == ("line-numbered",
                               ["the build:\n   1. compiles\n   2. links",
                                "the sweep is green"]))

    section = ("Acceptance:\n1. a is green\n2. b is green\n\n## Out of scope\n"
               "Do not touch the panel.\n\nContext: the number is internal.")
    check("cr10 the last item ends at a following heading line: %r"
          % (_reading(section),),
          _reading(section) == ("line-numbered", ["a is green", "b is green"]))

    big = "Acceptance:\n1. a\n" + "9" * 5000 + ". b"
    big_paren = "Acceptance: (1) a (" + "9" * 5000 + ") b"
    try:
        got = [_reading(big), _reading(big_paren), M.reading_line(big)]
        raised = None
    except ValueError as exc:
        got, raised = None, exc
    check("cr11 a digit run at a line start or in parentheses past the "
          "interpreter's integer limit raises nothing and opens no item: %r"
          % ((got, raised),),
          raised is None and got[0][0] == "line-numbered" and len(got[0][1]) == 1
          and got[1][0] == "parenthesised" and len(got[1][1]) == 1)

    md = "Acceptance:\n1. the first\n2. the second"
    check("cr12 the reading line says who is held to the items: the writer on "
          "the headless-writer route (`executor.writerModel` set): %r"
          % (M.reading_line(md),),
          "executor.writerModel" in M.reading_line(md)
          and "headless-writer route" in M.reading_line(md))


def _items(description):
    return M.acceptance_reading(description)["items"]


# The words each clause of the reading line carries, as the line prints them.
# A case asserts the clause by these and its absence by the same words, so a
# clause printed for every description is told apart from one printed never.
_MENTION = "not read as a marker"
_NUMBER = "inside an item, not its opener"
_FENCE = "never closed"
_LEFT_OUT = "is in no item"
_NONE_READ = "no clause was read"


def _quoted_in(sentence, line):
    """Whether `line` quotes `sentence`, whole or cut at a word with ` ...`."""
    return M._quoted(sentence) in line


def _measured_cases(check):
    """The descriptions a review measured as read short or not at all with
    nothing printed - each now reads the items a reader counts, or prints a
    line naming what was left out or could be read another way."""
    mention = ("Acceptance:\n(1) a.\n(2) The doc is updated. Acceptance: lists "
               "stay numbered.\n(3) c\n(4) d")
    line = M.reading_line(mention)
    check("cq1 (a) a marker opening a sentence inside item two is a mention: all "
          "four items are read, and the line names the mention, quoted",
          _items(mention) == ["a.", "The doc is updated. Acceptance: lists stay "
                                    "numbered.", "c", "d"]
          and _MENTION in line and '"Acceptance: lists stay numbered."' in line,
          "%r / %r" % (_items(mention), line))

    wrapped = ("Acceptance:\n(1) the reader handles the\nAcceptance: marker "
               "anywhere\n(2) b\n(3) c")
    line = M.reading_line(wrapped)
    check("cq2 (b) a wrapped line opening with the marker is a second marker: "
          "the line names both and quotes the body it did not read as in no item",
          _items(wrapped) == ["the reader handles the"]
          and "2 Acceptance markers" in line and _LEFT_OUT in line
          and '"marker anywhere (2) b (3) c"' in line,
          "%r / %r" % (_items(wrapped), line))

    mid = ["Rules hold as stated - Acceptance: (1) a is true (2) b is true",
           "Build the thing; Acceptance: (1) a (2) b",
           "When done, Acceptance: (1) a (2) b"]
    got = [(_items(d), M.reading_line(d)) for d in mid]
    check("cq3 (c) a marker part-way along a line after a dash, a semicolon or a "
          "comma reads no item, and the line says no clause was read and quotes "
          "the mention",
          all(items == [] and _NONE_READ in ln and _MENTION in ln
              and '"Acceptance: (1) a' in ln for items, ln in got), "%r" % (got,))

    spans = ["```make test``` is the gate.\n\nAcceptance:\n(1) a\n(2) b",
             "Ex:\n````\n```\ninner\n````\nAcceptance:\n(1) a\n(2) b"]
    got = [(_items(d), M.reading_line(d)) for d in spans]
    check("cq4 (d) an inline span of three backticks at a line start opens no "
          "fence, and a four-backtick fence is not closed by a three-backtick "
          "line: both lists are read whole, and nothing is printed",
          all(items == ["a", "b"] and ln == "" for items, ln in got), "%r" % (got,))

    glued = [("Acceptance: (1) a;(2) b;(3) c", ["a;", "b;", "c"]),
             ("Acceptance: (1) a,(2) b", ["a,", "b"])]
    got = [_items(d) for d, _want in glued]
    check("cq5 (e) a parenthesised number straight after a semicolon or a comma "
          "opens an item",
          got == [want for _d, want in glued], "%r" % (got,))

    folds = [("Acceptance:\n(1) a\n(2) b\n(4) c\n(5) d", 2, '"(4) c"'),
             ("Acceptance:\n(1) a\n(2) b\n(2) c\n(3) d", 3, '"(2) c"'),
             ("Acceptance:\n1. a\n2. b\n4. c", 2, '"4. c"')]
    got = [(len(_items(d)), M.reading_line(d)) for d, _n, _q in folds]
    nested = ("Acceptance:\n1. the build:\n   1. compiles\n   2. links\n"
              "2. the sweep is green")
    check("cq6 (f) a skipped or repeated number - parenthesised or at a line "
          "start - stays in the item before it, and the line names it with the "
          "first one quoted; a nested sub-step at a deeper indent could open "
          "nothing by its position and is not named (the twin)",
          all(n == want and _NUMBER in ln and quote in ln
              for (n, ln), (_d, want, quote) in zip(got, folds))
          and len(_items(nested)) == 2 and _NUMBER not in M.reading_line(nested),
          "%r / %r" % (got, M.reading_line(nested)))

    variants = ["ACCEPTANCE:\n(1) a\n(2) b", "acceptance:\n(1) a\n(2) b",
                "Acceptance :\n(1) a\n(2) b",
                "Acceptance" + chr(0xFF1A) + "\n(1) a\n(2) b"]
    got = [(_items(d), M.reading_line(d)) for d in variants]
    check("cq7 (g) the marker in another case, with a space before its colon or "
          "with a full-width colon reads no item, and the line says no clause "
          "was read and quotes it",
          all(items == [] and _NONE_READ in ln and _MENTION in ln
              and ('"%s' % d.split("\n")[0]) in ln
              for (items, ln), d in zip(got, variants)), "%r" % (got,))


# --- the conservation case: generated descriptions -------------------------------
# A description is built from segments whose role the generator knows, so the
# expectation - which items, which parts left out, which clauses - comes from
# the text as it was built and never from the reader's own fields.
_GEN_ITEMS = ("a holds", "b holds", "c holds")
_GEN_BODIES = (
    # (label, text before the marker, the marker, separator before each number)
    ("own-lines", "Do it.\n\n", "Acceptance:", "\n"),
    ("paragraph", "Do it. ", "Acceptance:", " "),
    ("bold", "Do it.\n\n", "**Acceptance:**", "\n"),
)


def _gen(body, disturbance):
    """`{"text", "region", "items", "leftOut", "tokens", "clauses", "quiet"}`
    for one generated description. `region` is where the first marker starts;
    `tokens` the marker and numbering text the generator wrote into the region;
    `clauses` the departure clauses the description owes."""
    label, pre, marker, sep = body
    items = list(_GEN_ITEMS)
    lead, tail, left, clauses = "", "", [], set()
    if disturbance == "mention":
        items[1] += ". The doc is updated. Acceptance: lists stay numbered."
        clauses.add(_MENTION)
    elif disturbance == "glued":
        items[1] = "b calls sys.exit(1) and reads rows[0](2)"
    elif disturbance == "skip":
        items[2] += sep + "(5) e holds"
        clauses.add(_NUMBER)
    elif disturbance == "repeat":
        items[2] += sep + "(3) c again"
        clauses.add(_NUMBER)
    elif disturbance == "inline-span":
        pre = "```make test``` runs it.\n\n" + pre
    elif disturbance == "second-marker":
        tail = "\n\nAcceptance: see the list above."
        left.append("see the list above.")
    elif disturbance == "heading":
        tail = "\n\n## Notes\nNothing else is in scope."
        left.append("## Notes\nNothing else is in scope.")
    elif disturbance == "lead-in":
        lead = " the checks below hold:"
        left.append("the checks below hold:")
    elif disturbance == "unclosed-fence":
        items[2] += "\n```\nexample"
        clauses.add(_FENCE)
    elif disturbance == "variant-case":
        items[2] += "\n\nACCEPTANCE: also this."
        clauses.add(_MENTION)
    numbers = ["(%d)" % (i + 1) for i in range(len(items))]
    listed = "".join("%s%s %s" % (sep, n, it) for n, it in zip(numbers, items))
    text = pre + marker + lead + listed + tail
    tokens = [marker] + numbers
    if disturbance == "second-marker":
        tokens.append("Acceptance:")
    if left:
        clauses.add(_LEFT_OUT)
    if disturbance == "second-marker":
        clauses.add("2 Acceptance markers")
    return {"text": text, "region": len(pre), "items": items, "leftOut": left,
            "tokens": tokens, "clauses": clauses,
            "quiet": not clauses}


_GEN_DISTURBANCES = ("none", "mention", "glued", "skip", "repeat", "inline-span",
                     "second-marker", "heading", "lead-in", "unclosed-fence",
                     "variant-case")


def _nonspace(text):
    """The characters of `text` that are not whitespace, as a sorted list - a
    multiset two texts can be compared by."""
    return sorted(ch for ch in text if not ch.isspace())


def _gen_verdict(case):
    """The list of what the reader got wrong about one generated description,
    empty when nothing."""
    reading = M.acceptance_reading(case["text"])
    line = M.reading_line(case["text"])
    wrong = []
    if reading["items"] != case["items"]:
        wrong.append("items %r, built %r" % (reading["items"], case["items"]))
    got_left = sorted(part["text"] for part in reading.get("leftOut", []))
    if got_left != sorted(case["leftOut"]):
        wrong.append("left out %r, built %r" % (got_left, case["leftOut"]))
    for part in case["leftOut"]:
        start = '"%s' % (" ".join(part.split())[:12],)
        if start not in line:
            wrong.append("the line does not quote %s" % (start,))
    every = (_MENTION, _NUMBER, _FENCE, _LEFT_OUT, "2 Acceptance markers")
    for clause in every:
        if (clause in case["clauses"]) != (clause in line):
            wrong.append("clause %r %s" % (clause, "missing" if clause
                                           in case["clauses"] else "printed"))
    if case["quiet"] != (line == ""):
        wrong.append("quiet %s, line %r" % (case["quiet"], line))
    # CONSERVATION, the subtraction: every non-space character from the first
    # marker to the end is in an item the reader read or a part it names as
    # left out, or is the marker and numbering text the generator wrote.
    region = _nonspace(case["text"][case["region"]:])
    held = _nonspace("".join(reading["items"]
                             + [part["text"] for part in reading.get("leftOut", [])]
                             + case["tokens"]))
    if region != held:
        wrong.append("conservation: region holds %d non-space characters, items, "
                     "parts left out and tokens %d" % (len(region), len(held)))
    # The reader's own subtraction must agree that nothing was left over.
    if reading.get("unaccounted"):
        wrong.append("the reader's own remainder is %r" % (reading["unaccounted"],))
    return wrong


def _conservation_cases(check):
    """Every generated description reads its built items, names each part it
    left out, prints exactly the clauses its disturbance owes, and conserves
    every character after its first marker."""
    cases = [(body[0], d, _gen(body, d)) for body in _GEN_BODIES
             for d in _GEN_DISTURBANCES]
    wrong = [(b, d, w) for b, d, case in cases for w in [_gen_verdict(case)] if w]
    quiet = [(b, d) for b, d, case in cases if case["quiet"]]
    check("cq8 over %d generated descriptions (%d list bodies crossed with %d "
          "disturbances, %d of them built to print nothing) each reads the items "
          "it was built with, names every part left out, prints exactly the "
          "clauses it owes, and holds every non-space character after its first "
          "marker in an item, a named part or the marker and numbering text"
          % (len(cases), len(_GEN_BODIES), len(_GEN_DISTURBANCES), len(quiet)),
          not wrong and len(cases) == len(_GEN_BODIES) * len(_GEN_DISTURBANCES),
          "%r" % (wrong,))


def _correction_cases(check):
    """The three corrections, each with the twin that tells it from its
    opposite, and the plain lists that must stay quiet."""
    inside = ("Acceptance:\n(1) a holds.\n(2) b holds. Acceptance: is named in "
              "the doc.\n(3) c holds")
    paragraph = "Do it. Acceptance: (1) a holds (2) b holds"
    check("cq9 a marker opening a sentence inside an item does not end the list "
          "- three items - and a marker opening a sentence as the FIRST marker "
          "still starts one written as a paragraph (the twin)",
          len(_items(inside)) == 3 and _MENTION in M.reading_line(inside)
          and _items(paragraph) == ["a holds", "b holds"]
          and M.reading_line(paragraph) == "",
          "%r / %r" % ((_items(inside), M.reading_line(inside)), _items(paragraph)))

    opens = ['Acceptance: (1) a;(2) b', 'Acceptance: (1) a,(2) b',
             'Acceptance: (1) say "ok"(2) b', 'Acceptance: (1) a -(2) b']
    glued = ("Acceptance: (1) calls f(2), g_(2), 3(2), rows[0](2), h()(2) and "
             "m{x}(2)\n(2) b")
    got = [len(_items(d)) for d in opens]
    check("cq10 a parenthesised number after a semicolon, a comma, a quote or a "
          "dash opens an item; after a letter, an underscore, a digit or a "
          "closing bracket it does not, and that list prints nothing (the twin: "
          "a class widened to every character opens items at the calls)",
          got == [2, 2, 2, 2] and len(_items(glued)) == 2
          and _items(glued)[1] == "b" and M.reading_line(glued) == "",
          "%r / %r" % (got, (_items(glued), M.reading_line(glued))))

    fences = [
        ("inline span", "```make test``` is the gate.\n\nAcceptance:\n(1) a\n(2) b"),
        ("longer fence", "````\n```\nAcceptance:\n(1) x\n```\n````\n\nAcceptance:"
                         "\n(1) a\n(2) b"),
        ("tilde fence", "~~~~\n~~~\nAcceptance:\n(1) x\n~~~~\n\nAcceptance:\n(1) a"
                        "\n(2) b"),
        ("text after a closing fence",
         "```\nx\n``` not a close\nAcceptance:\n(1) x\n```\n\nAcceptance:\n(1) a"
         "\n(2) b"),
        ("info string", "```bash\nAcceptance:\n(1) x\n```\nAcceptance:\n(1) a\n(2) b"),
    ]
    got = [(label, _items(d)) for label, d in fences]
    unclosed = "Run:\n```\nmake\n\nAcceptance:\n(1) a"
    check("cq11 an inline span at a line start opens no fence; a fence is closed "
          "only by the same character, at least as long, with nothing after it; "
          "a marker inside a real fence is no marker (the twin); and a fence "
          "open at the end is named",
          all(items == ["a", "b"] for _label, items in got)
          and _items(unclosed) == [] and _FENCE in M.reading_line(unclosed)
          and _NONE_READ in M.reading_line(unclosed),
          "%r / %r" % (got, M.reading_line(unclosed)))

    plain = ["Do it.\n\nAcceptance:\n(1) a holds\n(2) b holds\n(3) c holds",
             "Do it. Acceptance: (1) a holds (2) b holds",
             "Acceptance:\n(1) the tool calls sys.exit(1) on error\n(2) b",
             "Acceptance:\n(1) rows[0](2) is read\n(2) b",
             "**Acceptance:**\n(1) a\n(2) b",
             DESCRIPTION]
    got = [(len(_items(d)), M.reading_line(d)) for d in plain]
    check("cq12 ALLOW: a plain parenthesised list - on its own lines, in one "
          "paragraph after a sentence, with a call or an index in an item, under "
          "a bold marker - prints nothing (the twin of every clause above: a "
          "clause printed for every description goes red here)",
          [ln for _n, ln in got] == [""] * len(plain)
          and [n for n, _ln in got] == [3, 2, 2, 2, 2, 2], "%r" % (got,))

    ticked = "Name the `Acceptance:` marker in the docs.\n\nAcceptance:\n(1) a\n(2) b"
    only = "Write an `Acceptance:` list later.\n(1) a\n(2) b"
    check("cq14 a marker word in backticks is a place the word occurs and was "
          "not counted: beside a real marker the list is read and the mention "
          "named; alone, the line says no clause was read",
          _items(ticked) == ["a", "b"] and _MENTION in M.reading_line(ticked)
          and _items(only) == [] and _NONE_READ in M.reading_line(only),
          "%r / %r" % (M.reading_line(ticked), M.reading_line(only)))

    plain_reading = M.acceptance_reading("Acceptance:\n(1) a\n(2) b")
    lost = dict(plain_reading, unaccounted=[{"at": 3, "text": "lost words here"}])
    said = M.describe_reading(lost)
    check("cq15 a reading whose own subtraction left text over - which no shape "
          "produces today - is never plain: the line names the stretch, quoted, "
          "while the same reading with nothing over prints nothing (the twin)",
          '1 stretch of text after the first marker in no item and in no part '
          'named here, first "lost words here"' in said
          and M.describe_reading(plain_reading) == "", "%r" % (said,))

    # No marker at all (a mention of the word only): task_clauses derives the
    # title and the stated sentences, so the line must name those, and only a
    # marker that reads no item may say the writer is held to nothing.
    prose = ("Refuse a start when the plan is red. Name the mention in the line. "
             "The word `Acceptance:` here opens no list.")
    task = {"title": "Say the clauses", "description": prose}
    derived = [c["text"] for c in M.task_clauses(task) if c["kind"] == "stated"]
    line = M.reading_line(prose)
    bare = M.reading_line("Acceptance:  ")
    check("cq16 a description with no Acceptance marker says the clauses "
          "task_clauses derives for it - the title and each stated sentence, "
          "quoted - and never that the writer is held to no acceptance clause; "
          "a marker that reads no item still says none is held (the twin)",
          len(derived) == 2 and _MENTION in line
          and all(_quoted_in(s, line) for s in derived)
          and "title" in line
          and "%d imperative sentences" % (len(derived),) in line
          and "held to no acceptance clause" not in line
          and "held to no acceptance clause" in bare,
          "%r / %r / %r" % (derived, line, bare))


def _hostile_cases(check):
    """The reader is called by add, scope and the drive's filing; it must
    answer every input, and in bounded time."""
    listed = "Acceptance:\n" + "".join("(%d) item\n" % i for i in range(1, 90001))
    inputs = [("empty", ""), ("None", None), ("a number", 42),
              ("a list", ["Acceptance: (1) a"]), ("a dict", {"description": 1}),
              ("only the marker", "Acceptance:"),
              ("the marker at the very end", "Do it. Acceptance:"),
              ("ten thousand line markers", "Acceptance:\n" * 10000),
              ("ten thousand markers on one line", "Do it. Acceptance: " * 10000),
              ("ten thousand mentions", "see `Acceptance:` " * 10000),
              ("ten thousand fences", "```\n" * 10000 + "Acceptance:\n(1) a"),
              ("a megabyte list", listed),
              ("a megabyte line", "Acceptance: (1) " + "a(1)b;" * 175000)]
    results = []
    for label, value in inputs:
        began = time.time()
        try:
            reading = M.acceptance_reading(value)
            line = M.reading_line(value)
            M.reading_summary(value)
            M.task_clauses({"description": value})
            ok = isinstance(reading["items"], list) and isinstance(line, str)
            why = ""
        except Exception as exc:                               # noqa: BLE001
            ok, why = False, "%s: %s" % (type(exc).__name__, exc)
        results.append((label, ok, round(time.time() - began, 2), why))
    slow = [r for r in results if r[2] > 10.0]
    check("cq13 every hostile input - empty, None, a non-string, only the "
          "marker, the marker at the end, ten thousand markers, mentions or "
          "fences, a megabyte description - returns a reading and a line, "
          "raising nothing, each inside ten seconds",
          all(ok for _l, ok, _t, _w in results) and not slow,
          "%r" % ([r for r in results if not r[1] or r[2] > 10.0] or results,))


# --- the wide reading: silent only on agreement -----------------------------------
# The words the wide reading's clause carries, as the line prints them. A case
# asserts the count and the parting line through these, so a clause printed for
# every description is told apart from one printed never.
_WIDE = "a wider reading of the same text finds"
_PART = "the two readings first part on line"


def _wide_said(line, count, at, quote):
    """Whether `line` carries the wide clause with this count, this parting line
    and this quoted text."""
    return ("%s %d item%s" % (_WIDE, count, "" if count == 1 else "s") in line
            and "%s %d: %s" % (_PART, at, quote) in line)


def _wide_measured_cases(check):
    """The shapes a third review measured as read short with nothing printed:
    each now prints a line giving what a wider reading finds and where the two
    readings part - while what the task is held to does not move."""
    continued = [
        ("Acceptance:\n(1) a holds\n(2) b holds\n3. c holds\n4. d holds", 4,
         '"3. c holds"'),
        ("Acceptance:\n(1) a holds\n(2) b holds\n3) c holds", 3, '"3) c holds"'),
        ("Acceptance:\n(1) a holds\n(2) b holds\n[3] c holds", 3, '"[3] c holds"'),
    ]
    got = [(len(_items(d)), M.reading_line(d)) for d, _n, _q in continued]
    check("cw1 (a) a parenthesised list continued by `3.`, `3)` or `[3]` at a line "
          "start still reads two items, and the line says a wider reading finds "
          "the count written and that the two part on line 4, quoted",
          all(n == 2 and _wide_said(ln, want, 4, quote)
              for (n, ln), (_d, want, quote) in zip(got, continued)), "%r" % (got,))

    body = "\n(1) a holds\n(2) b holds"
    spellings = ["**Acceptance**:", "## Acceptance", "Acceptance criteria:",
                 "**Acceptance criteria:**", "Acceptance -", "Acceptance" + chr(0xA0) + ":"]
    got = [(_items("Do it.\n\n" + s + body), M.reading_line("Do it.\n\n" + s + body))
           for s in spellings]
    check("cw2 (b) the marker with emphasis around the word, as a heading, with a "
          "second word before the colon, followed by a dash, or with a no-break "
          "space before the colon reads no item, and the line says no clause was "
          "read, that a wider reading finds two, and that they part on line 4",
          all(items == [] and _NONE_READ in ln
              and _wide_said(ln, 2, 4, '"(1) a holds"') for items, ln in got),
          "%r" % (got,))

    folded = [
        ("Acceptance:\n(1) a holds\n" + chr(0xFF08) + "2" + chr(0xFF09) + " b holds",
         1, 2, 3, '"' + chr(0xFF08) + "2" + chr(0xFF09) + ' b holds"'),
        ("Do it.\n\nAccep" + chr(0x200B) + "tance:\n(1) a holds\n(2) b holds",
         0, 2, 4, '"(1) a holds"'),
    ]
    got = [(len(_items(d)), M.reading_line(d)) for d, _s, _w, _l, _q in folded]
    # Full-width DIGITS in plain brackets are a digit run to the strict reading
    # already, so the two readings agree and nothing is printed: the twin that
    # tells a fold of the text from a line printed for every non-ASCII list.
    digits = "Acceptance:\n(1) a holds\n(" + chr(0xFF12) + ") b holds"
    check("cw3 (c) a number in full-width brackets and a character without width "
          "inside the marker word read short as before, and the line gives the "
          "wide count and the parting line quoted as written; full-width digits, "
          "which the strict reading reads, print nothing",
          all(n == strict and _wide_said(ln, wide, at, quote)
              for (n, ln), (_d, strict, wide, at, quote) in zip(got, folded))
          and len(_items(digits)) == 2 and M.reading_line(digits) == "",
          "%r / %r" % (got, M.reading_line(digits)))


def _wide_allow_cases(check):
    """The twins that stay silent - a wide reading that over-reads a plain list
    goes red here."""
    quiet = [
        ("parenthesised, own lines", "Do it.\n\nAcceptance:\n(1) a holds\n(2) b holds"),
        ("parenthesised, one paragraph", "Do it. Acceptance: (1) a holds (2) b holds"),
        ("wrapped item lines",
         "Acceptance:\n(1) a holds, and it keeps\n  holding on the next line\n(2) b"),
        ("calls inside an item",
         "Acceptance:\n(1) the tool calls sys.exit(1) and f(2) on error\n(2) b"),
        ("an index before a number", "Acceptance:\n(1) rows[0](2) is read\n(2) b"),
        ("sub-steps in an item", "Acceptance: (1) do:\n1. x\n2. y\n(2) b"),
        ("no marker word", "Do it.\n(1) a holds\n(2) b holds"),
        ("the word without a colon in prose",
         "The acceptance tests run nightly.\n\nAcceptance:\n(1) a\n(2) b"),
        # Away from a line's start the wide reading's marker holds its colon;
        # a sentence opening with the bare word is prose, and no list is there.
        ("the word opening a sentence with no colon",
         "Ship it. Acceptance is checked by the nightly job."),
    ]
    got = [(label, M.reading_line(d)) for label, d in quiet]
    numbered = ["Acceptance:\n1. a holds\n2. b holds",
                "Acceptance:\n1. the build:\n   1. compiles\n   2. links\n2. green"]
    lines = [M.reading_line(d) for d in numbered]
    check("cw4 ALLOW: a plain parenthesised list on its own lines and in one "
          "paragraph, wrapped item lines, `exit(1)` and `f(2)` in an item, an index "
          "glued before a number, sub-steps in an item and a description with no "
          "marker word print nothing; a plain list numbered at line starts, nested "
          "or not, prints its line with no wide clause",
          [ln for _l, ln in got] == [""] * len(quiet)
          and all(ln and _WIDE not in ln for ln in lines),
          "%r / %r" % ([g for g in got if g[1]], lines))


# The generated descriptions. Each marker spelling and each numbering form is a
# part the case places, so the count of items written is known from the
# construction and never from the reader.
_GEN_MARKERS = (
    # (spelling, strict) - strict: the reader holds a task to the list under it
    ("Acceptance:", True), ("**Acceptance:**", True), ("## Acceptance:", True),
    ("> Acceptance:", True),
    ("**Acceptance**:", False), ("## Acceptance", False),
    ("Acceptance criteria:", False), ("**Acceptance criteria:**", False),
    ("Acceptance -", False), ("Acceptance" + chr(0xA0) + ":", False),
    ("Accep" + chr(0x200B) + "tance:", False), ("ACCEPTANCE:", False),
    ("acceptance:", False), ("Acceptance :", False),
    (chr(0xFF21) + "cceptance:", False),
)


def _fullwidth(n):
    return "".join(chr(0xFF10 + int(d)) for d in str(n))


_GEN_FORMS = (
    # (name, opener for item n)
    ("paren", lambda n: "(%d)" % n),
    ("dot", lambda n: "%d." % n),
    ("close", lambda n: "%d)" % n),
    ("bracket", lambda n: "[%d]" % n),
    ("full-width brackets", lambda n: chr(0xFF08) + str(n) + chr(0xFF09)),
    ("full-width digits", lambda n: "(%s)" % (_fullwidth(n),)),
)
_GEN_WRITTEN = ("a holds", "b holds", "c holds")


def _gen_numberings():
    """`[(name, [form index per item])]`: every form alone, and every ordered
    pair of forms split after the first and after the second item."""
    alone = [(_GEN_FORMS[f][0], [f] * len(_GEN_WRITTEN)) for f in range(len(_GEN_FORMS))]
    mixed = [("%s then %s" % (_GEN_FORMS[a][0], _GEN_FORMS[b][0]),
              [a] * k + [b] * (len(_GEN_WRITTEN) - k))
             for a in range(len(_GEN_FORMS)) for b in range(len(_GEN_FORMS)) if a != b
             for k in (1, 2)]
    return alone + mixed


def _gen_wide(marker, numbering):
    """One generated description, its item lines at line starts."""
    lines = ["%s %s" % (_GEN_FORMS[f][1](n), item)
             for n, (f, item) in enumerate(zip(numbering, _GEN_WRITTEN), 1)]
    return "Do it.\n\n%s\n%s" % (marker, "\n".join(lines))


def _wide_generated_cases(check):
    """The rule itself, as a property over descriptions whose item count the
    case wrote: whenever the strict reading's count differs from it, a line is
    printed, and it says the wider reading finds the count written."""
    written = len(_GEN_WRITTEN)
    built = [(m, strict, name, _gen_wide(m, numbering))
             for m, strict in _GEN_MARKERS for name, numbering in _gen_numberings()]
    built += [(m, strict, "paragraph", "Do it. %s %s" % (m, " ".join(
        "(%d) %s" % (n, item) for n, item in enumerate(_GEN_WRITTEN, 1))))
        for m, strict in _GEN_MARKERS if strict and not m.startswith(("#", ">"))]
    silent_short, unsaid, plain_loud = [], [], []
    for marker, strict, name, text in built:
        count, line = len(_items(text)), M.reading_line(text)
        if count != written and not line:
            silent_short.append((marker, name, count))
        elif count != written and "%s %d items" % (_WIDE, written) not in line:
            unsaid.append((marker, name, count, line))
        if strict and name in ("paren", "paragraph") and (count != written or line):
            plain_loud.append((marker, name, count, line))
    check("cw5 over %d generated descriptions (%d marker spellings crossed with "
          "every numbering form alone and every ordered pair of forms mixed), none "
          "whose strict count differs from the count written is silent, each such "
          "line says the wider reading finds the count written, and a strict "
          "marker over a plain parenthesised list reads every item and prints "
          "nothing" % (len(built), len(_GEN_MARKERS)),
          not silent_short and not unsaid and not plain_loud,
          "silent %r / unsaid %r / plain printed %r"
          % (silent_short[:5], unsaid[:3], plain_loud[:3]))


# --- the wide reading's bare word, parting line and equal counts -----------------
# The words of the equal-count clause, as the line prints them, and the parting
# clause read back into its line number and its quote.
_SAME = "the same number of items, placed differently"
_PART_AT = re.compile(r'first part on line (\d+): "(.*?)"')


def _written_lines(text):
    """The description's lines as written: any line end ends a line."""
    return re.split(r"\r\n|\r|\n", text)


def _parting(text, line):
    """`(number, quote, the line of the text as written there)` named by the
    wide clause, or None when the line names no parting line."""
    found = _PART_AT.search(line)
    if not found:
        return None
    number, quote = int(found.group(1)), found.group(2)
    lines = _written_lines(text)
    there = lines[number - 1] if 0 < number <= len(lines) else None
    return number, quote, there


def _quotes_its_line(text, line, at):
    """Whether the wide clause names line `at` and quotes text that is on it."""
    got = _parting(text, line)
    if got is None or got[0] != at or got[2] is None:
        return False
    quote = got[1][:-3] if got[1].endswith("...") else got[1]
    return bool(quote.strip()) and quote.strip() in got[2]


_HEAD = "Do it.\n\nAcceptance:\n"


def _wide_bare_cases(check):
    """A bare marker word is a marker in the wider reading only where a list
    numbered from one opens under it; a line that merely begins with it is
    prose. Each prose row is a reading that took the word at any line start
    (the bug); each marker row is a reading that took it nowhere."""
    prose = [
        ("an item wrapping onto a line beginning with the word",
         _HEAD + "(1) a holds\n(2) the\nAcceptance tests stay green.\n(3) c holds", 3),
        ("the same in lower case",
         _HEAD + "(1) a holds\n(2) and\nacceptance is by the owner.\n(3) c holds", 3),
        ("the same with emphasis around the word",
         _HEAD + "(1) a holds\n(2) see\n**Acceptance** in the handbook\n(3) c holds", 3),
        ("the same with underscores around the word in lower case",
         _HEAD + "(1) a holds\n(2) see\n_acceptance_ in the handbook\n(3) c holds", 3),
        ("the last item ending on a line beginning with the word",
         _HEAD + "(1) a holds\n(2) the\nAcceptance tests stay green", 2),
        ("a closing paragraph after a blank line",
         _HEAD + "(1) a holds\n(2) b holds\n\nAcceptance is by the owner.", 2),
        ("a closing paragraph after no blank line, lower case",
         _HEAD + "(1) a holds\n(2) b holds\nacceptance testing is manual", 2),
        ("a list under it opening at three, not one",
         "Do it.\n\nAcceptance tests stay green.\n(3) c holds\n(4) d holds", 0),
        ("no marker at all and a prose line beginning with the word",
         "Fix it.\n\nAcceptance tests must stay green.", 0),
        ("no marker at all, lower case, a line after it",
         "Fix it.\nacceptance is by review\nand nothing else.", 0),
    ]
    got = [(label, len(_items(d)), M.reading_line(d)) for label, d, _n in prose]
    check("cw9 a line that only begins with the marker word, without its colon - "
          "an item wrapping onto it in either case of its first letter or with "
          "emphasis, the last item, a closing paragraph after a blank line or "
          "none, a line whose list opens at three, a description with no marker - "
          "reads the items written and prints nothing",
          [(n, ln) for _l, n, ln in got] == [(want, "") for _l, _d, want in prose],
          "%r" % ([g for g, (_l, _d, want) in zip(got, prose)
                   if (g[1], g[2]) != (want, "")],))

    marked = [
        ("a heading", "Do it.\n\n## Acceptance\n(1) a holds\n(2) b holds", 4),
        ("a heading in lower case", "Do it.\n\n## acceptance\n(1) a holds\n(2) b holds", 4),
        ("a label with a second word", "Do it.\n\nAcceptance criteria\n1. a holds\n2. b holds", 4),
        ("a bold label", "Do it.\n\n**Acceptance**\n(1) a holds\n(2) b holds", 4),
        ("a label with a word in brackets",
         "Do it.\n\nAcceptance (criteria)\n1) a holds\n2) b holds", 4),
        ("a blank line between the label and the list",
         "Do it.\n\nAcceptance criteria\n\n[1] a holds\n[2] b holds", 5),
        ("the list opening on the word's own line",
         "Do it.\n\nAcceptance (1) a holds\n(2) b holds", 3),
    ]
    got = [(label, M.reading_line(d)) for label, d, _at in marked]
    check("cw10 ALLOW: a heading or a label holding the bare word, in either case, "
          "with other words or none, and a list numbered from one opening under it "
          "or on its own line, is a marker to the wider reading: the line says no "
          "clause was read, that a wider reading finds two, and quotes the line "
          "where they part",
          all(_NONE_READ in ln and "%s 2 items" % (_WIDE,) in ln
              and _quotes_its_line(d, ln, at)
              for (_l, ln), (_l2, d, at) in zip(got, marked)),
          "%r" % (got,))


# Colon-less labels of several words, as a review wrote them over its lists.
_SAME_LINE_LABELS = ("Acceptance criteria", "**Acceptance criteria**",
                     "Acceptance checks (all required)", "acceptance criteria",
                     "## Acceptance criteria")


def _wide_same_line_cases(check):
    """A colon-less label is read the same way whether its list opens on its own
    line or on the next. Each said row is a reading that took label words only
    across a line break (the bug); each quiet row is a reading that took label
    words on the word's own line before any lone reference or version number."""
    # A dotted, closing-bracket or square-bracketed number part-way along a line
    # opens no item to either reading - `Acceptance (1) a 2. b` is one item to
    # the word alone too - so those lists, written on one line, read as one item.
    mid_line = ("paren", "full-width brackets", "full-width digits")
    built = []
    for label in _SAME_LINE_LABELS:
        for name, opener in _GEN_FORMS:
            for where, gap in (("same line", " "), ("next line", "\n")):
                tail = " %s a holds%s%s b holds" % (opener(1), gap, opener(2))
                want = 2 if gap == "\n" or name in mid_line else 1
                built.append(("%s, %s, second item on the %s" % (label, name, where),
                              "Do it.\n\n%s%s" % (label, tail), "Do it.\n\nAcceptance" + tail,
                              want))
    got = [(label, _items(t), M.reading_line(t), t, M.reading_line(alone), want)
           for label, t, alone, want in built]
    said = "%s %%d item" % (_WIDE,)
    wrong = [(label, items, ln) for label, items, ln, t, alone, want in got
             if not (items == [] and _NONE_READ in ln and said % want in ln
                     and said % want in alone and _quotes_its_line(t, ln, 3))]
    check("cw14 a colon-less label of several words - plain, emphasised, with a word "
          "in brackets, in lower case, as a heading - with a two-item list opening on "
          "its own line in every numbering form, the second item on that line or the "
          "next, reads no strict item, and the line says no clause was read, that a "
          "wider reading finds the items the word alone finds, and quotes the "
          "label's line (over %d descriptions)" % (len(built),),
          not wrong, some_of(wrong, render=repr))

    prose = [
        ("a parenthesised reference later in the line",
         "Fix it.\n\nAcceptance tests cover step (1) of the flow."),
        ("a bracketed citation later in the line",
         "Fix it.\n\nAcceptance testing follows the guideline [1] of the handbook."),
        ("a closing-bracket reference later in the line, lower case",
         "Fix it.\n\nacceptance runs after phase 1) of the rollout."),
        ("a numbered reference later in the line, then prose on the next",
         "Fix it.\n\nAcceptance criteria are listed in section 1. of the guide.\nThat is all."),
        ("a version number directly after the word",
         "Fix it.\n\nAcceptance 1.2 is the version in use."),
        ("a version number after label words",
         "Fix it.\n\nAcceptance suite 1.0 ships today."),
        ("a reference numbered one, then a reference numbered three in the same form",
         "Fix it.\n\nAcceptance tests cover step (1) and step (3) of the flow."),
    ]
    got = [(label, len(_items(d)), M.reading_line(d)) for label, d in prose]
    check("cw15 ALLOW: a prose line beginning with the marker word and holding one "
          "reference numbered one later in the line - parenthesised, bracketed, "
          "closing-bracket, dotted - or a version number, directly or after label "
          "words, or a reference numbered one whose next is not numbered two, reads "
          "no item and prints nothing",
          [(n, ln) for _l, n, ln in got] == [(0, "")] * len(prose),
          "%r" % ([g for g in got if (g[1], g[2]) != (0, "")],))

    fenced = [
        ("the word, then a fence opening, then an opener numbered one",
         "Fix it.\n\nAcceptance\n```\n(1) not a list\n(2) still not\n```\nmore prose"),
        ("label words, then a fence opening, then a dotted opener numbered one",
         "Fix it.\n\nAcceptance example\n```\n1. not a list\n2. still not\n```\nmore prose"),
        ("the word, then a tilde fence opening, then a bracketed opener",
         "Fix it.\n\nacceptance\n~~~\n[1] not a list\n[2] still not\n~~~\nmore prose"),
    ]
    # The fence's own opening line is the next line holding text, and it opens
    # no item, so a walk that steps over it is what this row goes red for; the
    # fence check behind it cannot be reached while the walk stops there.
    got = [(label, len(_items(d)), M.reading_line(d)) for label, d in fenced]
    check("cw16 ALLOW: the marker word, alone or with label words, followed on the "
          "next line by a code fence whose first line is an opener numbered one, is "
          "no marker: no item is read and nothing is printed",
          [(n, ln) for _l, n, ln in got] == [(0, "")] * len(fenced),
          "%r" % ([g for g in got if (g[1], g[2]) != (0, "")],))


def _wide_parting_cases(check):
    """The parting line holds text: blank lines, a line of blanks and carriage
    returns between the list and the continuing numbering do not move it."""
    forms = [("3.", "4."), ("3)", "4)"), ("[3]", "[4]"),
             (chr(0xFF08) + "3" + chr(0xFF09), chr(0xFF08) + "4" + chr(0xFF09))]
    gaps = [("one blank line", "\n", "\n\n"), ("two blank lines", "\n", "\n\n\n"),
            ("a line of blanks", "\n", "\n \t \n"),
            ("carriage returns and line feeds", "\r\n", "\r\n\r\n")]
    built = []
    for three, four in forms:
        for label, eol, gap in gaps:
            head = eol.join(["Do it.", "", "Acceptance:", "(1) a holds", "(2) b holds"])
            text = head + gap + "%s c holds%s%s d holds" % (three, eol, four)
            at = len(_written_lines(head + gap))
            built.append(("%s after %s" % (three, label), text, at, "%s c holds" % (three,)))
    got = [(label, len(_items(t)), M.reading_line(t)) for label, t, _at, _q in built]
    wrong = [(label, n, ln) for (label, n, ln), (_l, t, at, quote) in zip(got, built)
             if not (n == 2 and "%s 4 items" % (_WIDE,) in ln
                     and _quotes_its_line(t, ln, at)
                     and '%s %d: "%s"' % (_PART, at, quote) in ln)]
    check("cw12 a parenthesised list continued by each other numbering after a "
          "blank line, two, a line of blanks, or with carriage-return line ends "
          "reads two items, and the line names the continuing line as written "
          "and quotes its text, never a blank line (over %d descriptions)"
          % (len(built),), not wrong, some_of(wrong, render=repr))


def _wide_equal_cases(check):
    """Two readings that count the same and place the items differently are
    said as that. A comparison of counts alone is silent on every row here."""
    equal = [
        (_HEAD + "(1) a holds\n(2) b holds\n3. c holds\n(3) d holds", 3, 6,
         "3. c holds"),
        (_HEAD + "(1) a holds\n(2) b holds\n\n3. c holds\n\n(3) d holds", 3, 7,
         "3. c holds"),
    ]
    got = [(len(_items(t)), M.reading_line(t)) for t, _n, _at, _q in equal]
    check("cw13 two readings that find the same number of items with different "
          "text print a line saying a wider reading finds the same number, placed "
          "differently, with no count given as if it differed, naming and quoting "
          "the parting line",
          all(n == want and "%s %s" % (_WIDE, _SAME) in ln
              and not re.search(r"%s \d+ item" % (re.escape(_WIDE),), ln)
              and '%s %d: "%s"' % (_PART, at, quote) in ln
              for (n, ln), (_t, want, at, quote) in zip(got, equal)),
          "%r" % (got,))
    unequal = _HEAD + "(1) a holds\n(2) b holds\n3. c holds"
    check("cw13b TWIN of cw13: unequal counts keep their sentence - the wider "
          "count is given and the equal-count words are not",
          "%s 3 items" % (_WIDE,) in M.reading_line(unequal)
          and _SAME not in M.reading_line(unequal), "%r" % (M.reading_line(unequal),))


# The plain half of the generated case. Prose is drawn from a vocabulary holding
# the marker word in both cases of its first letter and in emphasis, wrapped at
# several widths by the construction itself, so it knows which wrapped line
# begins with which word. One pool also holds a number and its opener as a
# word; a description where the wrap put one of those at a line start may
# print, and every other one must print nothing.
_PLAIN_WORDS = ("the", "sweep", "is", "green", "and", "it", "holds", "by", "owner",
                "tests", "stay", "reader", "runs", "nightly", "exit(1)", "f(2)",
                "rows[0](2)", "version", "3.8", "under", "review.")
_PLAIN_WORD = ("acceptance", "Acceptance", "**Acceptance**", "acceptance.")
# No opener numbered one: the bare word followed by one IS a marker, by the rule.
_PLAIN_NUMBERED = ("2.", "3.", "2)")
_PLAIN_POOLS = (
    ("lower", _PLAIN_WORDS + ("acceptance",) * 6),
    ("upper", _PLAIN_WORDS + ("Acceptance",) * 6),
    ("both, with emphasis", _PLAIN_WORDS + _PLAIN_WORD * 2),
    ("both, with numbers", _PLAIN_WORDS + _PLAIN_WORD * 2 + _PLAIN_NUMBERED),
)
_PLAIN_WIDTHS = (24, 40, 56, 72)
_PLAIN_LAYOUTS = ("own lines", "closing paragraph", "closing line", "paragraph",
                  "no marker")


def _plain_prose(rng, pool, words):
    return " ".join(rng.choice(pool) for _ in range(words))


def _plain_build(rng, pool, width, layout):
    """`(text, items written, lines the wrap began)` for one plain description:
    the item count comes from the construction, and so does each wrapped
    line's first word."""
    import textwrap

    def wrap(text):
        return textwrap.wrap(text, width, break_long_words=False,
                             break_on_hyphens=False)
    count = rng.randint(2, 4)
    items = ["(%d) %s" % (n, _plain_prose(rng, pool, rng.randint(4, 18)))
             for n in range(1, count + 1)]
    pre = wrap(_plain_prose(rng, pool, rng.randint(3, 14)))
    if layout == "no marker":
        lines = pre + wrap(_plain_prose(rng, pool, rng.randint(3, 14)))
        return "\n".join(lines), 0, lines
    if layout == "paragraph":
        lines = wrap("%s. Acceptance: %s" % (" ".join(pre), " ".join(items)))
        return "\n".join(lines), count, lines
    item_lines = [ln for item in items for ln in wrap(item)]
    lines = pre + ["", "Acceptance:"] + item_lines
    if layout == "closing paragraph":
        lines += [""] + wrap(_plain_prose(rng, pool, rng.randint(3, 12)))
    elif layout == "closing line":
        lines += wrap(_plain_prose(rng, pool, rng.randint(3, 12)))
    return "\n".join(lines), count, lines


def _wide_plain_generated_cases(check):
    """Generated plain lists whose prose holds the marker word are silent unless
    the construction put a number and its opener at a line start."""
    import random
    rng = random.Random(1739)
    built = []
    for pool_name, pool in _PLAIN_POOLS:
        for width in _PLAIN_WIDTHS:
            for layout in _PLAIN_LAYOUTS:
                for _ in range(12):
                    text, count, lines = _plain_build(rng, pool, width, layout)
                    firsts = [ln.split()[0] for ln in lines if ln.split()]
                    numbered = any(w in _PLAIN_NUMBERED for w in firsts)
                    built.append((pool_name, width, layout, text, count, numbered,
                                  firsts))
    loud, short = [], []
    for pool_name, width, layout, text, count, numbered, _f in built:
        got, line = len(_items(text)), M.reading_line(text)
        if got != count:
            short.append((pool_name, width, layout, got, count, text))
        if line and not numbered:
            loud.append((pool_name, width, layout, line[:160], text))
    held = [b for b in built if not b[5]]
    began = set(w for b in held for w in b[6] if w in _PLAIN_WORD)
    check("cw11 over %d generated plain lists (%d word pools, %d widths, %d "
          "layouts) whose prose holds the marker word in both cases of its first "
          "letter and in emphasis, each reads the items built, and every one whose "
          "wrapped lines begin with no number and its opener prints nothing; the "
          "construction began wrapped lines with each spelling of the word"
          % (len(built), len(_PLAIN_POOLS), len(_PLAIN_WIDTHS), len(_PLAIN_LAYOUTS)),
          not loud and not short and began == set(_PLAIN_WORD),
          "loud %d: %s / short %d: %s / began %r"
          % (len(loud), some_of(loud, render=repr), len(short),
             some_of(short, render=repr), sorted(began)))


def _conservation_check_cases(check):
    """The check that no text after the first marker is left outside every item
    and every named part - called directly on spans the case builds, and shown
    to be what turns a forgetful reading's line red."""
    text = "head words lost words here tail words"
    gap = (text.index("lost"), text.index(" tail"))
    covered = [(0, text.index(" lost")), (text.index("tail"), len(text))]
    found = M._unaccounted(text, (0, len(text)), covered)
    whole = M._unaccounted(text, (0, len(text)), covered + [gap])
    check("cw6 the conservation check, given spans that leave a gap, names exactly "
          "that gap, and given spans that cover everything names none (the twin)",
          found == [gap] and whole == [], "%r / %r" % (found, whole))

    description = "Acceptance: the lead text, then\n(1) a\n(2) b"
    keep_left, keep_check = M._left_part, M._unaccounted

    def forgetful(*_args):
        return []

    def answered():
        reading = M.acceptance_reading(description)
        line = M.reading_line(description)
        return (bool(reading["unaccounted"])
                and reading["unaccounted"][0]["text"].startswith("the lead text")
                and '1 stretch of text after the first marker in no item and in no '
                    'part named here, first "the lead text, then"' in line), line
    try:
        M._left_part = forgetful
        named, line = answered()
        M._unaccounted = lambda *_args: []
        silenced, quiet_line = answered()
    finally:
        M._left_part, M._unaccounted = keep_left, keep_check
    check("cw7 a reading whose shapes forget a part (the left-out parts made to "
          "name nothing) has the forgotten stretch named by the check and quoted "
          "by the line; with the check answering nothing the same assertion is "
          "red, so silencing it cannot pass",
          named and not silenced, "%r / %r" % (line, quiet_line))


# The work. A kind fails when the reading's cost per call, in units of linear work
# over the same text, grows by more than 2 ** (WIDE_POWER - 1) per doubling of the
# text from the shortest length to the longest; when one call at the longest takes
# more than WIDE_CEILING seconds or holds more than WIDE_BYTES per character at its
# peak; or when the child is still running at WIDE_DEADLINE - a kill is a failure,
# never a skip, and that deadline is the case's only hang bound. Each sample repeats
# its call until the process clock has moved at least WIDE_SAMPLE_TICKS of its own
# measured steps (and WIDE_SAMPLE_FLOOR seconds), so the clock's resolution moves a
# sample by at most one step in WIDE_SAMPLE_TICKS; dividing by a linear scan timed
# beside it in the same process cancels what a loaded or throttled runner does to
# both alike.
WIDE_UNITS = (1250, 10000)
WIDE_POWER = 1.5
WIDE_SAMPLE_TICKS = 100
WIDE_SAMPLE_FLOOR = 0.05
# The step is measured in the child that takes the samples, by spinning on the
# clock until it moves: the resolution the clock reports is not its step - Windows
# reports 1e-07 s for a clock that moves 15.625 ms at a time. Each spin gives up
# after WIDE_SPIN wall seconds, and one that saw no step adds nothing.
WIDE_SPINS = 5
WIDE_SPIN = 0.25
_TICK_SPIN = r'''
def measure_tick(clock, wall, spins, budget):
    largest = 0.0
    for _spin in range(spins):
        start = clock()
        now = start
        until = wall() + budget
        while now == start and wall() < until:
            now = clock()
        largest = max(largest, now - start)
    return largest
'''
WIDE_CEILING = 1.0
WIDE_BYTES = 2000
WIDE_DEADLINE = 120.0
# The subjects: the reading itself, and copies of it carrying a planted quadratic
# step - a Python loop and a backtracking regex - that the judgement must report.
# Two lengths read a quadratic step only once it outweighs the reading, and how a
# C-speed quadratic scan compares with the reading differs by platform, so each
# plant repeats its scan until one call at the shortest length costs
# WIDE_PLANT_WEIGHT times the reading's own call there, measured in the child.
WIDE_PLANT_WEIGHT = 4
WIDE_REAL = "the reading"
WIDE_PLANTS = ("the reading with a quadratic loop",
               "the reading with a backtracking regex")
_WIDE_TIMER = _TICK_SPIN + r'''
import json, re, sys, time, tracemalloc
sys.path.insert(0, sys.argv[1])
import _clause_coverage as M
clock = time.process_time
tick = measure_tick(clock, time.perf_counter, int(sys.argv[3]), float(sys.argv[4]))
target = max(int(sys.argv[5]) * tick, float(sys.argv[6]))
LINEAR = re.compile(r"\w+|\S")
BACKTRACK = re.compile(r"[^\x00]*\x00")


def linear(text):
    LINEAR.findall(text)


def scan(text):
    for end in range(0, len(text), 2):
        text.count("(", 0, end)


def backtrack(text):
    BACKTRACK.search(text)


def planted_with(scanner, passes):
    def planted(text):
        M.reading_line(text)
        for _pass in range(passes):
            scanner(text)
    return planted


def sample(fn, text):
    calls = 0
    began = clock()
    spent = 0.0
    while spent < target:
        fn(text)
        calls += 1
        spent = clock() - began
    return spent / calls, spent


KINDS = (
    ("list numbers on one line", lambda n: "Acceptance: (1) a" + " (1)" * n),
    ("line-start numbers after one line", lambda n: "Acceptance:\n(1) a" + " 3." * n),
    ("mentions on one line", lambda n: "Acceptance:\n(1) a " + "acceptance : " * n),
    ("markers on one line", lambda n: "Do it. Acceptance: " * n),
)


def weighed(scanner, text):
    reading = sample(M.reading_line, text)[0]
    one_pass = sample(scanner, text)[0]
    return planted_with(scanner, max(1, int(-(-%r * reading // one_pass))))


SUBJECTS = [(%r, lambda texts: M.reading_line, KINDS)] + [
    (name, lambda texts, scanner=scanner: weighed(scanner, texts[0]), KINDS[:1])
    for name, scanner in zip(
        %r, (scan, backtrack))]
units = json.loads(sys.argv[2])
scale = {}
out = []
for subject, build, kinds in SUBJECTS:
    for label, make in kinds:
        texts = [make(n) for n in units]
        fn = build(texts)
        if label not in scale:
            scale[label] = [sample(linear, text) for text in texts]
        took = [sample(fn, text) for text in texts]
        run = {"subject": subject, "kind": label, "tick": tick,
               "chars": [len(text) for text in texts],
               "reading": [t[0] for t in took], "linear": [s[0] for s in scale[label]],
               "spans": [t[1] for t in took] + [s[1] for s in scale[label]]}
        if subject == %r:
            tracemalloc.start()
            fn(texts[-1])
            run["peak"] = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
        out.append(run)
print(json.dumps(out))
''' % (WIDE_PLANT_WEIGHT, WIDE_REAL, WIDE_PLANTS, WIDE_REAL)


def _work_fault(run):
    """The fault text for one subject's samples, or None: a sample that spanned
    fewer than WIDE_SAMPLE_TICKS of the measured clock step, or a cost per call in
    units of linear work that grew by more than 2 ** (WIDE_POWER - 1) per doubling
    of the text between the shortest length and the longest."""
    least = min(run["spans"])
    if least < WIDE_SAMPLE_TICKS * run["tick"]:
        return "%s on %s: a sample spanned %gs, under %d steps of the measured %gs " \
               "tick" % (run["subject"], run["kind"], least, WIDE_SAMPLE_TICKS,
                         run["tick"])
    cost = [r / max(lin, 1e-12) for r, lin in zip(run["reading"], run["linear"])]
    stretch = float(run["chars"][-1]) / run["chars"][0]
    bound = stretch ** (WIDE_POWER - 1)
    excess = cost[-1] / max(cost[0], 1e-12)
    if excess <= bound:
        return None
    return "%s on %s: cost per call over linear work grew %.2fx over a %.2fx longer " \
           "text, past the %.2fx bound" % (run["subject"], run["kind"], excess,
                                          stretch, bound)


def _run_wide_timer():
    """The child's runs, or (None, fault) when it was killed or gave no answer."""
    import subprocess
    argv = [sys.executable, "-c", _WIDE_TIMER, os.path.dirname(M.__file__),
            json.dumps(list(WIDE_UNITS)), str(WIDE_SPINS), repr(WIDE_SPIN),
            str(WIDE_SAMPLE_TICKS), repr(WIDE_SAMPLE_FLOOR)]
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=WIDE_DEADLINE)
    except subprocess.TimeoutExpired:
        return None, "killed at the %gs deadline" % (WIDE_DEADLINE,)
    try:
        runs = json.loads(done.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
    except (ValueError, IndexError):
        runs = None
    if not isinstance(runs, list) or not runs:
        return None, "no answer (exit %d): %s" % (
            done.returncode, " ".join(done.stderr.decode("utf-8", "replace").split())[-300:])
    return runs, None


def _wide_timing_cases(check):
    """The reading's work at two lengths, beside copies carrying a planted quadratic."""
    runs, failed = _run_wide_timer()
    runs = runs or []
    real = [run for run in runs if run["subject"] == WIDE_REAL]
    faults = [failed] if failed else []
    for run in real:
        grew = _work_fault(run)
        if grew:
            faults.append(grew)
        if run["reading"][-1] > WIDE_CEILING:
            faults.append("%s took %.3fs per call at the longest" % (
                run["kind"], run["reading"][-1]))
        if run["peak"] > WIDE_BYTES * run["chars"][-1]:
            faults.append("%s held %d bytes for %d characters" % (
                run["kind"], run["peak"], run["chars"][-1]))
    if not failed and len(real) != 4:
        faults.append("%d kinds measured, not the 4 the child builds" % (len(real),))
    ticks = ", ".join(sorted(set("%gs" % (run["tick"],) for run in runs))) or "unmeasured"
    check("cw8 the reading's cost per call over list numbers, line-start numbers, "
          "mentions and markers on one line, in units of linear work, grows by at "
          "most 2 ** (WIDE_POWER - 1) per doubling across WIDE_UNITS, each sample "
          "spanning WIDE_SAMPLE_TICKS clock steps; one call stays under WIDE_CEILING "
          "seconds and WIDE_BYTES per character at the longest, in a child killed at "
          "WIDE_DEADLINE; the process clock's measured tick was %s" % (ticks,),
          not faults, "%s" % ("; ".join(faults),))
    planted = dict((run["subject"], _work_fault(run)) for run in runs
                   if run["subject"] in WIDE_PLANTS)
    caught = [name for name in WIDE_PLANTS
              if planted.get(name) and "past the" in planted[name]]
    check("cw8b the same measurement, in the same child, reports a growth fault for "
          "each copy of the reading carrying a planted quadratic step (%s) - so cw8's "
          "pass is the reading's, not a judgement that cannot fire"
          % (", ".join(WIDE_PLANTS),),
          not failed and caught == list(WIDE_PLANTS), "%s / %r" % (failed, planted))


# Two real task texts with no Acceptance marker: before the title and the
# imperative sentences were clauses, each owed only its tests.add entry.
_SCOPE_TASK = {"title": "task start refuses a scope gap before an executor is spent",
               "description": "The drive spends an executor before it knows the "
                              "scope. Refuse the start when a declared file is "
                              "outside the phase.",
               "tests": {"add": ["tests/test_x.py: a scope gap is refused"]}}
_MERGE_TASK = {"title": "a merge that fails leaves the branch recoverable",
               "description": "When the merge fails the operator is left with "
                              "nothing. Print a post-merge message and the "
                              "recovery step when the merge fails. The drive "
                              "must not delete the branch.",
               "tests": {"add": ["tests/test_x.py: the message names the step"]}}


def _derived_cases(check):
    scope = [(c["n"], c["kind"], c["text"]) for c in M.task_clauses(_SCOPE_TASK)]
    check("cd1 a title is a numbered clause of kind title after the tests.add "
          "entry, and the description's imperative sentence follows it, the "
          "plain statement before it not being one: %r" % (scope,),
          scope == [(1, "tests.add", "tests/test_x.py: a scope gap is refused"),
                    (2, "title", _SCOPE_TASK["title"]),
                    (3, "stated", "Refuse the start when a declared file is "
                                  "outside the phase.")])
    merge = [(c["n"], c["kind"], c["text"]) for c in M.task_clauses(_MERGE_TASK)]
    check("cd2 a sentence asking for a post-merge message and recovery step is "
          "a stated clause, and a `must not` sentence is one too: %r" % (merge,),
          [k for _n, k, _t in merge] == ["tests.add", "title", "stated", "stated"]
          and merge[2][2].startswith("Print a post-merge message")
          and merge[3][2] == "The drive must not delete the branch.")

    blocked = dict(_MERGE_TASK, description=_MERGE_TASK["description"]
                   + " Acceptance: (1) the message names the step.")
    kinds = [c["kind"] for c in M.task_clauses(blocked)]
    check("cd3 a task with an Acceptance block gets only the block's items after "
          "its tests.add entries - no title and no stated clause, the "
          "imperative prose before the marker included: %r" % (kinds,),
          kinds == ["tests.add", "acceptance"])

    clauses = M.task_clauses(_MERGE_TASK)
    answer = json.dumps({"1": {"delivered": True, "file": "a.py", "line": 1},
                         "2": {"delivered": True, "file": "a.py", "line": 2},
                         "4": {"delivered": True, "file": "a.py", "line": 4}})
    result = M.check(clauses, "done.\n" + answer, ["a.py"])
    gaps = [(g["n"], g["reason"]) for g in result["gaps"]]
    check("cd4 an answer leaving the stated clause 3 unanswered is a gap at "
          "check, exactly that clause and no other: %r" % (gaps,),
          gaps == [(3, "no-answer")] and result["covered"] is False)

    long_task = {"title": "T", "description": " ".join(
        "Write file %d." % i for i in range(M.DERIVED_CLAUSE_CAP + 3))}
    cut = M.task_clauses(long_task)
    check("cd5 past the cap the last slot says the rest are in the description "
          "and how many, rather than dropping them: %r" % (cut[-1],),
          len(cut) == M.DERIVED_CLAUSE_CAP and cut[-1]["kind"] == "rest"
          and "the rest are in the description: 5 more" in cut[-1]["text"])

    line = _LOOKUP.writer_closing_line(_MERGE_TASK)
    check("cd6 the writer's closing line numbers the derived clauses: the "
          "tests.add entry, the title, the stated sentences: %r" % (line,),
          "clause 1 is the Tests to add entries" in line
          and "clause 2 is the task's title" in line
          and "clauses 3 to 4 are the description's imperative sentences" in line
          and "Acceptance items" not in line)

    def stated(description):
        return [c["text"] for c in M.task_clauses({"description": description})
                if c["kind"] == "stated"]

    wrapped = stated("Refuse the start when a declared file is\noutside the phase,\n"
                     "and name the file.")
    check("cd7 a sentence hard-wrapped across lines is one clause holding its whole "
          "text, not a fragment per line: %r" % (wrapped,),
          wrapped == ["Refuse the start when a declared file is outside the phase, "
                      "and name the file."])
    abbreviated = stated("Print the step, e.g. the merge command, when it fails "
                         "(i.e. always). Keep the branch.")
    check("cd8 e.g. and i.e. do not end a sentence, even before a capital, while a "
          "real sentence end still does: %r" % (abbreviated,),
          abbreviated == ["Print the step, e.g. the merge command, when it fails "
                          "(i.e. always).", "Keep the branch."]
          and stated("Print the step, e.g. The merge command.")
          == ["Print the step, e.g. The merge command."])
    opened = stated("Prove the lint red. Find every caller. Edit the guide. "
                    "Decide the order. Correct the count.")
    check("cd9 a sentence opening with Prove, Find, Edit, Decide or Correct is a "
          "stated clause, each its own: %r" % (opened,),
          [t.split(" ", 1)[0] for t in opened]
          == ["Prove", "Find", "Edit", "Decide", "Correct"])
    fenced = stated("Print the step.\n```\nRefuse everything\nWrite nothing\n```\n"
                    "Keep the branch.")
    check("cd10 a line inside a code fence is not a clause, and the text after the "
          "fence is read again: %r" % (fenced,),
          fenced == ["Print the step.", "Keep the branch."])
    check("cd11 a curly-apostrophe Don\u2019t opens a negated clause as the straight "
          "one does: %r" % (stated("Don\u2019t delete the branch."),),
          stated("Don\u2019t delete the branch.") == ["Don\u2019t delete the branch."]
          and stated("Don't delete the branch.") == ["Don't delete the branch."])
    items = stated("Refuse the start:\n- Print the step when it fails\n  and say why\n"
                   "- Keep the branch\n\nWrite the log.")
    check("cd12 a list item and a blank line still end a clause, and a wrapped item "
          "is joined: %r" % (items,),
          items == ["Refuse the start:", "Print the step when it fails and say why",
                    "Keep the branch", "Write the log."])
    gated = M.task_clauses(dict(_MERGE_TASK, description="Prove it red.\nAcceptance:"
                                " (1) the message names the step."))
    check("cd13 an Acceptance block still gives only its items, the Prove sentence "
          "before the marker not one: %r" % ([c["kind"] for c in gated],),
          [c["kind"] for c in gated] == ["tests.add", "acceptance"])


_POINTER = "See K599 design B4."
_STATED = "Refuse the start when K599 is outside the phase."


def _pointer_reading_cases(check):
    check("pt1 a text that only points at ids is pointer-only and names its "
          "tokens, once each and in order: %r"
          % (M.pointer_tokens(_POINTER),),
          M.pointer_only(_POINTER) is True
          and M.pointer_tokens(_POINTER) == ["K599", "B4"]
          and M.pointer_tokens("K599 and K599, then BUG-12 and P218.5.")
          == ["K599", "BUG-12", "P218.5"])
    # The allow cases: each is a description a reader keyed on the token alone
    # would refuse, so each goes red the moment the reader loosens to that.
    check("pt2 an id with an imperative requirement beside it is not pointer-only",
          M.pointer_only(_STATED) is False
          and M.pointer_only("Write the reader. It must refuse K599 designs.") is False)
    check("pt3 an Acceptance item is a stated clause however many ids hold it",
          M.pointer_only("See K599. Acceptance: (1) the start is refused.") is False)
    check("pt4 a bare verb beside an id states nothing: `Fix K599.` is a pointer",
          M.pointer_only("Fix K599.") is True
          and M.pointer_only("Fix the bug in K599, see B4.") is True)
    check("pt5 no id, no pointer: empty, vague and non-text descriptions are "
          "another fault and are not read here",
          not any(M.pointer_only(d) for d in
                  ("", "See the design.", "Improve things", None, 7)))
    # The prefix class is any uppercase run, `F` included. The register-citation
    # lint reads `F` plus digits literally, so the text is joined at run time
    # rather than spelled: what is proven is the reader, not a citation.
    f_id = "F" + "599"
    f_text = "See %s design B4." % (f_id,)
    check("pt5b an `F`-prefixed id is an id as well: %r is pointer-only and "
          "names both tokens" % (f_text,),
          M.pointer_only(f_text) is True
          and M.pointer_tokens(f_text) == [f_id, "B4"])
    refusal = M.pointer_refusal(_POINTER) or ""
    check("pt6 the refusal names every token and asks for the requirement "
          "itself; a writable description has none: %r" % (refusal,),
          "'K599'" in refusal and "'B4'" in refusal
          and "requirement itself" in refusal
          and M.pointer_refusal(_STATED) is None)


def _pointer_door_cases(check):
    root = _harness.fixture_root("clause-pointer-")

    def project(name, tasks=()):
        proj = os.path.join(root, name)
        os.makedirs(os.path.join(proj, ".claude"))
        with open(os.path.join(proj, ".claude", "audit.config.json"), "w") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(mpath))
        plan = {"meta": {"version": 2, "buildCommands": {"test": "true"}},
                "phases": [{"id": "P1", "title": "Live", "status": "in_progress",
                            "testGate": ["test"],
                            "tasks": [{"id": "P1.1", "title": "pointing",
                                       "status": "pending", "files": ["src/a.ts"],
                                       "description": _POINTER,
                                       "attempts": 0, "maxAttempts": 3}]}],
                "fileIndex": {"src/a.ts": ["P1.1"]}, "bugs": []}
        with open(mpath, "w") as fh:
            json.dump(plan, fh, indent=1)
        return proj, mpath

    def run(argv):
        lines = []
        return _TASK.main(argv, out=lines.append), "\n".join(lines)

    def bytes_of(path):
        with open(path, "rb") as fh:
            return fh.read()

    proj, mpath = project("a")
    before = bytes_of(mpath)
    code, text = run(["add", "New guard", "--project-dir", proj,
                      "--description", _POINTER])
    check("pt7 add with a pointer-only description exits refused (2), names the "
          "tokens, and writes nothing: %r" % (text,),
          code == 2 and "K599" in text and "B4" in text
          and bytes_of(mpath) == before)

    code, text = run(["scope", "P1.1", "--project-dir", proj,
                      "--description", "Fix K599."])
    check("pt8 scope --description is refused the same way, nothing written: %r"
          % (text,), code == 2 and "K599" in text and bytes_of(mpath) == before)

    batch = os.path.join(proj, "batch.json")
    with open(batch, "w") as fh:
        json.dump({"request": "Make it exact.", "openChoices": [],
                   "phase": {"title": "Batch", "desiredOutcome": "exact"},
                   "tasks": [{"title": "t", "files": ["src/b.ts"],
                              "description": _POINTER}]}, fh)
    code, text = run(["add", "--from-file", batch, "--project-dir", proj])
    check("pt9 a batch task whose description only points is refused, naming "
          "the task and the token, nothing written: %r" % (text,),
          code == 2 and "tasks[0].description" in text and "K599" in text
          and text.count("\n  - ") == 1 and bytes_of(mpath) == before)

    # The allow side, and the clause that existing tasks are not read again:
    # P1.1 already holds a pointer-only description, and the add below - which
    # validates the plan before and after its write - still goes through.
    code, text = run(["add", "New guard", "--project-dir", proj,
                      "--description", _STATED,
                      "--tests-mode", "gate-only"])
    check("pt10 a described requirement is written, and the plan holding a "
          "pointer-only task already is not refused by its validator: %r"
          % (text,), code == 0 and bytes_of(mpath) != before)


def _wide_growth_cases(check):
    """The work judgement on built samples, and the tick measure."""
    tick = 0.015625
    span = WIDE_SAMPLE_TICKS * tick

    def run(reading, linear, spans=None):
        return {"subject": "s", "kind": "k", "tick": tick, "chars": [1000, 8000],
                "reading": reading, "linear": linear,
                "spans": spans or [span, span, span, span]}

    linear_shape = _work_fault(run([0.001, 0.008], [0.0001, 0.0008]))
    quadratic = _work_fault(run([0.001, 0.064], [0.0001, 0.0008]))
    check("cw17 a reading growing with linear work (8x over an 8x text) reads no work "
          "fault, and one growing 64x over the same text reads one naming 8.00x over "
          "linear work and the 2.83x bound",
          linear_shape is None and bool(quadratic) and "grew 8.00x" in quadratic
          and "2.83x bound" in quadratic, "%r / %r" % (linear_shape, quadratic))
    over = _work_fault(run([0.001, 0.0232], [0.0001, 0.0008]))
    under = _work_fault(run([0.001, 0.0220], [0.0001, 0.0008]))
    check("cw17b cost growth just over the 2.83x bound (2.90x) reads a fault, and just "
          "under it (2.75x) reads none",
          bool(over) and "grew 2.90x" in over and under is None, "%r / %r" % (over, under))
    short = _work_fault(run([0.001, 0.008], [0.0001, 0.0008],
                            [span, tick, span, span]))
    check("cw18 a sample spanning one tick of a 0.015625 s clock is reported as under "
          "WIDE_SAMPLE_TICKS steps even when its ratios read linear, and the same "
          "samples at WIDE_SAMPLE_TICKS steps read no fault",
          bool(short) and "spanned 0.015625s, under 100 steps" in short
          and linear_shape is None, "%r" % (short,))
    space = {}
    exec(_TICK_SPIN, space)
    measure = space["measure_tick"]
    calls = {"n": 0}

    def stepping():
        calls["n"] += 1
        return (calls["n"] // 7) * tick

    walls = {"t": 0.0}

    def wall():
        walls["t"] += 1e-4
        return walls["t"]

    found = measure(stepping, wall, WIDE_SPINS, WIDE_SPIN)
    frozen = measure(lambda: 0.5, wall, WIDE_SPINS, WIDE_SPIN)
    check("cw19 the tick measure reads a clock stepping 0.015625 s at a time as that "
          "step, and gives up on a clock that never moves within its wall budget, "
          "answering the step it saw (none)",
          abs(found - tick) < 1e-12 and frozen == 0.0, "%r / %r" % (found, frozen))


def _cases(check):
    _harness.stage(check, "cp-read", _pointer_reading_cases)
    _harness.stage(check, "cp-door", _pointer_door_cases)
    _harness.stage(check, "cw-measured", _wide_measured_cases)
    _harness.stage(check, "cw-allow", _wide_allow_cases)
    _harness.stage(check, "cw-generated", _wide_generated_cases)
    _harness.stage(check, "cw-bare", _wide_bare_cases)
    _harness.stage(check, "cw-same", _wide_same_line_cases)
    _harness.stage(check, "cw-plain", _wide_plain_generated_cases)
    _harness.stage(check, "cw-part", _wide_parting_cases)
    _harness.stage(check, "cw-equal", _wide_equal_cases)
    _harness.stage(check, "cw-conserve", _conservation_check_cases)
    _harness.stage(check, "cw-timing", _wide_timing_cases)
    _harness.stage(check, "cw-growth", _wide_growth_cases)
    _harness.stage(check, "cc-shape", _shape_cases)
    _harness.stage(check, "cc-marker", _marker_cases)
    _harness.stage(check, "cc-two", _two_marker_cases)
    _harness.stage(check, "cc-rule", _shape_rule_cases)
    _harness.stage(check, "cc-bound", _boundary_cases)
    _harness.stage(check, "cc-line", _reading_line_cases)
    _harness.stage(check, "cc-number", _numbering_cases)
    _harness.stage(check, "cc-derived", _derived_cases)
    _harness.stage(check, "cc-verdict", _verdict_cases)
    _harness.stage(check, "cc-path", _path_cases)
    _harness.stage(check, "cc-prohibition", _prohibition_cases)
    _harness.stage(check, "cc-empty", _empty_cases)
    _harness.stage(check, "cc-resume", _resume_cases)
    _harness.stage(check, "cq-measured", _measured_cases)
    _harness.stage(check, "cq-conserve", _conservation_cases)
    _harness.stage(check, "cq-correct", _correction_cases)
    _harness.stage(check, "cq-hostile", _hostile_cases)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__clause_coverage.py --selftest\n")
    raise SystemExit(2)
