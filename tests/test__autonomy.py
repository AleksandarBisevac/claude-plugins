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
    check("av8 the count reads a finding held by id, one held whole with no "
          "fix task, and leaves out one that already names its fix task",
          M._would_file({"findings": ["a-one", {"id": "a-two"},
                                      {"id": "a-three", "fixTask": "P1.9"}]})
          == 2)


OWN = M.own_facts("P1.1", ["src/app.py", "plugins/x/run-gate.py"],
                  ["tests/test_new_helper.py"])


def _widen_cases(check):
    for path, kind in (("tests/test_app.py", "own suite"),
                       ("tests/test_run_gate.py", "own suite"),
                       ("src/app.test.js", "own suite"),
                       ("tests/test_new_helper.py", "created test"),
                       ("docs/guide.md", "document"),
                       ("docs/research/notes.md", "document"),
                       ("changelog.d/P1.1.added.md", "changelog fragment")):
        check("aw1 %s is on the allowlist row %r: %r"
              % (path, kind, M.widen_class(path, OWN)),
              M.widen_class(path, OWN) == kind)
    for path in ("tests/test_other.py", "tests/test__output_lints.py",
                 "plugins/audit/reference/orchestrator.md",
                 "plugins/audit/reference/execute-task.md",
                 "plugins/audit/agents/executor.md", "docs/agents/brief.md",
                 "tools/lints/_output_lints.py", "requirements.txt",
                 "src/index.html", "examples/acme/report.html", "README.md",
                 "GUIDE.md", "docs/demo.html", "docs/CLAUDE.md",
                 "src/app.py", ".claude/hooks/guard.py", "hooks/hooks.json",
                 ".github/workflows/ci.yml", "CLAUDE.md", "SECURITY.md",
                 "plugins/audit/commands/run.md", "plugins/audit/skills/x/SKILL.md",
                 "changelog.d/P1.2.added.md", "changelog.d/P1.1.1.added.md",
                 "../outside/x.md", ""):
        check("aw2 %r is on no allowlist row, so a human widens by it: %r"
              % (path, M.widen_class(path, OWN)),
              M.widen_class(path, OWN) is None)
    check("aw2b a test the task neither declares the source of nor created "
          "is a human's: the suite of a module another task owns",
          M.widen_class("tests/test_app.py", M.own_facts("P1.1")) is None)
    facts = _facts(declared=OWN["files"], created=OWN["created"])
    asked = {"decision": "scope-gap", "task": "P1.1",
             "request": {"files": ["tests/test_app.py", "docs/x.md"]}}
    took = M.verdict(asked, _opts("scope-gap"), facts)
    check("aw3 a writer's request of its own suite and a document is widened "
          "by the drive, naming both rows: %r" % (took,),
          took["default"] == "widen" and took["human"] is False
          and "own suite" in took["reason"] and "document" in took["reason"])
    mixed = dict(asked, request={"files": ["tests/test_app.py", "src/app2.py"]})
    held = M.verdict(mixed, _opts("scope-gap"), facts)
    check("aw4 THE TWIN: one source file in the request names a human, and "
          "says which: %r" % (held,),
          held["human"] is True and "src/app2.py" in held["reason"])
    owned = M.verdict(asked, _opts("scope-gap"),
                      dict(facts, owned={"docs/x.md": "P1.2"}))
    check("aw5 a path another task holds names a human: %r"
          % (owned,), owned["human"] is True and "P1.2" in owned["reason"])
    runner = M.verdict({"decision": "scope-gap", "task": "P1.1"},
                       _opts("scope-gap"), facts)
    check("aw6 a scope gap with no writer request - the runner's config - is "
          "a human's: %r" % (runner,), runner["human"] is True)
    undeclared = M.verdict({"decision": "undeclared-change", "task": "P1.1",
                            "paths": ["changelog.d/P1.1.fixed.md"]},
                           _opts("undeclared-change"), ON)
    check("aw7 an undeclared change of the task's own fragment is widened: %r"
          % (undeclared,),
          undeclared["default"] == "widen" and undeclared["human"] is False)
    marked = M.verdict(dict(asked, **{M.HUMAN_KEY: "a reuse candidate in "
                                      "tests/, so a human decides"}),
                       _opts("scope-gap"), facts)
    check("aw8 a decision a caller marked for a human stays a human's, every "
          "path on the allowlist or not, its reason the mark's: %r" % (marked,),
          marked["human"] is True and "so a human decides" in marked["reason"]
          and marked["default"] == "widen")
    for decision in ("tree-behind", "gate-red-writer"):
        said = M.verdict({"decision": decision, "task": "P1.1",
                          M.HUMAN_KEY: "marked"}, _opts(decision), ON)
        check("aw9 the mark is read on %s too, not on a widen alone: %r"
              % (decision, said), said["human"] is True)


# Fixture paths of an imaginary project, none of them a file of this repo:
# a declared source carrying a line suffix, one under a never-widened
# directory, a document, a directory entry and a test.
SW_DECLARED = ["app/core/engine.py:10-20", "app/hooks/setup.py",
               "app/docs/guide.md", "app/lib/", "app/tests/test_engine.py"]
SW_SIBLING = "app/core/locks.py"


def _sw_facts(**over):
    return dict({"enabled": True, "spent": 0, "owned": {}, "guards": [],
                 "task": "P1.1", "declared": SW_DECLARED}, **over)


def _session_widen_cases(check):
    took = M.session_widen(SW_SIBLING, _sw_facts())
    check("as1 a source file beside a declared source (its line suffix "
          "dropped) is widened in session, naming the source and the count: "
          "%r" % (took,),
          took["widen"] is True
          and took["beside"] == "app/core/engine.py"
          and "1 of %d" % (M.SESSION_WIDEN_BOUND,) in took["reason"])
    for path in ("app/hooks/guard.py", "app/core/.claude/x.py",
                 "app/core/SECURITY.md", "app/core/notes.md",
                 "app/core/test_locks.py", "app/main.py", "app/lib/x.py",
                 "app/docs/other.py", "app/tests/test_x.py",
                 "app/core/engine.py", "../app/core/x.py", ""):
        said = M.session_widen(path, _sw_facts())
        check("as2 %r is outside the class - a never-list path, a document, a "
              "test, another directory, a directory entry's child or the "
              "declared file itself - so it is refused: %r" % (path, said),
              said["widen"] is False and said["reason"] == M.NOT_SIBLING)
    held = M.session_widen(SW_SIBLING, _sw_facts(owned={SW_SIBLING: "P1.2"}))
    check("as3 a sibling another live task holds is refused, naming it: %r"
          % (held,), held["widen"] is False and "P1.2" in held["reason"])
    at = M.session_widen(SW_SIBLING, _sw_facts(spent=M.SESSION_WIDEN_BOUND))
    under = M.session_widen(SW_SIBLING,
                            _sw_facts(spent=M.SESSION_WIDEN_BOUND - 1))
    check("as4 the bound: refused at SESSION_WIDEN_BOUND widens, and not one "
          "before: %r %r" % (at, under),
          at["widen"] is False and "bound" in at["reason"]
          and under["widen"] is True)
    off = M.session_widen(SW_SIBLING, _sw_facts(enabled=False))
    check("as5 executor.autonomy off refuses: %r" % (off,),
          off["widen"] is False and "executor.autonomy" in off["reason"])
    guards = ["scripts/governance/_autonomy.py", "hooks/run.py"]
    plugin = "vendor/plugins/audit/scripts/governance/"
    facts = _sw_facts(guards=guards,
                      declared=[plugin + "drive-phase.py"])
    guard = M.session_widen(plugin + "_autonomy.py", facts)
    free = M.session_widen(plugin + "_other.py", facts)
    tail = M.session_widen(plugin + "x_autonomy.py", facts)
    check("as8 a guard - a module a hook runs or imports, matched on its "
          "whole plugin-relative path wherever the plugin sits - is refused "
          "beside a declared file, while a free sibling and one merely "
          "ending in the guard's name are widened: %r %r %r"
          % (guard, free, tail),
          guard["widen"] is False and guard["reason"] == M.GUARDED
          and free["widen"] is True and tail["widen"] is True)
    rows = {"src/a.py": [{"taskId": "P1.1"}], "src/": [{"taskId": "P1.2"}],
            "lib/x.py": [{"taskId": "P1.3"}]}
    owned = M.held_by_others(["src/a.py", "src/b.py", "lib/x.py", "z.py"],
                             "P1.1", rows, [("gen/*.py", "P1.4")])
    gen = M.held_by_others(["gen/out.py"], "P1.1", {}, [("gen/*.py", "P1.4")])
    check("as6 held_by_others names the other task holding each path by a "
          "file entry, a directory entry or an output pattern, never the "
          "task itself: %r %r" % (owned, gen),
          owned == {"src/a.py": "P1.2", "src/b.py": "P1.2",
                    "lib/x.py": "P1.3"}
          and gen == {"gen/out.py": "P1.4"})
    also = M.live_others("P1.1", ["P1.1", "P1.2", "P1.3"],
                         {"P1.2": "pending", "P1.3": "done"}, {"P1.5": {}})
    check("as7 live_others is the wave's members not terminal and the marked "
          "trees, never the task itself: %r" % (also,),
          also == ["P1.2", "P1.5"])


def _triage_cases(check):
    opts = ("sign-off", "carry", "fix", "accept")
    base = {"decision": "triage", "findings": [],
            "reviewVerdict": M.CLEAN_VERDICT}
    clean = M.verdict(base, opts, ON)
    check("at1 a clean review with no finding open is signed off by the "
          "drive: %r" % (clean,),
          clean["default"] == "sign-off" and clean["human"] is False)
    lows = {"decision": "triage", "findings": [{"id": "1", "severity": "low"}],
            "reviewVerdict": "findings"}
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
    waiting = M.verdict(dict(base, answers=[{"task": "P1.1"}]), opts, ON)
    check("at5 a reviewer answer waiting names a human, nothing found or "
          "not: %r" % (waiting,), waiting["human"] is True)
    due = M.verdict(dict(base, reviewVerdict=M.NOT_DUE), opts, ON)
    check("at1b a phase the config owes no review, nothing open: signed off "
          "by the drive - no verdict is passed over: %r" % (due,),
          due["default"] == "sign-off" and due["human"] is False)
    for verdict in ("findings", None):
        said = M.verdict(dict(base, reviewVerdict=verdict), opts, ON)
        check("at6 nothing offered but the review's verdict is %r: a human "
              "signs off: %r" % (verdict, said),
              said["human"] is True and said["default"] is None)
    for key in ("noted", "left", "handed"):
        said = M.verdict(dict(base, **{key: [{"id": "2"}]}), opts, ON)
        check("at7 a clean verdict with a finding %s, out of the offered "
              "list: a human signs off: %r" % (key, said), said["human"] is True)
    after = dict(base, reviewVerdict="findings",
                 carried=[{"id": "1", "to": "B-1", "severity": "low"}])
    took = M.verdict(after, opts, ON)
    above = M.verdict(dict(after, carried=[
        {"id": "1", "to": "B-1", "severity": "low"},
        {"id": "2", "to": "B-1", "severity": "high"}]), opts, ON)
    check("at8 once the only findings are lows already carried the drive signs "
          "off; THE TWIN, a carried high among them, names a human: %r %r"
          % (took, above),
          took["default"] == "sign-off" and took["human"] is False
          and above["human"] is True)


def _phase_tree_cases(check):
    """The drive makes a phase's tree itself only for the standard branch
    from its parent with no tree there; each fact turned names a human, and
    `here` is never the drive's."""
    made = ("make-tree", "here")
    std = _facts(standardBranch=True, treeExists=False)
    took = M.verdict({"decision": "phase-tree"}, made, std)
    check("ap1 make-tree|here, the standard branch, no tree there, the setting "
          "on: the drive takes make-tree: %r" % (took,),
          took["default"] == "make-tree" and took["human"] is False)
    twins = [("not standard", M.verdict({"decision": "phase-tree"}, made,
                                        _facts(standardBranch=False,
                                               treeExists=False))),
             ("tree there", M.verdict({"decision": "phase-tree"}, made,
                                      _facts(standardBranch=True,
                                             treeExists=True,
                                             treeWhy="/x/repo-P1 is there"))),
             ("held elsewhere", M.verdict({"decision": "phase-tree"},
                                          ("go-there", "block"), std)),
             ("off", M.verdict({"decision": "phase-tree"}, made,
                               _facts(enabled=False, standardBranch=True,
                                      treeExists=False)))]
    check("ap2 THE TWINS: a branch that is not the standard one, a tree "
          "already there (its words in the reason), the branch held by another "
          "worktree and the setting off each name a human: %r" % (twins,),
          all(v["human"] is True for _n, v in twins)
          and "/x/repo-P1 is there" in twins[1][1]["reason"]
          and twins[2][1]["default"] is None
          and twins[3][1]["default"] == "make-tree")
    check("ap3 here - the branch cut in the checkout the drive runs in - is "
          "never the drive's default: %r" % ([v["default"] for _n, v in twins],),
          all(v["default"] != "here" for _n, v in twins + [("took", took)])
          and M.DRIVE_ANSWERS["phase-tree"][0] == "make-tree")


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
    _harness.stage(check, "as", _session_widen_cases)
    _harness.stage(check, "at", _triage_cases)
    _harness.stage(check, "ar", _record_cases)
    _harness.stage(check, "ap", _phase_tree_cases)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__autonomy.py --selftest\n")
    raise SystemExit(2)
