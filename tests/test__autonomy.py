#!/usr/bin/env python3
"""
The cases for `_autonomy.py` - which decisions the drive answers itself, and
every decision as data.

Every case is pure data in, data out: no repository, no temp directory. Each
"the drive takes it" case has a twin where one fact changes and a human is
named instead, so a verdict that answered everything, or nothing, goes red.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _autonomy as M                              # noqa: E402
import _decide                                     # noqa: E402

ON = {"enabled": True, "count": 0, "owned": {}, "carryTo": None,
      "carrySeverity": "low"}


def _facts(**over):
    return dict(ON, **over)


def _opts(decision):
    return tuple(_decide.DECISIONS[decision][0])


def _table_cases(check):
    check("au1 the two tables place every decision _decide names, once each, "
          "and name no other: %r" % (M.covered_gaps(),), M.covered_gaps() == [])
    check("au2 every default of the drive's table is an answer its decision "
          "offers: %r" % ([d for d, (a, _w) in M.DRIVE_ANSWERS.items()
                           if a not in _opts(d)],),
          all(a in _opts(d) for d, (a, _w) in M.DRIVE_ANSWERS.items()))
    check("au3 every recommended answer of the human table is one its "
          "decision offers, and every row carries a reason: %r"
          % ([d for d, (a, w) in M.HUMAN_ANSWERS.items()
              if (a is not None and a not in _opts(d)) or not w],),
          all((a is None or a in _opts(d)) and w
              for d, (a, w) in M.HUMAN_ANSWERS.items()))
    for decision in ("review-answer", "gate-red-base", "red-refused"):
        check("au4 %s is a human's by table" % (decision,),
              decision in M.HUMAN_ANSWERS and decision not in M.DRIVE_ANSWERS)
    try:
        M.verdict({"decision": "no-such"}, (), ON)
        raised = False
    except ValueError:
        raised = True
    check("au5 a decision in neither table is a ValueError, never a default",
          raised)


def _verdict_cases(check):
    for decision, answer in (("gate-red-writer", "resume"),
                             ("clauses-uncovered-writer", "resume"),
                             ("red-refused-writer", "resume"),
                             ("gate-red-base-unknown", "measure-base"),
                             ("tree-behind", "redo"),
                             ("tests-moved", "retry")):
        said = M.verdict({"decision": decision, "task": "P1.1"},
                         _opts(decision), ON)
        check("av1 %s: the drive takes %s itself: %r" % (decision, answer, said),
              said["default"] == answer and said["human"] is False)
    off = M.verdict({"decision": "tree-behind", "task": "P1.1"},
                    _opts("tree-behind"), _facts(enabled=False))
    check("av2 the setting off keeps the default and names a human: %r"
          % (off,), off["default"] == "redo" and off["human"] is True
          and "executor.autonomy" in off["reason"])
    bound = M.verdict({"decision": "tree-behind", "task": "P1.1"},
                      _opts("tree-behind"), _facts(count=M.AUTO_ANSWER_BOUND))
    under = M.verdict({"decision": "tree-behind", "task": "P1.1"},
                      _opts("tree-behind"), _facts(count=M.AUTO_ANSWER_BOUND - 1))
    check("av3 the bound: the drive's own answer stops at AUTO_ANSWER_BOUND "
          "answers on one subject, and not one before: %r %r" % (bound, under),
          bound["human"] is True and under["human"] is False)
    closed = M.verdict({"decision": "gate-red-writer", "task": "P1.1"},
                       ("retry", "block"), ON)
    check("av4 a default not open now is no default, and a human answers: %r"
          % (closed,), closed["default"] is None and closed["human"] is True)
    rr = M.verdict({"decision": "reviewer-return-refused", "task": "P1.1"},
                   ("resume", "block"), ON)
    check("av5 a refused reviewer return with no re-review open is resumed: %r"
          % (rr,), rr["default"] == "resume" and rr["human"] is False)
    human = M.verdict({"decision": "gate-red", "task": "P1.1"},
                      _opts("gate-red"), ON)
    check("av6 a human decision keeps its recommended default and names a "
          "human, the setting on: %r" % (human,),
          human["default"] == "retry" and human["human"] is True)
    many = M.verdict({"decision": "deferred-red", "task": "P1.1",
                      "findings": [str(i) for i in range(M.FILE_BOUND + 1)]},
                     ("fix", "queued", "block"), ON)
    few = M.verdict({"decision": "deferred-red", "task": "P1.1",
                     "findings": [str(i) for i in range(M.FILE_BOUND)]},
                    ("fix", "queued", "block"), ON)
    unfiled = M.verdict({"decision": "deferred-red", "task": "P1.1",
                         "suites": ["tests/test_a.py", "tests/test_b.py"]},
                        ("fix", "queued", "block"), ON)
    check("av7 a deferred red whose fix would file more than FILE_BOUND tasks "
          "is a human's and says how many; at the bound, and counting suites "
          "when nothing is filed yet, the drive files the fix: %r"
          % ((many, few, unfiled),),
          many["human"] is True
          and ("would file %d tasks" % (M.FILE_BOUND + 1,)) in many["reason"]
          and few["default"] == "fix" and few["human"] is False
          and unfiled["default"] == "fix" and unfiled["human"] is False)
    check("av8 the count reads a finding held by id, one held whole with no "
          "fix task, and leaves out one that already names its fix task",
          M._would_file({"findings": ["a-one", {"id": "a-two"},
                                      {"id": "a-three", "fixTask": "P1.9"}]})
          == 2)


def _widen_cases(check):
    for path, kind in (("tests/test_x.py", "test"),
                       ("docs/guide.md", "document"),
                       ("tools/lints/_deps.py", "lint table"),
                       ("examples/acme/report.html", "rendered artifact"),
                       ("changelog.d/P1.1.added.md", "changelog fragment")):
        check("aw1 %s is a %s the drive widens by: %r"
              % (path, kind, M.widen_class(path, "P1.1")),
              M.widen_class(path, "P1.1") == kind)
    for path in ("src/app.py", ".claude/hooks/guard.py", "hooks/hooks.json",
                 ".github/workflows/ci.yml", "CLAUDE.md", "SECURITY.md",
                 "plugins/audit/commands/run.md", "plugins/audit/skills/x/SKILL.md",
                 "changelog.d/P1.2.added.md", "changelog.d/P1.1.1.added.md",
                 "../outside/x.md", ""):
        check("aw2 %r is never widened by the drive: %r"
              % (path, M.widen_class(path, "P1.1")),
              M.widen_class(path, "P1.1") is None)
    asked = {"decision": "scope-gap", "task": "P1.1",
             "request": {"files": ["tests/test_x.py", "docs/x.md"]}}
    took = M.verdict(asked, _opts("scope-gap"), ON)
    check("aw3 a writer's request of a test and a document is widened by the "
          "drive, naming both classes: %r" % (took,),
          took["default"] == "widen" and took["human"] is False
          and "test" in took["reason"] and "document" in took["reason"])
    mixed = dict(asked, request={"files": ["tests/test_x.py", "src/app.py"]})
    held = M.verdict(mixed, _opts("scope-gap"), ON)
    check("aw4 THE TWIN: one source file in the request names a human, and "
          "says which: %r" % (held,),
          held["human"] is True and "src/app.py" in held["reason"])
    owned = M.verdict(asked, _opts("scope-gap"),
                      _facts(owned={"docs/x.md": "P1.2"}))
    check("aw5 a path another running task declares names a human: %r"
          % (owned,), owned["human"] is True and "P1.2" in owned["reason"])
    runner = M.verdict({"decision": "scope-gap", "task": "P1.1"},
                       _opts("scope-gap"), ON)
    check("aw6 a scope gap with no writer request - the runner's config - is "
          "a human's: %r" % (runner,), runner["human"] is True)
    undeclared = M.verdict({"decision": "undeclared-change", "task": "P1.1",
                            "paths": ["changelog.d/P1.1.fixed.md"]},
                           _opts("undeclared-change"), ON)
    check("aw7 an undeclared change of the task's own fragment is widened: %r"
          % (undeclared,),
          undeclared["default"] == "widen" and undeclared["human"] is False)


def _triage_cases(check):
    opts = ("sign-off", "carry", "fix", "accept")
    clean = M.verdict({"decision": "triage", "findings": []}, opts, ON)
    check("at1 a triage with no finding open is signed off by the drive: %r"
          % (clean,), clean["default"] == "sign-off" and clean["human"] is False)
    lows = {"decision": "triage", "findings": [{"id": "1", "severity": "low"}]}
    carried = M.verdict(lows, opts, _facts(carryTo="B-1"))
    check("at2 only lows, a carry target set: carried there: %r" % (carried,),
          carried["default"] == "carry" and carried["human"] is False
          and "B-1" in carried["reason"])
    nowhere = M.verdict(lows, opts, ON)
    check("at3 THE TWIN: only lows and no target names a human, saying "
          "review.carryLowsTo is unset: %r" % (nowhere,),
          nowhere["human"] is True and "carryLowsTo" in nowhere["reason"])
    med = M.verdict({"decision": "triage", "findings": [
        {"id": "1", "severity": "low"}, {"id": "2", "severity": "med"}]},
        opts, _facts(carryTo="B-1"))
    check("at4 a finding above low names a human, a target set or not: %r"
          % (med,), med["human"] is True)
    waiting = M.verdict({"decision": "triage", "findings": [],
                         "answers": [{"task": "P1.1"}]}, opts, ON)
    check("at5 a reviewer answer waiting names a human, nothing found or "
          "not: %r" % (waiting,), waiting["human"] is True)


def _record_cases(check):
    pending = {"decision": "review-high", "task": "P1.1",
               "findings": [{"id": "a"}, {"id": "b", "fixTask": "P1.9"}]}
    rec = M.record(pending, ("fix", "carry", "accept"), ("accept",), "P1.1",
                   ON, "next P1 --answer accept --reason ...")
    check("ar1 the record carries kind, subject, options, the answers needing "
          "a reason, default, human, reason, the command, and how many tasks "
          "fix would file: %r" % (rec,),
          rec["kind"] == "review-high" and rec["subject"] == "P1.1"
          and rec["options"] == ["fix", "carry", "accept"]
          and rec["needsReason"] == ["accept"] and rec["human"] is True
          and rec["default"] is None and rec["wouldFile"] == 1
          and rec["answer"].startswith("next P1"))
    check("ar2 the counted key is the decision and its subject, the phase "
          "for a phase decision",
          M.counted_key({"decision": "tree-behind", "task": "P1.1"}, "P1")
          == "tree-behind P1.1"
          and M.counted_key({"decision": "triage", "task": None}, "P1")
          == "triage P1")


def _cases(check):
    _harness.stage(check, "au", _table_cases)
    _harness.stage(check, "av", _verdict_cases)
    _harness.stage(check, "aw", _widen_cases)
    _harness.stage(check, "at", _triage_cases)
    _harness.stage(check, "ar", _record_cases)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__autonomy.py --selftest\n")
    raise SystemExit(2)
