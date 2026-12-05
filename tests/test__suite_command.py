#!/usr/bin/env python3
"""
The cases for `_suite_command.py` - which command runs the suites a task adds.

These call the functions directly. What the writer's prompt does with the
answers is held by the `ws` and `wp` cases in `test_audit_lookup.py`.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _suite_command as M                         # noqa: E402

_SUITE = "tests/test_refund.py"
_SWEEP = "python3 tools/sweep-selftests.py"


def _cut_cases(check):
    """`own_suite_command`: a declared command cut down to the task's suites."""
    cut = M.own_suite_command
    whole = "%s %s tests/test_other.py tools/_suite.py" % (_SWEEP, _SUITE)
    got = cut(whole, [_SUITE])
    check("sc1 the cut keeps the runner and drops every other path it is "
          "handed: %r" % (got,), got == "%s %s" % (_SWEEP, _SUITE))
    module_run = "python3 -m pytest tests/test_other.py %s -q" % (_SUITE,)
    shapes = (cut(module_run, [_SUITE]),
              cut("python3 a.py %s && vermin x.py" % (_SUITE,), [_SUITE]),
              cut(whole, ["tests/test_absent.py"]))
    check("sc2 the cut reads the command's shape: a module run has no script, "
          "so its first path is a suite and is dropped; a compound command and "
          "one naming none of the task's suites are not cut: %r" % (shapes,),
          shapes == ("python3 -m pytest %s -q" % (_SUITE,), None, None))
    rooted = cut("python3 $ROOT/tools/sweep-selftests.py %s tests/test_other.py"
                 % (_SUITE,), [_SUITE])
    check("sc3 a $ROOT word stays unquoted in the cut: %r" % (rooted,),
          rooted == "python3 $ROOT/tools/sweep-selftests.py %s" % (_SUITE,))
    only = "%s --only=tests/test_other.py" % (_SWEEP,)
    kept = cut("%s %s" % (only, _SUITE), [_SUITE])
    check("sc4 a --only=<suite> word is a flag the cut keeps whole: %r" % (kept,),
          kept == "%s %s" % (only, _SUITE))


def _plan(gate, spelled=()):
    """A plan whose one task gates on `gate`; `spelled` is a phase gate, where
    the plan can show a runner handed a suite path."""
    task = {"id": "P1.1", "tests": {"gate": list(gate)}}
    return {"meta": {"buildCommands": {}},
            "phases": [{"id": "P1", "testGate": list(spelled), "tasks": [task]}]}


def _coverage(gate, spelled=(), listed=(), suites=(_SUITE,)):
    return M.suite_coverage(_plan(gate, spelled), [(c, c) for c in gate],
                            list(listed), list(suites))


def _coverage_cases(check):
    """`suite_coverage`: `(derived, unrun)` for the suites nothing listed runs."""
    spelled = ("%s tests/test_other.py" % (_SWEEP,),)
    known = M.suite_taking_runners(_plan((_SWEEP,), spelled))
    check("sc5 a runner is known to take suites from the plan's own spelling, "
          "for the kind it is spelled with: %r" % (known,),
          known == {("script", "tools/sweep-selftests.py"): {".py"}})
    given = _coverage((_SWEEP,), spelled)
    check("sc6 an unrun suite is handed to the declared step of a known "
          "runner: %r" % (given,),
          given == (["%s %s" % (_SWEEP, _SUITE)], []))
    named = _coverage((_SWEEP,), listed=("%s %s" % (_SWEEP, _SUITE),))
    whole = _coverage((_SWEEP,), spelled, listed=(_SWEEP,))
    check("sc7 a suite a listed command names, or runs as a whole run, gets "
          "neither a command nor a line: %r" % ((named, whole),),
          named == ([], []) and whole == ([], []))
    bare = _coverage(())
    check("sc8 with no gate command the line says so: %r" % (bare,),
          bare == ([], ["%s: no command to run it is given - the task declares "
                        "no gate command" % (_SUITE,)]))
    unknown = _coverage((_SWEEP,))
    check("sc9 a runner the plan never hands a suite is given none, with the "
          "reason: %r" % (unknown,),
          unknown == ([], ["%s: no command to run it is given - no declared "
                           "command names it, and none is a single command "
                           "known to take suite paths" % (_SUITE,)]))
    ui = "tests/ui.test.js"
    other_kind = _coverage((_SWEEP,), spelled, suites=(ui,))
    check("sc10 a runner handed only another kind of suite is not handed this "
          "one, and the line names the kinds: %r" % (other_kind,),
          other_kind == ([], [
              "%s: no command to run it is given - no declared command names "
              "it, and the plan hands tools/sweep-selftests.py only .py suite "
              "paths" % (ui,)]))
    fixture = _coverage((_SWEEP,), spelled, suites=("fixtures/rates.json",))
    check("sc11 an added file that is no suite is asked about nowhere: %r"
          % (fixture,), fixture == ([], []))


def _naming_cases(check):
    """`naming_command`, `suite_command`'s first answer: the gate command
    naming a `tests.add` file as a path of its own - never one holding the name
    inside a longer one, and never on an entry naming no file, whose empty name
    is inside every command."""
    reader = M.naming_command
    task = {"id": "P1.1", "tests": {"mode": "tdd", "add": [
        "tests/test_a.py: a case", ": the case alone"]}}
    old = ("old", "python3 tests/test_a.py_old")
    own = ("own", "python3 -m pytest tests/test_a.py::test_x -q")
    whole = ("all", "python3 -m pytest")
    check("rm1 the command naming tests/test_a.py as a path of its own is the "
          "one picked, past one that names tests/test_a.py_old: %r"
          % (reader(task, [whole, old, own]),),
          reader(task, [whole, old, own]) == own[1])
    check("rm2 a command naming only a longer path that begins with the file's "
          "name is not the file's command - the substring reading's quirk: %r"
          % (reader(task, [old]),), reader(task, [old]) is None)
    bare = {"id": "P1.2", "tests": {"mode": "tdd", "add": [": the case alone"]}}
    check("rm3 an entry naming no file picks no command, a whole-project gate "
          "included: %r" % (reader(bare, [whole]),), reader(bare, [whole]) is None)
    spelled = [reader(task, [("a", "python3 ./tests/test_a.py")]),
               reader(task, [("b", 'python3 "tests/test_a.py" --selftest')]),
               reader(task, [("c", "node --test=tests/test_a.py")])]
    check("rm4 THE ALLOW TWIN: the file spelled with ./, quoted, or after an `=` "
          "is still the file: %r" % (spelled,), all(spelled))
    listed = [reader(task, [("d", "python3 -m pytest tests/test_a.py,tests/b.py")]),
              reader(task, [("e", "python3 tests/test_a.py;echo done")]),
              reader(task, [("f", "python3 $ROOT/tests/test_a.py")]),
              reader(task, [("g", "python3 ${ROOT}/tests/test_a.py")])]
    check("rm5 a comma or semicolon ends the path, and a `$VAR/` prefix leads "
          "it: %r" % (listed,), all(listed))
    glued = [reader(task, [("h", "python3 tests/test_a.py;x/tests/test_a.pyc")]),
             reader(task, [("i", "python3 xtests/test_a.py")]),
             reader(task, [("j", "python3 $ROOT/xtests/test_a.py")])]
    check("rm6 THE DENY TWIN: a longer name glued on either side is still not "
          "the file - only the first command words it: %r" % (glued,),
          glued[0] == "python3 tests/test_a.py;x/tests/test_a.pyc"
          and glued[1] is None and glued[2] is None)
    base = {"id": "P1.3", "tests": {"mode": "tdd", "add": ["test_a.py: a case"]}}
    one = reader(base, [whole, ("own", "python3 tests/test_a.py")])
    two = reader(base, [("x", "python3 tests/test_a.py lib/test_a.py")])
    check("rm7 a bare basename in tests.add is the file when exactly one path a "
          "gate command names ends in /<basename>, and no file when two do: %r"
          % ((one, two),), one == "python3 tests/test_a.py" and two is None)



# The shape the measurement hit: the gate entry is the plan's bare selftests
# runner, which names no file, and the plan records the runner's spelling.
_BARE_RUNNER = "python3 tools/sweep-selftests.py"
_ADDED = "tests/test_audit_task.py"


def _tdd_plan(spelling=_BARE_RUNNER + " {paths}", phase_spelled=()):
    task = {"id": "P1.1", "title": "t", "files": ["a.py"],
            "tests": {"mode": "tdd", "add": ["%s: a case" % (_ADDED,)]}}
    meta = {"buildCommands": {"selftests": _BARE_RUNNER}}
    if spelling is not None:
        meta["phaseGate"] = {"derived": {"spelling": spelling}}
    phase = {"id": "P1", "testGate": ["selftests"] + list(phase_spelled),
             "tasks": [task]}
    return {"meta": meta, "phases": [phase]}, phase, task


def _derived_cases(check):
    """`suite_command`: past the gate command naming the file, the command the
    writer's prompt derives for the task's suites, and the drive's
    `writer_test_text` answering with it byte for byte."""
    import _loader
    lookup = _loader.load_script("audit-lookup.py", modname="audit_lookup")
    drive = _loader.load_script("drive-phase.py", modname="drive_phase")
    manifest, phase, task = _tdd_plan()
    want = "%s %s" % (_BARE_RUNNER, _ADDED)
    got = M.suite_command(manifest, phase, task)
    prompt = lookup.compose_writer_prompt(
        manifest, phase, task, slow=[("selftests", 10 ** 9, 3)])
    line = "- %s (%s)" % (want, M.GIVEN_SUITES_NOTE)
    check("sc12 a tdd task whose gate entry is the bare selftests runner gets "
          "the command the brief derives for its tests.add file: %r" % (got,),
          got == (want, None))
    check("sc13 the brief lists that command once, under the given-suites "
          "note: %r" % ([x for x in prompt if _ADDED in x],),
          prompt.count(line) == 1)
    text = drive.writer_test_text(manifest, phase, task)
    check("sc14 writer_test_text returns the brief's line without its note, "
          "byte for byte: %r" % (text,),
          text[0] is not None and "- %s (%s)" % (text[0], M.GIVEN_SUITES_NOTE)
          == line and text[1] is None)
    named = _tdd_plan(phase_spelled=("%s %s -q" % (_BARE_RUNNER, _ADDED),))
    first = M.suite_command(*named)
    check("sc15 a gate command naming the file is still the answer before any "
          "derived one: %r" % (first,),
          first == ("%s %s -q" % (_BARE_RUNNER, _ADDED), None))
    unspelled = _tdd_plan(spelling=None)
    refused = M.suite_command(*unspelled)
    brief = lookup.compose_writer_prompt(
        unspelled[0], unspelled[1], unspelled[2], slow=[("selftests", 10 ** 9, 3)])
    reason = [x[2:] for x in brief
              if x.startswith("- %s: no command" % (_ADDED,))]
    check("sc16 THE REFUSAL TWIN: a plan spelling no runner with a suite gets "
          "no command, and the basis is the brief's own reason line: %r"
          % ((refused, reason),),
          refused[0] is None and reason == [refused[1]]
          and "no command to run it is given" in refused[1])
    told = drive.writer_test_text(*unspelled)
    check("sc17 writer_test_text answers the refusal with that same basis: %r"
          % (told,), told == refused)


def _own_plan(gate, add):
    """A tdd task whose own gate is `gate` and whose tests.add is `add`."""
    task = {"id": "P1.1", "title": "t", "files": ["a.py"],
            "tests": {"mode": "tdd", "add": ["%s: a case" % (a,) for a in add],
                      "gate": list(gate)}}
    phase = {"id": "P1", "testGate": [], "tasks": [task]}
    return {"meta": {"buildCommands": {}}, "phases": [phase]}, phase, task


def _own_cases(check):
    """`suite_command` runs exactly the suites tests.add names, and the
    writer's prompt lists that string, from the same call."""
    import _loader
    lookup = _loader.load_script("audit-lookup.py", modname="audit_lookup")
    whole = "%s tests/test_a.py tests/test_b.py" % (_BARE_RUNNER,)
    own = "%s tests/test_a.py" % (_BARE_RUNNER,)
    plan = _own_plan([whole], ["tests/test_a.py"])
    got = M.suite_command(*plan)
    prompt = lookup.compose_writer_prompt(*plan)
    line = "- %s (%s)" % (own, lookup.OWN_SUITES_NOTE)
    check("sc18 a gate entry naming the task's tests.add file among other "
          "suites is cut to the task's own: %r" % (got,), got == (own, None))
    check("sc19 the writer prompt lists that same string once, the whole "
          "entry still listed: %r" % (prompt,),
          prompt.count(line) == 1 and prompt.count("- %s" % (whole,)) == 1)
    alone = _own_plan([own], ["tests/test_a.py"])
    kept = M.suite_command(*alone)
    told = lookup.compose_writer_prompt(*alone)
    check("sc20 THE TWIN: a gate entry naming only the task's suite is "
          "returned unchanged, and the prompt names it on one line: %r"
          % ((kept, [x for x in told if x.startswith("- python3")]),),
          kept == (own, None)
          and [x for x in told if x.startswith("- python3")] == ["- %s" % (own,)])
    compound = "ruff check . && %s" % (whole,)
    uncut = M.suite_command(*_own_plan([compound], ["tests/test_a.py"]))
    check("sc21 a naming command the cut cannot rewrite runs uncut, and the "
          "basis says so: %r" % (uncut,),
          uncut[0] == compound and uncut[1] is not None and "uncut" in uncut[1])
    # Two runners: the sweep is spelled with .py suites, a node runner with
    # .js ones, and the task adds one of each.
    js = "node tools/run-js.mjs"
    task = {"id": "P1.1", "title": "t", "files": ["a.py"],
            "tests": {"mode": "tdd",
                      "add": ["tests/test_a.py: a", "tests/ui.test.js: b"]}}
    phase = {"id": "P1", "testGate": [
        "selftests", "jstests", "%s tests/test_other.py" % (_BARE_RUNNER,),
        "%s tests/other.test.js" % (js,)], "tasks": [task]}
    two = ({"meta": {"buildCommands": {"selftests": _BARE_RUNNER, "jstests": js}},
            "phases": [phase]}, phase, task)
    refused = M.suite_command(*two)
    derived = ["%s tests/test_a.py" % (_BARE_RUNNER,), "%s tests/ui.test.js" % (js,)]
    check("sc22 two derived commands of different runners are no one command: "
          "None, the basis naming both: %r" % (refused,),
          refused[0] is None and all("`%s`" % (c,) in refused[1] for c in derived))
    # Both bare runs slow, so no listed whole run covers the suites.
    brief = lookup.compose_writer_prompt(
        *two, slow=[("selftests", 10 ** 9, 3), ("jstests", 10 ** 9, 3)])
    check("sc23 ...and the writer prompt lists each of them once, under the "
          "given-suites note: %r" % ([x for x in brief if "test_a" in x or "ui.test" in x],),
          all(brief.count("- %s (%s)" % (c, M.GIVEN_SUITES_NOTE)) == 1
              for c in derived))


def _all_suites_cases(check):
    """Every suite tests.add names is run by the one command red-first runs,
    or the answer is None with a basis naming the suites left unrun - never a
    cut of the first naming entry alone. A cut that is possible is made: a
    bare-basename tests.add entry and a command behind `meta.nodePreamble`."""
    import _loader
    a, b = "tests/test_a.py", "tests/test_b.py"
    both = M.suite_command(*_own_plan([
        "%s %s tests/test_x.py" % (_BARE_RUNNER, a),
        "%s %s tests/test_y.py" % (_BARE_RUNNER, b)], [a, b]))
    check("sc24 added suites named by two entries of one runner are run by one "
          "command over both, and by no suite the task did not add: %r" % (both,),
          both == ("%s %s %s" % (_BARE_RUNNER, a, b), None))
    split = M.suite_command(*_own_plan([
        "%s %s" % (_BARE_RUNNER, a), "python3 -m pytest %s" % (b,)], [a, b]))
    check("sc25 added suites named by entries of two runners are no one "
          "command, and the basis names every suite left unrun: %r" % (split,),
          split[0] is None and split[1] is not None
          and a in split[1] and b in split[1])
    unnamed = M.suite_command(*_own_plan(
        ["%s %s tests/test_x.py" % (_BARE_RUNNER, a)], [a, b]))
    check("sc26 an added suite no entry names is run beside the cut, by the "
          "same runner the plan spells with that kind of suite: %r" % (unnamed,),
          unnamed == ("%s %s %s" % (_BARE_RUNNER, a, b), None))
    bare = M.suite_command(*_own_plan(
        ["%s %s tests/test_x.py" % (_BARE_RUNNER, a)], ["test_a.py"]))
    check("sc27 a bare-basename tests.add entry is cut to the one path the "
          "gate names for it: %r" % (bare,),
          bare == ("%s %s" % (_BARE_RUNNER, a), None))
    lead = "export PATH=/opt/node/bin:$PATH"
    plan = _own_plan(["%s %s tests/test_x.py" % (_BARE_RUNNER, a)], [a])
    plan[0]["meta"]["nodePreamble"] = lead
    pre = M.suite_command(*plan)
    check("sc28 a command behind meta.nodePreamble is cut, the preamble kept "
          "in front: %r" % (pre,),
          pre == ("%s && %s %s" % (lead, _BARE_RUNNER, a), None))
    redirected = "%s %s tests/test_x.py > out.txt" % (_BARE_RUNNER, a)
    plan = _own_plan([redirected], [a])
    plan[0]["meta"]["nodePreamble"] = lead
    told = M.suite_command(*plan)
    check("sc29 an uncut command's basis says why truthfully: a redirection "
          "behind the preamble is not called a compound command: %r" % (told,),
          told[0] == "%s && %s" % (lead, redirected) and told[1] is not None
          and "uncut" in told[1] and "compound" not in told[1])
    drive = _loader.load_script("drive-phase.py", modname="drive_phase_uncut")
    compound = "ruff check . && %s %s tests/test_x.py" % (_BARE_RUNNER, a)
    plan = _own_plan([compound], [a])
    argv, why = drive.writer_test_command(*plan)
    drive.red_args = lambda *args, **kw: []
    drive.red_reading = lambda ctx, task, args: (
        {"status": "proved", "basis": "new case red at HEAD"}, {}, None)
    drive.tree_head = lambda ctx, tree=None: "abc1234"
    block = drive.writer_prove({"gitRoot": ".", "manifest": "m"}, *plan)[0]
    check("sc30 the runs-uncut basis reaches the brief's command and the "
          "proof block the return is filed with: %r" % ((argv, why, block),),
          argv is not None and why is not None and "uncut" in why
          and isinstance(block, dict) and why in str(block.get("basis")))


def _option_value_cases(check):
    """A word directly after an option written without `=` may be its value:
    a cut never drops or moves it, and a command whose task suites stand only
    there runs uncut, with a basis saying why."""
    cut = M.own_suite_command
    a, b = "tests/test_a.py", "tests/test_b.py"
    pairs = (
        ("python3 -m pytest -c pytest.ini %s %s" % (a, b), [a],
         "python3 -m pytest -c pytest.ini %s" % (a,)),
        ("npx vitest run --config vitest.config.ts tests/a.test.ts tests/b.test.ts",
         ["tests/a.test.ts"], "npx vitest run --config vitest.config.ts tests/a.test.ts"),
        ("python3 -m pytest -p no:cacheprovider %s %s" % (a, b), [a],
         "python3 -m pytest -p no:cacheprovider %s" % (a,)),
        ("python3 -m pytest --ignore tests/test_old.py %s" % (a,), [a],
         "python3 -m pytest --ignore tests/test_old.py %s" % (a,)))
    got = [cut(command, added) for command, added, _want in pairs]
    check("sc31 a cut keeps every option's separate value in place (-c, "
          "--config, -p, --ignore): %r" % (got,),
          got == [want for _c, _a, want in pairs])
    sweep = cut("%s %s %s" % (_SWEEP, a, b), [a])
    check("sc32 THE OTHER DIRECTION: the sweep shape, with no option, is still "
          "cut to the task's suite: %r" % (sweep,), sweep == "%s %s" % (_SWEEP, a))
    gate = "python3 -m pytest -c pytest.ini %s" % (a,)
    alone = M.suite_command(*_own_plan([gate], [a]))
    check("sc33 a gate entry naming only the task's suite after an option's "
          "value is returned unchanged: %r" % (alone,), alone == (gate, None))
    ambiguous = "python3 -m pytest -x %s %s" % (a, b)
    kept = cut(ambiguous, [a])
    uncut = M.suite_command(*_own_plan([ambiguous], [a]))
    check("sc34 a task suite standing only where an option's value may is not "
          "cut - the command runs uncut, with a basis saying why: %r"
          % ((kept, uncut),),
          kept is None and uncut[0] == ambiguous and uncut[1] is not None
          and "option's value" in uncut[1])
    quiet = cut("python3 -m pytest -q %s %s" % (a, b), [a])
    check("sc35 an output-only option takes no value, so the path after it is "
          "still cut: %r" % (quiet,), quiet == "python3 -m pytest -q %s" % (a,))


def _cases(check):
    _cut_cases(check)
    _option_value_cases(check)
    _coverage_cases(check)
    _naming_cases(check)
    _derived_cases(check)
    _own_cases(check)
    _all_suites_cases(check)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__suite_command.py --selftest\n")
    raise SystemExit(2)
